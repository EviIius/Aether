"""Waiting for you (P3): one list of everything that needs the user.

Each item is the live state of something that already exists, not a copy of it: a fact the
model suggested remembering (Save or Don't save), values drafted for a form and changes
drafted to a file (reviewed on their card, or discarded), meeting notes that are ready or
couldn't be written, and what a watch has told (both opened or dismissed). Acting on one
anywhere, in its chat or on Home, takes it off the list.
"""

import json
import re
from typing import Any

from .db.core import Store
from .schemas import Inbox, InboxItem

LIMIT = 50
ENDING = re.compile(r"\.[A-Za-z][A-Za-z0-9]{1,4}$")  # Not the end of "v6.2".

MEMORY = (
    "SELECT 'memory' AS kind, m.id, m.text, m.chat_id, c.title AS chat_title, m.message_id, "
    "m.created_at AS at, NULL AS draft, NULL AS failed, NULL AS now FROM memories m "
    "LEFT JOIN chats c ON c.id = m.chat_id WHERE m.status = 'pending'"
)
FORMS = (
    "SELECT 'form' AS kind, d.id, a.filename AS text, d.chat_id, c.title AS chat_title, "
    "d.message_id, d.created_at AS at, d.values_json AS draft, NULL AS failed, NULL AS now "
    "FROM form_drafts d JOIN attachments a ON a.id = d.attachment_id "
    "LEFT JOIN chats c ON c.id = d.chat_id WHERE d.status = 'pending'"
)
# The newest changes drafted to a file: asking again takes the place of what was drafted before.
# After a week they're only in their chat: whoever wanted them has seen them there. An edited photo
# or PDF is there to be looked at and taken along, so it only waits where it's one of his files.
EDITS = (
    "SELECT 'edit' AS kind, e.id, e.filename AS text, e.chat_id, c.title AS chat_title, "
    "e.message_id, e.created_at AS at, e.shown_json AS draft, NULL AS failed, NULL AS now "
    "FROM file_drafts e JOIN chats c ON c.id = e.chat_id WHERE e.status = 'pending' "
    "AND (e.kind NOT IN ('image', 'pdf') OR e.ref LIKE 'doc:%' OR e.ref LIKE 'library:%') "
    "AND e.created_at > strftime('%Y-%m-%dT%H:%M:%S', 'now', '-7 days') "
    "AND NOT EXISTS (SELECT 1 FROM file_drafts later WHERE later.ref = e.ref "
    "AND later.created_at > e.created_at)"
)
# Notes wait from the moment they're ready (or failed) until they're opened or dismissed.
NOTES = (
    "SELECT 'notes' AS kind, n.attachment_id AS id, "
    "COALESCE(json_extract(m.document_json, '$.name'), a.filename) AS text, n.chat_id, "
    "c.title AS chat_title, n.message_id, n.updated_at AS at, NULL AS draft, "
    "CASE WHEN n.status = 'failed' THEN COALESCE(n.detail, 'Something went wrong.') END "
    "AS failed, NULL AS now FROM meeting_notes n JOIN attachments a ON a.id = n.attachment_id "
    "LEFT JOIN chats c ON c.id = n.chat_id LEFT JOIN messages m ON m.id = n.message_id "
    "WHERE n.status IN ('ready', 'failed') AND n.seen_at IS NULL"
)
# A watch in a chat of its own has the chat's name.
WATCHES = (
    "SELECT 'watch' AS kind, r.id, json_extract(r.watch_json, '$.alert.head') AS text, "
    "r.chat_id, CASE WHEN json_extract(r.watch_json, '$.own') THEN c.title "
    "ELSE COALESCE(NULLIF(json_extract(r.watch_json, '$.title'), ''), c.title) END "
    "AS chat_title, json_extract(r.watch_json, '$.alert.message_id') AS message_id, "
    "json_extract(r.watch_json, '$.alert.at') AS at, NULL AS draft, NULL AS failed, "
    "json_extract(r.watch_json, '$.now') AS now "
    "FROM routines r JOIN chats c ON c.id = r.chat_id "
    "WHERE json_extract(r.watch_json, '$.alert.head') IS NOT NULL"
)
WAITING = " UNION ALL ".join((MEMORY, FORMS, EDITS, NOTES, WATCHES))


def item(row: dict[str, Any]) -> InboxItem:
    kind = str(row["kind"])
    text = str(row["text"])
    return InboxItem.model_validate(
        {
            "kind": kind,
            "id": str(row["id"]),
            # Notes have a name; a recording without them is named without its ending.
            "text": (ENDING.sub("", text) or text) if kind == "notes" else text,
            "chat_id": row["chat_id"],
            "chat_title": row["chat_title"],
            "message_id": row["message_id"],
            "values": len(json.loads(row["draft"])) if row["draft"] else 0,
            "failed": row["failed"],
            "now": row["now"] or None,
            "created_at": str(row["at"]),
        }
    )


async def count(store: Store) -> int:
    row = await store.one(f"SELECT COUNT(*) AS n FROM ({WAITING})")
    return int(row["n"]) if row else 0


async def waiting(store: Store, limit: int = LIMIT) -> Inbox:
    """What a watch told first, for it's seldom and can't wait; then the newest."""
    rows = await store.rows(
        f"SELECT * FROM ({WAITING}) ORDER BY kind = 'watch' DESC, at DESC, id LIMIT ?", (limit,)
    )
    return Inbox(items=[item(dict(r)) for r in rows], count=await count(store))
