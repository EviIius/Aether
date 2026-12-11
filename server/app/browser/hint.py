"""What the model is told when the user asks to fill a web form it can't reach.

Without this, a model with no browser tools says Aether can't fill web forms at all. With
it, the model says what to change: turn Websites on, or list the site.
"""

from __future__ import annotations

import re

from . import sites

URL = re.compile(r"https?://[^\s<>\"')\]]+")
ASKS = re.compile(r"\bfill\w*\b|\b(complete|answer|submit)\b[^.?!\n]{0,40}\bforms?\b", re.I)

HINT = (
    "\n\nIf the user wants a form on a web page filled: Aether can fill web forms in its own "
    "browser on the user's Mac, but only on sites the user lists in Settings › Websites, with "
    "Websites turned on. {why} Don't say Aether can't fill web forms; say that in a sentence, "
    "then help with what you can."
)


def addresses(text: str) -> list[str]:
    return [u.rstrip(".,;:!?") for u in URL.findall(text)]


def hint(text: str, enabled: bool, listed: list[sites.Site], local: bool) -> str:
    """A note for the system prompt when the user asks to fill a page Aether can't open."""
    found = addresses(text)
    if not found or not ASKS.search(text):
        return ""
    if not enabled:
        why = "Websites is turned off right now."
    elif not local:
        why = "Pages are only read by a model running on this Mac, and this chat's model isn't."
    else:
        off = [sites.host_of(u) for u in found if not sites.allowed(u, listed)]
        if not off:
            return ""
        why = f"{off[0]} isn't on the user's list."
    return HINT.format(why=why)
