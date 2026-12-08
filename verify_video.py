"""Integration check for the rendered Japanese-caption fixture. Decodes the MP4."""

import argparse
import io
import subprocess

from PIL import Image, ImageStat

from media import probe


def verify(video):
    w, h, duration = probe(video)
    if abs(duration - 11) > 0.15:
        raise AssertionError(f"Unexpected duration {duration}")
    # Only inspect the study band. A blank band is uniform at any scene brightness.
    for t, active in [
        (0.25, False),
        (1.5, True),
        (3.5, False),
        (4.5, True),
        (6.75, False),
        (8.5, True),
        (10.75, False),
    ]:
        data = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-ss",
                str(t),
                "-i",
                video,
                "-frames:v",
                "1",
                "-f",
                "image2pipe",
                "-c:v",
                "png",
                "-",
            ]
        )
        frame = Image.open(io.BytesIO(data)).convert("L")
        band = frame.crop((0, h - round(w * 75 / 960), w, h - 4))
        contrast = ImageStat.Stat(band).stddev[0]
        if (contrast > 5) != active:
            raise AssertionError((t, contrast, active))
    audio = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=codec_name",
            "-of",
            "csv=p=0",
            video,
        ],
        text=True,
    )
    if not audio.strip():
        raise AssertionError("Missing audio")
    print(f"Verified {w}×{h}, {duration:.2f}s, audio and 7 caption states.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("video")
    verify(p.parse_args().video)
