#!/usr/bin/env python3
"""Make server/app/files/table_styles.json, the looks of Excel's own styles for tables (60) and
pivot tables (84), out of the standard's presetTableStyles.xml (ECMA-376, in the zip of Part 1;
Apache POI ships it too).

    cd server && uv run --no-sync python ../scripts/make_table_styles.py presetTableStyles.xml
"""

import json
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

SERVER = Path(__file__).resolve().parents[1] / "server"
sys.path.insert(0, str(SERVER))

from app.files.sheet_looks import S, partial  # noqa: E402

ELEMENT = f"{{{S}}}tableStyleElement"
source = Path(sys.argv[1]).read_text(encoding="utf-8")
found = {}
for style in ET.fromstring(
    source.replace("<presetTableStyles", f'<presetTableStyles xmlns="{S}"', 1)
):
    looks = [partial(node) for node in style.iter(f"{{{S}}}dxf")]
    parts = {part.get("type"): int(part.get("dxfId") or 0) for part in style.iter(ELEMENT)}
    # Its numbers for them begin at 1 for tables, and at 0 for pivot tables.
    first = 1 if max(parts.values(), default=0) == len(looks) else 0
    found[style.tag.split("}")[1]] = {name: looks[at - first] for name, at in parts.items()}
lines = (f" {json.dumps(name)}: {json.dumps(found[name])}" for name in sorted(found))
(SERVER / "app/files/table_styles.json").write_text("{\n" + ",\n".join(lines) + "\n}\n")
print(len(found), "styles")
