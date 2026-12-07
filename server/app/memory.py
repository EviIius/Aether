"""Memory: short facts about the user that every chat and routine can use.

The user adds them in Settings › Memory, or asks the model to remember something in a chat.
`remember` is a write tool, so what the model suggests waits as pending until the user taps
Save; only saved facts go into the system prompt, newest first and bounded, and only for
models on this Mac unless "Only with models on this Mac" is turned off. All of it is editable.
"""

import re
from typing import Any

from .db.connections import now, uid
from .db.core import Store
from .errors import AppError
from .library.privacy import local
from .schemas import Memory

MAX_ITEMS = 80
MAX_CHARS = 6000
HEADER = (
    "What the user has asked you to remember about them. Use it when it's relevant, "
    "without mentioning this list unless they ask. Never put it in web searches."
)


# Only a message that talks about remembering gets the remember tool, so the model can't
# save things nobody asked it to keep, and every other answer's tool list is unchanged.
INTENT = re.compile(
    r"\b(remember|memori[sz]e|don'?t forget|do not forget|keep in mind|from now on|"
    r"going forward|note that|make a note|save (?:this|that) (?:to|in))\b",
    re.IGNORECASE,
)
BLOCKS = re.compile(r"<(file|transcript|image_text)\b[^>]*>[\s\S]*?</\1>")


def asks_to_remember(text: str) -> bool:
    """Whether the user's own words (not attached files or transcripts) ask to remember."""
    return bool(INTENT.search(BLOCKS.sub("", text)))


def build(row: dict[str, Any]) -> Memory:
    return Memory(
        id=str(row["id"]),
        text=str(row["text"]),
        source=row["source"],
        status=row["status"],
        chat_id=row["chat_id"],
        chat_title=row.get("chat_title"),
        message_id=row["message_id"],
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


async def items(store: Store) -> list[Memory]:
    rows = await store.rows(
        "SELECT memories.*,chats.title AS chat_title FROM memories LEFT JOIN chats "
        "ON chats.id=memories.chat_id ORDER BY memories.updated_at DESC"
    )
    return [build(dict(r)) for r in rows]


async def one(store: Store, identifier: str) -> Memory:
    row = await store.one(
        "SELECT memories.*,chats.title AS chat_title FROM memories LEFT JOIN chats "
        "ON chats.id=memories.chat_id WHERE memories.id=?",
        (identifier,),
    )
    if not row:
        raise AppError("not_found", "That memory doesn't exist.", 404)
    return build(dict(row))


def clean(text: str) -> str:
    return " ".join(text.split())


async def add(store: Store, text: str) -> Memory:
    """The user saves a fact. The same fact twice is one memory, brought to the top; a
    suggestion waiting for them becomes saved."""
    fact = clean(text)
    if len(fact) < 2:
        raise AppError("validation_error", "Write the fact to remember.", 422)
    same = await store.one("SELECT id FROM memories WHERE lower(text)=lower(?)", (fact,))
    if same:
        await store.execute(
            "UPDATE memories SET status='saved',updated_at=? WHERE id=?", (now(), same["id"])
        )
        return await one(store, str(same["id"]))
    identifier, date = uid(), now()
    await store.execute(
        "INSERT INTO memories (id,text,source,status,created_at,updated_at) "
        "VALUES (?,?,'you','saved',?,?)",
        (identifier, fact, date, date),
    )
    return await one(store, identifier)


async def suggest(store: Store, text: str, chat_id: str, message_id: str) -> Memory:
    """The model suggests a fact from a chat. It waits for the user's Save under that answer
    (or in Settings) and is never used before. A fact already saved stays as it is."""
    fact = clean(text)
    same = await store.one("SELECT id,status FROM memories WHERE lower(text)=lower(?)", (fact,))
    if same and same["status"] == "saved":
        return await one(store, str(same["id"]))
    if same:  # Suggested again: the newest answer shows it.
        await store.execute(
            "UPDATE memories SET chat_id=?,message_id=?,updated_at=? WHERE id=?",
            (chat_id, message_id, now(), same["id"]),
        )
        return await one(store, str(same["id"]))
    identifier, date = uid(), now()
    await store.execute(
        "INSERT INTO memories (id,text,source,status,chat_id,message_id,created_at,updated_at) "
        "VALUES (?,?,'chat','pending',?,?,?,?)",
        (identifier, fact, chat_id, message_id, date, date),
    )
    return await one(store, identifier)


async def save(store: Store, identifier: str) -> Memory:
    """The user's Save on a suggestion: the only way a model's fact reaches a prompt."""
    item = await one(store, identifier)
    if item.status == "pending":
        await store.execute(
            "UPDATE memories SET status='saved',updated_at=? WHERE id=?", (now(), identifier)
        )
    return await one(store, identifier)


async def edit(store: Store, identifier: str, text: str) -> Memory:
    await one(store, identifier)
    fact = clean(text)
    if len(fact) < 2:
        raise AppError("validation_error", "Write the fact to remember.", 422)
    await store.execute(
        "UPDATE memories SET text=?,updated_at=? WHERE id=?", (fact, now(), identifier)
    )
    return await one(store, identifier)


async def forget(store: Store, identifier: str) -> None:
    await one(store, identifier)
    await store.execute("DELETE FROM memories WHERE id=?", (identifier,))


async def usable(store: Store, values: dict[str, Any], connection_id: str) -> bool:
    """Whether memory may go to this model at all."""
    if values.get("memory.enabled", True) is False:
        return False
    return values.get("memory.requires_local", True) is False or await local(store, connection_id)


async def block(store: Store, values: dict[str, Any], connection_id: str) -> tuple[str, list[str]]:
    """The memory section for a system prompt, and the facts in it (empty when off)."""
    if not await usable(store, values, connection_id):
        return "", []
    rows = await store.rows(
        "SELECT text FROM memories WHERE status='saved' ORDER BY updated_at DESC LIMIT ?",
        (MAX_ITEMS,),
    )
    facts: list[str] = []
    size = 0
    for row in rows:
        fact = str(row["text"])
        if size + len(fact) > MAX_CHARS:
            break
        facts.append(fact)
        size += len(fact) + 3
    if not facts:
        return "", []
    return HEADER + "\n" + "\n".join("- " + fact for fact in facts), facts
