import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from compute import detect_compute, dispatch, gpu_command, read_status
from web import create_app


class ComputeTests(unittest.TestCase):
    def test_web_startup_publishes_detected_backend(self):
        with tempfile.TemporaryDirectory() as directory:
            media = Path(directory) / "media"
            media.mkdir()
            for backend in ("cpu", "cuda"):
                status = dict(backend=backend, cuda_detected=backend == "cuda",
                              device="Test GPU" if backend == "cuda" else None,
                              cpu_cli="cpu", detail="Startup probe completed")
                with patch("web.detect_compute", return_value=status) as probe, \
                     patch("web.threading.Thread"):
                    app = create_app(media, Path(directory) / backend)
                    self.assertEqual(app.test_client().get("/compute").json["backend"], backend)
                    probe.assert_called_once_with()

    def test_no_cuda_uses_cpu_and_handles_probe_timeout(self):
        import subprocess
        with patch.dict(os.environ, {}, clear=True), \
             patch("compute.cpu_cli", return_value="cpu-decoder"), \
             patch("compute.shutil.which", return_value=None):
            status = detect_compute()
            self.assertEqual(status["backend"], "cpu")
            self.assertFalse(status["cuda_detected"])
            with patch("compute.subprocess.call", return_value=0) as run:
                dispatch(["-m", "model", "-f", "audio"], status)
                self.assertEqual(run.call_args.args[0],
                                 ["cpu-decoder", "-m", "model", "-f", "audio", "--no-gpu"])
        with patch.dict(os.environ, {}, clear=True), \
             patch("compute.cpu_cli", return_value="cpu-decoder"), \
             patch("compute.shutil.which", return_value="docker"), \
             patch("compute.subprocess.run", side_effect=subprocess.TimeoutExpired("docker", 20)):
            self.assertEqual(detect_compute()["backend"], "cpu")

    def test_cuda_driver_probe_and_docker_failure(self):
        with patch.dict(os.environ, {}, clear=True), \
             patch("compute.cpu_cli", return_value="cpu-decoder"), \
             patch("compute.shutil.which", return_value="docker"), \
             patch("compute.subprocess.run") as probe:
            probe.return_value.returncode = 0
            probe.return_value.stdout = json.dumps({"device": "Test GPU"})
            status = detect_compute()
            self.assertEqual(status["backend"], "cuda")
            self.assertEqual(status["device"], "Test GPU")
            self.assertIn("--pull", probe.call_args.args[0])
            self.assertIn("cuInit", probe.call_args.args[0][-1])
            probe.return_value.returncode = 1
            self.assertEqual(detect_compute()["backend"], "cpu")

    def test_native_cuda_and_runtime_fallback_updates_ui(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "compute.json"
            with patch.dict(os.environ, {"WHISPER_CUDA_CLI": "cuda-decoder",
                                        "ANIME_COMPUTE_STATUS": str(path)}), \
                 patch("compute.cpu_cli", return_value="cpu-decoder"), \
                 patch("compute.shutil.which", return_value="cuda-decoder"), \
                 patch("compute.subprocess.run") as probe:
                probe.return_value.returncode = 0
                probe.return_value.stdout = json.dumps({"device": "Test GPU"})
                status = detect_compute()
                self.assertEqual(status["transport"], "native")
                with patch("compute.subprocess.call", side_effect=[1, 0]) as run:
                    self.assertEqual(dispatch(["-m", "model", "-f", "audio"], status), 0)
                    self.assertEqual(run.call_args_list[0].args[0][0], "cuda-decoder")
                    self.assertEqual(run.call_args_list[1].args[0][0], "cpu-decoder")
                self.assertEqual(read_status()["backend"], "cpu")
                media = Path(directory) / "media"
                media.mkdir()
                app = create_app(media, directory, start_worker=False)
                client = app.test_client()
                self.assertEqual(client.get("/compute").json["backend"], "cpu")
                with patch("web.subprocess.run") as codex:
                    codex.return_value.returncode = 1
                    self.assertIn(b"CPU transcription", client.get("/").data)
                path.write_text(json.dumps(status))
                self.assertEqual(client.get("/compute").json["device"], "Test GPU")
                with patch("web.subprocess.run") as codex:
                    codex.return_value.returncode = 1
                    self.assertIn(b"CUDA", client.get("/").data)

    def test_cancel_does_not_start_cpu_retry(self):
        status = dict(backend="cuda", transport="native", cuda_cli="gpu", cpu_cli="cpu")
        with patch("compute.subprocess.call", return_value=143) as run:
            self.assertEqual(dispatch([], status), 143)
            self.assertEqual(run.call_count, 1)

    def test_docker_command_maps_paths_and_rejects_unmounted_output(self):
        status = dict(transport="docker")
        args = ["-m", "/models/large.bin", "-f", "/work/audio.wav", "-of", "/work/audio.wav"]
        cmd = gpu_command(args, status)
        self.assertIn("/models/model.bin", cmd)
        self.assertEqual(cmd[-1], "/audio/audio.wav")
        self.assertEqual(args[1], "/models/large.bin")
        with self.assertRaises(ValueError):
            gpu_command([*args[:-1], "/elsewhere/output"], status)
