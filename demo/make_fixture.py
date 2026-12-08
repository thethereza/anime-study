"""Generate controlled test media from a locally downloaded 240p film copy."""

import argparse
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np
import pyopenjtalk
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
LINES = [
    (0.5, 3.25, "もう大丈夫？", "Are you okay now?"),
    (3.75, 6.5, "うん、ありがとう。", "Yeah, thanks."),
    (7, 10.5, "じゃあ、一緒に行こう。", "Then let's go together."),
]


def create(film, font, outline=False, output=ROOT):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    rate = 48000
    sound = np.zeros(11 * rate, dtype=np.int16)
    for start, end, jp, en in LINES:
        sig, sr = pyopenjtalk.tts(jp)
        assert sr == rate and len(sig) < (end - start) * rate
        at = round((start + 0.12) * rate)
        sound[at : at + len(sig)] = np.clip(sig, -32768, 32767)
    with tempfile.TemporaryDirectory() as d:
        wav = Path(d) / "audio.wav"
        with wave.open(str(wav), "wb") as f:
            f.setparams((1, 2, rate, 0, "NONE", "not compressed"))
            f.writeframes(sound.tobytes())
        for kind, idx in [("ja", 2), ("en", 3)]:
            filters = ["[0:v]scale=720:536,setsar=1,fps=24[v0]"]
            args = [
                "ffmpeg",
                "-loglevel",
                "error",
                "-y",
                "-ss",
                "387",
                "-i",
                film,
                "-i",
                str(wav),
            ]
            for i, row in enumerate(LINES):
                im = Image.new("RGBA", (720, 62))
                draw = ImageDraw.Draw(im)
                if not outline:
                    draw.rounded_rectangle(
                        (95, 2, 625, 58), radius=8, fill=(10, 13, 20, 231)
                    )
                draw.text(
                    (360, 31),
                    row[idx],
                    font=ImageFont.truetype(font, 32),
                    anchor="mm",
                    stroke_width=2 if outline else 1,
                    stroke_fill="black" if outline else "white",
                    fill="white",
                )
                path = Path(d) / f"sub{i}.png"
                im.save(path)
                args += ["-i", str(path)]
                filters.append(
                    f"[v{i}][{i + 2}:v]overlay=0:450:enable='gte(t,{row[0]})*lt(t,{row[1]})'[v{i + 1}]"
                )
            subprocess.run(
                args
                + [
                    "-filter_complex",
                    ";".join(filters),
                    "-map",
                    "[v3]",
                    "-map",
                    "1:a",
                    "-t",
                    "11",
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    "-c:a",
                    "aac",
                    "-movflags",
                    "+faststart",
                    str(output / f"input-{kind}.mp4"),
                ],
                check=True,
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("film")
    p.add_argument(
        "--font", default="/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
    )
    p.add_argument("--outline", action="store_true")
    p.add_argument("--output", default=ROOT)
    a = p.parse_args()
    create(a.film, a.font, a.outline, a.output)
