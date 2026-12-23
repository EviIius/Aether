"""Fillable PDF forms: list a form's fields, and fill a copy. Runs only in the worker process.

A field's name is its fully qualified PDF name (e.g. `topmostSubform[0].Page1[0].f1_01[0]`).
Its label is the tooltip (/TU) the form's author wrote for screen readers. On IRS and most
bank and HR forms that is the printed caption. Many forms have none, so the words printed
beside each box are read from the page too (`caption`): to the left of a box or just above
it, and to the right of a checkbox or radio button, where they also name that option. Without
a tooltip the caption is the label; without either, the last part of the name.
Fields are numbered in the form's own tab order (each page's annotation order), the order a
person filling it would follow, so the model and the review card agree on "field 12".

Filling never touches the original: it writes a new file. Text goes in as typed, checkboxes
take their own on-state, radio groups and lists take one of their options, and read-only,
signature and push-button fields are never filled. Viewers are told to draw the values
(/NeedAppearances), and an XFA layer is dropped so every viewer shows the filled fields.
"""

import bisect
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pypdf import PageObject, PdfReader, PdfWriter
from pypdf.generic import ContentStream, DictionaryObject, NameObject

from . import written

FIELD_LIMIT = 2000
VALUE_LIMIT = 2000
DEPTH_LIMIT = 64
TRUE = {"1", "y", "yes", "true", "on", "x", "checked", "check", "selected"}
READ_ONLY, MULTILINE, RADIO, PUSHBUTTON, COMBO = 1, 1 << 12, 1 << 15, 1 << 16, 1 << 17
RUN_LIMIT = 6000  # Printed text pieces read per page.
LEFT_REACH, RIGHT_REACH, BESIDE = 460.0, 220.0, 40.0  # Points.
LEADERS = re.compile(r"(?:\s*\.){3,}")  # Dot leaders: ". . . ." between a caption and its box.
WORDS = re.compile(r"[a-z0-9]+")
MARK = "/AetherFound"  # On a form whose fields Aether found in the picture (flat.py).

Box = tuple[float, float, float, float]  # x0, y0, x1, y1 in PDF points, y up.


@dataclass
class FormField:
    number: int
    name: str
    label: str
    kind: str  # text, checkbox, radio, choice
    page: int
    value: str = ""
    options: list[str] = field(default_factory=list)
    max_length: int | None = None
    multiline: bool = False
    caption: str = ""  # The words printed beside the box, when the page has a text layer.
    option_labels: list[str] = field(default_factory=list)  # Beside `options`; "" if none.


@dataclass(frozen=True)
class Run:
    """Words printed on a page: where they start and end, and their baseline."""

    x: float
    end: float
    y: float
    height: float
    text: str
    bold: bool = False


@dataclass(frozen=True)
class Near:
    text: str
    gap: float  # Points between the words and the box.


def parents(node: Any) -> list[DictionaryObject]:
    """The node and its ancestors, nearest first (a field inherits keys from its parents)."""
    chain: list[DictionaryObject] = []
    while isinstance(node, DictionaryObject) and len(chain) < DEPTH_LIMIT:
        chain.append(node)
        parent = node.get("/Parent")
        node = parent.get_object() if parent is not None else None
    return chain


def inherited(chain: list[DictionaryObject], key: str) -> Any:
    return next((node[key] for node in chain if key in node), None)


def qualified(chain: list[DictionaryObject]) -> str:
    return ".".join(str(node["/T"]) for node in reversed(chain) if "/T" in node)


def states(widget: DictionaryObject) -> list[str]:
    """A button widget's on-state names, from its appearance dictionary (never /Off)."""
    appearance = widget.get("/AP")
    normal = appearance.get_object().get("/N") if appearance is not None else None
    normal = normal.get_object() if normal is not None else None
    if not isinstance(normal, DictionaryObject):
        return []
    return [str(name) for name in normal if str(name) != "/Off"]


def plain(name: str) -> str:
    return name[1:] if name.startswith("/") else name


def options(choices: Any) -> list[tuple[str, str]]:
    """A list's options as (export value, shown text): the export value is what's stored."""
    values = []
    for choice in choices.get_object() if choices is not None else []:
        choice = choice.get_object()
        if isinstance(choice, list) and choice:
            shown = str(choice[1].get_object()) if len(choice) > 1 else ""
            values.append((str(choice[0].get_object()), shown))
        else:
            values.append((str(choice), ""))
    return values


def pieces(page: PageObject) -> list[Any]:
    """Every piece of text the page draws, with its place, font and spacing.

    Uses pypdf's layout-mode internals (pinned in uv.lock), which follow the text and
    graphics state for each text operation; anything unexpected means no printed words,
    never a failure: the form still reads, with tooltips and names."""
    try:
        from pypdf._text_extraction._layout_mode._fixed_width_page import (  # noqa: PLC0415
            recurse_to_target_op,
            set_font_operation,
        )
        from pypdf._text_extraction._layout_mode._text_state_manager import (  # noqa: PLC0415
            TextStateManager,
        )

        contents = page.get("/Contents")
        if contents is None:
            return []
        fonts = page._layout_mode_fonts()
        operations = iter(ContentStream(contents.get_object(), page.pdf, "bytes").operations)
        state = TextStateManager()
        found: list[Any] = []
        for operands, operator in operations:
            if operator == b"BT":
                found.extend(recurse_to_target_op(operations, state, b"ET", fonts, True)[1])
            elif operator == b"q":
                found.extend(recurse_to_target_op(operations, state, b"Q", fonts, True)[1])
            elif operator == b"Tf":
                set_font_operation(state, fonts, operands)
            else:
                state.set_state_param(operator, operands)
            if len(found) > RUN_LIMIT:
                break
        return [piece for piece in found[:RUN_LIMIT] if not piece.rotated]
    except Exception:
        return []


def printed(page: PageObject) -> list[Run]:
    """The text the page draws, piece by piece, lowest first."""
    runs = []
    for piece in pieces(page):
        text = " ".join(str(piece.text).split())
        if text:
            x, end = float(piece.tx), float(piece.displaced_tx)
            runs.append(
                Run(min(x, end), max(x, end), float(piece.ty), float(piece.font_height), text)
            )
    return sorted(runs, key=lambda run: run.y)


def rect(widget: DictionaryObject) -> Box | None:
    try:
        box = widget["/Rect"].get_object()
        if not isinstance(box, list):
            return None
        x0, y0, x1, y1 = (float(value) for value in box)
    except Exception:
        return None
    return min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)


def tidy(words: list[Run]) -> str:
    text = LEADERS.sub(" ", " ".join(run.text for run in sorted(words, key=lambda r: r.x)))
    return " ".join(text.split()).strip(" :")[:160]


def beside(
    box: Box, runs: list[Run], boxes: list[Box]
) -> tuple[Near | None, Near | None, Near | None, Near | None]:
    """The words printed to the left of a box, above it, to its right, and inside it.

    Left and right stop at the next box on the same row, so a row like
    "City [___] State [__] ZIP [_____]" gives each box its own word. Above means the
    nearest line over the box that overlaps it, and close enough to be its caption."""
    x0, y0, x1, y1 = box
    ys = [run.y for run in runs]
    near = runs[bisect.bisect_left(ys, y0 - 3) : bisect.bisect_right(ys, y1 + 30)]
    row = [r for r in near if r.y <= y1 + 1]
    others = [b for b in boxes if b != box and min(b[3], y1) - max(b[1], y0) > 1]
    stop_left = max([b[2] for b in others if b[2] <= x0 + 1], default=x0 - LEFT_REACH)
    stop_right = min([b[0] for b in others if b[0] >= x1 - 1], default=x1 + RIGHT_REACH)

    left_words = [r for r in row if max(stop_left, x0 - LEFT_REACH) - 1 <= r.x < x0 - 1]
    right_words = [r for r in row if x1 - 2 <= r.x < min(stop_right, x1 + RIGHT_REACH)]
    inside_words = [
        r
        for r in row
        if x0 - 1 <= r.x and r.end <= x1 + 1 and y0 - 1 <= r.y and r not in right_words
    ]
    over = [
        r
        for r in near
        if y1 - 1 < r.y <= y1 + max(6.0, 1.4 * r.height) and r.end > x0 + 2 and r.x < x1 - 2
    ]
    above = None
    if over:
        line = min(r.y for r in over)
        above = Near(tidy([r for r in over if abs(r.y - line) < 1.5]), line - y1)
    left = (
        Near(tidy(left_words), max(0.0, x0 - max(r.end for r in left_words)))
        if left_words
        else None
    )
    right = (
        Near(tidy(right_words), max(0.0, min(r.x for r in right_words) - x1))
        if right_words
        else None
    )
    inside = None
    if inside_words:
        top = max(r.y for r in inside_words)
        inside = Near(tidy([r for r in inside_words if abs(r.y - top) < 1.5]), 6.0)
    return (*(n if n and n.text else None for n in (left, above, right, inside)),)  # type: ignore[return-value]


def caption_of(kind: str, near: tuple[Near | None, ...]) -> tuple[str, str]:
    """(the field's caption, the words naming this one box's option)."""
    left, above, right, inside = near
    own = right if right and right.gap <= BESIDE else None
    if kind in ("checkbox", "radio") and own is None and left and left.gap <= BESIDE:
        own = left
    if kind == "checkbox" and own:
        return own.text, own.text
    candidates = [n for n in (left, above, inside) if n and n is not own]
    if kind not in ("checkbox", "radio") and not candidates and right and right.gap <= BESIDE:
        candidates = [right]
    caption = min(candidates, key=lambda n: n.gap).text if candidates else ""
    return caption, own.text if own and kind in ("checkbox", "radio") else ""


def adds(caption: str, label: str) -> bool:
    """Whether the printed words say something the label doesn't (most of them are new)."""
    words = set(WORDS.findall(caption.lower()))
    return bool(words) and len(words - set(WORDS.findall(label.lower()))) * 2 > len(words)


def aether_found(pdf: PdfReader | PdfWriter) -> DictionaryObject | None:
    """The form, when its fields were put there by Aether: their labels are the printed
    words."""
    form = pdf.root_object.get("/AcroForm")
    form = form.get_object() if form is not None else None
    return form if isinstance(form, DictionaryObject) and MARK in form else None


def read(reader: PdfReader, captions: bool = True) -> list[FormField]:
    found: dict[str, FormField] = {}
    captions = captions and aether_found(reader) is None
    for page_number, page in enumerate(reader.pages, 1):
        widgets = [annotation.get_object() for annotation in page.get("/Annots") or []]
        widgets = [
            w for w in widgets if isinstance(w, DictionaryObject) and w.get("/Subtype") == "/Widget"
        ]
        if not widgets:
            continue
        boxes = [rect(widget) for widget in widgets]
        every = [box for box in boxes if box]
        runs = printed(page) if captions else []
        for widget, box in zip(widgets, boxes, strict=True):
            chain = parents(widget)
            name = qualified(chain)
            kind = inherited(chain, "/FT")
            flags = int(inherited(chain, "/Ff") or 0)
            if not name or kind not in ("/Tx", "/Btn", "/Ch") or flags & READ_ONLY:
                continue
            if kind == "/Btn" and flags & PUSHBUTTON:
                continue
            sort = {"/Tx": "text", "/Ch": "choice"}.get(str(kind)) or (
                "radio" if flags & RADIO else "checkbox"
            )
            words = beside(box, runs, every) if box and runs else (None, None, None, None)
            caption, own = caption_of(sort, words)
            item = found.get(name)
            if item is None:
                if len(found) >= FIELD_LIMIT:
                    return list(found.values())
                tooltip = inherited(chain, "/TU")
                label = str(tooltip).strip() if tooltip else ""
                label = label or caption or name.split(".")[-1]
                value = inherited(chain, "/V")
                item = FormField(
                    len(found) + 1, name, " ".join(label.split())[:300], sort, page_number
                )
                item.caption = caption
                if sort == "text":
                    length = inherited(chain, "/MaxLen")
                    item.max_length = int(length) if length is not None else None
                    item.multiline = bool(flags & MULTILINE)
                    item.value = str(value) if value is not None else ""
                elif sort == "choice":
                    pairs = options(inherited(chain, "/Opt"))
                    item.options = [export for export, _ in pairs]
                    item.option_labels = [
                        shown if shown != export else "" for export, shown in pairs
                    ]
                    item.value = str(value) if value is not None else ""
                else:
                    item.value = plain(str(value)) if value not in (None, "/Off") else ""
                found[name] = item
            if item.kind in ("checkbox", "radio"):
                for state in states(widget):
                    if plain(state) not in item.options:
                        item.options.append(plain(state))
                        item.option_labels.append(
                            own if own.lower() != plain(state).lower() else ""
                        )
    return list(found.values())


def read_path(path: Path) -> list[FormField]:
    reader = PdfReader(path)
    if reader.is_encrypted:
        raise ValueError("encrypted")
    return read(reader)


def wanted(item: FormField, value: str) -> str | None:
    """The value as the field stores it, or None when it doesn't fit the field."""
    value = value.strip()
    if item.kind == "text":
        value = value[: item.max_length or VALUE_LIMIT]
        return value
    # An option may be named by its value or by the words printed beside it.
    named = {o.lower(): o for o in item.options}
    for option, words in zip(item.options, item.option_labels, strict=False):
        if words:
            named.setdefault(words.lower(), option)
    if item.kind == "choice":
        match = named.get(value.lower())
        return match if match is not None or not item.options else None
    if item.kind == "checkbox":
        if not value or value.lower() in {"0", "n", "no", "false", "off", "unchecked"}:
            return "Off"
        if value.lower() in TRUE or value.lower() in named:
            return item.options[0] if item.options else "Yes"
        return None
    # A radio group takes one of its own options.
    return named.get(value.lower())


def redraw(source: Path, target: Path) -> int:
    """What was typed into the fields Aether put on a printed form, on its lines and in its
    boxes: a viewer draws them its own way."""
    writer = PdfWriter(clone_from=PdfReader(source))
    form = aether_found(writer)
    if form is None:
        return 0
    drawn = 0
    for page in writer.pages:
        for annotation in page.get("/Annots") or []:
            widget = annotation.get_object()
            if not isinstance(widget, DictionaryObject) or widget.get("/FT") != "/Tx":
                continue
            value = widget.get("/V")
            text = str(value.get_object()) if value is not None else ""
            if text or "/AP" in widget:
                written.draw(writer, form, widget, text)
                drawn += 1
    writer.set_need_appearances_writer(False)
    with target.open("xb") as output:
        target.chmod(0o600)
        writer.write(output)
    return drawn


def fill(source: Path, target: Path, values: dict[str, str]) -> int:
    reader = PdfReader(source)
    if reader.is_encrypted:
        raise ValueError("encrypted")
    by_name = {item.name: item for item in read(reader, captions=False)}
    chosen = {}
    for name, value in values.items():
        item = by_name.get(name)
        stored = wanted(item, str(value)) if item else None
        if item and stored is not None:
            chosen[name] = stored
    writer = PdfWriter(clone_from=reader)
    found = aether_found(writer)
    texts = {n: v for n, v in chosen.items() if by_name[n].kind in ("text", "choice")}
    if texts:
        writer.update_page_form_field_values(None, texts, auto_regenerate=False)
    for page in writer.pages:
        for annotation in page.get("/Annots") or []:
            widget = annotation.get_object()
            if not isinstance(widget, DictionaryObject):
                continue
            chain = parents(widget)
            name = qualified(chain)
            if name in texts and found is not None:
                # A field Aether put on a printed form: on its line, in its boxes.
                written.draw(writer, found, widget, chosen[name])
            if name not in chosen or by_name[name].kind not in ("checkbox", "radio"):
                continue
            state = chosen[name]
            own = [plain(s) for s in states(widget)]
            widget[NameObject("/AS")] = NameObject("/" + (state if state in own else "Off"))
            # The value lives on the field: the widget itself when it carries the name.
            owner = next(node for node in chain if "/T" in node)
            owner[NameObject("/V")] = NameObject("/" + state)
    form = writer.root_object.get("/AcroForm")
    form = form.get_object() if form is not None else None
    if form is not None and "/XFA" in form:
        del form["/XFA"]
    # Viewers draw the values; on a printed form only Aether knows where its lines are.
    writer.set_need_appearances_writer(found is None)
    with target.open("xb") as output:
        target.chmod(0o600)
        writer.write(output)
    return len(chosen)
