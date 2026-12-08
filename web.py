"""Anime Study's local web UI, batch queue, and Codex sign-in."""
from contextlib import contextmanager
import hmac
import json
import math
import os
from pathlib import Path
import re
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlparse
import uuid

from flask import Flask, Response, abort, flash, redirect, render_template, request, send_file, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from batch import DEFAULT_ROI, MODES, LAYOUTS, PROVIDER_LABELS, PROVIDER_MODELS, destinations
from media import read
from preview import region, sample_preview
from playback import details, stream_video
from speech_models import available_models, configured_model
from compute import detect_compute, save_status

VIDEO_EXTENSIONS = {".mkv", ".mp4", ".mov", ".webm", ".m4v", ".avi"}
GENERATED = re.compile(r"-study(?:-pronunciation)?\.mp4$", re.I)
ROOT = Path(__file__).resolve().parent


class DeviceLogin:
    def __init__(self):
        self.lock = threading.Lock()
        self.status = {"state": "idle"}

    def start(self):
        with self.lock:
            if self.status["state"] == "pending":
                return
            self.status = {"state": "pending"}
            threading.Thread(target=self.run, daemon=True).start()

    def set(self, **values):
        with self.lock:
            self.status.update(values)

    def run(self):
        try:
            with tempfile.TemporaryFile() as log:
                with subprocess.Popen(
                    ["codex", "login", "--device-auth"], stdin=subprocess.DEVNULL,
                    stdout=log, stderr=subprocess.STDOUT,
                    cwd="/tmp",
                ) as child:
                    deadline = time.monotonic() + 900
                    while True:
                        message = os.pread(log.fileno(), 32768, 0).decode(errors="replace")
                        message = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", message)
                        for url in re.findall(r"https://[^\s<>]+", message):
                            parsed = urlparse(url)
                            if parsed.hostname in {"auth.openai.com", "auth0.openai.com", "chatgpt.com"}:
                                self.set(url=url)
                                break
                        code = re.search(r"\b[A-Z0-9]{4,6}-[A-Z0-9]{4,6}\b", message)
                        if code:
                            self.set(code=code.group())
                        result = child.poll()
                        if result is not None:
                            if result == 0:
                                self.finish("completed")
                            else:
                                self.finish("failed", "Enable device code login in ChatGPT security settings and try again.")
                            return
                        if time.monotonic() > deadline:
                            child.kill()
                            self.finish("failed", "The device sign-in expired. Start again for a new code.")
                            return
                        time.sleep(.5)
        except OSError:
            self.finish("failed", "Could not start the Codex CLI")

    def finish(self, state, detail=None):
        with self.lock:
            self.status = {"state": state, "detail": detail}


def create_app(media_dir=None, state_dir=None, start_worker=True):
    app = Flask(__name__)
    media_dir = Path(media_dir or os.environ.get("ANIME_MEDIA_DIR", "/media")).resolve()
    state_dir = Path(state_dir or os.environ.get("ANIME_STATE_DIR", "/state")).resolve()
    state_dir.mkdir(parents=True, exist_ok=True)
    db_path = state_dir / "jobs.sqlite3"
    device = DeviceLogin()
    claude_key_file = state_dir / "anthropic-key"
    preview_slots = threading.BoundedSemaphore(2)
    compute_path = state_dir / "compute.json"
    if start_worker:
        save_status(detect_compute(), compute_path)

    def compute_status():
        try:
            status = read(compute_path)
        except (OSError, ValueError):
            status = dict(backend="cpu", cuda_detected=False, device=None,
                          detail="Hardware detection has not run.")
        return {key: status.get(key) for key in ("backend", "cuda_detected", "device", "detail")}

    @contextmanager
    def connect():
        db = sqlite3.connect(db_path)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    with connect() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY, source TEXT NOT NULL, mode TEXT NOT NULL,
                status TEXT NOT NULL, roi TEXT NOT NULL, track INTEGER NOT NULL,
                model TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP, detail TEXT
            );
            CREATE UNIQUE INDEX IF NOT EXISTS unique_active_job ON jobs(source, mode)
                WHERE status IN ('queued', 'running');
        """)
        if "provider" not in {row["name"] for row in db.execute("PRAGMA table_info(jobs)")}:
            db.execute("ALTER TABLE jobs ADD COLUMN provider TEXT NOT NULL DEFAULT 'codex'")
        if "hz" not in {row["name"] for row in db.execute("PRAGMA table_info(jobs)")}:
            db.execute("ALTER TABLE jobs ADD COLUMN hz INTEGER NOT NULL DEFAULT 8")
        if "checkpoint_id" not in {row["name"] for row in db.execute("PRAGMA table_info(jobs)")}:
            db.execute("ALTER TABLE jobs ADD COLUMN checkpoint_id TEXT")
        if "layout" not in {row["name"] for row in db.execute("PRAGMA table_info(jobs)")}:
            db.execute("ALTER TABLE jobs ADD COLUMN layout TEXT NOT NULL DEFAULT 'band'")
        if "whisper_model" not in {row["name"] for row in db.execute("PRAGMA table_info(jobs)")}:
            db.execute("ALTER TABLE jobs ADD COLUMN whisper_model TEXT")
            installed = {m["id"]: m["path"] for m in available_models()}
            for job in db.execute("SELECT id, checkpoint_id FROM jobs").fetchall():
                result = state_dir / "work" / (job["checkpoint_id"] or job["id"]) / "result.json"
                try:
                    name = Path(read(result)["whisper_model"]).name
                except (OSError, ValueError, KeyError, TypeError):
                    continue
                if name in installed:
                    db.execute("UPDATE jobs SET whisper_model=? WHERE id=?", (installed[name], job["id"]))
        db.execute("INSERT OR IGNORE INTO settings VALUES ('secret', ?)", (secrets.token_hex(32),))
        app.secret_key = db.execute("SELECT value FROM settings WHERE key='secret'").fetchone()[0]
        if start_worker:
            db.execute("UPDATE jobs SET status='interrupted', detail='Server stopped during processing' "
                       "WHERE status='running'")
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Strict",
                      MAX_CONTENT_LENGTH=512 * 1024)

    def read_settings(*keys):
        with connect() as db:
            return {key: row[0] if (row := db.execute(
                "SELECT value FROM settings WHERE key=?", (key,)).fetchone()) else "" for key in keys}

    def password():
        return read_settings("password")["password"]

    def resolve(relative, directory=False):
        rel = Path(relative)
        if rel.is_absolute() or ".." in rel.parts:
            abort(400)
        candidate = (media_dir / rel).resolve()
        if not candidate.is_relative_to(media_dir):
            abort(400)
        if directory:
            if not candidate.is_dir():
                abort(404)
        elif not candidate.is_file():
            abort(404)
        return candidate

    def source(relative):
        path = resolve(relative)
        if path.suffix.lower() not in VIDEO_EXTENSIONS or GENERATED.search(path.name):
            abort(400)
        return path

    def children(folder):
        for item in sorted(folder.iterdir(), key=lambda p: p.name.casefold()):
            if not item.is_symlink() and not item.name.startswith("."):
                yield item

    def actor():
        try:
            result = subprocess.run(
                ["codex", "login", "status"], capture_output=True, text=True,
                timeout=4, cwd="/tmp",
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        return result.returncode == 0 and "chatgpt" in (result.stdout + result.stderr).lower()

    def claude_key():
        try:
            return claude_key_file.read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            return os.environ.get("ANTHROPIC_API_KEY", "").strip()

    def claude_ready():
        return bool(claude_key())

    @app.post("/claude-key")
    def update_claude_key():
        if request.form.get("action") == "clear":
            key = ""
        else:
            key = request.form.get("key", "").strip()
            if not key or len(key) > 512 or not key.isascii() or any(
                not c.isprintable() or c.isspace() for c in key
            ):
                flash("Enter a valid Anthropic API key.")
                return redirect(url_for("index", folder=request.form.get("folder", ".")))
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=state_dir,
                                         prefix=".anthropic-", delete=False) as file:
            path = Path(file.name)
            try:
                file.write(key)
                file.close()
                path.replace(claude_key_file)
            finally:
                path.unlink(missing_ok=True)
        with connect() as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES ('provider', 'claude')")
        flash("Claude API key saved." if key else "Claude API key cleared.")
        return redirect(url_for("index", folder=request.form.get("folder", ".")))

    def queue(job_source, mode, roi, track, model, provider, hz=4, checkpoint_id=None, whisper_model=None, layout="expanded"):
        with connect() as db:
            db.execute("INSERT OR IGNORE INTO jobs(id, source, mode, status, roi, track, model, provider, hz, checkpoint_id, whisper_model, layout) "
                       "VALUES (?, ?, ?,  'queued', ?, ?, ?, ?, ?, ?, ?, ?)",
                       (uuid.uuid4().hex, job_source, mode, json.dumps(roi), track, model, provider, hz,
                        checkpoint_id, whisper_model or configured_model(),layout))

    def worker():
        while True:
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")
                job = db.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY rowid LIMIT 1").fetchone()
                if job:
                    db.execute("UPDATE jobs SET status='running' WHERE id=?", (job["id"],))
            if not job:
                time.sleep(.8)
                continue
            status, detail = "failed", "Processing stopped before writing a result"
            try:
                path = source(job["source"])
                output, meta_path = destinations(path, job["mode"])
                if output.is_symlink() or meta_path.is_symlink():
                    raise ValueError("Output and metadata paths must be regular files")
                work = state_dir / "work" / (job["checkpoint_id"] or job["id"])
                work.mkdir(parents=True, exist_ok=True)
                environment = os.environ.copy()
                environment["ANIME_COMPUTE_STATUS"] = str(compute_path)
                environment.pop("ANTHROPIC_API_KEY", None)
                if job["provider"] == "claude":
                    environment["ANTHROPIC_API_KEY"] = claude_key()
                with (work / "process.log").open("ab") as log:
                    subprocess.run(
                        [sys.executable, str(ROOT / "batch.py"), str(path), job["mode"], str(work),
                         "--model", job["whisper_model"] or configured_model(),
                         "--whisper", str(ROOT / "whisper-auto.py"),
                         "--layout",job["layout"],
                         "--hz", str(job["hz"]), "--provider", job["provider"], "--annotation-model", job["model"], "--track", str(job["track"]),
                         "--roi", *map(str, json.loads(job["roi"]))],
                        stdout=log, stderr=subprocess.STDOUT, check=False, env=environment,
                    )
                if (work / "result.json").is_file():
                    meta = read(work / "result.json")
                    status, detail = meta["status"], meta.get("error")
            except Exception as exc:
                app.logger.warning("Job %s failed: %s", job["id"], exc)
                detail = str(exc)
            with connect() as db:
                db.execute("UPDATE jobs SET status=?, detail=? WHERE id=?", (status, detail, job["id"]))

    @app.before_request
    def access():
        if request.endpoint in {"static", "health"}:
            return
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        if request.method == "POST":
            if not hmac.compare_digest(request.form.get("csrf", ""), session["csrf"]):
                abort(403)
        digest = password()
        if digest and request.endpoint != "login":
            if not hmac.compare_digest(session.get("password_version", ""),
                                       hmac.digest(app.secret_key.encode(), digest.encode(), "sha256").hex()):
                return redirect(url_for("login"))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if not password():
            return redirect(url_for("index"))
        if request.method == "POST":
            digest = password()
            if digest and check_password_hash(digest, request.form.get("password", "")):
                session.clear()
                session["password_version"] = hmac.digest(
                    app.secret_key.encode(), digest.encode(), "sha256").hex()
                return redirect(url_for("index"))
            time.sleep(.5)
            flash("Incorrect password.")
        return render_template("login.html")

    @app.post("/password")
    def update_password():
        digest = password()
        if digest and not check_password_hash(digest, request.form.get("current", "")):
            abort(403)
        new = request.form.get("new", "")
        with connect() as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES ('password', ?)",
                       (generate_password_hash(new) if new else "",))
        session.clear()
        return redirect(url_for("index"))

    @app.get("/")
    def index():
        folder = resolve(request.args.get("folder", "."), directory=True)
        current = str(folder.relative_to(media_dir))
        folders, files = [], []
        for p in children(folder):
            relative = str(p.relative_to(media_dir))
            if p.is_dir():
                folders.append((p.name, relative))
            elif p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS and not GENERATED.search(p.name):
                outputs = {}
                for mode in MODES:
                    output, meta = destinations(p, mode)
                    outputs[mode] = dict(
                        exists=output.is_file() and not output.is_symlink(),
                        metadata=meta.is_file() and not meta.is_symlink(),
                    )
                info = details(p)
                elapsed = round(info["duration"]) if info else 0
                files.append(dict(name=p.name, path=relative, outputs=outputs,
                                  media=info, duration_label=f"{elapsed // 60}:{elapsed % 60:02d}"
                                  if info else "—"))
        with connect() as db:
            jobs = db.execute("SELECT * FROM jobs ORDER BY rowid DESC LIMIT 50").fetchall()
        settings = read_settings("roi", "provider", "model", "model_codex", "model_claude", "hz", "whisper_model", "layout")
        speech_models = available_models()
        selected_speech = settings["whisper_model"] or Path(configured_model()).name
        if selected_speech not in {m["id"] for m in speech_models}:
            selected_speech = speech_models[0]["id"] if speech_models else ""
        return render_template(
            "index.html", current=current, parent=str(folder.parent.relative_to(media_dir))
            if folder != media_dir else None, folders=folders, files=files, jobs=jobs,
            modes=MODES, device=dict(device.status), signed_in=actor(), protected=bool(password()),
            roi=settings["roi"] or " ".join(map(str, DEFAULT_ROI)), hz=int(settings["hz"] or 4),
            provider=settings["provider"] or "codex",
            model_options=PROVIDER_MODELS, provider_labels=PROVIDER_LABELS,
            selected_models={"codex": settings["model_codex"] or settings["model"],
                             "claude": settings["model_claude"]},
            claude_ready=claude_ready(), claude_key_saved=claude_key_file.is_file(),
            speech_models=speech_models, selected_speech=selected_speech,
            compute=compute_status(),
            layouts=LAYOUTS, layout=settings["layout"] or "expanded",
        )

    @app.get("/compute")
    def compute_info():
        return compute_status()

    @app.get("/jobs")
    def job_status():
        with connect() as db:
            jobs = db.execute("SELECT * FROM jobs ORDER BY rowid DESC LIMIT 50").fetchall()
        rows = []
        for j in jobs:
            row = dict(j)
            heartbeat = state_dir / "work" / (j["checkpoint_id"] or j["id"]) / "stage.json"
            if heartbeat.is_file():
                snapshot = read(heartbeat)
                row["stage"] = snapshot.get("stage")
                row["progress"] = snapshot
            rows.append(row)
        return {"jobs": rows}

    @app.post("/preview")
    def preview():
        path = source(request.form.get("source", ""))
        try:
            roi = region(request.form.get("roi", ""))
        except ValueError:
            return {"error": "Enter four ordered coordinates between 0 and 1."}, 400
        try:
            return {"source": path.name, "frames": sample_preview(path, roi)}
        except (OSError, ValueError, StopIteration, subprocess.SubprocessError):
            return {"error": "Could not decode the preview frames."}, 422

    @app.get("/preview/video")
    def preview_video():
        path = source(request.args.get("source", ""))
        info = details(path)
        try:
            track = int(request.args.get("track", "0"))
            start = float(request.args.get("start", "0"))
        except ValueError:
            abort(400)
        if not info or not (0 <= track < len(info["tracks"])):
            abort(400)
        if not math.isfinite(start) or not 0 <= start < info["duration"]:
            abort(400)
        if not preview_slots.acquire(blocking=False):
            abort(429)

        stream = stream_video(path, track, start)

        def release():
            try:
                stream.close()
            finally:
                preview_slots.release()

        try:
            first_frame = next(stream)
        except (OSError, StopIteration):
            release()
            abort(422)

        def playback():
            yield first_frame
            yield from stream

        response = Response(playback(), mimetype="video/mp4")
        response.headers["Cache-Control"] = "no-store"
        response.call_on_close(release)
        return response

    @app.post("/queue")
    def enqueue():
        mode = request.form.get("mode")
        if mode not in MODES:
            abort(400)
        layout = request.form.get("layout","expanded")
        if layout not in LAYOUTS:
            abort(400)
        try:
            roi = region(request.form.get("roi", ""))
            hz = int(request.form.get("hz", "4"))
            if hz not in (2, 4, 8):
                raise ValueError()
        except ValueError:
            flash("Enter a valid subtitle region and choose a sampling rate of 2, 4 or 8 FPS.")
            return redirect(url_for("index"))
        provider = request.form.get("provider", "codex")
        if provider not in PROVIDER_MODELS:
            abort(400)
        model = request.form.get("model", "").strip() or PROVIDER_MODELS[provider][0][0]
        if model not in dict(PROVIDER_MODELS[provider]):
            abort(400)
        speech_id = request.form.get("whisper_model", "")
        speech_model = configured_model()
        if speech_id:
            speech = next((m for m in available_models() if m["id"] == speech_id), None)
            if not speech:
                flash("The selected transcription model is no longer installed. Refresh Settings.")
                return redirect(url_for("index", folder=request.form.get("folder", ".")))
            speech_model = speech["path"]
        if (provider == "codex" and not actor()) or (provider == "claude" and not claude_ready()):
            flash("Sign in to Codex or configure ANTHROPIC_API_KEY for the selected provider.")
            return redirect(url_for("index", folder=request.form.get("folder", ".")))
        # Confirm the whole selection before queuing anything, including new files.
        replacements = []
        for relative in request.form.getlist("files"):
            path = source(relative)
            output, meta_path = destinations(path, mode)
            if output.is_file() and not output.is_symlink() and not meta_path.is_symlink():
                replacements.append(output.name)
        if replacements and request.form.get("replace") != "1":
            return render_template("confirm_overwrite.html", outputs=replacements,
                                   fields=[(key, value) for key, value in request.form.items(multi=True)
                                           if key != "replace"],
                                   folder=request.form.get("folder", "."))
        with connect() as db:
            db.executemany("INSERT OR REPLACE INTO settings VALUES (?, ?)", [
                ("roi", " ".join(map(str, roi))),
                ("provider", provider), (f"model_{provider}", model), ("hz", str(hz)),
                ("whisper_model", Path(speech_model).name),
                ("layout",layout),
            ])
        for relative in request.form.getlist("files"):
            path = source(relative)
            output, meta_path = destinations(path, mode)
            if output.is_symlink() or meta_path.is_symlink():
                flash(f"Skipped {path.name} because an output path is a symbolic link.")
            elif any(p != path and p.stem == path.stem and p.suffix.lower() in VIDEO_EXTENSIONS
                     for p in children(path.parent)):
                flash(f"Skipped {path.name} because another source uses the same output name.")
            else:
                info = details(path)
                try:
                    track = int(request.form.get(f"track:{relative}",
                                                 info["default_track"] if info else 0))
                    if track < 0 or (info and track >= len(info["tracks"])):
                        raise ValueError()
                except ValueError:
                    flash(f"Skipped {path.name} because the selected audio track is unavailable.")
                    continue
                queue(str(path.relative_to(media_dir)), mode, roi, track, model, provider, hz,
                      whisper_model=speech_model,layout=layout)
        return redirect(url_for("index", folder=request.form.get("folder", ".")))

    @app.post("/retry/<job_id>")
    def retry_job(job_id):
        with connect() as db:
            job = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if not job or job["status"] not in ("failed", "interrupted", "completed_with_warnings", "partial"):
            abort(404)
        provider = job["provider"]
        result_path=state_dir/"work"/(job["checkpoint_id"] or job["id"])/"result.json"
        try:
            result=read(result_path)
            render_only=(result.get("layout")==job["layout"] and
                         result.get("stages",{}).get("render",{}).get("status")=="failed")
        except (OSError,ValueError):
            render_only=False
        if not render_only and ((provider == "codex" and not actor()) or (provider == "claude" and not claude_ready())):
            flash("Connect the job's annotation provider before retrying.")
        else:
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")
                active = db.execute("SELECT id FROM jobs WHERE source=? AND mode=? "
                                    "AND status IN ('queued','running')",
                                    (job["source"], job["mode"])).fetchone()
                if active:
                    flash("This video already has a queued or running job.")
                else:
                    db.execute("UPDATE jobs SET status='queued', detail='Resuming saved work', "
                               "checkpoint_id=COALESCE(checkpoint_id,id) WHERE id=?",
                               (job_id,))
        return redirect(url_for("index"))

    @app.get("/stats")
    def stats():
        path = source(request.args.get("source", ""))
        mode = request.args.get("mode", "")
        if mode not in MODES:
            abort(400)
        _, target = destinations(path, mode)
        if target.is_symlink() or not target.is_file():
            abort(404)
        return render_template("stats.html", meta=read(target),
                               source=request.args["source"], mode=mode)

    @app.get("/artifact")
    def artifact():
        path = source(request.args.get("source", ""))
        mode = request.args.get("mode", "")
        if mode not in MODES:
            abort(400)
        output, meta = destinations(path, mode)
        target = meta if request.args.get("kind") == "metadata" else output
        if target.is_symlink() or not target.is_file():
            abort(404)
        return send_file(target, conditional=True)

    @app.post("/codex/<action>")
    def codex(action):
        if action == "login":
            device.start()
        elif action == "logout":
            with device.lock:
                if device.status["state"] != "pending":
                    try:
                        subprocess.run(["codex", "logout"], timeout=10, capture_output=True,
                                       check=True, cwd="/tmp")
                    except (OSError, subprocess.SubprocessError):
                        flash("Codex sign-out failed.")
                    else:
                        device.status = {"state": "idle"}
        else:
            abort(404)
        return redirect(url_for("index"))

    @app.get("/health")
    def health():
        return {"ready": media_dir.is_dir() and os.access(media_dir, os.R_OK | os.W_OK)}

    if start_worker:
        threading.Thread(target=worker, daemon=True).start()
    return app


if __name__ == "__main__":
    from waitress import serve

    serve(create_app(), host="0.0.0.0", port=8080, threads=6)
