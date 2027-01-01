"""A small invented editor in the place of WordCraft, for the tests: GitHub's machines don't get
the real ones, and nothing in the tests should depend on how those look. It's put where
`make craft` puts them, with the pinned version."""

import gzip
import shutil
from pathlib import Path

from app.craft.apps import pinned

FIXTURE = Path(__file__).parent / "fixtures/editor"
PROGRAM = bytes(range(64))


def put_in(home: Path) -> Path:
    """Into the editors' folder. Gives back the folder of its page."""
    app = pinned()["wordcraft"]
    web = home / app.id / app.version / "web"
    web.mkdir(parents=True)
    shutil.copy(FIXTURE / "index.html", web / "index.html")
    shutil.copy(FIXTURE / "editor.js", web / "editor-0123456789abcdef.js")
    packed = gzip.compress(PROGRAM, mtime=0)
    (web / "editor-0123456789abcdef_bg.wasm.gz").write_bytes(packed)
    return web
