"""Waiting for you (P3): one list of everything that needs the user.

Each item is the live state of something that already exists, not a copy of it: a fact the
model suggested remembering (Save or Don't save), values drafted for a form (reviewed on the
form's card, or discarded), and meeting notes that are ready or couldn't be written (opened or
dismissed). Acting on one anywhere, in its chat or on Home, takes it off the list.
"""

import json
from pathlib import Path
from typing import Any

from .db.core import Store
from .schemas import Inbox, InboxItem

LIMIT = 50

MEMORY = (
    "SELECT 'memory' AS kind, m.id, m.text, m.chat_id, c.title AS chat_title, m.message_id, "
    "m.created_at AS at, NULL AS draft, NULL AS failed FROM memories m "
    "LEFT JOIN chats c ON c.id = m.chat_id WHERE m.status = 'pending'"
)
FORMS = (
    "SELECT 'form' AS kind, d.id, a.filename AS text, d.chat_id, c.title AS chat_title, "
    "d.message_id, d.created_at AS at, d.values_json AS draft, NULL AS failed "
    "FROM form_drafts d JOIN attachments a ON a.id = d.attachment_id "
    "LEFT JOIN chats c ON c.id = d.chat_id WHERE d.status = 'pending'"
)
# Notes wait from the moment they're ready (or failed) until they're opened or dismissed.
NOTES = (
    "SELECT 'notes' AS kind, n.attachment_id AS id, a.filename AS text, n.chat_id, "
    "c.title AS chat_title, n.message_id, n.updated_at AS at, NULL AS draft, "
    "CASE WHEN n.status = 'failed' THEN COALESCE(n.detail, 'Something went wrong.') END "
    "AS failed FROM meeting_notes n JOIN attachments a ON a.id = n.attachment_id "
    "LEFT JOIN chats c ON c.id = n.chat_id "
    "WHERE n.status IN ('ready', 'failed') AND n.seen_at IS NULL"
)
WAITING = f"{MEMORY} UNION ALL {FORMS} UNION ALL {NOTES}"


def item(row: dict[str, Any]) -> InboxItem:
    kind = str(row["kind"])
    text = str(row["text"])
    return InboxItem.model_validate(
        {
            "kind": kind,
            "id": str(row["id"]),
            # A recording is named by its title, not its file name.
            "text": (Path(text).stem or text) if kind == "notes" else text,
            "chat_id": row["chat_id"],
            "chat_title": row["chat_title"],
            "message_id": row["message_id"],
            "values": len(json.loads(row["draft"])) if row["draft"] else 0,
            "failed": row["failed"],
            "created_at": str(row["at"]),
        }
    )


async def count(store: Store) -> int:
    row = await store.one(f"SELECT COUNT(*) AS n FROM ({WAITING})")
    return int(row["n"]) if row else 0


async def waiting(store: Store, limit: int = LIMIT) -> Inbox:
    """Newest first."""
    rows = await store.rows(f"SELECT * FROM ({WAITING}) ORDER BY at DESC, id LIMIT ?", (limit,))
    return Inbox(items=[item(dict(r)) for r in rows], count=await count(store))
