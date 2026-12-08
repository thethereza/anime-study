import json
import threading
from unittest.mock import patch
import tempfile
from pathlib import Path
import unittest

from alignment import align
from pipeline import select_results, run
from render import video_encoder
from progress import Progress
from media import read, save
from transcribe import timestamped, read_whisper


class PipelineTests(unittest.TestCase):
    def test_tokens_align_without_repeating_full_segment(self):
        ocr={"cues":[dict(start=1,end=2,text="First"),dict(start=2,end=3,text="Second")]}
        speech=[dict(start=1,end=3,text="はいどうも",tokens=[
            dict(start=1.1,end=1.8,text="はい"),dict(start=2.1,end=2.8,text="どうも")])]
        rows=align(ocr,speech)
        self.assertEqual([c["ja"] for c in rows],["はい","どうも"])
        self.assertEqual([(c["start"],c["end"]) for c in rows],[(1,2),(2,3)])

    def test_leading_name_tokens_do_not_make_extra_cues(self):
        ocr={"cues":[dict(start=0,end=4.5,text="Thanks to my items."),
                      dict(start=6,end=7.25,text="Irene-sama!"),
                      dict(start=8,end=9.5,text="Glad you are safe.")]}
        speech=[dict(start=0,end=4.04,text="アイテムです",tokens=[
                    dict(start=0,end=4,text="アイテムです")]),
                dict(start=4.04,end=9.46,text="アイリーン様 よくぞご無事で",tokens=[
                    dict(start=4.1,end=4.5,text="ア"),
                    dict(start=4.5,end=7,text="イリーン様"),
                    dict(start=7.8,end=9.4,text=" よくぞご無事で")])]
        cues=align(ocr,speech)
        self.assertEqual(len(cues),3)
        self.assertEqual(cues[0]["ja"],"アイテムです")
        self.assertTrue(cues[1]["ja"].startswith("アイリーン"))
        self.assertIn("アイリーン様",cues[2]["asr_evidence"])

    def test_advisories_do_not_discard_usable_dialogue(self):
        cue=dict(id=1,start=0,end=3,ja="はい",evidence="Yes.")
        answer=dict(id=1,ja="はい",english="Yes.",warning="Spelling uncertain",
                    groups=[dict(ja="はい",romaji="hai",gloss="yes")],cue_type="dialogue")
        study,fallback,issues=select_results([cue],[answer],"study")
        self.assertEqual(len(study),1)
        self.assertEqual(issues[0]["severity"],"advisory")

    def test_song_skips_and_unusable_cue_falls_back(self):
        cues=[dict(id=1,start=0,end=3,ja="はい",evidence="Yes."),
              dict(id=2,start=3,end=6,ja="歌",evidence="Song")]
        answers=[dict(id=1,ja="",groups=[],english="",warning="Unclear",cue_type="unclear"),
                 dict(id=2,ja="",groups=[],english="",warning="",cue_type="song")]
        study,fallback,issues=select_results(cues,answers,"study")
        self.assertEqual([s["id"] for s in study],[1])
        self.assertEqual(fallback,[1])
        self.assertEqual([s["severity"] for s in issues],["unusable","advisory","skipped"])

    def test_progress_exposes_concurrent_stages(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Progress(Path(folder))
            try:
                p.update("ocr",25,"frames")
                p.update("transcribe",15,"audio")
                data=read(Path(folder)/"stage.json")
                self.assertEqual(data["stage"],"ocr + transcribe")
                self.assertEqual(data["stages"]["ocr"]["percent"],25)
            finally:
                p.close()

    def test_parallel_extraction_and_checkpoint_reuse(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            source=root/"input.mp4"
            source.write_bytes(b"fixture")
            model=root/"model.bin"
            model.write_bytes(b"model")
            barrier=threading.Barrier(2)
            def ocr(video,roi,hz,out,work,**kwargs):
                barrier.wait(timeout=5)
                save(out,{"cues":[dict(start=.5,end=3,text="Yes.")],"events":[],"stats":{}})
            def speech(video,model,out,*args,**kwargs):
                barrier.wait(timeout=5)
                save(out,[dict(start=.5,end=3,text="はい",tokens=[
                    dict(start=.6,end=2.8,text="はい")])])
            def annotate(packet,*args):
                return [dict(id=1,ja="はい",english="Yes.",warning="",
                             groups=[dict(ja="はい",romaji="hai",gloss="yes")],cue_type="dialogue")]
            def render(video,study,out,**kwargs):
                Path(out).write_bytes(b"encoded")
            def words(packet,*args,**kwargs):
                return [dict(id=1,words=[dict(ja="はい",reading="hai",meaning="yes",group=1)],
                             forms=[],roles=["response"],warning="")]
            with patch("pipeline.probe",return_value=(960,540,11)), \
                 patch("subtitle_events.extract",side_effect=ocr) as ocr_call, \
                 patch("pipeline.transcribe",side_effect=speech) as asr_call, \
                 patch("pipeline.codex_batch",side_effect=annotate) as ai_call, \
                 patch("enrich.codex_batch",side_effect=words) as words_call, \
                 patch("pipeline.render",side_effect=render) as render_call:
                with patch('pipeline.enrich',side_effect=RuntimeError('word stage interrupted')):
                    self.assertFalse(run(source,"study",root/"work",str(model),"whisper-cli","",
                                         (.1,.8,.9,.95),0))
                render_call.side_effect=ValueError('render failure')
                with patch('pipeline.select_results',side_effect=AssertionError('must reuse validation')):
                    self.assertFalse(run(source,"study",root/"work",str(model),"whisper-cli","",
                                         (.1,.8,.9,.95),0))
                self.assertEqual(read(root/"work/result.json")["resumed_from"],"enrich")
                render_call.side_effect=render
                with patch('pipeline.enrich',side_effect=AssertionError('must reuse enrichment')), \
                     patch('pipeline.select_results',side_effect=AssertionError('must reuse validation')), \
                     patch('alignment.align',side_effect=AssertionError('must reuse alignment')):
                    self.assertTrue(run(source,"study",root/"work",str(model),"whisper-cli","",
                                        (.1,.8,.9,.95),0))
                self.assertEqual(ocr_call.call_count,1)
                self.assertEqual(asr_call.call_count,1)
                self.assertEqual(ai_call.call_count,1)
                self.assertEqual(words_call.call_count,1)
                self.assertEqual(render_call.call_args.kwargs["style"],"expanded")
                self.assertEqual(read(root/"work/result.json")["word_analysis_cues"],1)
                self.assertEqual(read(root/"work/result.json")["resumed_from"],"render")
                self.assertTrue(read(root/"work/stage.json")["stages"]["enrich"]["reused"])
                # Old failed runs have the enriched file/result but no stage manifest.
                cache=Path(read(root/"work/result.json")["checkpoint_directory"])
                (cache/'render-ready.json').unlink()
                (cache/'validated.json').unlink()
                legacy=read(root/'work/result.json')
                legacy['status']='failed';legacy['stages']['render']['status']='failed'
                save(root/'work/result.json',legacy)
                with patch('pipeline.enrich',side_effect=AssertionError('legacy enrichment repeated')):
                    self.assertTrue(run(source,"study",root/"work",str(model),"whisper-cli","",
                                        (.1,.8,.9,.95),0))

    def test_bpe_bytes_split_across_tokens(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"whisper.json"
            # A UTF-8 Japanese character split into two raw token JSON strings.
            prefix=b'{"transcription":[{"text":"'+ "恩".encode()+b'","tokens":['
            token1=b'{"text":"'+bytes([0xe6,0x81])+b'","offsets":{"from":0,"to":50}},'
            token2=b'{"text":"'+bytes([0xa9])+b'","offsets":{"from":50,"to":100}}]}]}'
            path.write_bytes(prefix+token1+token2)
            result=read_whisper(path)
            self.assertEqual(result[0]["text"],"恩")
            self.assertEqual(result[0]["tokens"][0]["text"],"恩")

    def test_gpu_encoder_probe_and_cpu_fallback(self):
        video_encoder.cache_clear()
        with patch("render.subprocess.run") as probe:
            probe.return_value.returncode=0
            self.assertEqual(video_encoder("auto"),"h264_nvenc")
        video_encoder.cache_clear()
        with patch("render.subprocess.run") as probe:
            probe.return_value.returncode=1
            self.assertEqual(video_encoder("auto"),"libx264")
            with self.assertRaises(ValueError):
                video_encoder("h264_nvenc")
        video_encoder.cache_clear()

    def test_token_times_keep_absolute_offsets(self):
        rows=[dict(offsets={"from":0,"to":1000},text="はい",tokens=[
            dict(text="はい",offsets={"from":200,"to":900},p=.9),
            dict(text="[_END_]",offsets={"from":900,"to":1000},p=1)])]
        parsed=timestamped(rows,120)
        self.assertEqual(parsed[0]["tokens"],[dict(start=120.2,end=120.9,text="はい",probability=.9)])


if __name__=="__main__":
    unittest.main()
