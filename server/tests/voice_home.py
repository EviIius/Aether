"""A voice's folder as `make voice` leaves it, with a stand-in for its engine."""

import json
import sys
from pathlib import Path
from typing import Any

from app.speech.breeze import MODELS, Breeze

ENGINE = Path(__file__).parent / "fake_voice"


def voice_home(home: Path, **told: Any) -> Path:
    python = home / "venv/bin/python"
    python.parent.mkdir(parents=True, exist_ok=True)
    python.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    python.chmod(0o755)
    for model in MODELS:
        (home / model).mkdir(exist_ok=True)
        (home / model / "config.json").write_text("{}")
        (home / model / "model.safetensors").write_bytes(b"")
    (home / "test.json").write_text(json.dumps(told))
    return home


def install(breeze: Breeze, home: Path, **told: Any) -> None:
    """Gives a running app a better voice, and ears."""
    breeze.home = voice_home(home, **told)
    breeze.recipes, breeze.engine = ENGINE / "voices.json", ENGINE


def lines(home: Path, name: str) -> list[Any]:
    file = home / name
    return [json.loads(line) for line in file.read_text().splitlines()] if file.exists() else []
