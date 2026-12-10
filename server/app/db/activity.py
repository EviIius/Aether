"""Activity log: the agent's tool calls and connected apps' reads, newest first."""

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


async def record_connected(
    store: Store,
    client: str,
    tool: str,
    summary: str,
    status: str,
    detail: str | None,
    ms: float | None,
) -> None:
    """One read by a connected app (MCP). Kept until the database is reset."""
    await store.execute(
        "INSERT INTO mcp_activity(id,created_at,client,tool,tier,summary,status,detail,ms)"
        " VALUES (?,?,?,?,'read',?,?,?,?)",
        (uid(), now(), client[:60], tool, summary[:300], status, detail, ms),
    )


async def record_browser(
    store: Store, tool: str, summary: str, status: str, detail: str | None, ms: float | None
) -> None:
    """Something the user did through Aether's browser: typed approved values, pressed."""
    await store.execute(
        "INSERT INTO browser_activity(id,created_at,tool,summary,status,detail,ms)"
        " VALUES (?,?,?,?,?,?,?)",
        (uid(), now(), tool, summary[:300], status, detail, ms),
    )


BROWSER = "Aether's browser"


async def page(store: Store, before: str | None = None, limit: int = 50) -> ActivityPage:
    """Return activity newest first. `before` is the cursor from the previous page."""
    created, _, identifier = (before or "").partition("|")
    rows = await store.rows(
        "SELECT * FROM ("
        " SELECT tool_activity.id, tool_activity.created_at, messages.chat_id AS chat_id,"
        " chats.title AS chat_title, tool_activity.message_id, tool_activity.tool,"
        " tool_activity.tier, tool_activity.summary, tool_activity.status,"
        " tool_activity.detail, tool_activity.ms, NULL AS client"
        " FROM tool_activity JOIN messages ON messages.id=tool_activity.message_id"
        " JOIN chats ON chats.id=messages.chat_id"
        " UNION ALL"
        " SELECT id, created_at, NULL, NULL, NULL, tool, tier, summary, status, detail, ms,"
        " client FROM mcp_activity"
        " UNION ALL"
        " SELECT id, created_at, NULL, NULL, NULL, tool, 'act', summary, status, detail, ms,"
        " ? FROM browser_activity"
        ") WHERE (? = '' OR created_at < ? OR (created_at = ? AND id < ?))"
        " ORDER BY created_at DESC, id DESC LIMIT ?",
        (BROWSER, created, created, created, identifier, limit + 1),
    )
    items = [ActivityItem.model_validate(row) for row in rows[:limit]]
    following = None
    if len(rows) > limit and items:
        following = items[-1].created_at + "|" + items[-1].id
    return ActivityPage(items=items, next=following)
