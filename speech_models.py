"""Discover local multilingual whisper.cpp models without accepting client paths."""
import os
from pathlib import Path
import re


DEFAULT_MODEL = "/models/ggml-large-v3-turbo-q5_0.bin"
MODEL_NAME = re.compile(
    r"(?:ggml-)?(?P<name>tiny|base|small|medium|large-v[123](?:-turbo)?)"
    r"(?P<quant>-q[458]_[01])?\.bin$"
)


def configured_model():
    return str(Path(os.environ.get("WHISPER_MODEL", DEFAULT_MODEL)).resolve())


def available_models():
    default = Path(configured_model())
    folder = Path(os.environ.get("WHISPER_MODELS_DIR", str(default.parent)))
    candidates = [default, *sorted(folder.glob("*.bin"))]
    models = {}
    for path in candidates:
        match = MODEL_NAME.fullmatch(path.name)
        if not path.is_file() or path.stat().st_size == 0 or (not match and path != default):
            continue
        if match:
            name = match["name"].replace("large-v", "Large v").replace("-turbo", " Turbo").title()
            label = f"Whisper {name}" + (" · " + match["quant"][1:].upper() if match["quant"] else "")
        else:
            label = path.stem
        models.setdefault(path.name, dict(id=path.name, path=str(path.resolve()), label=label))
    return list(models.values())
