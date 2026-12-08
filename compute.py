"""Probe CUDA once at startup and dispatch Whisper with a CPU safety net."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
CUDA_PROBE = '''import ctypes,json
cuda=ctypes.CDLL("libcuda.so.1")
assert cuda.cuInit(0)==0, "CUDA driver initialization failed"
count=ctypes.c_int()
assert cuda.cuDeviceGetCount(ctypes.byref(count))==0 and count.value>0, "No CUDA devices"
name=ctypes.create_string_buffer(256)
assert cuda.cuDeviceGetName(name,256,0)==0, "Cannot read CUDA device"
print(json.dumps({"device":name.value.decode()}))
'''


def cpu_cli():
    configured = os.environ.get("WHISPER_CLI", "whisper-cli")
    candidates = [os.environ.get("WHISPER_CPU_CLI"), "/usr/local/bin/whisper-cpu-cli"]
    if Path(configured).name not in {"whisper-gpu.py", "whisper-auto.py"}:
        candidates.append(configured)
    candidates += [str(ROOT.parent / "whisper.cpp/build/bin/whisper-cli"), "whisper-cli"]
    for candidate in candidates:
        if candidate and Path(candidate).name in {"whisper-gpu.py", "whisper-auto.py"}:
            continue
        if candidate and (found := shutil.which(candidate)):
            return found
    return os.environ.get("WHISPER_CPU_CLI", "whisper-cli")


def detect_compute():
    status = dict(backend="cpu", cuda_detected=False, device=None, transport=None,
                  cpu_cli=cpu_cli(), detail="CUDA unavailable; using CPU transcription.")
    native = os.environ.get("WHISPER_CUDA_CLI")
    if native and shutil.which(native):
        try:
            probe = subprocess.run([sys.executable, "-c", CUDA_PROBE],
                                   capture_output=True, text=True, timeout=10)
            if probe.returncode == 0:
                return dict(status, backend="cuda", cuda_detected=True, transport="native",
                            cuda_cli=native, device=json.loads(probe.stdout)["device"],
                            detail="CUDA detected; GPU transcription enabled.")
        except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
            pass
    if shutil.which("docker"):
        try:
            probe = subprocess.run([
                "docker", "run", "--rm", "--pull", "never", "--gpus", "all",
                "--entrypoint", "python", os.environ.get("ANIME_GPU_IMAGE", "anime-study:gpu"),
                "-c", CUDA_PROBE,
            ], capture_output=True, text=True, timeout=20)
            if probe.returncode == 0:
                return dict(status, backend="cuda", cuda_detected=True, transport="docker",
                            device=json.loads(probe.stdout)["device"],
                            detail="CUDA detected through Docker; GPU transcription enabled.")
        except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
            pass
    return status


def save_status(status, filename=None):
    filename = filename or os.environ.get("ANIME_COMPUTE_STATUS")
    if not filename:
        return
    path = Path(filename)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as file:
        temp = Path(file.name)
        try:
            json.dump(status, file)
            file.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def read_status():
    filename = os.environ.get("ANIME_COMPUTE_STATUS")
    if filename:
        try:
            return json.loads(Path(filename).read_text())
        except (OSError, ValueError):
            pass
    return detect_compute()


def gpu_command(args, status):
    if status["transport"] == "native":
        return [status["cuda_cli"], *args]
    args = list(args)
    command = ["docker", "run", "--rm", "--pull", "never", "--gpus", "all",
               "--user", f"{os.getuid()}:{os.getgid()}"]
    if "-m" in args and "-f" in args:
        model_index, audio_index = args.index("-m") + 1, args.index("-f") + 1
        model, audio = Path(args[model_index]).resolve(), Path(args[audio_index]).resolve()
        args[model_index], args[audio_index] = "/models/model.bin", "/audio/" + audio.name
        command += ["--mount", f"type=bind,source={model},target=/models/model.bin,readonly",
                    "--mount", f"type=bind,source={audio.parent},target=/audio"]
        if "-of" in args:
            index = args.index("-of") + 1
            output = Path(args[index]).resolve()
            if output.parent != audio.parent:
                raise ValueError("GPU wrapper requires the output prefix beside the decoded WAV")
            args[index] = "/audio/" + output.name
    return [*command, "--entrypoint", "/usr/local/bin/whisper-cli",
            os.environ.get("ANIME_GPU_IMAGE", "anime-study:gpu"), *args]


def dispatch(args, status=None):
    status = status or read_status()
    if status["backend"] == "cuda":
        try:
            code = subprocess.call(gpu_command(args, status))
            if code == 0:
                return 0
            if code < 0 or code in (130, 143):
                return code  # Respect cancellation instead of starting another decode.
            reason = f"GPU decoder exited with code {code}"
        except (OSError, subprocess.SubprocessError) as exc:
            reason = type(exc).__name__
        status = dict(status, backend="cpu", detail=f"{reason}; switched to CPU transcription.")
        save_status(status)
        print(status["detail"], file=sys.stderr, flush=True)
    # --no-gpu is accepted by CPU and CUDA whisper.cpp builds.
    return subprocess.call([status["cpu_cli"], *args, "--no-gpu"])
