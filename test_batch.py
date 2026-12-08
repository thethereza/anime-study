import base64
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from batch import claude_batch, checked_answers, collect_tokens, make_cues, process
from preview import region, sample_preview
from web import create_app


def caption(start, end, text):
    return dict(start=start, end=end, text=text)


class BatchTests(unittest.TestCase):
    def test_separates_caption_windows_and_merges_duplicate_ocr(self):
        ocr = {"cues": [
            caption(0, 1, "Quest clear."),
            caption(1.125, 2, "Quest clear!"),
            caption(2.5, 4, "Your affinity maxed out."),
        ]}
        calls = []

        def decode(windows):
            calls.extend(windows)
            return ["クエストクリア", "好感度がマックスです"]

        cues = make_cues(ocr, [caption(0, 4, "クエストクリア 好感度がマックスです")], decode)
        self.assertEqual([(c["start"], c["end"]) for c in calls], [(0, 2), (2.5, 4)])
        self.assertEqual([c["ja"] for c in cues], ["クエストクリア", "好感度がマックスです"])

    def test_best_effort_and_failure_threshold(self):
        cues = [dict(id=1, start=0, end=4, ja="はい", evidence="Yes."),
                dict(id=2, start=5, end=6, ja="", evidence="See you.")]
        answers = [
            dict(id=1, ja="はい", english="Yes.", warning="",
                 groups=[dict(ja="はい", romaji="high", gloss="yes")]),
            dict(id=2, ja="", english="", warning="unclear", groups=[]),
        ]
        results, fallback = checked_answers(cues, answers, "study-pronunciation", [])
        self.assertEqual(fallback, [2])
        self.assertEqual(results[-1]["english"], "See you.")
        cues[1]["end"] = 8
        results, fallback = checked_answers(cues, answers, "study-pronunciation", [])
        self.assertEqual(len(results), 2)
        self.assertEqual(fallback, [2])

    def test_usage_preserves_missing_and_zero(self):
        entry = {"tokens": None}
        collect_tokens('log\n{"type":"turn.completed","usage":{"input_tokens":12,"cached_input_tokens":0,"output_tokens":4}}',
                       entry)
        self.assertEqual(entry["tokens"], dict(input_tokens=12, cached_input_tokens=0, output_tokens=4))

    def test_claude_annotation_and_usage(self):
        packet = {"targets": [1], "cues": []}
        answers = [{"id": 1, "ja": "はい", "english": "Yes", "warning": "",
                    "groups": [{"ja": "はい", "romaji": "high", "gloss": "yes"}]}]
        reply = {"content": [{"type": "text", "text": json.dumps({"answers": answers})}],
                 "usage": {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 4}}
        calls = []
        with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test-key"}), patch("batch.urlopen") as open_url:
            open_url.return_value.__enter__.return_value = io.StringIO(json.dumps(reply))
            self.assertEqual(claude_batch(packet, "study-pronunciation", calls, [],
                                          "claude-sonnet-5-5"), answers)
            request = open_url.call_args.args[0]
            self.assertEqual(request.full_url, "https://api.anthropic.com/v1/messages")
            self.assertEqual(request.get_header("X-api-key"), "test-key")
            self.assertNotIn("test-key", json.dumps(calls))
            self.assertEqual(calls[0]["tokens"],
                             {"input_tokens": 14, "output_tokens": 5, "cached_input_tokens": 4})

    def test_preview_returns_three_frames_with_boxes(self):
        demo = Path(__file__).parent / "demo" / "input-en.mp4"
        samples = sample_preview(demo, region(".1 .7 .9 .9"))
        self.assertEqual(len(samples), 3)
        self.assertEqual([s["seconds"] for s in samples], sorted(s["seconds"] for s in samples))
        for sample in samples:
            with Image.open(io.BytesIO(base64.b64decode(sample["jpeg"]))) as frame:
                x, y = round(.1 * (frame.width - 1)), round(.7 * (frame.height - 1))
                red, green, blue = frame.getpixel((x + 5, y + 1))
                self.assertGreater(green, red)
                self.assertGreater(green, blue)

    def test_broken_media_writes_failure_metadata(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            video = root / "broken.mkv"
            video.write_bytes(b"not a video")
            self.assertFalse(process(video, "study", root / "work", "unused", "unused", "", (0, .8, 1, 1), 0))
            self.assertTrue((root / "broken-study.meta.json").is_file())
            self.assertFalse((root / "broken-study.mp4").exists())


class WebTests(unittest.TestCase):
    def test_existing_outputs_require_confirmation_before_any_jobs_are_queued(self):
        from html.parser import HTMLParser
        from werkzeug.datastructures import MultiDict

        class HiddenFields(HTMLParser):
            def __init__(self):
                super().__init__()
                self.fields = []

            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag == "input" and attrs.get("type") == "hidden":
                    self.fields.append((attrs["name"], attrs["value"]))

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            media = root / "media"
            media.mkdir()
            for name in ("source.mkv", "second.mov"):
                (media / name).touch()
            output = media / "source-study.mp4"
            output.write_bytes(b"existing output")
            with patch("web.subprocess.run") as codex, patch("web.details", return_value=None):
                codex.return_value.returncode = 0
                codex.return_value.stdout = "Logged in using ChatGPT"
                codex.return_value.stderr = ""
                client = create_app(media, root / "state", start_worker=False).test_client()
                client.get("/")
                with client.session_transaction() as session:
                    csrf = session["csrf"]
                payload = dict(csrf=csrf, mode="study", files=["source.mkv", "second.mov"],
                               roi=".13 .81 .87 .97", layout="expanded", hz="8",
                               **{"track:source.mkv": "1"})
                response = client.post("/queue", data=payload)
                self.assertEqual(response.status_code, 200)
                self.assertIn(b"Overwrite existing outputs?", response.data)
                self.assertIn(b"source-study.mp4", response.data)
                self.assertEqual(client.get("/jobs").json["jobs"], [])
                client.get("/")  # Cancel/back does not queue or modify the old video.
                self.assertEqual(output.read_bytes(), b"existing output")
                self.assertEqual(client.get("/jobs").json["jobs"], [])
                form = HiddenFields()
                form.feed(response.data.decode())
                confirmed = MultiDict(form.fields + [("replace", "1")])
                self.assertEqual(confirmed.getlist("files"), payload["files"])
                self.assertEqual(client.post("/queue", data=confirmed).status_code, 302)
                jobs = client.get("/jobs").json["jobs"]
                self.assertEqual(len(jobs), 2)
                self.assertTrue(all(j["hz"] == 8 and j["layout"] == "expanded" for j in jobs))
                self.assertEqual(next(j for j in jobs if j["source"] == "source.mkv")["track"], 1)
                self.assertEqual(output.read_bytes(), b"existing output")

    def test_speech_model_selection_persists_and_retry_keeps_original(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            media = root / "media"
            media.mkdir()
            (media / "source.mkv").touch()
            models = root / "models"
            models.mkdir()
            turbo = models / "ggml-large-v3-turbo-q5_0.bin"
            small = models / "small-q5_1.bin"
            for path in (turbo, small, models / "ggml-small.en.bin", models / "unrelated.bin"):
                path.write_bytes(b"model fixture")
            state = root / "state"
            with patch.dict("os.environ", {"WHISPER_MODEL": str(turbo), "WHISPER_MODELS_DIR": str(models)}), \
                 patch("web.subprocess.run") as codex, patch("web.details", return_value=None):
                codex.return_value.returncode = 0
                codex.return_value.stdout = "Logged in using ChatGPT"
                codex.return_value.stderr = ""
                app = create_app(media, state, start_worker=False)
                client = app.test_client()
                page = client.get("/").data
                self.assertIn(b'value="small-q5_1.bin"', page)
                self.assertNotIn(b'ggml-small.en.bin', page)
                self.assertNotIn(b'unrelated.bin', page)
                with client.session_transaction() as session:
                    csrf = session["csrf"]
                payload = dict(csrf=csrf, mode="study", files=["source.mkv"],
                               roi=".13 .81 .87 .97", whisper_model=small.name,layout="outline")
                client.post("/queue", data=payload)
                job = client.get("/jobs").json["jobs"][0]
                self.assertEqual(job["whisper_model"], str(small))
                self.assertEqual(job["layout"],"outline")
                self.assertIn(b'value="small-q5_1.bin" selected', client.get("/").data)
                with sqlite3.connect(state / "jobs.sqlite3") as db:
                    db.execute("UPDATE jobs SET status='partial'")
                client.post("/queue", data=dict(payload, whisper_model="/etc/passwd"))
                self.assertEqual(len(client.get("/jobs").json["jobs"]), 1)
                self.assertEqual(client.post("/queue",data=dict(payload,layout="unknown")).status_code,400)
                with patch.dict("os.environ", {"WHISPER_MODEL": str(models / "ggml-medium.bin")}):
                    client.post("/retry/" + job["id"], data={"csrf": csrf})
                retry = client.get("/jobs").json["jobs"][0]
                self.assertEqual(retry["whisper_model"], str(small))
                self.assertEqual(retry["checkpoint_id"], job["id"])
                self.assertEqual(retry["layout"],"outline")
                self.assertEqual(retry["id"],job["id"])
                self.assertEqual(len(client.get("/jobs").json["jobs"]),1)

    def test_library_queue_password_and_mount_boundary(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            media = root / "media"
            media.mkdir()
            for name in ("source.mkv", "source-study.mp4", "second.mov"):
                (media / name).touch()
            (media / "escape").symlink_to(root, target_is_directory=True)
            app = create_app(media, root / "state", start_worker=False)
            app.testing = True
            client = app.test_client()
            with patch("web.subprocess.run") as codex:
                codex.return_value.returncode = 0
                codex.return_value.stdout = "Logged in using ChatGPT"
                codex.return_value.stderr = ""
                self.assertIn(b"source.mkv", client.get("/").data)
                self.assertNotIn(b"value=\"source-study.mp4\"", client.get("/").data)
                self.assertEqual(client.get("/?folder=escape").status_code, 400)

                def csrf():
                    with client.session_transaction() as session:
                        return session["csrf"]

                payload = dict(csrf=csrf(), mode="study-pronunciation", files=["source.mkv", "second.mov"],
                               roi=".13 .81 .87 .97", track="0")
                payload["hz"] = "2"
                payload["track:source.mkv"] = "1"
                media_info = {"default_track": 0, "tracks": [{"index": 0}, {"index": 1}]}
                with patch("web.details", return_value=media_info):
                    self.assertEqual(client.post("/queue", data=payload).status_code, 302)
                    self.assertEqual(client.post("/queue", data=payload).status_code, 302)
                jobs = client.get("/jobs").json["jobs"]
                self.assertEqual(len(jobs), 2)
                self.assertTrue(all(j["provider"] == "codex" for j in jobs))
                self.assertTrue(all(j["hz"] == 2 for j in jobs))
                self.assertEqual({j["source"]: j["track"] for j in jobs},
                                 {"source.mkv": 1, "second.mov": 0})
                self.assertEqual(client.post("/preview", data={
                    "csrf": csrf(), "source": "source.mkv", "roi": "0 .7 1 .95",
                }).status_code, 422)
                claude = dict(payload, mode="study", provider="claude", model="claude-sonnet-5-5",
                              files=["second.mov"])
                with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test-key"}):
                    bad = dict(claude, model="gpt-6.2-sol")
                    self.assertEqual(client.post("/queue", data=bad).status_code, 400)
                    self.assertEqual(client.post("/queue", data=claude).status_code, 302)
                self.assertEqual(client.get("/jobs").json["jobs"][0]["provider"], "claude")
                response = client.post("/claude-key", data={
                    "csrf": csrf(), "action": "save", "key": "saved-test-key",
                }, follow_redirects=True)
                key_file = root / "state" / "anthropic-key"
                self.assertEqual(key_file.stat().st_mode & 0o777, 0o600)
                self.assertEqual(key_file.read_text(), "saved-test-key")
                self.assertNotIn(b"saved-test-key", response.data)
                client.post("/claude-key", data={"csrf": csrf(), "action": "clear"})
                self.assertEqual(key_file.read_text(), "")

                self.assertTrue(all(j["mode"] == "study-pronunciation" for j in jobs))
                self.assertEqual(client.post("/password", data={"new": "test"}).status_code, 403)
                client.post("/password", data={"new": "test", "csrf": csrf()})
                self.assertEqual(client.get("/").location, "/login")
                self.assertTrue(client.get("/health").json["ready"])
                client.post("/login", data={"password": "test", "csrf": csrf()})
                self.assertEqual(client.get("/").status_code, 200)


if __name__ == "__main__":
    unittest.main()
