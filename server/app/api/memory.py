from fastapi import APIRouter, Request

from .. import memory
from ..schemas import Memory, MemoryInput

router = APIRouter(prefix="/api/memory")


@router.get("")
async def listing(request: Request) -> list[Memory]:
    return await memory.items(request.app.state.store)


@router.post("", status_code=201)
async def add(body: MemoryInput, request: Request) -> Memory:
    return await memory.add(request.app.state.store, body.text)


@router.post("/{identifier}/save")
async def save(identifier: str, request: Request) -> Memory:
    return await memory.save(request.app.state.store, identifier)


@router.patch("/{identifier}")
async def edit(identifier: str, body: MemoryInput, request: Request) -> Memory:
    return await memory.edit(request.app.state.store, identifier, body.text)


@router.delete("/{identifier}", status_code=204)
async def forget(identifier: str, request: Request) -> None:
    await memory.forget(request.app.state.store, identifier)
