"""Private subprocess protocol for forms. Never send form contents to stdout or logs.

python -m app.forms.worker fields <form.pdf> <result.json>
python -m app.forms.worker fill <form.pdf> <values.json> <filled.pdf> <result.json>
"""

import json
import logging
import sys
from dataclasses import asdict
from pathlib import Path

from . import fields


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
