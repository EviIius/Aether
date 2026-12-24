import os
import sys
from collections.abc import Iterator

import httpcore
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


LOOPBACK = {"127.0.0.1", "localhost", "::1", "[::1]"}


@pytest.fixture(autouse=True)
def offline_web(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never reach the public web. DuckDuckGo and any request to a host other than
    this machine fail at once, as a dropped connection would; respx mocks still answer,
    and a test that fakes DDGS replaces this stub. Without it, blending asks the next
    provider live and a test run could spend the owner's search allowance."""

    class OfflineDDGS:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def text(self, *args: object, **kwargs: object) -> list[dict[str, str]]:
            raise RuntimeError("DuckDuckGo is off in tests")

    monkeypatch.setattr(providers, "DDGS", OfflineDDGS)

    def local(request: httpcore.Request) -> None:
        host = request.url.host.decode("ascii", "replace")
        if host not in LOOPBACK and not host.endswith(".localhost"):
            raise httpcore.ConnectError("The public web is off in tests: " + host)

    real_async = httpcore.AsyncConnectionPool.handle_async_request
    real_sync = httpcore.ConnectionPool.handle_request

    # respx wraps these methods by name, so the guards keep the originals' names; a
    # mocked route then answers before the guard is reached.
    async def handle_async_request(
        self: httpcore.AsyncConnectionPool, request: httpcore.Request
    ) -> httpcore.Response:
        local(request)
        return await real_async(self, request)

    def handle_request(
        self: httpcore.ConnectionPool, request: httpcore.Request
    ) -> httpcore.Response:
        local(request)
        return real_sync(self, request)

    monkeypatch.setattr(httpcore.AsyncConnectionPool, "handle_async_request", handle_async_request)
    monkeypatch.setattr(httpcore.ConnectionPool, "handle_request", handle_request)


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    """On GitHub, says what failed on the run's own page. The full log is only for people who
    are signed in there."""
    if report.failed and os.environ.get("GITHUB_ACTIONS") == "true":
        said = report.longreprtext[-3000:]
        for sign, code in (("%", "%25"), ("\r", ""), ("\n", "%0A")):
            said = said.replace(sign, code)
        print(f"\n::error title={report.nodeid.replace(',', ' ')}::{said}", file=sys.__stdout__)
