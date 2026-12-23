"""From a voice's bare samples to something a phone plays: the same pause after every sentence,
and a small file. macOS's own `afconvert` makes that an eighth of the size; without it the
sound goes out as it is."""

from __future__ import annotations

import io
import logging
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from numpy.typing import NDArray

RATE = 24_000  # What Ollama's voices speak in: 16 bits, one channel.
WINDOW = RATE // 100  # Ten milliseconds.
BEFORE, AFTER = 4, 7  # Windows of quiet that stay around the words.
AFCONVERT = Path("/usr/bin/afconvert")
log = logging.getLogger(__name__)

Samples = NDArray[np.int16]


@dataclass(frozen=True)
class Sound:
    data: bytes
    media_type: str
    seconds: float


def trimmed(samples: Samples) -> Samples:
    """Without the quiet before and after the words: voices leave different amounts of it."""
    whole = len(samples) // WINDOW
    if not whole:
        return samples
    levels = np.abs(samples[: whole * WINDOW].reshape(whole, WINDOW).astype(np.int32)).max(axis=1)
    loud = np.flatnonzero(levels > max(60, int(levels.max()) // 60))
    if not len(loud):
        return samples[:0]
    first = max(0, int(loud[0]) - BEFORE)
    last = min(whole, int(loud[-1]) + 1 + AFTER)
    return samples[first * WINDOW : last * WINDOW]


def wav(samples: Samples) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes(samples.astype("<i2").tobytes())
    return out.getvalue()


def small(data: bytes, converter: Path = AFCONVERT) -> bytes | None:
    """The same as AAC, or nothing when this isn't a Mac or it didn't work."""
    if not converter.is_file():
        return None
    with TemporaryDirectory(prefix="aether-speech-") as folder:
        raw, made = Path(folder) / "in.wav", Path(folder) / "out.m4a"
        raw.write_bytes(data)
        try:
            subprocess.run(
                [str(converter), "-f", "m4af", "-d", "aac", "-b", "48000", str(raw), str(made)],
                check=True,
                capture_output=True,
                timeout=20,
            )
            found = made.read_bytes()
        except (OSError, subprocess.SubprocessError) as exc:
            log.warning("afconvert didn't work: %s", type(exc).__name__)
            return None
    return found if len(found) > 200 else None


def finish(pcm: bytes, rest: int, converter: Path = AFCONVERT) -> Sound:
    """One passage, ready to play, with `rest` milliseconds of quiet at its end."""
    samples = np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype="<i2").astype(np.int16)
    quiet = np.zeros(RATE * rest // 1000, dtype=np.int16)
    whole = np.concatenate([trimmed(samples), quiet])
    data = wav(whole)
    seconds = len(whole) / RATE
    if made := small(data, converter):
        return Sound(made, "audio/mp4", seconds)
    return Sound(data, "audio/wav", seconds)
