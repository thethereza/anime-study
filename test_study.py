import copy
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from annotate import codex, normalized, ollama, prepare, prompt, validate
from media import read
from ocr import segment
from render import Layout, fontpath
from transcribe import dialogue

DEMO = Path(__file__).resolve().parent / "demo"


class Tests(unittest.TestCase):
    def setUp(self):
        self.c = read(DEMO / "cues-ja.json")
        self.a = read(DEMO / "answers.json")

    def test_caption_timings_and_text(self):
        for lang in ("en", "ja"):
            ocr = read(DEMO / f"ocr-{lang}.json")
            found = segment(ocr["observations"], 11)
            self.assertEqual(
                [(c["start"], c["end"]) for c in found],
                [(0.5, 3.25), (3.75, 6.5), (7, 10.5)],
            )
            gold = (
                ["もう大丈夫？", "うん、ありがとう。", "じゃあ、一緒に行こう。"]
                if lang == "ja"
                else ["Are you okay now?", "Yeah, thanks.", "Then let's go together."]
            )
            self.assertEqual(
                [normalized(c["text"]) for c in found], list(map(normalized, gold))
            )

    def test_outline_over_animation(self):
        for lang in ("ja", "en"):
            ordinary = read(DEMO / f"ocr-{lang}.json")["cues"]
            outlined = read(DEMO / f"ocr-outline-{lang}.json")["cues"]
            self.assertEqual(ordinary, outlined)

    def test_captionless(self):
        self.assertEqual(segment([(0, ""), (0.25, "noise"), (0.5, "")], 1), [])

    def test_repeat_after_pause(self):
        self.assertEqual(
            len(
                segment(
                    [
                        (0, "Hi"),
                        (0.25, "Hi"),
                        (0.5, ""),
                        (0.75, ""),
                        (1, "Hi"),
                        (1.25, "Hi"),
                    ],
                    1.5,
                )
            ),
            2,
        )

    def test_english_requires_speech(self):
        with self.assertRaises(ValueError):
            prepare(read(DEMO / "ocr-en.json"))

    def test_english_uses_audio(self):
        c = prepare(read(DEMO / "ocr-en.json"), read(DEMO / "asr-small.json"))
        self.assertEqual(len(validate(c, self.a)), 3)
        self.assertIn("okay", c[0]["evidence"])

    def test_effects_are_not_dialogue(self):
        for text in ("[音楽]", "[鳴き声]", "【拍手】", "♪"):
            self.assertFalse(dialogue(text))
        self.assertTrue(dialogue("ありがとう。"))

    def test_context(self):
        packet = prompt(self.c, 1, 2)
        self.assertIn("Target IDs: [2]", packet)
        self.assertIn(self.c[0]["ja"], packet)

    def test_wrong_reading_script(self):
        self.a[0]["groups"][0]["romaji"] = "もう"
        with self.assertRaises(ValueError):
            validate(self.c, self.a)

    def test_dropped_span(self):
        self.a[0]["groups"].pop()
        with self.assertRaises(ValueError):
            validate(self.c, self.a)

    def test_flagged(self):
        self.a[2]["review"] = "ambiguous"
        with self.assertRaises(ValueError):
            validate(self.c, self.a)

    def test_overlap(self):
        self.c[1]["start"] = 1
        with self.assertRaises(ValueError):
            validate(self.c, self.a)

    def test_compact_and_outline(self):
        jp = fontpath("Noto Sans CJK JP")
        latin = fontpath("DejaVu Sans")
        heights = []
        for show in (True, False):
            band = Layout(960,jp,latin,show,"band")
            heights.append(band.panel(band.arrange(self.a[-1]),1,1).height)
        self.assertEqual(heights, [128,94])
        outline = Layout(960,jp,latin,False,"outline")
        self.assertIsNone(outline.panel(None,1,1).getbbox())
        panel = outline.panel(outline.arrange(self.a[-1]),1,1)
        self.assertEqual(panel.getpixel((0,0))[3],0)
        colors = set(panel.getdata())
        self.assertIn((0,0,0,255),colors)
        self.assertIn((255,255,255,255),colors)

    def test_long_lines(self):
        lay = Layout(960, fontpath("Noto Sans CJK JP"), fontpath("DejaVu Sans"))
        cue = copy.deepcopy(self.a[-1])
        cue["groups"] *= 3
        plan = lay.arrange(cue)
        self.assertEqual(len(plan[0]), 2)
        self.assertTrue(all(width <= 888 for width in plan[1]))
        cue["groups"] *= 10
        with self.assertRaises(ValueError):
            lay.arrange(cue)

    def test_codex_protocol(self):
        def fake(args, **kwargs):
            self.assertIn("read-only", args)
            self.assertIn("Target IDs: [1, 2, 3]", kwargs["input"])
            Path(args[args.index("--output-last-message") + 1]).write_text(
                json.dumps(self.a)
            )
            return SimpleNamespace(returncode=0)

        with patch("annotate.subprocess.run", side_effect=fake):
            self.assertEqual(len(validate(self.c, codex(self.c))), 3)

    def test_local_model_protocol(self):
        answers = self.a

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                payload = json.loads(
                    self.rfile.read(int(self.headers["Content-Length"]))
                )
                assert (
                    self.path == "/api/generate" and "Target IDs" in payload["prompt"]
                )
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"response": json.dumps(answers)}).encode())

        with HTTPServer(("127.0.0.1", 0), Handler) as srv:
            worker = threading.Thread(target=srv.handle_request)
            worker.start()
            result = ollama(self.c, "mock", f"http://127.0.0.1:{srv.server_port}")
            worker.join()
        self.assertEqual(len(validate(self.c, result)), 3)


if __name__ == "__main__":
    unittest.main()
