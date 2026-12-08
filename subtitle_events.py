"""Stream subtitle samples, detect text boxes, and recognize stable caption events."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import tempfile
import time

import cv2
import numpy as np
from PIL import Image

from media import probe, save
from ocr import key, recognize


class TextDetector:
    def __init__(self):
        from rapidocr_onnxruntime import RapidOCR
        self.engine = RapidOCR(intra_op_num_threads=1, inter_op_num_threads=1, det_limit_type="max", det_limit_side_len=960)

    def __call__(self, image):
        boxes, _ = self.engine.text_det(image)
        if boxes is None:
            return []
        return [[max(0, int(box[:, 0].min()) - 5), max(0, int(box[:, 1].min()) - 4),
                 min(image.shape[1], int(box[:, 0].max()) + 6),
                 min(image.shape[0], int(box[:, 1].max()) + 5)] for box in np.asarray(boxes)]


def ink(image, boxes=None):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    mask = ((gray > 190) & ((image.max(axis=2).astype(int) - image.min(axis=2)) < 65)).astype(np.uint8)
    # Keep bright strokes near dark outlines to reduce bright scenery.
    dark = cv2.dilate((gray < 100).astype(np.uint8), np.ones((5, 5), np.uint8))
    mask *= dark
    if boxes is not None:
        selected = np.zeros_like(mask)
        for left, top, right, bottom in boxes:
            selected[top:bottom, left:right] = mask[top:bottom, left:right]
        mask = selected
    return mask


def changed(a, b):
    total = int(np.count_nonzero(a)) + int(np.count_nonzero(b))
    if not total:
        return False
    difference = a != b
    if np.count_nonzero(difference) / total > .16:
        return True
    # A short word can change while most of a long caption remains identical.
    for y in range(0, a.shape[0], 24):
        for x in range(0, a.shape[1], 24):
            changed_pixels = np.count_nonzero(difference[y:y+24, x:x+24])
            ink_pixels = np.count_nonzero(a[y:y+24, x:x+24]) + np.count_nonzero(b[y:y+24, x:x+24])
            if changed_pixels >= 12 and changed_pixels / max(1, ink_pixels) > .45:
                return True
    return False


def sampled_frames(video, roi, hz):
    width, height, duration = probe(video)
    left, top, right, bottom = roi
    crop_width, crop_height = max(2, int((right-left)*width)//2*2), max(2, int((bottom-top)*height)//2*2)
    out_height = max(2, round(crop_height * 640 / crop_width)//2*2)
    filters = (f"fps={hz}:start_time=0:round=up,crop={crop_width}:{crop_height}:"
               f"{int(left*width)}:{int(top*height)},scale=640:{out_height}")
    command = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(video), "-map", "0:V:0",
               "-vf", filters, "-threads", str(max(1, (os.cpu_count() or 4)//2)), "-pix_fmt", "bgr24", "-f", "rawvideo", "-"]
    size = 640 * out_height * 3
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as child:
        try:
            index = 0
            while True:
                data = child.stdout.read(size)
                if not data:
                    break
                if len(data) != size:
                    raise ValueError("Incomplete sampled video frame")
                if index / hz >= duration:
                    child.kill()
                    child.wait()
                    return
                yield index / hz, np.frombuffer(data, np.uint8).reshape(out_height, 640, 3).copy()
                index += 1
            if child.wait():
                raise RuntimeError("Subtitle sampling failed")
        finally:
            if child.poll() is None:
                child.kill()


def detect_events(samples, detector, stats, progress=None, duration=1):
    """Confirm transitions twice and retain their first timestamp."""
    events, current, pending = [], None, None
    raw_previous = None
    boxes = []
    for timestamp, image in samples:
        stats["sampled_frames"] += 1
        if progress and stats["sampled_frames"] % 8 == 0:
            progress(timestamp / duration * 65, f"Sampled {timestamp:.1f} / {duration:.1f} seconds")
        raw = ink(image)
        if raw_previous is None or changed(raw_previous, raw):
            started = time.monotonic()
            boxes = detector(image)
            stats["detection_seconds"] += time.monotonic() - started
            stats["detector_calls"] += 1
            raw_previous = raw
        mask = ink(image, boxes)
        candidate = dict(start=timestamp, mask=mask, image=image, boxes=boxes, count=1,
                         clarity=int(np.count_nonzero(mask)))
        if current is None:
            current = candidate
            continue
        if not changed(current["mask"], mask):
            current["count"] += 1
            if candidate["clarity"] > current["clarity"]:
                current.update(image=image, boxes=boxes, clarity=candidate["clarity"])
            pending = None
            continue
        if pending is not None and not changed(pending["mask"], mask):
            current["end"] = pending["start"]
            events.append(current)
            pending["count"] += 1
            current, pending = pending, None
        else:
            pending = candidate
    if current is not None:
        events.append(current)
    return events


def merge_identical_cues(cues):
    """Join touching readings with identical text, allowing whitespace differences."""
    merged = []
    for cue in cues:
        text = " ".join(cue["text"].split())
        if (merged and text and text == " ".join(merged[-1]["text"].split())
                and abs(cue["start"] - merged[-1]["end"]) < 1e-6):
            merged[-1]["end"] = cue["end"]
        else:
            merged.append(dict(cue))
    return merged


def extract(video, roi, hz, out, work, detector=None, progress=None):
    detector = detector or TextDetector()
    duration = probe(video)[2]
    stats = dict(sampled_frames=0, detector_calls=0, detection_seconds=0.0,
                 recognition_seconds=0.0, ocr_calls=0, retries=0, reused_readings=0)
    events = detect_events(sampled_frames(video, roi, hz), detector, stats, progress, duration)
    cues, records = [], []
    images = work / "subtitle-events"
    images.mkdir(parents=True, exist_ok=True)
    jobs = [e for e in events if e["boxes"] and e["count"] >= 2]

    def recognize_event(job):
        number, event = job
        end = event.get("end", duration)
        boxes = event["boxes"]
        left, top = min(b[0] for b in boxes), min(b[1] for b in boxes)
        right, bottom = max(b[2] for b in boxes), max(b[3] for b in boxes)
        image = event["image"]
        file = images / f"event-{number:05d}.png"
        Image.fromarray(cv2.cvtColor(image, cv2.COLOR_BGR2RGB)).save(file)
        started = time.monotonic()
        calls = 1
        with tempfile.TemporaryDirectory() as tmp:
            crop = Path(tmp) / "crop.png"
            Image.fromarray(cv2.cvtColor(image[top:bottom, left:right], cv2.COLOR_BGR2RGB)).resize(
                (max(1, (right-left)*2), max(1, (bottom-top)*2))).save(crop)
            text = recognize(crop, "eng", 40)
            if len(key(text)) < 3:
                text = recognize(file, "eng", 30)
                calls += 1
        record = dict(start=event["start"], end=end, text=text, boxes=boxes,
                      image=str(file), timestamp=(event["start"] + end) / 2,
                      uncertain=len(key(text)) < 3)
        return record, calls, time.monotonic()-started, event["count"]

    workers = max(1, (os.cpu_count() or 4)//2)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for record, calls, seconds, count in pool.map(recognize_event, enumerate(jobs)):
            records.append(record)
            stats["ocr_calls"] += calls
            stats["retries"] += calls-1
            stats["recognition_seconds"] += seconds
            stats["reused_readings"] += max(0, count-1)
            if record["text"].strip():
                cues.append({k:record[k] for k in ("start", "end", "text")})
            if progress:
                progress(65+35*len(records)/max(1,len(jobs)), f"OCR {len(records)} / {len(jobs)} captions")
    stats["ocr_workers"] = workers
    stats["recognition_seconds_note"] = "Summed worker time; recognition workers run in parallel"
    stats["caption_events"] = len(records)
    result = dict(lang="eng", cues=merge_identical_cues(cues), events=records, stats=stats)
    save(out, result)
    return result
