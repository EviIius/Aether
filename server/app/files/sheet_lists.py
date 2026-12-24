"""Drop-down lists on a sheet: which cells have one, and where its words come from.

Excel keeps them as "data validation", those with words from another sheet in an extension of
their own. The words are listed there, or a range, a name or a table's column has them.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from xml.etree import ElementTree as ET

from .calc import Calculator, Grid, Unknown, Wrong, parsed, text_of
from .sheet_drawings import areas
from .sheet_looks import q
from .sheet_tables import corners

XM = "http://schemas.microsoft.com/office/excel/2006/main"
X14 = "http://schemas.microsoft.com/office/spreadsheetml/2009/9/main"
MOST = 500  # Lists on a sheet, and words in one.
Box = tuple[int, int, int, int]


def lists_of(root: ET.Element) -> list[tuple[list[Box], str]]:
    """The cells that are filled in from a list, and what says which."""
    found: list[tuple[list[Box], str]] = []
    nodes = [
        *((one, one.get("sqref"), one.findtext(q("formula1")))
          for one in root.findall(f"{q('dataValidations')}/{q('dataValidation')}")),
        *((one, one.findtext(f"{{{XM}}}sqref"), one.findtext(f"{{{X14}}}formula1/{{{XM}}}f"))
          for one in root.iter(f"{{{X14}}}dataValidation")),
    ]  # fmt: skip
    for node, places, says in nodes[:MOST]:
        # "showDropDown" is how Excel notes that there's no arrow.
        if node.get("type") != "list" or node.get("showDropDown") in ("1", "true") or not says:
            continue
        boxes = [box for one in (places or "").split()[:MOST] if (box := corners(one))]
        if boxes:
            found.append((boxes, says.strip()))
    return found


def words_for(
    says: str,
    here: tuple[int, int, int],
    sheets: list[str],
    names: dict[str, str],
    shown: Callable[[int, Box], Iterable[str]],
    calculator: Callable[[], Calculator | None],
) -> list[str]:
    """What there is to choose, each once: `here` is the first cell with the list."""
    if says.startswith('"'):
        words: Iterable[str] = says.strip('"').replace('""', '"').split(",")
    else:
        told = {name.casefold(): text for name, text in names.items()}.get(says.casefold(), says)
        own = sheets[here[0]].replace("'", "''")
        places = list(areas(told)) or list(areas(f"'{own}'!{told}"))
        known = {name.casefold(): at for at, name in enumerate(sheets)}
        if places and all(name.casefold() in known for name, _ in places):
            words = [word for name, box in places for word in shown(known[name.casefold()], box)]
        else:
            words = reckoned(told, here, calculator())
    clean = (word.strip()[:200] for word in words)
    return list(dict.fromkeys(word for word in clean if word))[:MOST]


def reckoned(says: str, here: tuple[int, int, int], calc: Calculator | None) -> list[str]:
    """The words where a formula leads, as far as Aether can follow it."""
    if calc is None:
        return []
    calc.here = here
    try:
        found = calc.eval(parsed(says))
        return [text_of(one) for one in (found.flat() if isinstance(found, Grid) else [found])]
    except (Unknown, Wrong):
        return []
