"""Resume a project in two phases: extract evidence, then export reviewed annotations."""

import argparse
from pathlib import Path

from annotate import codex, ollama, prepare, prompt, validate
from detect import sample
from media import read, save
from ocr import run
from render import render, display_options
from transcribe import transcribe


def main():
    p = argparse.ArgumentParser(description=__doc__)
    subs = p.add_subparsers(dest="cmd", required=True)
    extract = q = argparse.ArgumentParser(add_help=False)
    q.add_argument("video")
    q.add_argument("project", type=Path)
    q.add_argument("--lang", choices=("jpn", "eng"), required=True)
    q.add_argument("--model")
    q.add_argument("--whisper-cli", default="whisper-cli")
    q.add_argument("--track", type=int, default=0)
    q.add_argument("--roi", type=float, nargs=4, default=(0.04, 0.72, 0.96, 0.97))
    q.add_argument("--hz", type=float, default=4)
    q.add_argument("--confidence", type=float)
    export = q = argparse.ArgumentParser(add_help=False)
    q.add_argument("out")
    choice = q.add_mutually_exclusive_group(required=True)
    choice.add_argument("--answers")
    choice.add_argument("--ollama")
    choice.add_argument("--codex", action="store_true")
    q.add_argument("--trim-bottom", type=float, default=0)
    q.add_argument("--width", type=int, default=960)
    display_options(q)
    subs.add_parser("run", parents=[extract, export], help="Extract, annotate and render in one invocation")
    subs.add_parser("extract", parents=[extract])
    project = argparse.ArgumentParser(add_help=False)
    project.add_argument("project", type=Path)
    subs.add_parser("export", parents=[project, export])
    a = p.parse_args()
    d = a.project
    if a.cmd in ("run", "extract"):
        if a.lang == "eng" and not a.model:
            p.error("English captions require --model for Japanese audio")
        video = str(Path(a.video).resolve())
        sample(video, d / "frames", a.roi, a.hz)
        threshold = (
            a.confidence
            if a.confidence is not None
            else (15 if a.lang == "jpn" else 45)
        )
        run(d / "frames", d / "ocr.json", a.lang, threshold, 2)
        speech = None
        if a.model:
            transcribe(video, a.model, d / "asr.json", a.whisper_cli, a.track)
            speech = read(d / "asr.json")
        cues = prepare(read(d / "ocr.json"), speech)
        save(d / "cues.json", cues)
        save(d / "project.json", dict(video=video, track=a.track))
        for i in range(0, len(cues), 12):
            (d / f"prompt-{i // 12 + 1:03d}.txt").write_text(
                prompt(cues, i, i + 12), encoding="utf-8"
            )
    if a.cmd in ("run", "export"):
        cues = read(d / "cues.json")
        src = read(d / "project.json")
        if a.answers:
            answers = read(a.answers)
        elif a.codex:
            answers = codex(cues)
        else:
            answers = ollama(cues, a.ollama, "http://localhost:11434")
        checked = validate(cues, answers)
        save(d / "study.json", checked)
        render(
            src["video"],
            checked,
            a.out,
            a.width,
            trim=a.trim_bottom,
            track=src["track"],
            show_japanese=not a.hide_japanese,
            style=a.style,
            bottom_offset=a.bottom_offset,
        )


if __name__ == "__main__":
    main()
