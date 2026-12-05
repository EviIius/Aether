from collections.abc import Iterator

import pytest

from app.search import providers
from app.search.extract import Page
from tests.test_chat import chat_app as chat_app


@pytest.fixture(autouse=True)
def no_reader_services(request: pytest.FixtureRequest) -> Iterator[None]:
    """Reader services are real network calls. Tests that exercise them mock HTTP and
    opt in with @pytest.mark.readers; everywhere else they fail at once, offline."""
    if request.node.get_closest_marker("readers"):
        yield
        return
    patch = pytest.MonkeyPatch()

    async def offline(*args: object) -> Page:
        raise ValueError("Reader services are off in tests")

    patch.setattr(providers, "exa_read", offline)
    patch.setattr(providers, "ollama_read", offline)
    yield
    patch.undo()
