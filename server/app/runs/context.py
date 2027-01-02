from dataclasses import dataclass, field
from datetime import datetime
from html import escape
from ipaddress import ip_address
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlsplit

from ..db.core import Store
from ..edits.reach import Editable, editable
from ..edits.service import told as told_of_edits
from ..errors import AppError
from ..files.current import current, seen
from ..forms.service import forms_along
from ..images.seen import size_of
from ..meetings import asked
from ..office.spoken import Spoken, spoken
from ..projects.along import Project, project_of
from ..providers.base import ChatRequest, ProviderMessage
from ..schemas import Chat, Message, ModelInfo
from ..search import citations
from ..watch.words import standing
from . import earlier
from .earlier import Earlier


@dataclass
class Context:
    messages: list[ProviderMessage]
    used_tokens: int
    dropped: int
    reserve: int
    ratio: float
    has_recording: bool = False
    memory: list[str] = field(default_factory=list)  # Facts from memory in the system prompt.
    has_form: bool = False  # A fillable PDF is attached in this branch: offer the form tools.
    earlier: Earlier = field(default_factory=Earlier)  # What earlier answers cite.
    project: Project = field(default_factory=Project)  # What the chat's project sends along.
    # The files in this chat and its project that changes can be drafted for (SPEC §F23).
    files: list[Editable] = field(default_factory=list)
    recordings: list[Spoken] = field(default_factory=list)  # The nearest first.
    maybe_form: bool = False  # He asks to fill in a PDF or a photo that has no fields yet.


def path(messages: list[Message], leaf: str | None) -> list[Message]:
    by_id = {m.id: m for m in messages}
    out: list[Message] = []
    visited: set[str] = set()
    while leaf and leaf in by_id and leaf not in visited:
        visited.add(leaf)
        msg = by_id[leaf]
        out.append(msg)
        leaf = msg.parent_id
    return list(reversed(out))


def text_path(messages: list[Message], leaf: str | None) -> list[Message]:
    """Keep image ancestry for navigation; exclude it from text context/budgeting."""
    return [message for message in path(messages, leaf) if message.kind != "image"]


def since_brief(selected: list[Message]) -> list[Message]:
    """A daily brief starts over: earlier days don't go along with it, or with what's asked
    about it afterwards."""
    for index in range(len(selected) - 1, -1, -1):
        if selected[index].brief:
            return selected[max(0, index - 1) :]
    return selected


async def carried(store: Store, identifier: str) -> str:
    """A recording's transcript carried by reference (meeting notes), in the same block an
    attached recording gives. Frozen separately ("runs/context.py carried transcript")."""
    from ..db.attachments import best_text

    row = await store.one("SELECT filename FROM attachments WHERE id=?", (identifier,))
    try:
        text, duration = await best_text(store, identifier)
    except AppError:
        return "[This recording's transcript is no longer in Aether.]\n"
    seconds = int(duration)
    clock = f"{seconds // 3600}:{seconds // 60 % 60:02}:{seconds % 60:02}"
    name = escape(str(row["filename"]) if row else "recording", quote=True)
    return (
        f'<transcript name="{name}" duration="{clock}">\n'
        + text.replace("</transcript>", "&lt;/transcript&gt;")
        + "\n</transcript>\n"
    )


async def watched(store: Store, chat_id: str) -> str:
    """In a watch's own chat, how the watch stands, for what's asked there. Frozen in
    tests/test_prompt_hashes.py with the watches' prompts."""
    row = await store.one(
        "SELECT schedule_json,enabled,watch_json FROM routines "
        "WHERE chat_id=? AND watch_json IS NOT NULL",
        (chat_id,),
    )
    return "\n\n" + standing(row) if row else ""


async def projected(
    store: Store,
    chat: Chat,
    model: ModelInfo,
    settings: dict[str, Any],
    ratio: float,
    recording: bool,
) -> Project:
    """What the chat's project sends along. A recording's chat, like the meeting notes, hears of
    a project only when that has something to say."""
    return await project_of(
        store,
        chat,
        model.connection_id,
        bool(settings.get("library.requires_local", True)),
        model.context_length or 8192,
        ratio,
        named=not recording,
    )


def told(project: Project) -> str:
    """Its part of the system prompt (projects/prompt.py, frozen with it)."""
    return "\n\n" + project.told() if project.name else ""


def called(picture: Path, file: Path, filename: str) -> str:
    """A picture's name and size: "IMG_0142.jpg, 4032 × 3024 pixels"."""
    whole = next(file.parent.glob(f"{file.name.split('.', 1)[0]}.original.*"), file)
    size = size_of(picture if picture != file else whole)
    return f"{filename}, {size[0]} × {size[1]} pixels" if size else filename


def image_text(recognized: Path, filename: str) -> str:
    """A photo's recognized text, read on upload (macOS), so the model has exact digits.

    Frozen separately in tests/test_prompt_hashes.py ("runs/context.py image text").
    """
    if not recognized.is_file():
        return ""
    text = recognized.read_text(errors="replace").replace("</image_text>", "&lt;/image_text&gt;")
    return f'<image_text name="{escape(filename, quote=True)}">\n{text}\n</image_text>\n'


LEARN_FROM = 8000  # Characters. A shorter call is mostly the chat template's own words.


def learned(ratio: float, request: ChatRequest, prompt_tokens: int) -> float | None:
    """A model's tokens per character after one more call (SPEC §C8), or None when the call
    says little about text. A short question with many tools would pass for dense text, and
    then every page and file is cut to half the size it could have."""
    size = request.characters()
    if size < LEARN_FROM or not prompt_tokens or any(m.images for m in request.messages):
        return None
    # A runtime that counts only what it hadn't read before would make text look too light.
    return 0.7 * ratio + 0.3 * max(0.25, min(1, prompt_tokens / size))


async def assemble(
    store: Store,
    data_dir: Path,
    chat: Chat,
    messages: list[Message],
    leaf: str | None,
    model: ModelInfo,
    params: dict[str, Any],
    settings: dict[str, Any],
) -> Context:
    pref = await store.one(
        "SELECT tokens_per_char FROM model_prefs WHERE connection_id=? AND model_id=?",
        (model.connection_id, model.model_id),
    )
    ratio = float(str(pref["tokens_per_char"])) if pref and pref["tokens_per_char"] else 0.3
    system = (
        chat.system_prompt if chat.system_prompt is not None else settings["default_system_prompt"]
    )
    if settings["include_current_date"]:
        system += (
            "\n\nCurrent date: " + datetime.now().astimezone().strftime("%A, %B %-d, %Y") + "."
        )
    from ..memory import block

    remembered, facts = await block(store, settings, model.connection_id)
    if remembered:
        system += "\n\n" + remembered
    system += await watched(store, chat.id)
    selected = since_brief(text_path(messages, leaf))
    has_recording = any(a.kind == "audio" for m in selected for a in m.attachments)
    # A notes chat carries its recording by reference; it is a recording chat all the same.
    has_recording = has_recording or any(m.transcript_of for m in selected)
    project = await projected(store, chat, model, settings, ratio, has_recording)
    system += told(project)
    if has_recording:
        connection = await store.one(
            "SELECT base_url FROM connections WHERE id=?", (model.connection_id,)
        )
        host = urlsplit(str(connection["base_url"])).hostname if connection else None
        local = host == "localhost"
        try:
            local = local or bool(host and ip_address(host).is_loopback)
        except ValueError:
            pass
        if not local:
            raise AppError(
                "recording_requires_local", "Recordings can only be sent to local Ollama.", 422
            )
    last_users = {m.id for m in [m for m in selected if m.role == "user"][-3:]}
    output = [ProviderMessage("system", system)]
    cite = await earlier.numbered(store, [m.id for m in selected if m.role == "assistant"])
    drafts = await told_of_edits(store, chat.id)
    answers: list[tuple[Message, ProviderMessage]] = []
    for m in selected:
        if m.role == "assistant" and m.status in ("error", "interrupted"):
            continue
        content = m.content
        if m.role == "assistant":
            # Their labels mean nothing under this answer's numbers (see earlier.py). Code
            # keeps its brackets.
            content = citations.renumber(content, {}) if m.id in cite else citations.loose(content)
            if m.id in drafts:
                content += drafts[m.id]
        images: list[bytes] = []
        names: list[str] = []
        for attachment in m.attachments:
            row = await store.one("SELECT path FROM attachments WHERE id=?", (attachment.id,))
            if not row:
                continue
            file = (data_dir / str(row["path"])).resolve()
            if not file.is_relative_to(data_dir.resolve()):
                raise AppError("validation_error", "Invalid attachment path.")
            if attachment.kind == "text":
                content = (
                    f'<file name="{escape(attachment.filename, quote=True)}">'
                    + current(file).read_text(errors="replace")
                    + "</file>\n"
                    + content
                )
            elif attachment.kind == "audio":
                from ..db.attachments import best_text

                text, duration = await best_text(store, attachment.id)
                seconds = int(duration)
                clock = f"{seconds // 3600}:{seconds // 60 % 60:02}:{seconds % 60:02}"
                content = (
                    f'<transcript name="{escape(attachment.filename, quote=True)}" '
                    f'duration="{clock}">\n'
                    + text.replace("</transcript>", "&lt;/transcript&gt;")
                    + "\n</transcript>\n"
                    + content
                )
            else:
                picture, recognized = seen(file)
                names.append(called(picture, file, attachment.filename))
                if m.id in last_users:
                    images.append(picture.read_bytes())
                else:
                    content = "[image omitted]\n" + content
                content = image_text(recognized, attachment.filename) + content
        if m.transcript_of:
            content = await carried(store, m.transcript_of) + content
        if m.recordings:
            content = await asked.told(store, m.recordings) + content
        output.append(ProviderMessage(cast(Any, m.role), content, images, names=names))
        if m.role == "assistant":
            answers.append((m, output[-1]))
    maximum = model.context_length or 8192
    reserve = int(params.get("max_tokens") or max(1024, min(8192, maximum * 0.25)))
    available = maximum - reserve - 256

    def size() -> int:
        return sum(int(len(m.content) * ratio) + 800 * len(m.images) + 4 for m in output)

    dropped = 0
    while size() > available and len(output) > 2:
        output.pop(1)
        dropped += 1
    if size() > available:
        raise AppError(
            "context_overflow", "The latest message exceeds the model's context window.", 422
        )
    if any(m.images for m in output) and model.vision is not True:
        raise AppError("vision_required", "Images need a vision model.", 422)
    has_form, maybe_form = forms_along(selected, data_dir)
    kept = {id(message) for message in output}
    return Context(
        output,
        size(),
        dropped,
        reserve,
        ratio,
        has_recording,
        facts,
        has_form,
        await earlier.gather(
            store,
            [(m, said) for m, said in answers if id(said) in kept],
            cite,
            project.sources,
        ),
        project,
        await editable(store, selected, project),
        await spoken(store, selected),
        maybe_form,
    )
