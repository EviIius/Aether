"""Activity log: one row per agent tool call, newest first."""

from ..schemas import ActivityItem, ActivityPage
from .connections import now, uid
from .core import Store


async def record(
    store: Store,
    message_id: str,
    tool: str,
    tier: str,
    summary: str,
    status: str,
    detail: str | None,
    ms: float | None,
) -> None:
    await store.execute(
        "INSERT INTO tool_activity(id,created_at,message_id,tool,tier,summary,status,detail,ms)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        (uid(), now(), message_id, tool, tier, summary[:300], status, detail, ms),
    )


async def page(store: Store, before: str | None = None, limit: int = 50) -> ActivityPage:
    """Return activity newest first. `before` is the cursor from the previous page."""
    created, _, identifier = (before or "").partition("|")
    rows = await store.rows(
        "SELECT tool_activity.*, messages.chat_id AS chat_id, chats.title AS chat_title "
        "FROM tool_activity JOIN messages ON messages.id=tool_activity.message_id "
        "JOIN chats ON chats.id=messages.chat_id "
        "WHERE (? = '' OR tool_activity.created_at < ? "
        "OR (tool_activity.created_at = ? AND tool_activity.id < ?)) "
        "ORDER BY tool_activity.created_at DESC, tool_activity.id DESC LIMIT ?",
        (created, created, created, identifier, limit + 1),
    )
    items = [ActivityItem.model_validate(row) for row in rows[:limit]]
    following = None
    if len(rows) > limit and items:
        following = items[-1].created_at + "|" + items[-1].id
    return ActivityPage(items=items, next=following)
