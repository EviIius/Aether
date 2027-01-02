import asyncio
import logging
import mimetypes
import os
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from starlette.middleware.gzip import DEFAULT_EXCLUDED_CONTENT_TYPES, GZipMiddleware

from .agent.loop import Agent
from .api import (
    activity,
    attachments,
    backup,
    brief,
    chat_images,
    chats,
    connected_apps,
    connections,
    craft,
    edits,
    files,
    folders,
    forms,
    image_references,
    images,
    inbox,
    library,
    meetings,
    memory,
    messages,
    models,
    notes,
    presets,
    push,
    routines,
    runs,
    search,
    share,
    speech,
    transcription,
)
from .api import browser as browser_api
from .api import settings as settings_api
from .api.health import router as health_router
from .backup import Backups
from .brief.service import Briefs
from .browser.session import Browser
from .capacity import Capacity
from .changes import Changes
from .config import APP_NAME, VERSION, Settings
from .craft.apps import Craft
from .craft.installed import Installed
from .craft.tool import Tools
from .db.core import Store, connect
from .documents.kinds import DOCUMENT_TYPES
from .documents.service import Extractor
from .edits.service import Edits
from .errors import AppError, register_handlers
from .files.current import Current
from .files.service import Files
from .forms.service import Forms
from .images.jobs import Images
from .images.uploads import ImageUploads
from .library.ingest import Library
from .library.pipeline import Pipeline as LibraryPipeline
from .library.sites import Sites
from .meetings.index import Index
from .notes import MeetingNotes
from .providers.registry import Registry
from .push import Push
from .research.service import Research
from .routines import Routines
from .runs.manager import RunManager
from .search.pipeline import Pipeline
from .security import SecurityMiddleware
from .share.service import Sharing
from .speech.service import Speech
from .transcribe.cleanup import Cleanups
from .transcribe.jobs import TranscriptionManager
from .watch.service import Watches

# pdf.js's worker is a module script, which browsers load only as JavaScript; some systems'
# MIME tables don't know `.mjs`.
mimetypes.add_type("text/javascript", ".mjs")
# What's packed already (recordings, pictures, documents), or comes in live.
PACKED = (*DEFAULT_EXCLUDED_CONTENT_TYPES, "application/octet-stream", *DOCUMENT_TYPES.values())


def create_app(settings: Settings | None = None, static_dir: Path | None = None) -> FastAPI:
    config = settings or Settings()
    static = (static_dir or Path(__file__).parent / "static").resolve()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logging.basicConfig(level=config.log_level, format="%(levelname)s %(name)s: %(message)s")
        # Matplotlib (Word figures) keeps its font cache with Aether's data, not in ~/.matplotlib.
        os.environ.setdefault("MPLCONFIGDIR", str(config.data_dir / "cache" / "matplotlib"))
        async with connect(config.data_dir) as db:
            app.state.db = db
            app.state.store = Store(db)
            app.state.config = config
            app.state.documents = Extractor()
            app.state.forms = Forms(config.data_dir)
            app.state.image_uploads = ImageUploads()
            app.state.image_uploads.recover(config.data_dir / "attachments")
            app.state.documents.recover(config.data_dir / "attachments")
            app.state.capacity = Capacity(
                config.data_dir / "native.lock" if config.image_home else None
            )
            app.state.registry = Registry(
                app.state.store, app.state.capacity if config.image_home else None
            )
            app.state.images = Images(
                app.state.store, config.data_dir, config.image_home, app.state.capacity
            )
            app.state.images.engine.models_changed = lambda: setattr(
                app.state.registry, "updated", 0
            )
            app.state.runs = RunManager(app.state.store, app.state.registry, config.data_dir)
            app.state.push = Push(app.state.store)
            app.state.runs.push = app.state.push
            app.state.search = Pipeline(app.state.runs, config.web_fixtures)
            app.state.runs.web_hook = app.state.search
            app.state.runs.web_finalize = app.state.search.finalize
            app.state.runs.agent = Agent(app.state.runs, app.state.search.fixtures)
            app.state.transcription = TranscriptionManager(
                app.state.store, config.transcribe_home, config.data_dir
            )
            app.state.cleanup = Cleanups(app.state.transcription, app.state.runs)
            app.state.runs.agent.transcription = app.state.transcription
            if config.image_home:
                app.state.transcription.engine.capacity = app.state.capacity
            app.state.library = Library(app.state.store, app.state.runs, config.data_dir)
            await app.state.library.start()
            app.state.runs.agent.library = app.state.library
            app.state.recordings = Index(app.state.store, app.state.library)
            app.state.runs.agent.recordings = app.state.recordings
            app.state.runs.agent.forms = app.state.forms
            app.state.library_search = LibraryPipeline(app.state.runs, app.state.library)
            app.state.files = Files(app.state.store, config.data_dir, app.state.library.folder)
            app.state.files.changed = Current(
                app.state.store, config.data_dir, app.state.documents, app.state.library
            )
            app.state.craft = Craft(config.craft_home or config.data_dir.parent / "craft")
            app.state.installed = Installed()
            tools = Tools(app.state.craft)
            app.state.edits = Edits(app.state.store, app.state.files, tools)
            await app.state.edits.sweep()
            app.state.runs.agent.edits = app.state.edits
            app.state.runs.library_hook = app.state.library_search
            app.state.runs.library_finalize = app.state.library_search.finalize
            await app.state.runs.recover()
            await app.state.transcription.recover()
            await app.state.images.recover()
            # Forms whose attachment is gone (an unsent upload swept elsewhere, say) go too.
            known = await app.state.store.rows("SELECT id FROM attachments")
            app.state.forms.sweep({str(row["id"]) for row in known})
            app.state.backups = Backups(
                app.state.store,
                config.data_dir.expanduser().resolve(),
                images=app.state.images if config.image_home else None,
            )
            await app.state.backups.start()
            # The voice's program and models are kept beside the data, not in it.
            app.state.speech = Speech(
                app.state.store, app.state.registry, config.data_dir.parent / "voice"
            )
            app.state.briefs = Briefs(app)
            app.state.runs.brief = app.state.briefs
            app.state.research = Research(app)
            app.state.runs.research = app.state.research
            app.state.watches = Watches(app)
            app.state.runs.watches = app.state.watches
            app.state.routines = Routines(app)
            await app.state.routines.start()
            app.state.notes = MeetingNotes(app)
            await app.state.notes.start()
            app.state.sharing = Sharing(app)
            app.state.sites = Sites(app)
            await app.state.sites.start()
            app.state.browser_changes = Changes()
            app.state.browser = Browser(
                config.data_dir / "browser" / "profile",
                lambda: browser_api.listed(app.state.store),
                headless=config.browser_headless,
                on_change=app.state.browser_changes.publish,
                window_now=lambda: browser_api.window(app.state.store),
                desktop=config.browser_desktop,
            )
            app.state.runs.agent.browser = app.state.browser
            app_watch = asyncio.create_task(app.state.browser.keep_attached())
            try:
                yield
            finally:
                app_watch.cancel()
                await app.state.sharing.close()
                if config.browser_desktop:
                    await app.state.browser.detach()
                else:
                    await app.state.browser.close()
                await app.state.sites.close()
                await app.state.notes.close()
                await app.state.images.close()
                await app.state.library.close()
                await app.state.backups.close()
                await app.state.documents.close()
                await app.state.image_uploads.close()
                await app.state.transcription.close()
                await app.state.routines.close()
                await app.state.watches.close()
                await app.state.runs.close()
                await app.state.speech.close()
                await app.state.push.close()
                await app.state.registry.close()

    app = FastAPI(
        title=APP_NAME,
        version=VERSION,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    register_handlers(app)
    if config.dev:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
            allow_methods=["*"],
            allow_headers=["*"],
        )
    app.add_middleware(attachments.UploadSpaceGuard, data_dir=config.data_dir)
    # The app itself and what it reads are a third of the size on their way to the phone.
    app.add_middleware(
        GZipMiddleware, minimum_size=1400, compresslevel=4, exclude_content_types=PACKED
    )
    app.add_middleware(SecurityMiddleware, settings=config)

    app.include_router(health_router)
    for router in (
        activity.router,
        attachments.router,
        edits.router,
        files.router,
        files.docs_router,
        folders.router,
        images.router,
        image_references.router,
        library.router,
        backup.router,
        brief.router,
        transcription.router,
        chats.router,
        chat_images.router,
        connected_apps.router,
        connections.router,
        craft.router,
        craft.pages,
        messages.router,
        models.router,
        presets.router,
        meetings.router,
        memory.router,
        forms.router,
        browser_api.router,
        inbox.router,
        notes.router,
        push.router,
        routines.router,
        runs.router,
        settings_api.router,
        share.router,
        search.router,
        speech.router,
    ):
        app.include_router(router)

    @app.get("/{path:path}", include_in_schema=False)
    async def asset(path: str) -> FileResponse:
        if (
            path in ("api", "mcp")
            or path.startswith("api/")
            or ((path == "design" or path.startswith("design/")) and not config.dev)
        ):
            raise AppError("not_found", "Not found.", 404)
        candidate = (static / path).resolve()
        if not candidate.is_relative_to(static):
            raise AppError("not_found", "Not found.", 404)
        if candidate.is_file():
            cache = (
                "public, max-age=31536000, immutable"
                if path.startswith("assets/")
                and re.search(r"[-.][A-Za-z0-9_-]{8,}\.", candidate.name)
                else "no-cache"
            )
            return FileResponse(
                candidate,
                headers={"Cache-Control": "no-cache" if candidate.name == "index.html" else cache},
            )
        index = static / "index.html"
        if not index.exists():
            raise AppError("not_found", "Build the web app before serving it.", 404)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
