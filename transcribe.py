"""Japanese ASR with timestamped tokens and resumable, contextual audio chunks."""
import json
import argparse
import math
import os
import re
import subprocess
import tempfile
from collections import deque
from pathlib import Path

from media import probe, read, save


def dialogue(text):
    return bool(text.strip()) and not re.fullmatch(
        r"(?:\s*(?:\[[^\]]+\]|【[^】]+】|\(音楽\)|（音楽）|[♪♫]+)\s*)+", text
    )


def decode(wav, model, cli, *, threads=None, progress=None):
    wav = str(Path(wav).resolve())
    model = str(Path(model).resolve())
    cli = str(Path(cli).resolve()) if "/" in cli else cli
    count = threads() if callable(threads) else threads
    count = count or os.cpu_count() or 4
    command = [cli, "-m", model, "-f", wav, "-l", "ja", "-ojf", "-pp",
               "-t", str(count), "-of", wav]
    tail = deque(maxlen=12)
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, bufsize=1, cwd=str(Path(wav).parent)) as child:
        for line in child.stdout:
            tail.append(line.strip())
            match = re.search(r"progress\s*=\s*(\d+)%", line)
            if match and progress:
                progress(int(match[1]))
        if child.wait():
            raise RuntimeError("Whisper decoding failed: " + " ".join(tail)[-800:])
    return read_whisper(wav + ".json")


def read_whisper(path):
    # whisper.cpp writes raw BPE bytes inside token strings. A Japanese character
    # may span multiple tokens, so decoding each JSON string as UTF-8 can fail.
    data=json.loads(Path(path).read_bytes().decode("latin1"))
    def utf8(text):
        try:
            return text.encode("latin1").decode("utf-8")
        except (UnicodeEncodeError,UnicodeDecodeError):
            return text
    for row in data["transcription"]:
        row["text"]=utf8(row["text"])
        merged=[]
        pending=b""
        first=None
        last=None
        for token in row.get("tokens",[]):
            raw=token["text"]
            if raw.startswith("[_"):
                continue
            try:
                encoded=raw.encode("latin1")
            except UnicodeEncodeError:
                encoded=raw.encode("utf-8")
            pending+=encoded
            first=first or token
            last=token
            try:
                text=pending.decode("utf-8")
            except UnicodeDecodeError:
                continue
            times=dict(first.get("offsets",{}))
            if "to" in last.get("offsets",{}):
                times["to"]=last["offsets"]["to"]
            merged.append(dict(text=text,offsets=times,p=first.get("p")))
            pending=b""
            first=None
        # If token recovery is incomplete, retain the intact segment text.
        if not pending:
            row["tokens"]=merged
        else:
            row["tokens"]=[]
    return data["transcription"]


def timestamped(rows, offset=0):
    result = []
    for row in rows:
        if not dialogue(row["text"]):
            continue
        start = offset + row["offsets"]["from"] / 1000
        end = offset + row["offsets"]["to"] / 1000
        if not (math.isfinite(start) and math.isfinite(end) and start < end):
            continue
        tokens = []
        for token in row.get("tokens", []):
            times = token.get("offsets", {})
            text = token.get("text", "")
            if not text or text.startswith("[_") or times.get("from", -1) < 0:
                continue
            a, b = offset + times["from"]/1000, offset + times.get("to", -1)/1000
            if a < b:
                tokens.append(dict(start=a, end=b, text=text, probability=token.get("p")))
        result.append(dict(start=start, end=end, text=row["text"].strip(), tokens=tokens))
    return result


def transcribe(video, model, out, cli="whisper-cli", track=0, *, windows=None,
               progress=None, threads=None, checkpoint=None, chunk_seconds=120):
    duration = probe(video)[2]
    directory = tempfile.TemporaryDirectory() if checkpoint is None else None
    root = Path(directory.name) if directory else Path(checkpoint)
    root.mkdir(parents=True, exist_ok=True)
    try:
        wav = root / "speech.wav"
        if not wav.is_file():
            temporary = root / "speech-building.wav"
            subprocess.run(
                ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(video),
                 "-map", f"0:a:{track}", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
                 str(temporary)], check=True,
            )
            temporary.replace(wav)
        targets = windows if windows is not None else [
            (start, min(duration, start + chunk_seconds))
            for start in range(0, math.ceil(duration), chunk_seconds)
        ]
        result = []
        for index, (start, end) in enumerate(targets):
            cached = root / f"{'window' if windows is not None else 'chunk'}-{index:05d}.json"
            if cached.is_file():
                recovered = read(cached)
            else:
                # Keep surrounding speech for language context and trim by token time later.
                left, right = max(0, start-2), min(duration, end+2)
                clip = root / "decoding.wav"
                subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", str(left),
                                "-i", str(wav), "-t", str(right-left), str(clip)], check=True)
                def update(percent):
                    if progress:
                        progress((index + percent/100) / max(1,len(targets)) * 100,
                                 f"Audio chunk {index+1} / {len(targets)} · {start:.0f}–{end:.0f}s")
                update(0)
                recovered = timestamped(decode(str(clip), model, cli, threads=threads,
                                               progress=update), left)
                save(cached, recovered)
            trimmed = []
            for row in recovered:
                tokens = [t for t in row["tokens"] if start <= (t["start"]+t["end"])/2 < end]
                if tokens:
                    trimmed.append(dict(start=max(start, tokens[0]["start"]),
                                        end=min(end, tokens[-1]["end"]),
                                        text=(row["text"] if len(tokens)==len(row["tokens"]) else "".join(t["text"] for t in tokens)).strip(), tokens=tokens))
                elif not row["tokens"] and start <= (row["start"]+row["end"])/2 < end:
                    trimmed.append(dict(row, start=max(start,row["start"]), end=min(end,row["end"])))
            if windows is not None:
                result.append(dict(start=start, end=end, text=" ".join(r["text"] for r in trimmed),
                                   tokens=[t for r in trimmed for t in r["tokens"]]))
            else:
                result.extend(trimmed)
            if progress:
                progress((index+1)/max(1,len(targets))*100,
                         f"Transcribed {end:.1f} / {duration:.1f} seconds")
        save(out, result)
    finally:
        if directory:
            directory.cleanup()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video")
    parser.add_argument("model")
    parser.add_argument("out")
    parser.add_argument("--cli", default="whisper-cli")
    parser.add_argument("--track", type=int, default=0)
    args = parser.parse_args()
    transcribe(args.video, args.model, args.out, args.cli, args.track)
