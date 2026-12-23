"""Private subprocess protocol for forms. Never send form contents to stdout or logs.

python -m app.forms.worker fields <form.pdf> <result.json>
python -m app.forms.worker fill <form.pdf> <values.json> <filled.pdf> <result.json>
python -m app.forms.worker find <printed.pdf or photo> <with-fields.pdf> <result.json>
python -m app.forms.worker draw <typed-into.pdf> <redrawn.pdf> <result.json>
"""

import json
import logging
import sys
from dataclasses import asdict
from pathlib import Path

from . import fields


def find(source: Path, target: Path) -> int:
    """A printed form, as a PDF or a photo, gets a field at every blank."""
    from ..documents import ocr
    from . import flat, photo

    if not ocr.available():
        return 0
    if source.suffix.lower() == ".pdf":
        return flat.prepare(source, target, asked=True)
    page = target.with_name(target.name + ".page")
    try:
        photo.page(source, page, ocr.corners(source))
        return flat.prepare(page, target, asked=True)
    finally:
        page.unlink(missing_ok=True)


def main() -> None:
    logging.disable(logging.CRITICAL)
    command, *args = sys.argv[1:]
    output = Path(args[-1])
    result: dict[str, object]
    try:
        if command == "fields":
            result = {"fields": [asdict(item) for item in fields.read_path(Path(args[0]))]}
        elif command == "fill":
            values = json.loads(Path(args[1]).read_text(encoding="utf-8"))
            result = {"filled": fields.fill(Path(args[0]), Path(args[2]), values)}
        elif command == "draw":
            result = {"drawn": fields.redraw(Path(args[0]), Path(args[1]))}
        elif command == "find":
            result = {"found": find(Path(args[0]), Path(args[1]))}
        else:
            result = {"error": "form_unreadable"}
    except ValueError as exc:
        result = {"error": "form_encrypted" if str(exc) == "encrypted" else "form_unreadable"}
    except Exception:
        # Parser exceptions can contain private filenames or form contents.
        result = {"error": "form_unreadable"}
    with output.open("x", encoding="utf-8") as destination:
        output.chmod(0o600)
        json.dump(result, destination, ensure_ascii=False)


if __name__ == "__main__":
    main()
