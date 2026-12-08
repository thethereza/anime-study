"""Atomic progress snapshots shared by the worker and browser."""
from datetime import datetime, timezone
import threading
import time

import psutil

from media import save


STAGES = (
    ("ocr", "Subtitle detection and OCR"), ("transcribe", "Japanese transcription"),
    ("align", "Timeline matching"), ("recovery", "Targeted recovery"),
    ("annotate", "AI annotation"), ("validate", "Validation"),
    ("enrich", "Word and grammar analysis"), ("render", "Video rendering"),
)


class Progress:
    def __init__(self, work):
        self.work = work
        self.started = time.monotonic()
        self.lock = threading.RLock()
        self.data = {"stage": "starting", "stages": {
            key: {"label": label, "status": "pending", "percent": 0, "detail": ""}
            for key, label in STAGES
        }}
        self.processes = {}
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.pulse, daemon=True)
        self.thread.start()

    def pulse(self):
        while not self.stop.wait(1):
            self.write()

    def write(self):
        with self.lock:
            root = psutil.Process()
            members = [root, *root.children(recursive=True)]
            rss = 0
            cpu = 0
            for p in members:
                try:
                    rss += p.memory_info().rss
                    process = self.processes.setdefault(p.pid, p)
                    cpu += process.cpu_percent()
                except psutil.Error:
                    pass
            self.data.update(elapsed_seconds=round(time.monotonic()-self.started, 1),
                             updated_at=datetime.now(timezone.utc).isoformat(),
                             memory_bytes=rss, cpu_percent=round(cpu, 1))
            save(self.work / "stage.json", self.data)

    def update(self, name, percent=None, detail="", status="running"):
        with self.lock:
            row = self.data["stages"][name]
            if row["status"] != "running" and status == "running":
                row["started"] = time.monotonic()
            row.update(status=status, detail=detail)
            if percent is not None:
                row["percent"] = max(0, min(100, round(percent, 1)))
            if status in {"completed", "failed", "skipped"}:
                row["seconds"] = round(row.get("seconds", 0) +
                                       time.monotonic()-row.get("started", time.monotonic()), 3)
            active = [k for k, r in self.data["stages"].items() if r["status"] == "running"]
            self.data["stage"] = " + ".join(active) or name
            self.write()

    def done(self, name, detail=""):
        self.update(name, 100, detail, "completed")

    def reuse(self, name):
        with self.lock:
            self.data["stages"][name]["reused"] = True
            self.done(name, "Reused saved result")

    def close(self):
        self.stop.set()
        self.thread.join()
        self.write()
