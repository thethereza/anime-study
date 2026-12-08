"""Sample the subtitle region independently of OCR; retain crops for review."""

import argparse
import subprocess
from pathlib import Path

from media import probe, save


def sample(video, folder, roi=(0.04, 0.72, 0.96, 0.97), hz=4):
    w, h, duration = probe(video)
    x, y, right, bottom = roi
    if not (0 <= x < right <= 1 and 0 <= y < bottom <= 1 and 0 < hz <= 30):
        raise ValueError("Invalid normalized ROI or sampling frequency")
    folder = Path(folder)
    folder.mkdir(exist_ok=True, parents=True)
    if any(folder.glob("frame-*.png")):
        raise ValueError("Choose an empty crop folder")
    crop = (
        f"crop={int((right - x) * w)}:{int((bottom - y) * h)}:{int(x * w)}:{int(y * h)}"
    )
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            video,
            "-map",
            "0:v:0",
            "-vf",
            f"fps={hz}:start_time=0:round=up,{crop},scale=960:-1,format=gray",
            str(folder / "frame-%06d.png"),
        ],
        check=True,
    )
    frames = [
        {"t": i / hz, "image": p.name}
        for i, p in enumerate(sorted(folder.glob("frame-*.png")))
    ]
    save(folder / "samples.json", {"duration": duration, "hz": hz, "frames": frames})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("video")
    p.add_argument("folder")
    p.add_argument("--roi", type=float, nargs=4, default=(0.04, 0.72, 0.96, 0.97))
    p.add_argument("--hz", type=float, default=4)
    a = p.parse_args()
    sample(a.video, a.folder, a.roi, a.hz)
