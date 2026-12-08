"""Draw the OCR region on three sampled frames."""
from functools import lru_cache
import threading
import base64
import io
import random
import subprocess

from PIL import Image, ImageDraw

from media import probe


_DETECTOR_LOCK = threading.Lock()


@lru_cache(maxsize=1)
def preview_detector():
    from subtitle_events import TextDetector
    return TextDetector()


def region(value):
    left, top, right, bottom = map(float, value.split())
    if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
        raise ValueError("Use four numbers in left, top, right, bottom order, between 0 and 1.")
    return left, top, right, bottom


def sample_preview(video, roi):
    _, _, duration = probe(video)
    # Pick a random frame from each third to cover the whole clip.
    end = max(0, duration - .15)
    frames = []
    for i in range(3):
        time = (i + random.random()) * end / 3
        command = ["ffmpeg", "-v", "error", "-ss", f"{time:.6f}", "-i", str(video),
                   "-map", "0:v:0", "-frames:v", "1", "-vf", "scale=min(720\\,iw):-2",
                   "-threads", "1", "-f", "image2pipe", "-vcodec", "png", "-"]
        raw = subprocess.check_output(command, stderr=subprocess.DEVNULL, timeout=15)
        if not raw:
            command[command.index("-ss") + 1] = "0"
            raw = subprocess.check_output(command, stderr=subprocess.DEVNULL, timeout=15)
            time = 0
        with Image.open(io.BytesIO(raw)) as image:
            draw = ImageDraw.Draw(image)
            bounds = tuple(round(v * (image.size[i % 2] - 1)) for i, v in enumerate(roi))
            import cv2
            import numpy as np
            with _DETECTOR_LOCK:
                boxes = preview_detector()(cv2.cvtColor(np.array(image.crop(bounds)), cv2.COLOR_RGB2BGR))
            for left, top, right, bottom in boxes:
                draw.rectangle((bounds[0]+left, bounds[1]+top, bounds[0]+right, bounds[1]+bottom),
                               outline="#ffcc66", width=2)
            draw.rectangle(bounds, outline="#101619", width=6)
            draw.rectangle(bounds, outline="#9be2c4", width=3)
            data = io.BytesIO()
            image.convert("RGB").save(data, format="JPEG", quality=86)
        frames.append({"seconds": round(time, 2), "jpeg": base64.b64encode(data.getvalue()).decode()})
    return frames
