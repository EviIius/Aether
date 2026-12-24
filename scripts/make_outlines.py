"""PowerPoint's own shapes, from the Office Open XML standard, for Aether's file reader.

ECMA-376, Part 1 comes with `presetShapeDefinitions.xml`: for each of the shapes in PowerPoint's
menu the handles, the sums its points come from, where its words stand, and its outline. This
writes them as short lines into server/app/files/outlines.json. It only has to run again when
the standard changes, from server/:

    uv run --no-sync python ../scripts/make_outlines.py presetShapeDefinitions.xml
"""

import json
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))

from app.files.drawing import a, local, written  # noqa: E402

ABOUT = "Out of ECMA-376, Part 1 (presetShapeDefinitions.xml), by scripts/make_outlines.py."


def shape(node: ET.Element) -> dict[str, object]:
    def sums(name: str) -> str:
        return ";".join(
            f"{g.get('name')} {g.get('fmla')}" for g in node.iterfind(f"{a(name)}/{a('gd')}")
        )

    words = node.find(a("rect"))
    found: dict[str, object] = {"handles": sums("avLst"), "sums": sums("gdLst")}
    if words is not None:
        found["words"] = " ".join(words.get(side) or side for side in "ltrb")
    found["paths"] = [written(one) for one in node.iterfind(f"{a('pathLst')}/{a('path')}")]
    return found


def main() -> None:
    root = ET.parse(sys.argv[1]).getroot()
    lines = [f" {json.dumps(local(one))}: {json.dumps(shape(one))}" for one in root]
    target = ROOT / "server/app/files/outlines.json"
    target.write_text(
        f'{{"about": {json.dumps(ABOUT)},\n"shapes": {{\n' + ",\n".join(lines) + "\n}}\n", "utf-8"
    )
    print(len(lines), "shapes,", target.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
