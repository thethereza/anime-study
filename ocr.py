"""Read cropped frames and detect stable subtitle changes on the text timeline."""

import argparse
import os
import csv
import io
import re
import subprocess
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

from PIL import Image, ImageOps

from media import read, save


def recognize(image, lang, minimum):
    with Image.open(image) as frame:
        # Classic white outlined subtitles: isolate bright ink and normalize polarity.
        ink = frame.convert("L").point(lambda v: 0 if v >= 195 else 255)
        stream = io.BytesIO()
        ImageOps.expand(ink, border=16, fill=255).save(stream, format="PNG")
    tsv = subprocess.check_output(
        [
            "tesseract",
            "stdin",
            "stdout",
            "-l",
            lang,
            "--psm",
            "6",
            "-c",
            "tessedit_create_tsv=1",
        ],
        input=stream.getvalue(),
        stderr=subprocess.DEVNULL,
        env={**os.environ, "OMP_THREAD_LIMIT": "1"},
    ).decode()
    if "conf" not in tsv.splitlines()[0]:
        raise ValueError("Tesseract did not return TSV")
    words = [
        r["text"].strip()
        for r in csv.DictReader(
            io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE
        )
        if r.get("text") and float(r["conf"]) >= minimum
    ]
    return ("" if lang == "jpn" else " ").join(words)


def key(s):
    return re.sub(r"[^\wぁ-ヿ一-龯]", "", s).casefold()


def segment(samples, duration, min_frames=2):
    groups = []
    for t, s in samples:
        k = key(s)
        old = key(groups[-1][1][0]) if groups else None
        if old is not None and (
            k == old
            or (
                min(len(k), len(old)) >= 8
                and SequenceMatcher(None, k, old).ratio() >= 0.90
            )
        ):
            groups[-1][1].append(s)
        else:
            groups.append((t, [s]))
    cues = []
    for i, (start, items) in enumerate(groups):
        if key(items[0]) and len(items) >= min_frames:
            cues.append(
                dict(
                    start=start,
                    end=groups[i + 1][0] if i + 1 < len(groups) else duration,
                    text=Counter(items).most_common(1)[0][0],
                )
            )
    # Heal one rejected frame between identical readings, keeping long pauses.
    merged = []
    step = min(
        (b[0] - a[0] for a, b in zip(samples, samples[1:]) if b[0] > a[0]), default=0
    )
    for c in cues:
        if (
            merged
            and key(merged[-1]["text"]) == key(c["text"])
            and c["start"] - merged[-1]["end"] <= step + 1e-6
        ):
            merged[-1]["end"] = c["end"]
        else:
            merged.append(c)
    return merged


def run(folder, out, lang, minimum, hold):
    folder = Path(folder)
    data = read(folder / "samples.json")
    observations = [
        (f["t"], recognize(folder / f["image"], lang, minimum)) for f in data["frames"]
    ]
    save(
        out,
        dict(
            lang=lang,
            observations=observations,
            cues=segment(observations, data["duration"], hold),
        ),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder")
    p.add_argument("out")
    p.add_argument("--lang", choices=["jpn", "eng"], required=True)
    p.add_argument("--confidence", type=float, default=45)
    p.add_argument("--hold", type=int, default=2)
    a = p.parse_args()
    run(a.folder, a.out, a.lang, a.confidence, a.hold)
