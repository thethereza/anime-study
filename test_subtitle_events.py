import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np

from subtitle_events import changed, detect_events, extract, ink, merge_identical_cues


def frame(text):
    image = np.zeros((70, 300, 3), dtype=np.uint8)
    cv2.putText(image, text, (15, 45), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
    return image


class SubtitleEventsTests(unittest.TestCase):
    def test_merge_identical_readings_preserves_changes_and_pauses(self):
        cues = [dict(start=0, end=1, text="I can go."),
                dict(start=1, end=1.5, text="I can\ngo."),
                dict(start=1.5, end=2, text="I can go."),
                dict(start=2, end=3, text="I can't go."),
                dict(start=3.5, end=4, text="I can't go."),
                dict(start=4, end=5, text="I can't go?")]
        merged = merge_identical_cues(cues)
        self.assertEqual([(c["start"], c["end"]) for c in merged],
                         [(0, 2), (2, 3), (3.5, 4), (4, 5)])
        self.assertEqual(merged[0]["text"], "I can go.")
        self.assertEqual(cues[0]["end"], 1)

    def test_text_changes_same_box_and_repeat_after_pause(self):
        samples = []
        texts = ["ONE"] * 5 + ["TWO"] * 5 + [""] * 4 + ["ONE"] * 4
        for i, text in enumerate(texts):
            samples.append((i / 4, frame(text)))
        stats = dict(sampled_frames=0, detector_calls=0, detection_seconds=0)
        events = detect_events(samples, lambda image: [[0, 0, 300, 70]] if image.any() else [], stats)
        self.assertEqual([e["start"] for e in events], [0, 1.25, 2.5, 3.5])
        self.assertLess(stats["detector_calls"], len(samples))

    def test_small_word_change_in_long_caption(self):
        images = []
        for text in ("I can save her this time", "I can NOT save her this time"):
            image = np.zeros((70, 900, 3), dtype=np.uint8)
            cv2.putText(image, text, (10, 45), cv2.FONT_HERSHEY_SIMPLEX, .8, (255,255,255), 2)
            images.append(ink(image))
        self.assertTrue(changed(*images))

    def test_ignores_one_sample_glitch(self):
        stats = dict(sampled_frames=0, detector_calls=0, detection_seconds=0)
        events = detect_events([(i/4, frame(t)) for i,t in enumerate(
            ["ONE", "ONE", "TWO", "ONE", "ONE"])],
            lambda image: [[0, 0, 300, 70]], stats)
        self.assertEqual(len(events), 1)

    def test_fixture_boundaries_and_reduced_ocr_calls(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            result = extract(str(Path(__file__).parent / "demo/input-en.mp4"),
                             (.17, .855, .83, .935), 4, path / "ocr.json", path)
            self.assertEqual([(c["start"],c["end"]) for c in result["cues"]],
                             [(0.5,3.25),(3.75,6.5),(7,10.5)])
            self.assertEqual(result["stats"]["ocr_calls"], 3)
            self.assertEqual(result["stats"]["sampled_frames"], 44)


if __name__ == "__main__":
    unittest.main()
