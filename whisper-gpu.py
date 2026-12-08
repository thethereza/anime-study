#!/usr/bin/env python3
"""Run future development Whisper calls in the GPU image."""
import os
from pathlib import Path
import subprocess
import sys

args = sys.argv[1:]
if "-m" not in args or "-f" not in args:
    raise SystemExit(subprocess.call([
        "docker", "run", "--rm", "--gpus", "all", "--entrypoint", "/usr/local/bin/whisper-cli",
        os.environ.get("ANIME_GPU_IMAGE", "anime-study:gpu"), *args,
    ]))
model_index = args.index("-m") + 1
model = Path(args[model_index]).resolve()
args[model_index] = "/models/model.bin"
audio_index = args.index("-f") + 1
audio = Path(args[audio_index]).resolve()
args[audio_index] = "/audio/" + audio.name
mounts = [
    "--mount", f"type=bind,source={model},target=/models/model.bin,readonly",
    "--mount", f"type=bind,source={audio.parent},target=/audio",
]
if "-of" in args:
    index = args.index("-of") + 1
    output = Path(args[index]).resolve()
    source = Path(sys.argv[sys.argv.index("-f") + 1]).resolve()
    if output.parent != source.parent:
        raise SystemExit("GPU wrapper requires the output prefix beside the decoded WAV")
    args[index] = "/audio/" + output.name
raise SystemExit(subprocess.call(
    ["docker", "run", "--rm", "--gpus", "all", "--user", f"{os.getuid()}:{os.getgid()}", *mounts,
     "--entrypoint", "/usr/local/bin/whisper-cli",
     os.environ.get("ANIME_GPU_IMAGE", "anime-study:gpu"), *args]
))
