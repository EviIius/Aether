import asyncio
import re
from typing import Any

from ..db import settings
from ..db.connections import now
from ..db.core import Store
from ..providers.base import ChatRequest, ProviderMessage, TextDelta
from ..schemas import ModelInfo
from .manager import Run, RunManager
from .outloud import plain

# Frozen in tests/test_prompt_hashes.py. As one message with the chat behind it, as it was until
# 23 December 2026, Qwen4 took part in a chat that was only small talk instead of naming it, or
# made its name up ("Morning greeting", in the evening). Like this 24 of 24 names were right.
RULE = (
    "You name chats, so that someone finds them again in a list. Answer with the name only: "
    "three to six words on what the chat is about, without quotes or a full stop. Name nothing "
    "that isn't in it, such as a time of day."
)
CHAT = "<chat>\nThey: {said}\n\nAether: {answer}\n</chat>\n\nThe name of this chat:"


async def unnamed(store: Store, run: Run) -> bool:
    """Whether the chat is on its first answer, and nobody named it."""
    chat = await store.one("SELECT title_source FROM chats WHERE id=?", (run.message.chat_id,))
    count = await store.one(
        "SELECT count(*) AS n FROM messages WHERE chat_id=? AND role='assistant'",
        (run.message.chat_id,),
    )
    return bool(chat and chat["title_source"] != "user" and count and count["n"] == 1)


async def wanted(store: Store, run: Run, values: dict[str, Any]) -> bool:
    return bool(values["auto_title"]) and await unnamed(store, run)


async def title(manager: RunManager, run: Run, model: ModelInfo) -> None:
    if run.message.watch or (run.message.research and run.message.research.title):
        return  # Named after its plan, or what it watches, already.
    store = manager.store
    if run.message.document and run.message.document.notes:
        if await unnamed(store, run):  # Notes have the name of their file.
            await name(store, run, run.message.document.name)
        return
    values = await settings.get(store)
    if not await wanted(store, run, values):
        return
    parent = await store.one("SELECT content FROM messages WHERE id=?", (run.message.parent_id,))
    utility = values.get("utility_model")
    if utility:
        model = await manager.registry.resolve(utility["connection_id"], utility["model_id"])
    adapter = await manager.registry.adapter(model.connection_id)
    said = str(parent["content"] if parent else "")[:1000]
    req = ChatRequest(
        model.model_id,
        [
            ProviderMessage("system", RULE),
            ProviderMessage("user", CHAT.format(said=said, answer=run.message.content[:500])),
        ],
        {"temperature": 0.2, "max_tokens": 24},
        model.context_length,
        "off",
    )
    text = ""
    async with asyncio.timeout(20):
        async with manager.semaphores.setdefault(model.connection_id, asyncio.Semaphore(1)):
            stream = plain(adapter, req)
            try:
                async for event in stream:
                    if isinstance(event, TextDelta):
                        text += event.text
            finally:
                await stream.aclose()
    await name(store, run, plain_title(text))


async def name(store: Store, run: Run, text: str) -> None:
    if not text:
        return
    await store.execute(
        "UPDATE chats SET title=?,title_source='auto',updated_at=? WHERE id=? AND"
        " title_source!='user'",
        (text, now(), run.message.chat_id),
    )
    current = await store.one("SELECT title_source FROM chats WHERE id=?", (run.message.chat_id,))
    if current and current["title_source"] == "auto":
        await store.execute(
            "UPDATE chat_search SET title=? WHERE chat_id=?", (text, run.message.chat_id)
        )
        await run.emit("chat.title", {"chat_id": run.message.chat_id, "title": text})


def plain_title(text: str) -> str:
    """A title as plain words: no thinking, quotes, "Title:", Markdown marks or full stop."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    text = text.strip().splitlines()[0] if text.strip() else ""
    text = re.sub(r"^\s*(#+\s*|title\s*:\s*)", "", text, flags=re.I)
    text = re.sub(r"(\*\*|__|\*|`|~~)", "", text)
    for _ in range(2):
        text = text.strip().rstrip(".").strip().strip("\"'“”‘’")
    return " ".join(text.split())[:80]
