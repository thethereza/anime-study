"""Resumable parallel extraction, contextual annotation, and best-effort rendering."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

from annotate import validate, normalized
from batch import (codex_batch, claude_batch, destinations, utc, stage, cpu_seconds,
                   TOKEN_FIELDS, recover_frames)
from media import probe, read, save
from progress import Progress
from render import Layout, fontpath, render, video_encoder
from transcribe import transcribe
from enrich import enrich


def select_results(cues, answers, mode, layout="band"):
    """Keep supported groups, separate advisories from unusable coverage."""
    study, issues, fallback = [], [], []
    expanded=layout=="expanded"
    layout=None if expanded else Layout(1280,fontpath("Noto Sans CJK JP"),fontpath("DejaVu Sans"),False,"band")
    for cue, answer in zip(cues, answers, strict=True):
        if answer.get("cue_type") == "song" or (
            answer.get("cue_type") == "non_dialogue" and not normalized(cue.get("asr_evidence",""))):
            issues.append(dict(id=cue["id"],start=cue["start"],end=cue["end"],
                               severity="skipped",reason=answer["cue_type"]))
            continue
        warning=answer.get("warning","").strip()
        item={k:v for k,v in answer.items() if k not in {"warning","cue_type"}}
        reason=""
        try:
            if not normalized(cue["ja"]) and not normalized(cue.get("asr_evidence","")):
                raise ValueError("No recoverable Japanese in the source transcription")
            checked=validate([dict(cue,ja=item["ja"])],[item])[0]
            if mode=="study-pronunciation" and any(not g["romaji"].isascii() for g in checked["groups"]):
                raise ValueError("Pronunciation must use English sound spellings")
            if not expanded:
                layout.arrange(checked)
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            reason=str(exc)
            # Preserve a supported English reading for a failed phrase cue.
            if cue["evidence"] and not cue.get("subtitle_uncertain"):
                checked=dict(cue,groups=[],english=cue["evidence"])
                try:
                    if not expanded:
                        layout.arrange(checked)
                except ValueError:
                    checked=None
                if checked:
                    fallback.append(cue["id"])
            else:
                checked=None
            issues.append(dict(id=cue["id"],start=cue["start"],end=cue["end"],
                               severity="unusable",reason=reason))
        if checked:
            study.append(checked)
        if warning:
            issues.append(dict(id=cue["id"],start=cue["start"],end=cue["end"],
                               severity="advisory",reason=warning))
    return study,fallback,issues


def context_rows(cues):
    """Keep model context compact; detailed token evidence remains on disk."""
    fields=("id","start","end","ja","evidence","evidence_source","alignment_uncertain","asr_evidence")
    return [{k:c[k] for k in fields if k in c} for c in cues]



# Each later-stage checkpoint carries the quality/usage metadata needed to avoid
# replaying completed upstream work. Source and settings are checked by cache digest.
CHECKPOINT_META = ("warnings", "annotation_calls", "subtitle_detection", "vision_fallback",
                   "cue_count", "coverage", "issues", "subtitle_only_cue_count",
                   "expanded_study_file", "word_analysis_cues", "transcription_compute")


def saved_stage(cache, layout, previous):
    for filename, stage_name in (("render-ready.json", "render"), ("validated.json", "enrich")):
        path=cache/filename
        if path.is_file():
            record=read(path)
            if record.get("layout")==layout and (cache/record["study_file"]).is_file():
                return stage_name,record,read(cache/record["study_file"])
    # Support completed validation/enrichment from releases before stage manifests.
    if (previous.get("status")=="failed" and previous.get("layout")==layout
            and previous.get("checkpoint_directory")==str(cache)
            and previous.get("stages",{}).get("render",{}).get("status")=="failed"):
        name="study-expanded.json" if layout=="expanded" else "study.json"
        if (cache/name).is_file():
            record=dict(layout=layout,study_file=name,
                        meta={k:previous[k] for k in CHECKPOINT_META if k in previous})
            return "render",record,read(cache/name)
    return None,None,None


def save_stage(cache, filename, layout, study_file, meta):
    save(cache/filename,dict(layout=layout,study_file=study_file,
                            meta={k:meta[k] for k in CHECKPOINT_META if k in meta}))


def run(video, mode, work, model, whisper, annotation_model, roi, track, provider="codex", hz=4, layout="expanded"):
    video,work=Path(video),Path(work)
    work.mkdir(parents=True,exist_ok=True)
    output,sidecar=destinations(video,mode)
    meta=dict(schema_version=2,source=video.name,mode=mode,started_at=utc(),status="failed",
              provider=provider,requested_model=annotation_model or None,
              whisper_model=Path(model).name,audio_track=track,roi=roi,sampling_hz=hz,layout=layout,
              stages={},warnings=[],annotation_calls=[],subscription_credits=None,
              credit_status="Only provider-reported token usage is available")
    previous=read(work/"result.json") if (work/"result.json").is_file() else {}
    progress=Progress(work)
    initial_cpu=cpu_seconds()
    started=time.monotonic()
    shared_mode=0o600
    error=None
    try:
        if hz not in (2,4,8):
            raise ValueError("Subtitle sampling rate must be 2, 4 or 8 FPS")
        if layout not in ("expanded","band","outline"):
            raise ValueError("Unknown output layout")
        source=video.stat()
        shared_mode|=source.st_mode & 0o444
        width,height,duration=probe(video)
        meta["input"]=dict(width=width,height=height,duration_seconds=duration,
                           bytes=source.st_size,mtime_ns=source.st_mtime_ns)
        fingerprint=dict(version=4,video=str(video.resolve()),size=source.st_size,
                         mtime=source.st_mtime_ns,model=str(Path(model).resolve()),
                         model_size=Path(model).stat().st_size,roi=roi,track=track,hz=hz,
                         mode=mode,provider=provider,annotation_model=annotation_model)
        digest=hashlib.sha256(json.dumps(fingerprint,sort_keys=True).encode()).hexdigest()
        cache=work/"cache"/digest[:20]
        cache.mkdir(parents=True,exist_ok=True)
        save(cache/"inputs.json",fingerprint)
        meta["checkpoint_directory"]=str(cache)
        if (cache/"usage.json").is_file():
            meta["annotation_calls"]=read(cache/"usage.json")
        annotate=claude_batch if provider=="claude" else codex_batch
        cpu=os.cpu_count() or 4
        def ocr_task():
            if (cache/"ocr.json").is_file():
                progress.reuse("ocr")
                return read(cache/"ocr.json")
            from subtitle_events import extract
            progress.update("ocr",0,"Sampling subtitle region")
            if not (cache/"ocr.json").is_file():
                extract(video,roi,hz,cache/"ocr.json",cache,
                        progress=lambda p,d:progress.update("ocr",p,d))
            progress.done("ocr","Subtitle evidence saved")
            return read(cache/"ocr.json")

        def asr_task():
            if (cache/"asr.json").is_file():
                progress.reuse("transcribe")
                return read(cache/"asr.json")
            progress.update("transcribe",0,"Decoding Japanese audio")
            if not (cache/"asr.json").is_file():
                transcribe(str(video),model,cache/"asr.json",whisper,track,
                           checkpoint=cache/"audio",
                           threads=cpu,
                           progress=lambda p,d:progress.update("transcribe",p,d))
            progress.done("transcribe","Timestamped Japanese saved")
            return read(cache/"asr.json")

        with stage("processing",meta):
            resume,record,study=saved_stage(cache,layout,previous)
            if record:
                meta.update(record["meta"])
                if (cache/"usage.json").is_file():
                    meta["annotation_calls"]=read(cache/"usage.json")
                meta["resumed_from"]=resume
                for name in ("ocr","transcribe","align","recovery","annotate","validate"):
                    progress.reuse(name)
                fallback=[r["id"] for r in meta.get("issues",[]) if r["severity"]=="unusable"
                          and any(c["id"]==r["id"] and not c.get("groups") for c in study)]
                unusable=[r for r in meta.get("issues",[]) if r["severity"]=="unusable"]
            else:
                with ThreadPoolExecutor(max_workers=2) as pool:
                    ocr_future=pool.submit(ocr_task)
                    speech_future=pool.submit(asr_task)
                    # Keep both independent checkpoints even when the other stage fails.
                    ocr=speech=None
                    try:
                        ocr=ocr_future.result()
                    except Exception as exc:
                        meta["warnings"].append(f"Subtitle extraction failed: {exc}")
                        progress.update("ocr",detail="Failed; retaining speech evidence",status="failed")
                    try:
                        speech=speech_future.result()
                    except Exception as exc:
                        meta["warnings"].append(f"Transcription failed: {exc}")
                        progress.update("transcribe",detail="Failed; retaining subtitle evidence",status="failed")
                if not speech:
                    raise ValueError("No Japanese speech recovered. Completed OCR is checkpointed.")
                if ocr is None:
                    ocr=dict(cues=[],events=[],stats={})
                meta["subtitle_detection"]=ocr["stats"]
                progress.update("recovery",0,"Checking isolated missing subtitles")
                if (cache/"ocr-reviewed.json").is_file():
                    ocr=read(cache/"ocr-reviewed.json")
                elif len(ocr["cues"]) or len(speech)<=8:
                    def frame_annotate(*args,**kwargs):
                        progress.update("recovery",min(95,meta.get("vision_fallback",{}).get("attempted",0)/8*100),
                                        "Reading an uncertain subtitle frame")
                        return annotate(*args,**kwargs)
                    ocr=recover_frames(ocr,speech,video,cache,frame_annotate,mode,annotation_model,meta)
                    save(cache/"usage.json",meta["annotation_calls"])
                else:
                    meta["warnings"].append("Broad OCR failure; using speech timing and skipping broad image analysis")
                progress.done("recovery","Subtitle review saved")
                progress.update("align",0,"Matching Japanese tokens to subtitle transitions")
                from alignment import align
                cues=align(ocr,speech)
                if not cues:
                    raise ValueError("No usable dialogue timeline")
                save(cache/"cues.json",cues)
                meta["cue_count"]=len(cues)
                progress.done("align",f"Matched {len(cues)} display cues")
                progress.update("annotate",0,"Preparing contextual annotations")
                prior_calls=read(cache/"usage.json") if (cache/"usage.json").is_file() else []
                meta["annotation_calls"]=prior_calls
                answers=[]
                for start in range(0,len(cues),12):
                    checkpoint=cache/f"answers-{start//12:05d}.json"
                    targets=cues[start:start+12]
                    packet=dict(targets=[c["id"] for c in targets],cues=context_rows(cues[max(0,start-3):start+15]))
                    progress.update("annotate",start/len(cues)*100,
                                    f"Cues {start+1}–{min(len(cues),start+12)} / {len(cues)}")
                    if checkpoint.is_file():
                        batch=read(checkpoint)
                    else:
                        try:
                            batch=annotate(packet,mode,meta["annotation_calls"],meta["warnings"],annotation_model)
                        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                            meta["warnings"].append(f"Annotation batch at cue {start+1} failed: {exc}")
                            batch=[dict(id=c["id"],ja="",groups=[],english="",
                                        warning="Annotation unavailable",cue_type="unclear") for c in targets]
                        else:
                            save(checkpoint,batch)
                        finally:
                            save(cache/"usage.json",meta["annotation_calls"])
                    answers.extend(batch)
                save(cache/"answers.json",answers)
                progress.done("annotate","Completed annotations saved by batch")

                # Revisit only a small set of suspect audio cues, with larger context.
                progress.update("recovery",0,"Checking isolated speech errors")
                suspect=[(i,c) for i,(c,a) in enumerate(zip(cues,answers))
                         if (not a["groups"] or a.get("cue_type")=="unclear") and a.get("cue_type") not in {"song","non_dialogue"}]
                # Per-file cap avoids restarting decoding on hundreds of fragments.
                for n,(index,cue) in enumerate(suspect[:4]):
                    review=cache/f"review-{cue['id']:05d}.json"
                    if review.is_file():
                        answers[index]=read(review)
                        continue
                    if cue["end"]-cue["start"]<.5:
                        continue
                    progress.update("recovery",n/max(1,min(4,len(suspect)))*100,
                                    f"Reviewing cue {cue['id']} with surrounding audio")
                    try:
                        repaired=cache/f"speech-review-{cue['id']}.json"
                        if not repaired.is_file():
                            transcribe(str(video),model,repaired,whisper,track,
                                       windows=[(max(0,cue["start"]-1),min(duration,cue["end"]+1))],
                                       threads=cpu)
                        packet=dict(targets=[cue["id"]],cues=context_rows(cues[max(0,index-2):index+3]),
                                    recovered_audio=read(repaired),
                                    review_instruction="Use surrounding audio only as context. Annotate the target utterance.")
                        answer=annotate(packet,mode,meta["annotation_calls"],meta["warnings"],annotation_model)[0]
                        answers[index]=answer
                        save(review,answer)
                    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError):
                        meta["warnings"].append(f"Speech review failed for cue {cue['id']}")
                    finally:
                        save(cache/"usage.json",meta["annotation_calls"])
                save(cache/"answers-reviewed.json",answers)
                progress.done("recovery",f"Reviewed up to {min(4,len(suspect))} suspect cues")
                progress.update("validate",0,"Validating individual cues")
                study,fallback,issues=select_results(cues,answers,mode,layout)
                save(cache/"issues.json",issues)
                save(cache/"study.json",study)
                unusable=[r for r in issues if r["severity"]=="unusable"]
                skipped=[r for r in issues if r["severity"]=="skipped"]
                meta["coverage"]=dict(total_cues=len(cues),rendered_cues=len(study),
                                      unusable_cues=len(unusable),skipped_cues=len(skipped),
                                      dialogue_seconds=sum(c["end"]-c["start"] for c in cues),
                                      unusable_seconds=sum(r["end"]-r["start"] for r in unusable))
                meta["issues"]=issues
                meta["subtitle_only_cue_count"]=len(fallback)
                meta["warnings"] += [f"Cue {r['id']}: {r['reason']}" for r in issues if r["severity"]!="skipped"]
                if not study:
                    raise ValueError("No usable study or English cues remain; extraction checkpoints are retained")
                progress.done("validate",f"Retained {len(study)} / {len(cues)} cues")
                save_stage(cache,"validated.json",layout,"study.json",meta)
            if resume=="render" and layout=="expanded":
                progress.reuse("enrich")
            elif layout=="expanded":
                progress.update("enrich",0,"Preparing word and grammar notes")
                study=enrich(study,mode,provider,annotation_model,cache/"word-analysis",
                             meta["annotation_calls"],meta["warnings"],
                             progress=lambda p,d:progress.update("enrich",p,d))
                save(cache/"usage.json",meta["annotation_calls"])
                save(cache/"study-expanded.json",study)
                meta["expanded_study_file"]=str(cache/"study-expanded.json")
                meta["word_analysis_cues"]=sum(bool(c.get("word_analysis")) for c in study)
                progress.done("enrich","Word and grammar notes saved")
            else:
                progress.update("enrich",100,"Not needed for this layout",status="skipped")
            save_stage(cache,"render-ready.json",layout,
                       "study-expanded.json" if layout=="expanded" else "study.json",meta)
            progress.update("render",0,"Preparing study overlay")
            with tempfile.NamedTemporaryFile(prefix=".anime-study-",suffix=".tmp",
                                             dir=output.parent,delete=False) as f:
                temporary=Path(f.name)
            try:
                render(str(video),study,temporary,width=1920 if layout=="expanded" else 1280,
                       style=layout,track=track,show_japanese=False,
                       english_only_ids=fallback,progress=lambda p,d:progress.update("render",p,d),
                       warnings=meta["warnings"])
                w,h,d=probe(temporary)
                if abs(d-duration)>.15:
                    raise ValueError("Encoded duration differs from source")
                temporary.chmod(shared_mode)
                temporary.replace(output)
                meta["output"]=dict(file=output.name,width=w,height=h,duration_seconds=d,
                                    bytes=output.stat().st_size,video_encoder=video_encoder())
            finally:
                temporary.unlink(missing_ok=True)
            progress.done("render","Video saved beside the source")
            meta["status"]="partial" if unusable else "completed_with_warnings" if meta["warnings"] else "completed"
    except (OSError,ValueError,RuntimeError,StopIteration,subprocess.SubprocessError) as exc:
        error=str(exc) or "Could not read video"
        meta["error"]=error
        for name,row in progress.data["stages"].items():
            if row["status"]=="running":
                progress.update(name,detail=error,status="failed")
    finally:
        if os.environ.get("ANIME_COMPUTE_STATUS"):
            try:
                meta["transcription_compute"] = read(os.environ["ANIME_COMPUTE_STATUS"])
            except (OSError, ValueError):
                pass
        meta["elapsed_seconds"]=round(time.monotonic()-started,3)
        meta["cpu_seconds"]=round(cpu_seconds()-initial_cpu,3)
        meta["completed_at"]=utc()
        meta["sampled_peak_rss_bytes"]=meta["stages"].get("processing",{}).get("sampled_peak_rss_bytes")
        meta["stages"].update({name:dict(seconds=row.get("seconds",0),cpu_seconds=None,
                                      sampled_peak_rss_bytes=None,status=row["status"],reused=row.get("reused",False))
                               for name,row in progress.data["stages"].items()})
        calls=meta["annotation_calls"]
        meta["tokens"]={key:sum(c.get("tokens",{}).get(key,0) for c in calls if c.get("tokens") is not None)
                       if any(key in (c.get("tokens") or {}) for c in calls) else None for key in TOKEN_FIELDS}
        meta["usage_complete"]=bool(calls) and all(c.get("tokens") is not None for c in calls)
        if provider=="codex":
            meta["codex_calls"]=calls
        if sidecar.is_file():
            try:
                previous=read(sidecar)
                meta["previous_attempts"]=previous.pop("previous_attempts",[])+[previous]
            except (OSError,ValueError,AttributeError):
                meta["warnings"].append("Previous metadata could not be read")
        try:
            save(sidecar,meta,mode=shared_mode)
        except OSError as exc:
            error=f"Could not save metadata: {exc}"
            meta.update(status="failed",error=error)
        save(work/"result.json",meta)
        progress.close()
    return error is None
