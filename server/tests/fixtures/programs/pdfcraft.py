"""A stand-in for PdfCraft without a window (tests/programs.py): `run --script <json> --report` and
`render`, for the PDFs that programs.py writes, whose lines stand plainly in them."""

import json
import re
import sys
from collections.abc import Callable
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from pypdf import PageObject, PdfReader, PdfWriter, Transformation
from pypdf.annotations import Highlight
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    FloatObject,
    NameObject,
)

LINE = re.compile(r"BT /F1 (\d+) Tf (\d+) (\d+) Td \((.*?)\) Tj ET")
PATTERNS = {
    "email": r"[\w.]+@[\w.]+\w",
    "credit-card": r"\b(?:\d{4} ){3}\d{4}\b",
    "ssn": r"\b\d{3}-\d{2}-\d{4}\b",
    "date": r"\b\d{1,2}/\d{1,2}/\d{2,4}\b|\b\d{4}-\d\d-\d\d\b",
    "iban": r"\b[A-Z]{2}\d{2}(?: ?\d{4}){3,}",
}
docs: dict[int, PdfWriter] = {}
marks: list[tuple[int, re.Pattern[str] | None, list[float]]] = []
Held = dict[str, Any]


class Stopped(Exception):
    pass


def said(page: PageObject) -> str:
    stream = page.get_contents()
    return stream.get_data().decode("latin-1") if stream is not None else ""


def put(page: PageObject, text: str) -> None:
    stream = DecodedStreamObject()
    stream.set_data(text.encode("latin-1"))
    page[NameObject("/Contents")] = stream
    about = {"Type": "Font", "Subtype": "Type1", "BaseFont": "Helvetica"}
    font = DictionaryObject({NameObject(f"/{k}"): NameObject(f"/{v}") for k, v in about.items()})
    held = page.get("/Resources")
    resources = DictionaryObject(held.get_object() if held is not None else {})
    there = resources.get("/Font")
    fonts = DictionaryObject(there.get_object() if there is not None else {})
    fonts.setdefault(NameObject("/F1"), font)
    resources[NameObject("/Font")] = fonts
    page[NameObject("/Resources")] = resources


def lines(page: PageObject) -> list[str]:
    return [found[4] for found in LINE.finditer(said(page))]


def changed(page: PageObject, pattern: re.Pattern[str], to: str) -> int:
    times = 0

    def swap(found: re.Match[str]) -> str:
        nonlocal times
        text, count = pattern.subn(lambda _: to, found[4])
        times += count
        return f"BT /F1 {found[1]} Tf {found[2]} {found[3]} Td ({text}) Tj ET"

    put(page, LINE.sub(swap, said(page)))
    return times


def phrase(words: str, whole: bool) -> re.Pattern[str]:
    edge = r"\b" if whole else ""
    return re.compile(edge + re.escape(words) + edge, re.I)


def chosen(args: Held) -> list[int]:
    doc = docs[args["doc"]]
    return (
        [args["page"]]
        if "page" in args
        else args.get("pages") or list(range(1, len(doc.pages) + 1))
    )


def doc_open(args: Held) -> Held:
    docs[max(docs, default=0) + 1] = PdfWriter(clone_from=args["path"])
    return {}


def doc_create(args: Held) -> Held:
    made = PdfWriter()
    for _ in range(args["pages"]):
        made.add_blank_page(args["width"], args["height"])
    docs[max(docs) + 1] = made
    return {}


def doc_save(args: Held) -> Held:
    """Written anew: what was taken out isn't somewhere in it any more."""
    made = docs[args["doc"]]
    made.compress_identical_objects(remove_unreferenced=True)
    made.write(args["path"])
    return {}


def page_insert_file(args: Held) -> Held:
    other = PdfReader(args["path"])
    for n, number in enumerate(args["pages"]):
        docs[args["doc"]].insert_page(other.pages[number - 1], args["at"] - 1 + n)
    return {}


def page_rotate(args: Held) -> Held:
    for number in chosen(args):
        docs[args["doc"]].pages[number - 1].rotate(args["degrees"])
    return {}


def page_delete(args: Held) -> Held:
    for number in sorted(args["pages"], reverse=True):
        docs[args["doc"]].remove_page(number - 1)
    return {}


def page_move(args: Held) -> Held:
    doc = docs[args["doc"]]
    (number,) = args["pages"]
    page = doc.pages[number - 1]
    doc.remove_page(number - 1)
    doc.insert_page(page, args["to"] - 1)
    return {}


def page_add_image(args: Held) -> Held:
    page = docs[args["doc"]].pages[args["page"] - 1]
    left, top, right, bottom = args["rect"]
    with Image.open(args["path"]) as image:
        image.convert("RGB").save("picture.pdf", resolution=72)
    drawn = PdfReader("picture.pdf").pages[0]
    part = (right - left) / float(drawn.mediabox.width)
    where = Transformation().scale(part).translate(left, float(page.mediabox.height) - bottom)
    page.merge_transformed_page(drawn, where)
    return {}


def text_replace(args: Held) -> Held:
    doc, pattern = docs[args["doc"]], phrase(args["find"], args.get("whole_words", False))
    times = {n: changed(doc.pages[n - 1], pattern, args["replace"]) for n in chosen(args)}
    return {"replaced": sum(times.values()), "pages": [n for n, count in times.items() if count]}


def redact_mark(args: Held) -> Held:
    doc, out = docs[args["doc"]], Held()
    if "rect" in args:
        marks.append((args["page"], None, args["rect"]))
        return {"marked": 1, "pages_marked": [args["page"]]}
    if "words" in args:
        asked = [(one, phrase(one, args.get("whole_words", False))) for one in args["words"]]
    else:
        asked = [("", re.compile(args.get("regex") or PATTERNS[args["pattern"]]))]
    there = {
        word: {
            n: sum(len(p.findall(line)) for line in lines(doc.pages[n - 1])) for n in chosen(args)
        }
        for word, p in asked
    }
    if "words" in args:
        out["matched_words"] = [{"word": w, "marked": sum(c.values())} for w, c in there.items()]
    marked = sum(sum(counts.values()) for counts in there.values())
    if not marked:
        raise Stopped("nothing matched, so nothing was marked")
    numbers = sorted({n for counts in there.values() for n, count in counts.items() if count})
    marks.extend((n, pattern, []) for n in numbers for _, pattern in asked)
    return {**out, "marked": marked, "pages_marked": numbers}


def redact_apply(args: Held) -> Held:
    doc, patterns = docs[args["doc"]], [pattern for _, pattern, _ in marks if pattern]
    for number, pattern, rect in marks:
        page = doc.pages[number - 1]
        if pattern:
            changed(page, pattern, "")
            continue
        high = float(page.mediabox.height)
        kept = [f for f in LINE.finditer(said(page)) if not rect[1] <= high - int(f[3]) <= rect[3]]
        black = f"0 g {rect[0]} {high - rect[3]} {rect[2] - rect[0]} {rect[3] - rect[1]} re f"
        put(page, "\n".join([*(f[0] for f in kept), black]))
    if doc.metadata:
        doc.metadata = {
            key: value
            for key, value in doc.metadata.items()
            if not any(pattern.search(str(value)) for pattern in patterns)
        }
    told = {
        "bookmarks": [str(one.title) for one in doc.outline if not isinstance(one, list)],
        "comments": [str(one.get("/Contents", "")) for one in comments(doc)],
        "attachments": list(doc.attachments),
    }
    held = {
        kind: sum(any(pattern.search(text) for pattern in patterns) for text in texts)
        for kind, texts in told.items()
    }
    return {"applied": len(marks), "still_holding": held}


def comments(doc: PdfWriter) -> list[Any]:
    return [one.get_object() for page in doc.pages for one in page.get("/Annots") or []]


def doc_hidden_info(args: Held) -> Held:
    doc = docs[args["doc"]]
    counts = {
        "bookmarks": len(doc.outline),
        "comments": len(comments(doc)),
        "attachments": len(list(doc.attachments)),
    }
    return {"categories": [{"category": one, "count": count} for one, count in counts.items()]}


def doc_remove_hidden(args: Held) -> Held:
    doc = docs[args["doc"]]
    if "comments" in args["categories"]:
        for page in doc.pages:
            page.pop("/Annots", None)
    if "bookmarks" in args["categories"]:
        doc.root_object.pop("/Outlines", None)
    if "attachments" in args["categories"]:
        doc.root_object.pop("/Names", None)
    return {}


def ocr_recognize(args: Held) -> Held:
    for number in chosen(args):
        page = docs[args["doc"]].pages[number - 1]
        if not lines(page):
            put(page, said(page) + "\nBT /F1 12 Tf 72 400 Td (Recognized words) Tj ET")
    return {}


def doc_header_footer(args: Held) -> Held:
    for number in chosen(args):
        page = docs[args["doc"]].pages[number - 1]
        put(page, f"{said(page)}\nBT /F1 10 Tf 300 30 Td ({number}) Tj ET")
    return {}


def doc_watermark(args: Held) -> Held:
    for number in chosen(args):
        page = docs[args["doc"]].pages[number - 1]
        put(page, f"{said(page)}\nBT /F1 60 Tf 150 380 Td ({args['text']}) Tj ET")
    return {}


def text_find(args: Held) -> Held:
    pattern = phrase(args["query"], False)
    found = [
        {"page": n}
        for n, page in enumerate(docs[args["doc"]].pages, 1)
        for line in lines(page)
        for _ in pattern.findall(line)
    ]
    return {"matches": found[: args["limit"]], "count": len(found)}


def comment_add(args: Held) -> Held:
    quads = ArrayObject([FloatObject(one) for one in (72, 700, 200, 700, 72, 680, 200, 680)])
    mark = Highlight(rect=(72, 680, 200, 700), quad_points=quads)
    docs[args["doc"]].add_annotation(args["page"] - 1, mark)
    return {}


def doc_reduce(args: Held) -> Held:
    return doc_save(args)


def nothing(args: Held) -> Held:
    return {"count": 0}


KINDS = ("doc_", "page_", "text_", "redact_", "ocr_", "comment_")
DO: dict[str, Callable[[Held], Held]] = {
    name: what for name, what in globals().items() if name.startswith(KINDS)
}
DO |= {"doc_close": nothing, "doc_audit_redactions": nothing, "page_enhance_scan": nothing}


def run(steps: list[Held]) -> None:
    done = []
    for n, step in enumerate(steps, 1):
        try:
            result = DO[step["tool"]](step["args"])
        except Stopped as exc:
            sys.exit(f"pdfcraft-cli: step {n} ({step['tool']}): {exc}")
        done.append({"step": n, "tool": step["tool"], "status": "ok", "result": [result]})
    print(json.dumps({"ok": True, "steps": done}))


def render(told: list[str]) -> None:
    asked = {told[n]: told[n + 1] for n in range(1, len(told) - 1, 2)}
    page = PdfReader(told[0]).pages[int(asked["--page"]) - 1]
    part, high = float(asked["--dpi"]) / 72, float(page.mediabox.height)
    size = (round(float(page.mediabox.width) * part), round(high * part))
    image = Image.new("RGB", size, "white")
    pen = ImageDraw.Draw(image)
    for large, x, y, text in LINE.findall(said(page)):
        font = ImageFont.load_default(int(large) * part)
        pen.text((int(x) * part, (high - int(y) - int(large)) * part), text, "black", font)
    image.rotate(-page.rotation, expand=True).save(asked["--out"])


if __name__ == "__main__":
    if sys.argv[1] == "render":
        render(sys.argv[2:])
    else:
        with open(sys.argv[sys.argv.index("--script") + 1]) as script:
            run(json.load(script))
