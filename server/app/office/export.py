"""Answers as Word, Excel or PowerPoint files, and chats as Word ones, with their sources."""

from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import quote

from ..schemas import Chat, Message, Source
from ..search import citations
from . import docx, naming, pptx, xlsx
from .markdown import Block, Heading, Paragraph, Run, first_heading, parse

MIME = {"docx": docx.MIME, "xlsx": xlsx.MIME, "pptx": pptx.MIME}
UNSAFE_NAME = re.compile(r'[\x00-\x1f\x7f/\\:*?"<>|#%&{}$!\'@+`=]')


def cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ")


def in_order(content: str, sources: list[Source]) -> tuple[str, list[Source]]:
    """The answer with its sources numbered as they come up, and those sources. An answer
    keeps the numbers it was written with, which leave gaps where one wasn't used; in a file
    the list counts 1, 2, 3."""
    by_number = {source.n: source for source in sources}
    used = [n for n in citations.in_order(content) if n in by_number]
    if not used:
        return content, sources
    numbers = {n: place for place, n in enumerate(used, 1)}
    listed = [by_number[n].model_copy(update={"n": numbers[n]}) for n in used]
    return citations.renumber(content, numbers), listed


def with_sources(content: str, sources: list[Source], kind: str) -> str:
    """The answer, followed by its sources: a list for Word, a sheet for Excel, a slide for
    PowerPoint."""
    if not sources:
        return content
    content, sources = in_order(content, sources)
    if kind != "xlsx":
        lines = []
        for source in sources:
            where = source.site_name or source.domain
            link = source.url if source.url.startswith(("http://", "https://")) else ""
            name = f"[{source.title or where}]({link})" if link else (source.title or where)
            lines.append(f"{source.n}. {name}" + (f" · {where}" if where and link else ""))
        return content.rstrip() + "\n\n## Sources\n\n" + "\n".join(lines) + "\n"
    rows = "\n".join(
        f"| {source.n} | {cell(source.title)} | {cell(source.site_name or source.domain)} | "
        f"{cell(source.url)} |"
        for source in sources
    )
    return (
        content.rstrip()
        + "\n\n## Sources\n\n| # | Title | Site | Link |\n|---|---|---|---|\n"
        + rows
    )


def title_of(content: str, chat: Chat | None) -> str:
    return first_heading(parse(content)) or (chat.title if chat else "") or "Aether answer"


def filename(title: str, kind: str) -> str:
    name = UNSAFE_NAME.sub(" ", title)
    name = " ".join(name.split()).strip(" .")[:80].strip() or "Aether answer"
    return f"{name}.{kind}"


def disposition(name: str) -> str:
    fallback = name.encode("ascii", "replace").decode().replace("?", "-")
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(name, safe='')}"


def answer(
    message: Message,
    chat: Chat | None,
    sources: list[Source],
    kind: str,
    design: bytes | None = None,
) -> tuple[bytes, str]:
    """The file and its name, without the ending's dot. `design`: that of a presentation."""
    title = title_of(message.content, chat)
    text = with_sources(message.content, sources, kind)
    moment = datetime.fromisoformat(message.created_at.replace("Z", "+00:00"))
    if kind == "docx":
        body = docx.build(text, title, moment, naming.is_notes(message))
    elif kind == "pptx":
        body = pptx.build(text, title, moment, design)
    else:
        body = xlsx.build(text, title, moment)
    return body, f"{naming.of(message, chat)}.{kind}"


def chat_document(chat: Chat, branch: list[Message], sources: dict[str, list[Source]]) -> bytes:
    """The chat as one Word document: its title, then each turn under "You" or "Aether",
    with an answer's own headings moved down two levels to sit inside its turn."""
    blocks: list[Block] = [Heading(1, [Run(chat.title or "Chat")])]
    for message in branch:
        if message.kind != "text" or not message.content.strip():
            continue
        speaker = "You" if message.role == "user" else "Aether"
        blocks.append(Heading(2, [Run(speaker)]))
        text = message.content
        if message.role == "assistant":
            text = with_sources(text, sources.get(message.id, []), "docx")
        for block in parse(text):
            if isinstance(block, Heading):
                block.level = min(block.level + 2, 4)
            blocks.append(block)
    if len(blocks) == 1:
        blocks.append(Paragraph([Run("This chat has no text yet.")]))
    moment = datetime.fromisoformat(chat.updated_at.replace("Z", "+00:00"))
    return docx.build_blocks(blocks, chat.title, moment)
