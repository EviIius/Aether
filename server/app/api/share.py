"""Sharing from the iPhone: what its Shortcuts send, and the Shortcuts themselves (SPEC §F27)."""

from urllib.parse import quote

from fastapi import APIRouter, Request, Response
from starlette.datastructures import UploadFile

from ..errors import AppError
from ..schemas import ShareReply, ShareShortcut, ShareState
from ..share import shortcut
from ..share.service import Sharing
from .attachments import upload

router = APIRouter(prefix="/api/share")
WORDS = 200_000  # Characters of shared text.
QUESTION = 4_000


def sharing(request: Request) -> Sharing:
    found: Sharing = request.app.state.sharing
    return found


def address(request: Request) -> str:
    """Where the phone reaches Aether. Asked for on the Mac itself, it's the Mac's address in
    the tailnet, not "localhost"."""
    host = request.headers.get("host", "")
    if host.split(":")[0] in {"localhost", "127.0.0.1"}:
        others = request.app.state.config.hosts - {"localhost", "127.0.0.1", "::1"}
        if named := sorted(others, key=lambda one: ("." not in one, one)):
            return f"https://{named[0]}"
    return f"{request.url.scheme}://{host}"


@router.post("")
async def share(request: Request) -> ShareReply:
    """A file, a page's address or some text, and what he'd like to know about it. The answer
    is always a sentence for the phone: a Shortcut shows nothing else."""
    async with sharing(request).arriving():
        try:
            async with request.form(max_files=1, max_fields=4, max_part_size=1024 * 1024) as form:
                ask = str(form.get("ask") or "").strip()[:QUESTION]
                file, words = form.get("file"), str(form.get("text") or "")[:WORDS]
                if isinstance(file, UploadFile) and file.size:
                    item = await upload(file, request, "mix")  # type: ignore[arg-type]
                    if item.kind == "audio":
                        return ShareReply(
                            said="It's being written down. You'll find it under Meetings."
                        )
                    await sharing(request).file(item, ask)
                elif words.strip():
                    await sharing(request).text(words, ask)
                else:
                    return ShareReply(ok=False, said="There was nothing in it.")
        except AppError as exc:
            return ShareReply(ok=False, said=exc.message)
    if await sharing(request).answers():
        return ShareReply(said="On it. The answer comes as a notification.")
    return ShareReply(said="On it. The answer will be in Aether.")


@router.get("")
async def state(request: Request) -> ShareState:
    """Whether this Mac can make the Shortcuts, and what they are."""
    return ShareState(
        ready=shortcut.SIGNER.exists(),
        address=f"{address(request)}/api/share",
        notifies=await sharing(request).answers(),
        shortcuts=[
            ShareShortcut(id=which, name=kind.name, question=kind.question)
            for which, kind in shortcut.KINDS.items()
        ],
    )


@router.get("/{which}.shortcut")
async def file(which: shortcut.Which, request: Request) -> Response:
    """One of them, to open on the phone."""
    data = await shortcut.signed(which, address(request))
    name = f"{shortcut.KINDS[which].name}.shortcut"
    return Response(
        data,
        media_type="application/x-apple-shortcut",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
    )
