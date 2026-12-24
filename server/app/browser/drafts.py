"""Page drafts: values the model proposed for the page in Aether's browser.

`fill_page` stores one; the review card shows it; the user's "Type into page" types the
values they kept (`type_draft`), and only after the browser checks the page is unchanged.
"""

from __future__ import annotations

import json
from time import monotonic
from typing import Any

from ..db import activity
from ..db.cards import changed, rewrite
from ..db.connections import now, uid
from ..db.core import Store
from ..errors import AppError
from ..schemas import PageDraft, PageDraftField, PageRow, PageSensitive, PageTypedField
from .session import Browser


def from_row(row: Any) -> PageDraft:
    return PageDraft(
        id=str(row["id"]),
        message_id=row["message_id"],
        url=str(row["url"]),
        title=str(row["title"]),
        fingerprint=str(row["fingerprint"]),
        status=row["status"],
        fields=[PageDraftField.model_validate(f) for f in json.loads(row["values_json"])],
        sensitive=[PageSensitive.model_validate(f) for f in json.loads(row["sensitive_json"])],
        typed=[PageTypedField.model_validate(f) for f in json.loads(row["typed_json"])],
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


async def create(
    store: Store,
    chat_id: str,
    message_id: str,
    url: str,
    title: str,
    fingerprint: str,
    fields: list[PageDraftField],
    sensitive: list[PageSensitive],
) -> PageDraft:
    identifier, stamp = uid(), now()
    await store.execute(
        "INSERT INTO page_drafts(id,chat_id,message_id,url,title,fingerprint,values_json,"
        "sensitive_json,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            identifier,
            chat_id,
            message_id,
            url,
            title,
            fingerprint,
            json.dumps([f.model_dump() for f in fields]),
            json.dumps([f.model_dump() for f in sensitive]),
            stamp,
            stamp,
        ),
    )
    return await get(store, identifier)


async def get(store: Store, identifier: str) -> PageDraft:
    row = await store.one("SELECT * FROM page_drafts WHERE id=?", (identifier,))
    if row is None:
        raise AppError("draft_not_found", "That draft is gone.", 404)
    return from_row(row)


async def for_message(store: Store, message_id: str) -> list[PageDraft]:
    rows = await store.rows(
        "SELECT * FROM page_drafts WHERE message_id=? ORDER BY created_at", (message_id,)
    )
    return [from_row(r) for r in rows]


async def change(store: Store, identifier: str, rows: list[PageRow]) -> PageDraft:
    """Keeps what the user has changed on the card so far. Nothing is typed yet."""
    await get(store, identifier)
    await rewrite(store, "page_drafts", identifier, changed({r.number: r for r in rows}, "number"))
    return await get(store, identifier)


async def dismiss(store: Store, identifier: str) -> PageDraft:
    await store.execute(
        "UPDATE page_drafts SET status='dismissed',updated_at=? WHERE id=? AND status='pending'",
        (now(), identifier),
    )
    return await get(store, identifier)


async def restore(store: Store, identifier: str) -> PageDraft:
    """Discarded by mistake."""
    await store.execute(
        "UPDATE page_drafts SET status='pending',updated_at=? WHERE id=? AND status='dismissed'",
        (now(), identifier),
    )
    return await get(store, identifier)


async def type_draft(
    store: Store, browser: Browser, identifier: str, values: list[tuple[int, str]]
) -> PageDraft:
    """The user's tap: type the values they kept into the page the draft was made for."""
    draft = await get(store, identifier)
    if draft.status != "pending":
        raise AppError("draft_done", "These values were already typed or dismissed.", 409)
    drafted = {f.number: f for f in draft.fields}
    wanted = [(n, v.strip()) for n, v in values if n in drafted and v.strip()]
    if not wanted:
        raise AppError("nothing_to_type", "Keep at least one value to type.", 422)
    started = monotonic()
    try:
        async with browser.working("Typing your values"):
            typed = await browser.type_values(draft.fingerprint, wanted)
    except AppError as exc:
        await activity.record_browser(
            store, "type_into_page", draft.title or draft.url, "failed", exc.message, None
        )
        raise
    done = [
        PageTypedField(number=t.number, label=t.label, ok=t.ok, problem=t.problem) for t in typed
    ]
    stamp = now()
    await store.execute(
        "UPDATE page_drafts SET status='typed',typed_json=?,updated_at=? WHERE id=?",
        (json.dumps([d.model_dump() for d in done]), stamp, identifier),
    )
    shown = "; ".join(
        f"{t.label}: {t.value}" if t.ok else f"{t.label}: not typed ({t.problem})" for t in typed
    )
    await activity.record_browser(
        store,
        "type_into_page",
        draft.title or draft.url,
        "done" if all(t.ok for t in typed) else "failed",
        shown[:2000],
        (monotonic() - started) * 1000,
    )
    return await get(store, identifier)
