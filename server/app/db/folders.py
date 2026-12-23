"""Folders, which are projects once they have instructions or files (SPEC §F22)."""

from ..errors import AppError
from ..schemas import Folder, FolderCreate, FolderPatch
from .connections import now, uid
from .core import Store

FOLDER = (
    "SELECT folders.*, (SELECT COUNT(*) FROM chats WHERE folder_id=folders.id "
    "AND EXISTS (SELECT 1 FROM messages WHERE chat_id=chats.id)) AS count, "
    "(SELECT COUNT(*) FROM project_files WHERE folder_id=folders.id) AS files FROM folders"
)


async def get(store: Store, identifier: str) -> Folder:
    row = await store.one(FOLDER + " WHERE id=?", (identifier,))
    if not row:
        raise AppError("not_found", "Project not found.", 404)
    return Folder(**row)


async def listing(store: Store) -> list[Folder]:
    """The one used last comes first: written in, given a file, or changed."""
    used = (
        " ORDER BY MAX(folders.updated_at, "
        "COALESCE((SELECT MAX(updated_at) FROM chats WHERE folder_id=folders.id), ''), "
        "COALESCE((SELECT MAX(created_at) FROM project_files WHERE folder_id=folders.id), '')) "
        "DESC,folders.id"
    )
    return [Folder(**row) for row in await store.rows(FOLDER + used)]


def name(value: str | None) -> str:
    if not value or not value.strip():
        raise AppError("validation_error", "Give the project a name.", 422)
    return value.strip()


async def create(store: Store, body: FolderCreate) -> Folder:
    identifier, date = uid(), now()
    await store.execute(
        "INSERT INTO folders(id,name,position,created_at,updated_at,instructions,icon,color) "
        "VALUES (?,?,(SELECT COALESCE(MAX(position),-1)+1 FROM folders),?,?,?,?,?)",
        (
            identifier,
            name(body.name),
            date,
            date,
            body.instructions.strip(),
            body.icon,
            body.color,
        ),
    )
    return await get(store, identifier)


async def patch(store: Store, identifier: str, body: FolderPatch) -> Folder:
    await get(store, identifier)
    values = body.model_dump(exclude_unset=True)
    if "name" in values:
        values["name"] = name(values["name"])
    if "position" in values and values["position"] is None:
        raise AppError("validation_error", "Give the project a position.", 422)
    if "instructions" in values:
        values["instructions"] = (values["instructions"] or "").strip()
    values["updated_at"] = now()
    await store.execute(
        "UPDATE folders SET " + ",".join(k + "=?" for k in values) + " WHERE id=?",
        (*values.values(), identifier),
    )
    return await get(store, identifier)


async def delete(store: Store, identifier: str) -> None:
    await get(store, identifier)
    await store.execute("DELETE FROM folders WHERE id=?", (identifier,))
