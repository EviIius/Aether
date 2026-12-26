"""Colours as a page writes them (#RRGGBB): how light they are, and how they stand on each other."""

from __future__ import annotations


def parts(tone: str) -> tuple[int, int, int]:
    return int(tone[1:3], 16), int(tone[3:5], 16), int(tone[5:7], 16)


def light(tone: str) -> float:
    """From 0 for black to 1 for white, as eyes see it."""
    red, green, blue = (
        one / 12.92 if one <= 0.04045 else ((one + 0.055) / 1.055) ** 2.4
        for one in (part / 255 for part in parts(tone))
    )
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(one: str, other: str) -> float:
    """From 1, for the same, to 21. Words are read from 4.5 on."""
    if not one or not other:
        return 1
    low, high = sorted((light(one), light(other)))
    return (high + 0.05) / (low + 0.05)


def mixed(one: str, other: str, share: float) -> str:
    """A bit of the other in one."""
    some = zip(parts(one), parts(other), strict=True)
    return "#" + "".join(f"{round(low + (high - low) * share):02X}" for low, high in some)


def strong(tone: str, paper: str) -> bool:
    """Whether a colour is one that something is marked with: no grey, and seen on this ground."""
    some = parts(tone)
    return max(some) - min(some) > 24 and contrast(tone, paper) >= 2


def apart(one: str, other: str) -> bool:
    """Whether two colours are told apart at once."""
    return sum(abs(a - b) for a, b in zip(parts(one), parts(other), strict=True)) > 72
