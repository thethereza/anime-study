"""Match speech evidence to fixed subtitle intervals without creating word fragments."""
from batch import normalized


def align(ocr, speech):
    captions=sorted((c for c in ocr["cues"] if normalized(c["text"])),key=lambda c:c["start"])
    candidates=[dict(start=c["start"],end=c["end"],ja="",evidence=c["text"],
                     evidence_language="en",evidence_source=c.get("evidence_source","ocr"),
                     tokens=[],asr_evidence="") for c in captions]
    speech_only=[]
    for row in speech:
        span=row["end"]-row["start"]
        matching=[i for i,c in enumerate(captions)
                  if max(0,min(row["end"],c["end"])-max(row["start"],c["start"]))
                  >= min(.5,span*.18)]
        if not matching:
            if span >= .3:
                speech_only.append(dict(start=row["start"],end=row["end"],ja=row["text"],
                                        evidence="",evidence_language="en",tokens=row.get("tokens",[]),
                                        asr_evidence=row["text"],evidence_source="audio"))
            continue
        for index in matching:
            candidates[index]["asr_evidence"] += row["text"]+" "
        tokens=row.get("tokens",[])
        if not tokens:
            owner=max(matching,key=lambda i:min(row["end"],captions[i]["end"])-max(row["start"],captions[i]["start"]))
            candidates[owner]["ja"]+=row["text"]
        for token in tokens:
            middle=(token["start"]+token["end"])/2
            owner=min(matching,key=lambda i:abs(middle-(captions[i]["start"]+captions[i]["end"])/2))
            candidates[owner]["tokens"].append(token)
    for cue in candidates:
        if cue["tokens"]:
            cue["ja"]="".join(t["text"] for t in sorted(cue["tokens"],key=lambda t:t["start"])).strip()
        if not cue["ja"]:
            cue["ja"]=cue["asr_evidence"].strip()
        cue["alignment_uncertain"]=not cue["tokens"] or any(
            t["start"]<cue["start"]-.35 or t["end"]>cue["end"]+.35 for t in cue["tokens"])
    rows=sorted([*candidates,*speech_only],key=lambda c:c["start"])
    cursor=0
    result=[]
    for row in rows:
        row["start"]=max(cursor,row["start"])
        if row["start"]<row["end"]:
            result.append(dict(row,id=len(result)+1))
            cursor=row["end"]
    return result
