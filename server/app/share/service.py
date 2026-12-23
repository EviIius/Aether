"""What's shared from the phone becomes a chat of its own, and the answer a notification
(SPEC §F27)."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import cast

from fastapi import FastAPI, Request

from ..db import settings
from ..db.connections import now
from ..errors import AppError
from ..schemas import Attachment, ChatCreate, Send

log = logging.getLogger("aether.share")

PAUSE = 2.5  # Seconds after a file before it's asked about: several come one after the other.
PICTURES = 4  # As many as a message takes.
FILES = 10
LONG = 1_500  # Characters of shared text a message shows; more goes along as a file.
LINK = re.compile(r"https?://\S+")
ABOUT = {
    "files": "What is this? Tell me what matters in it.",
    "page": "Summarize this page.",
    "text": "Explain this briefly.",
}


@dataclass
class Batch:
    ask: str
    files: list[Attachment] = field(default_factory=list)


class Sharing:
    def __init__(self, app: FastAPI) -> None:
        self.app = app
        self.pause = PAUSE
        self.batch: Batch | None = None
        self.coming = 0  # Files on their way just now.
        self.timer: asyncio.TimerHandle | None = None
        self.asking: set[asyncio.Task[None]] = set()

    @asynccontextmanager
    async def arriving(self) -> AsyncIterator[None]:
        """While something comes in, what came before it waits for it."""
        self.coming += 1
        self.wait()
        try:
            yield
        finally:
            self.coming -= 1
            self.wait()

    def wait(self) -> None:
        if self.timer:
            self.timer.cancel()
        self.timer = None
        if self.batch and not self.coming:
            self.timer = asyncio.get_running_loop().call_later(self.pause, self.ripen)

    def ripen(self) -> None:
        self.timer = None
        task = asyncio.create_task(self.flush(), name="shared")
        self.asking.add(task)
        task.add_done_callback(self.asking.discard)

    async def flush(self) -> None:
        batch, self.batch = self.batch, None
        if batch:
            await self.chat(batch.ask or ABOUT["files"], batch.files)

    async def file(self, item: Attachment, ask: str) -> None:
        """One file. The next one with the same question belongs to it."""
        batch = self.batch
        pictures = sum(one.kind == "image" for one in batch.files) if batch else 0
        full = pictures >= PICTURES if item.kind == "image" else False
        if batch and (batch.ask != ask or full or len(batch.files) >= FILES):
            await self.flush()
        self.batch = self.batch or Batch(ask)
        self.batch.files.append(item)

    async def text(self, shared: str, ask: str) -> None:
        """A page's address, or some words."""
        shared = shared.strip()
        if LINK.fullmatch(shared):
            await self.chat(f"{ask or ABOUT['page']}\n\n{shared}", [], web=True)
            return
        ask = ask or ABOUT["text"]
        if len(shared) > LONG:
            await self.chat(ask, [await self.kept(shared)])
        else:
            await self.chat(f"{ask}\n\n“{shared}”", [])

    async def kept(self, words: str) -> Attachment:
        import io

        from fastapi import UploadFile

        from ..api.attachments import upload

        first = re.sub(r"[^\w\s-]", "", words[:60]).split()[:6]
        name = " ".join(first) or "Shared text"
        file = UploadFile(io.BytesIO(words.encode()), filename=f"{name}.txt")
        return await upload(file, self.request, "mix")

    @property
    def request(self) -> Request:
        return cast(Request, SimpleNamespace(app=self.app))

    async def chat(self, content: str, files: list[Attachment], web: bool | None = None) -> None:
        """Asks it in a new chat. What goes wrong here is told on the phone: nobody looks."""
        from ..api.chats import create, send

        chat = await create(ChatCreate(web_enabled=web), self.request)
        body = Send(content=content, attachment_ids=[one.id for one in files])
        try:
            response = await send(chat.id, body, self.request)
        except AppError as exc:
            log.warning("What was shared couldn't be asked about: %s", exc.code)
            # The files stay for a week, but an empty chat is nothing to open.
            await self.app.state.store.execute("DELETE FROM chats WHERE id=?", (chat.id,))
            name = files[0].filename if files else "what you shared"
            await self.tell(f"Couldn't ask about {name}", exc.message)
            return
        self.app.state.runs.runs[response.run_id].shared = True

    async def tell(self, title: str, body: str) -> None:
        if push := self.app.state.push:
            await push.send(title, body, "/", "share-" + now())

    async def answers(self) -> bool:
        """Whether the phone hears about answers."""
        store = self.app.state.store
        if (await settings.get(store)).get("push.answers", True) is False:
            return False
        return await store.one("SELECT 1 FROM push_devices LIMIT 1") is not None

    async def close(self) -> None:
        """What's still waiting is asked, so that it's there to try again."""
        if self.timer:
            self.timer.cancel()
            self.ripen()
        await asyncio.gather(*self.asking, return_exceptions=True)
