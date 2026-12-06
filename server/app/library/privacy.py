"""Validate Library privacy before accepting an answer request."""

from ipaddress import ip_address
from urllib.parse import urlsplit

from ..db.core import Store
from ..errors import AppError


async def local(store: Store, connection_id: str) -> bool:
    """Whether a connection's models run on this Mac (localhost or a loopback address)."""
    connection = await store.one("SELECT base_url FROM connections WHERE id=?", (connection_id,))
    host = urlsplit(connection["base_url"]).hostname if connection else None
    if host == "localhost":
        return True
    try:
        return bool(host and ip_address(host).is_loopback)
    except ValueError:
        return False


async def guard(store: Store, connection_id: str, values: dict[str, object]) -> None:
    if not values["library.requires_local"]:
        return
    if not await local(store, connection_id):
        raise AppError("library_requires_local", "Library text can only go to local Ollama.", 422)
