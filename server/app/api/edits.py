"""Changes a model drafted to a file (SPEC §F23): see them, apply the ones kept, take them back."""

from fastapi import APIRouter, Request

from ..edits.service import Edits
from ..schemas import FileDraft, FileDraftApply, FileDraftPreview, FilePreview, FileResult

router = APIRouter(prefix="/api/edits", tags=["edits"])


def edits(request: Request) -> Edits:
    found: Edits = request.app.state.edits
    return found


@router.get("")
async def drafts(message_id: str, request: Request) -> list[FileDraft]:
    return await edits(request).of(message_id)


@router.post("/{identifier}/apply")
async def apply(identifier: str, body: FileDraftApply, request: Request) -> FileDraft:
    """Make the kept changes. One of Aether's own files changes in place; of any other an
    edited copy is kept, and the original stays as it was."""
    return await edits(request).apply(identifier, body.keep, body.new_file)


@router.post("/{identifier}/result")
async def result(identifier: str, body: FileDraftPreview, request: Request) -> FileResult:
    """A picture or a PDF as the kept steps would leave it. Nothing changes in the file."""
    return await edits(request).result(identifier, body.keep)


@router.post("/{identifier}/preview")
async def preview(identifier: str, body: FileDraftPreview, request: Request) -> FilePreview:
    """The file as the kept changes would leave it. Reads only."""
    return await edits(request).preview(identifier, body.keep, body.brief)


@router.post("/{identifier}/undo")
async def undo(identifier: str, request: Request) -> FileDraft:
    return await edits(request).undo(identifier)


@router.post("/{identifier}/dismiss")
async def dismiss(identifier: str, request: Request) -> FileDraft:
    return await edits(request).dismiss(identifier)


@router.post("/{identifier}/restore")
async def restore(identifier: str, request: Request) -> FileDraft:
    return await edits(request).restore(identifier)
