"""Fillable PDF forms: list a form's fields, and fill a copy. Runs only in the worker process.

A field's name is its fully qualified PDF name (e.g. `topmostSubform[0].Page1[0].f1_01[0]`).
Its label is the tooltip (/TU) the form's author wrote for screen readers. On IRS and most
bank and HR forms that is the printed caption; without one, the last part of the name.
Fields are numbered in the form's own tab order (each page's annotation order), the order a
person filling it would follow, so the model and the review card agree on "field 12".

Filling never touches the original: it writes a new file. Text goes in as typed, checkboxes
take their own on-state, radio groups and lists take one of their options, and read-only,
signature and push-button fields are never filled. Viewers are told to draw the values
(/NeedAppearances), and an XFA layer is dropped so every viewer shows the filled fields.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pypdf import PdfReader, PdfWriter
from pypdf.generic import DictionaryObject, NameObject

FIELD_LIMIT = 2000
VALUE_LIMIT = 2000
DEPTH_LIMIT = 64
TRUE = {"1", "y", "yes", "true", "on", "x", "checked", "check", "selected"}
READ_ONLY, MULTILINE, RADIO, PUSHBUTTON, COMBO = 1, 1 << 12, 1 << 15, 1 << 16, 1 << 17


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


def options(choices: Any) -> list[str]:
    values = []
    for choice in choices.get_object() if choices is not None else []:
        choice = choice.get_object()
        # An option is either text or [export value, shown text]; the export value counts.
        values.append(str(choice[0] if isinstance(choice, list) else choice))
    return values


def read(reader: PdfReader) -> list[FormField]:
    found: dict[str, FormField] = {}
    for page_number, page in enumerate(reader.pages, 1):
        for annotation in page.get("/Annots") or []:
            widget = annotation.get_object()
            if not isinstance(widget, DictionaryObject) or widget.get("/Subtype") != "/Widget":
                continue
            chain = parents(widget)
            name = qualified(chain)
            kind = inherited(chain, "/FT")
            flags = int(inherited(chain, "/Ff") or 0)
            if not name or kind not in ("/Tx", "/Btn", "/Ch") or flags & READ_ONLY:
                continue
            if kind == "/Btn" and flags & PUSHBUTTON:
                continue
            item = found.get(name)
            if item is None:
                if len(found) >= FIELD_LIMIT:
                    return list(found.values())
                tooltip = inherited(chain, "/TU")
                label = str(tooltip).strip() if tooltip else name.split(".")[-1]
                value = inherited(chain, "/V")
                item = FormField(
                    len(found) + 1, name, " ".join(label.split())[:300], "", page_number
                )
                if kind == "/Tx":
                    item.kind = "text"
                    length = inherited(chain, "/MaxLen")
                    item.max_length = int(length) if length is not None else None
                    item.multiline = bool(flags & MULTILINE)
                    item.value = str(value) if value is not None else ""
                elif kind == "/Ch":
                    item.kind = "choice"
                    item.options = options(inherited(chain, "/Opt"))
                    item.value = str(value) if value is not None else ""
                else:
                    item.kind = "radio" if flags & RADIO else "checkbox"
                    item.value = plain(str(value)) if value not in (None, "/Off") else ""
                found[name] = item
            if item.kind in ("checkbox", "radio"):
                for state in states(widget):
                    if plain(state) not in item.options:
                        item.options.append(plain(state))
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
    if item.kind == "choice":
        match = next((o for o in item.options if o.lower() == value.lower()), None)
        return match if match is not None or not item.options else None
    if item.kind == "checkbox":
        if not value or value.lower() in {"0", "n", "no", "false", "off", "unchecked"}:
            return "Off"
        if value.lower() in TRUE or value in item.options:
            return item.options[0] if item.options else "Yes"
        return None
    # A radio group takes one of its own options.
    return next((o for o in item.options if o.lower() == value.lower()), None)


def fill(source: Path, target: Path, values: dict[str, str]) -> int:
    reader = PdfReader(source)
    if reader.is_encrypted:
        raise ValueError("encrypted")
    by_name = {item.name: item for item in read(reader)}
    chosen = {}
    for name, value in values.items():
        item = by_name.get(name)
        stored = wanted(item, str(value)) if item else None
        if item and stored is not None:
            chosen[name] = stored
    writer = PdfWriter(clone_from=reader)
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
            if name not in chosen or by_name[name].kind not in ("checkbox", "radio"):
                continue
            state = chosen[name]
            own = [plain(s) for s in states(widget)]
            widget[NameObject("/AS")] = NameObject("/" + (state if state in own else "Off"))
            # The value lives on the field: the widget itself when it carries the name.
            owner = next(node for node in chain if "/T" in node)
            owner[NameObject("/V")] = NameObject("/" + state)
    form = writer.root_object.get("/AcroForm")
    if form is not None:
        form = form.get_object()
        if "/XFA" in form:
            del form["/XFA"]
    writer.set_need_appearances_writer(True)
    with target.open("xb") as output:
        target.chmod(0o600)
        writer.write(output)
    return len(chosen)
