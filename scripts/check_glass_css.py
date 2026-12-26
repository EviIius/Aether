#!/usr/bin/env python3
"""Fail when a built stylesheet has a rule that loses its blur, or one that slows every page down.

Vite's minifier merges -webkit-backdrop-filter and backdrop-filter and keeps only the last one, so
a rule written `backdrop-filter: …; -webkit-backdrop-filter: …;` reaches the browser with the
prefixed line only, which Chrome ignores.

And `.a:has(.b) span` has Chrome go through every span there is whenever anything is put on the
page, `.a:has(.b) *` through everything: 0.1 s each time in a long file. What's after a :has() needs
a class or an attribute, or the element with the :has() says it with a custom property.

Usage: python3 scripts/check_glass_css.py server/app/static/assets
       python3 scripts/check_glass_css.py --source web/src
"""

import argparse
import pathlib
import re

RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
COMMENTS = re.compile(r"/\*.*?\*/", re.S)
DECLARATION = re.compile(r"^(-webkit-backdrop-filter|backdrop-filter)\s*:")


def problems(css: str, *, source: bool = False) -> list[str]:
    found = []
    for selector, body in RULE.findall(COMMENTS.sub("", css)):
        names = [
            match.group(1)
            for declaration in body.split(";")
            if (match := DECLARATION.match(declaration.strip()))
        ]
        if "-webkit-backdrop-filter" not in names:
            continue
        label = selector.strip()[:160]
        if "backdrop-filter" not in names:
            found.append(f"{label}: prefixed backdrop-filter without standard declaration")
        elif source and names[-1] == "-webkit-backdrop-filter":
            found.append(f"{label}: standard backdrop-filter must follow the prefixed declaration")
    return found


def split(selector: str, at: str) -> list[str]:
    """The parts of a selector between commas, or between combinators, but not within brackets."""
    parts, depth = [""], 0
    for index, one in enumerate(selector):
        escaped = index > 0 and selector[index - 1] == "\\"
        if not escaped:
            depth += (one in "([") - (one in ")]")
        if one in at and not depth and not escaped:
            parts.append("")
        else:
            parts[-1] += one
    return [part.strip() for part in parts if part.strip()]


def inner(compound: str) -> list[str]:
    """What's in the brackets of :is(), :where() and :not() of a compound."""
    found = []
    for match in re.finditer(r":(?:is|where|not)\(", compound):
        depth, end = 1, match.end()
        while end < len(compound) and depth:
            if compound[end - 1] != "\\":
                depth += (compound[end] == "(") - (compound[end] == ")")
            end += 1
        found.append(compound[match.end() : end - 1])
    return found


def costly(selector: str) -> bool:
    """Whether something without a name of its own depends on what another element has in it."""
    for one in split(selector, ","):
        *before, last = split(one, " >+~\n\t")
        if any(":has(" in compound for compound in before) and not re.search(r"[.#\[]", last):
            return True
        if any(costly(part) for compound in (*before, last) for part in inner(compound)):
            return True
    return False


def slow(css: str) -> list[str]:
    rules = (selector.strip() for selector, _ in RULE.findall(COMMENTS.sub("", css)))
    return [
        f"{selector[:160]}: goes through the whole page whenever something is put on it"
        for selector in rules
        if ":has(" in selector and not selector.startswith("@") and costly(selector)
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", type=pathlib.Path,
                        default=pathlib.Path(__file__).resolve().parents[1] / "server/app/static/assets")
    parser.add_argument("--source", action="store_true", help="also reject unsafe declaration order")
    args = parser.parse_args()
    root = args.root
    files = sorted(root.rglob("*.css") if args.source else root.glob("*.css"))
    if not files:
        print(f"check_glass_css: no .css files under {root}; run vite build first")
        return 2
    bad = [(str(f.relative_to(root)), s) for f in files
           for s in problems(f.read_text(), source=args.source)]
    # PdfView is pdf.js with its own styles, there only while a PDF is open.
    bad += [(str(f.relative_to(root)), s) for f in files if not f.name.startswith("PdfView-")
            for s in slow(f.read_text())]
    for name, selector in bad:
        print(f"{name}: {selector}")
    if bad:
        print(f"check_glass_css: {len(bad)} rule(s) to write otherwise")
        return 1
    print(f"check_glass_css: {len(files)} stylesheet(s) OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
