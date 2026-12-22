"""What Aether does by itself besides the user's scheduled tasks: sites and feeds it reads
again, the nightly backup, notes from recordings. Shown under them on the Scheduled page."""

from datetime import datetime, timedelta
from typing import Any

from .backup import next_delay
from .db import settings
from .schemas import BackgroundTask


def days(count: int) -> str:
    return "Every day" if count == 1 else f"Every {count} days"


async def tasks(state: Any) -> list[BackgroundTask]:
    found = []
    for site in await state.sites.all():
        if site.refresh_days is None and site.status not in ("queued", "reading"):
            continue  # Read once, when it was added.
        pages = f"{site.pages} {'page' if site.pages == 1 else 'pages'}"
        if site.kind == "feed":
            pages = f"{site.pages} {'item' if site.pages == 1 else 'items'}"
        reading = site.status in ("queued", "reading")
        found.append(
            BackgroundTask(
                id=site.id,
                kind=site.kind,
                title=site.title or site.url,
                every=days(site.refresh_days) if site.refresh_days else "Once",
                state="running" if reading else "failed" if site.status == "failed" else "ok",
                detail=site.detail or pages if site.status == "failed" else pages,
                next_run_at=site.next_read_at,
                last_run_at=site.last_read_at,
            )
        )
    values = await settings.get(state.store)
    found.append(
        BackgroundTask(
            id="notes",
            kind="notes",
            title="Meeting notes",
            every="When a recording is transcribed",
            state="ok" if values["notes.auto"] else "off",
        )
    )
    backup = state.backups.status()
    moment = datetime.now().astimezone()
    found.append(
        BackgroundTask(
            id="backup",
            kind="backup",
            title="Backup",
            every="Every night",
            state="failed" if backup.warning else "ok",
            detail=backup.warning or "",
            next_run_at=(moment + timedelta(seconds=next_delay(datetime.now()))).isoformat(),
            last_run_at=backup.last_at,
        )
    )
    return found
