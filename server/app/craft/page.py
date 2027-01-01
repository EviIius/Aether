"""An editor's page, sealed off from Aether.

The editors are other people's programs, and what they open may come from anywhere. So each one
runs in a frame the browser gives no origin of its own (`sandbox allow-scripts`, in the frame and
in this header): to it, Aether is another site. It can't read Aether's data, storage or pages,
load anything but its own files, or reach the network. What it opens and what it saves go through
`frame.js` as messages to the page around it, which decides what to do with them."""

from __future__ import annotations

import base64
import hashlib
import re
from pathlib import Path

from .apps import App

FRAME = Path(__file__).with_name("frame.js")
CANVAS = re.compile(r"<canvas\b([^>]*)></canvas>")
SCRIPT = re.compile(r"<script\b([^>]*)>(.*?)</script>", re.S)
# What the browser would fetch for it ahead: that comes from the page around it (frame.js).
AHEAD = re.compile(r"<link\b[^>]*\bas=\"fetch\"[^>]*>")
# Its files are asked for by a page without an origin, so they're open to any page. They're what
# anybody can download from its makers.
ASSET = {
    "Access-Control-Allow-Origin": "*",
    "Content-Security-Policy": "default-src 'none'; sandbox",
}


def sealed(app: App, html: str, host: str) -> tuple[str, dict[str, str]]:
    """The editor's own page with Aether's messenger in it, and the rules it's under. `host` is
    the address it was asked for at."""
    told = ' data-host="page"' if app.hosted else ""
    page, found = CANVAS.subn(
        lambda canvas: (
            f"<canvas{canvas[1]}{told}></canvas>"
            f'<script src="/craft/frame.js" data-app="{app.id}"></script>'
        ),
        AHEAD.sub("", html),
        count=1,
    )
    if not found:
        raise ValueError(f"{app.name}'s page isn't as it was")
    here = f"{host}{app.path}"
    own = " ".join(
        f"'sha256-{base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()}'"
        for about, text in SCRIPT.findall(page)
        if "src=" not in about
    )
    rules = (
        "default-src 'none'; "
        f"script-src {here} {host}/craft/frame.js 'wasm-unsafe-eval' {own}; "
        "style-src 'unsafe-inline'; "
        f"img-src {here} data: blob:; media-src {here} data: blob:; font-src {here} data: blob:; "
        f"connect-src {here}; worker-src {here} blob:; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'self'; sandbox allow-scripts"
    )
    return page, {"Content-Security-Policy": rules, "Cache-Control": "no-cache"}
