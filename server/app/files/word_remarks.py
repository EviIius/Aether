"""What people said of a Word document beside its words, and who changed which of them."""

from __future__ import annotations

from typing import Any
from xml.etree import ElementTree as ET

from .ooxml import Package, relationships
from .word_looks import q

OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments"
NEWER = "http://schemas.microsoft.com/office/2011/relationships/commentsExtended"
W14 = "http://schemas.microsoft.com/office/word/2010/wordml"
W15 = "http://schemas.microsoft.com/office/word/2012/wordml"
LONGEST = 4000  # What one comment shows.


class Remarks:
    """The comments of a document, each with its answers, and which words they're about."""

    def __init__(self, package: Package, part: str, root: ET.Element) -> None:
        self.package, self.rels = package, relationships(package, part)
        self.people: list[str] = []
        self.threads: list[dict[str, Any]] = []
        self.about: dict[ET.Element, int] = {}  # Each run that a comment is about.
        self.shown: set[int] = set()
        self.known: dict[str, int] = {}  # The thread a comment is in, by its id.
        held = self.read(OFFICE)
        if held is None:
            return
        self.gather(held)
        open_ones: list[str] = []
        for node in root.iter():
            ident = node.get(q("id")) or ""
            if node.tag == q("commentRangeStart") and ident in self.known:
                open_ones.append(ident)
            elif node.tag == q("commentRangeEnd") and ident in open_ones:
                open_ones.remove(ident)
            elif node.tag == q("r") and open_ones:
                self.about[node] = self.known[open_ones[-1]]

    def read(self, kind: str) -> ET.Element | None:
        for one, target, external in self.rels.values():
            if one == kind and not external and self.package.has(target):
                return self.package.xml(target)
        return None

    def gather(self, held: ET.Element) -> None:
        """The threads: a newer part says which comment answers which, and which are done."""
        more = self.read(NEWER)
        answers: dict[str, tuple[str, bool]] = {}
        for one in more if more is not None else ():
            answers[one.get(f"{{{W15}}}paraId") or ""] = (
                one.get(f"{{{W15}}}paraIdParent") or "",
                (one.get(f"{{{W15}}}done") or "0") in ("1", "true"),
            )
        threads: dict[str, int] = {}  # By the id of a comment's last paragraph.
        for node in held.findall(q("comment")):
            lines = ["".join(t.text or "" for t in p.iter(q("t"))) for p in node.iter(q("p"))]
            named = [p.get(f"{{{W14}}}paraId") or "" for p in node.iter(q("p"))]
            last = named[-1] if named else ""
            parent, done = answers.get(last, ("", False))
            said = {**self.by(node), "text": "\n".join(lines).strip()[:LONGEST]}
            at = threads.get(parent) if parent else None
            if at is None:
                at = len(self.threads)
                self.threads.append({**said, **({"done": True} if done else {})})
            else:
                self.threads[at].setdefault("answers", []).append(said)
            if last:
                threads[last] = at
            self.known[node.get(q("id")) or ""] = at

    def by(self, node: ET.Element) -> dict[str, Any]:
        """Who said or changed something, and when."""
        name, when = node.get(q("author")) or "", node.get(q("date")) or ""
        found: dict[str, Any] = {}
        if name:
            if name not in self.people:
                self.people.append(name)
            found["by"] = self.people.index(name)
        if when:
            found["when"] = when
        return found
