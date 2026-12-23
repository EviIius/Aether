"""What a project sends along with the messages of its chats (SPEC §F22): its instructions, and
its files. Short files go along in full, so the model always has them; long ones are looked up."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from html import escape

from ..db.connections import now
from ..db.core import Store
from ..documents.extract import Extracted
from ..library.extract import passages
from ..library.privacy import local
from ..research import proof
from ..schemas import Chat, Passage, Source
from ..search.rank import bm25, tokenize
from . import prompt

# Characters of files that go along in full: about 12,000 tokens. The Mac reads them in some
# eight seconds the first time, and keeps them for the next message.
ROOM = 48_000
SHARE = 0.25  # And never more than this much of the model's window.
CLOSING = re.compile(r"</\s*(?:file|instructions)\s*>", re.I)


@dataclass
class File:
    id: str
    name: str
    text: str
    pages: int | None

    @property
    def described(self) -> str:
        return f"- {self.name}" + (f" ({self.pages} pages)" if (self.pages or 0) > 1 else "")


@dataclass
class Project:
    """A chat's project, as an answer has it. Empty for a chat in none."""

    id: str = ""
    name: str = ""
    instructions: str = ""
    along: list[File] = field(default_factory=list)
    longer: list[File] = field(default_factory=list)
    held: bool = False  # It has files, and the model isn't on this Mac.
    sources: list[Source] = field(default_factory=list)  # The files in full, numbered from 1.

    def told(self, labelled: bool = True, looks: bool = True) -> str:
        """Its part of the system prompt: with its files' labels or without, and whether this
        answer can look things up in the long ones."""
        if not self.name:
            return ""
        parts = [prompt.ABOUT.format(name=self.name.replace('"', "'"))]
        if self.instructions:
            parts.append(prompt.INSTRUCTIONS.format(text=CLOSING.sub("", self.instructions)))
        if self.along:
            blocks = []
            for number, file in enumerate(self.along, 1):
                label = f"Citation label: [{number}]\n\n" if labelled else ""
                name = escape(file.name, quote=True)
                blocks.append(
                    f'<file name="{name}">\n{label}{CLOSING.sub("", file.text).strip()}\n</file>'
                )
            rules = (prompt.LABELLED if labelled else prompt.PLAIN) + prompt.RULES
            parts.append(prompt.FILES.format(files="\n".join(blocks)) + rules)
        if self.longer:
            names = "\n".join(file.described for file in self.longer)
            parts.append((prompt.LONGER if looks else prompt.UNSEEN).format(files=names))
        if self.held:
            parts.append(prompt.HELD)
        return "\n\n".join(parts)


def fitting(sizes: Iterable[tuple[str, int]], room: int = ROOM) -> set[str]:
    """Which files go along: the short ones first, for as long as there's room. A style guide
    or a list of names is no use when it has to be looked up."""
    chosen, used = set(), 0
    for identifier, size in sorted(sizes, key=lambda pair: (pair[1], pair[0])):
        if used + size > room:
            break
        chosen.add(identifier)
        used += size
    return chosen


async def files_of(store: Store, folder_id: str) -> list[File]:
    """A project's files that have been read, as they were added."""
    rows = await store.rows(
        "SELECT d.id,d.filename,d.extracted_text,d.pages FROM project_files p "
        "JOIN library_documents d ON d.id=p.document_id "
        "WHERE p.folder_id=? AND d.extracted_text IS NOT NULL ORDER BY p.created_at,d.id",
        (folder_id,),
    )
    return [
        File(str(r["id"]), str(r["filename"]), str(r["extracted_text"]), r["pages"]) for r in rows
    ]


def source_of(file: File, number: int, chosen: Sequence[Passage] | None = None) -> Source:
    """A file as a numbered source, with all its passages or the ones chosen."""
    if chosen is None:
        chosen = [
            Passage(source_url=file.id, **{k: v for k, v in item.items()})
            for item in passages(file.id, Extracted(file.text, file.pages, len(file.text)))
        ]
    pages = [p.page_start for p in chosen if p.page_start is not None]
    first = min(pages) if pages else None
    return Source(
        n=number,
        url=f"/api/library/documents/{file.id}/file" + (f"#page={first}" if first else ""),
        title=file.name,
        site_name=file.name,
        domain="",
        fetched_at=now(),
        kind="document",
        document_id=file.id,
        page_start=first,
        page_end=max(pages) if pages else None,
        passages=list(chosen),
    )


async def project_of(
    store: Store,
    chat: Chat,
    connection_id: str,
    requires_local: bool,
    window: int,
    ratio: float,
    named: bool = True,
) -> Project:
    """The project a chat is in, with what goes along. With `named` off, one that has neither
    instructions nor files isn't mentioned."""
    if not chat.folder_id:
        return Project()
    row = await store.one("SELECT name,instructions FROM folders WHERE id=?", (chat.folder_id,))
    if not row:
        return Project()
    instructions = str(row["instructions"]).strip()
    files = await files_of(store, chat.folder_id)
    if not named and not instructions and not files:
        return Project()
    project = Project(chat.folder_id, str(row["name"]), instructions)
    if files and requires_local and not await local(store, connection_id):
        project.held = True
        return project
    room = min(ROOM, int(SHARE * window / max(ratio, 0.05)))
    chosen = fitting(((file.id, len(file.text)) for file in files), room)
    project.along = [file for file in files if file.id in chosen]
    project.longer = [file for file in files if file.id not in chosen]
    project.sources = [source_of(file, n) for n, file in enumerate(project.along, 1)]
    return project


# Labels ------------------------------------------------------------------------------------------

# Common in English and hardly anywhere else: "is", "in", "of" and "was" are Dutch words too.
ENGLISH = {"the", "and", "to", "with", "that", "this", "are", "from", "for", "by", "it", "you"}
WORD = re.compile(r"[^\W\d_]+", re.U)
ENOUGH = 5  # Words in a sentence before there's anything to compare.
KEPT = 8  # Passages of a file that stay with an answer.


def english(text: str) -> bool:
    words = [word.lower() for word in WORD.findall(text)]
    return bool(words) and sum(word in ENGLISH for word in words) >= 0.06 * len(words)


def unfounded(sentence: str, words: set[str], numbers: set[str]) -> bool:
    """Whether a sentence says nothing that's in the file it names: general knowledge about the
    same subject, which small models like to give a label too."""
    said = {word for word in tokenize(proof.CITE.sub(" ", sentence)) if len(word) > 2}
    said = {word for word in said if not word.isdigit()}
    if len(said) < ENOUGH or numbers & set(proof.numbers(sentence)):
        return False
    shared = len(said & words)
    return shared == 0 or (shared == 1 and len(said) >= 8)


def checked(
    text: str, sources: Sequence[Source], cuts: Iterable[int]
) -> tuple[str, dict[int, int]]:
    """An answer without the labels its files can't carry, and where the cuts moved to. Only
    English against English: a translation shares no words with its file."""
    by_number = {source.n: source for source in sources}
    whole = {
        n: "\n".join(p.heading + "\n" + p.text for p in s.passages) for n, s in by_number.items()
    }
    spans: list[tuple[int, int]] = []
    if english(text):
        known = {
            n: (set(tokenize(body)), set(proof.numbers(body)))
            for n, body in whole.items()
            if english(body)
        }
        for claim in proof.claims(text, by_number):
            wrong = {n for n in claim.cites if n in known and unfounded(claim.text, *known[n])}
            for match in proof.CITE.finditer(text, claim.start, claim.end):
                if int(match[1]) in wrong:
                    start = match.start()
                    while start > claim.start and text[start - 1] in " \t":
                        start -= 1
                    spans.append((start, match.end()))
    out, at = "", 0
    for start, end in spans:
        out += text[at:start]
        at = end
    moved = {
        cut: cut - sum(min(cut, end) - start for start, end in spans if start < cut) for cut in cuts
    }
    return out + text[at:], moved


def resting(text: str, source: Source, most: int = KEPT) -> Source:
    """A file with the passages that an answer's sentences rest on, instead of all of it."""
    if len(source.passages) <= most:
        return source
    bodies = [p.heading + "\n" + p.text for p in source.passages]
    chosen: dict[int, None] = {}
    for claim in proof.claims(text, {source.n: source}):
        scores = bm25(claim.text, bodies)
        for index in sorted(range(len(bodies)), key=lambda i: -scores[i])[:2]:
            if scores[index] > 0 and len(chosen) < most:
                chosen[index] = None
    kept = [source.passages[i] for i in sorted(chosen or {0: None})]
    pages = [p.page_start for p in kept if p.page_start is not None]
    first = min(pages) if pages else None
    return source.model_copy(
        update={
            "passages": kept,
            "page_start": first,
            "page_end": max(pages) if pages else None,
            "url": source.url.split("#", 1)[0] + (f"#page={first}" if first else ""),
        }
    )
