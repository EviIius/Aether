"""How big a context this computer can give a model.

Ollama's MLX runner takes memory for a chat only as it fills, and never loads a model again for
a bigger context, so more room costs nothing until it's used. Measured on a 64 GB M5 Pro with
Qwen4 35B (22 December 2026): 24.5 GB loaded, whatever the context; 27.3 GB at 54,000 tokens,
30.1 at 125,000, 33.3 at 254,000, and facts from anywhere in them found. Reading is what
takes time: 1,500 tokens a second at 54,000, 1,000 at 254,000; after that a chat's next message
starts within two seconds, because what was read is kept.
"""

import os
from ipaddress import ip_address
from urllib.parse import urlsplit

EVERYDAY = 262_144  # What a chat may fill unless the user chooses otherwise.
SIZES = (65_536, 131_072, EVERYDAY, 524_288, 1_048_576)
TOKEN_BYTES = 40_000  # A little above what was measured.
GPU_SHARE = 0.8  # Of the memory; macOS keeps the rest from the GPU.
LOADED_SHARE = 0.75  # Of a model's size on disk; the parts for pictures load when needed.
FIRST_WORD = 300.0  # Seconds a model has for its first word, and for being loaded before.


def here(base_url: str) -> bool:
    """Whether a runtime runs on this computer."""
    host = urlsplit(base_url).hostname or ""
    try:
        return host == "localhost" or ip_address(host).is_loopback
    except ValueError:
        return False


def memory() -> int | None:
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (ValueError, OSError, AttributeError):
        return None


def room(maximum: int, disk: int, total: int | None) -> int | None:
    """The biggest of the usual sizes that fits beside the model, or None when that isn't
    known."""
    if not total:
        return None
    free = total * GPU_SHARE - disk * LOADED_SHARE
    fits = [size for size in SIZES if size <= maximum and size * TOKEN_BYTES <= free]
    return max(fits, default=None)


def first_word(characters: int, quick: bool = False) -> float:
    """Seconds to wait for a model's first word: a long chat is read before it answers. One
    that just stopped in the middle of an answer gets less time."""
    return max(60.0 if quick else FIRST_WORD, characters / 1200)
