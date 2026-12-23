"""Projects (SPEC §F22). They began as folders, and the address stays."""

from fastapi import APIRouter, Request, UploadFile

from ..db import folders
from ..library import files
from ..projects import service
from ..schemas import (
    Folder,
    FolderCreate,
    FolderPatch,
    Project,
    ProjectAdd,
    ProjectText,
)

router = APIRouter(prefix="/api/folders")


@router.get("")
async def listing(request: Request) -> list[Folder]:
    return await folders.listing(request.app.state.store)


@router.post("", status_code=201)
async def create(body: FolderCreate, request: Request) -> Folder:
    return await folders.create(request.app.state.store, body)


@router.get("/{identifier}")
async def project(identifier: str, request: Request) -> Project:
    """A project with its files, and how its chats get them."""
    return await service.project(request.app, identifier)


@router.patch("/{identifier}")
async def patch(identifier: str, body: FolderPatch, request: Request) -> Folder:
    return await folders.patch(request.app.state.store, identifier, body)


@router.delete("/{identifier}", status_code=204)
async def delete(identifier: str, request: Request) -> None:
    await service.remove(request.app, identifier)


@router.post("/{identifier}/files", status_code=201)
async def upload(identifier: str, file: UploadFile, request: Request) -> Project:
    place = files.Place(folder_id=identifier)
    await files.upload(service.library_of(request.app), file, place)
    return await service.project(request.app, identifier)


@router.post("/{identifier}/files/add")
async def add(identifier: str, body: ProjectAdd, request: Request) -> Project:
    """Use files of the Library in a project too."""
    return await service.add(request.app, identifier, body.document_ids)


@router.post("/{identifier}/files/text", status_code=201)
async def text(identifier: str, body: ProjectText, request: Request) -> Project:
    await service.text(request.app, identifier, body)
    return await service.project(request.app, identifier)


@router.delete("/{identifier}/files/{document}")
async def take_out(identifier: str, document: str, request: Request) -> Project:
    await service.take_out(request.app, identifier, document)
    return await service.project(request.app, identifier)
