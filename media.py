"""Shared media probing and JSON checkpoints."""

from collections import deque
import subprocess
import json
from pathlib import Path


def probe(video):
    raw = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            str(video),
        ]
    )
    data = json.loads(raw)
    stream = next(s for s in data["streams"] if s["codec_type"] == "video")
    return stream["width"], stream["height"], float(data["format"]["duration"])


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save(path, value, *, mode=None):
    dest = Path(path)
    dest.parent.mkdir(exist_ok=True, parents=True)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    if mode is not None:
        tmp.chmod(mode)
    tmp.replace(dest)


def encode_progress(command, duration, callback):
    """Run FFmpeg while forwarding machine-readable media progress."""
    tail = deque(maxlen=12)
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, bufsize=1) as child:
        for line in child.stdout:
            tail.append(line.strip())
            if line.startswith("out_time_ms="):
                try:
                    seconds = int(line.split("=", 1)[1]) / 1000000
                    callback(min(99, seconds / max(.001, duration) * 100),
                             f"Encoded {seconds:.1f} / {duration:.1f} seconds")
                except ValueError:
                    pass
        if child.wait():
            raise RuntimeError("FFmpeg encoding failed: " + " ".join(tail)[-800:])
