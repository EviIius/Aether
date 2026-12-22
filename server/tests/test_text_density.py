"""How many tokens a model's characters make: learned from calls that are mostly text."""

import sqlite3
from pathlib import Path

import httpx
from fastapi import FastAPI

from app.providers.base import ChatRequest, ProviderMessage
from app.runs.context import LEARN_FROM, learned
from tests.test_chat import chat_app  # noqa: F401

MIGRATIONS = Path(__file__).resolve().parents[1] / "app/db/migrations"


def call(text: str, **more: object) -> ChatRequest:
    return ChatRequest("m", [ProviderMessage("user", text)], **more)  # type: ignore[arg-type]


def test_everything_the_model_reads_counts() -> None:
    tools = [{"type": "function", "function": {"name": "look_up"}}]
    step = ProviderMessage(
        "assistant", "Looking.", thinking="Hm.", tool_calls=[{"function": {"name": "look_up"}}]
    )
    request = ChatRequest("m", [ProviderMessage("user", "Hello"), step], tools=tools)
    assert request.characters() > len("Hello") + len("Looking.") + len("Hm.") + 2 * len("look_up")
    assert call("Hello").characters() == 5


def test_short_calls_and_pictures_teach_nothing() -> None:
    # A short question with six tools: 2,000 tokens for 700 characters says nothing about text.
    assert learned(0.3, call("Why?" * 175), 2000) is None
    long = call("word " * (LEARN_FROM // 5))
    assert learned(0.3, long, 0) is None
    long.messages[0].images = [b"png"]
    assert learned(0.3, long, 2600) is None


def test_long_calls_move_it_a_little_each_time() -> None:
    long = call("word " * 4000)  # 20,000 characters.
    assert learned(0.3, long, 8000) == 0.7 * 0.3 + 0.3 * 0.4
    # What a runtime had read before may not be counted: text never gets that light.
    assert learned(0.3, long, 500) == 0.7 * 0.3 + 0.3 * 0.25
    assert learned(0.3, long, 90_000) == 0.7 * 0.3 + 0.3 * 1


def test_what_was_learned_before_is_forgotten_once() -> None:
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE model_prefs(model_id TEXT, tokens_per_char REAL)")
    db.execute("INSERT INTO model_prefs VALUES ('m', 0.57)")
    db.executescript((MIGRATIONS / "032_text_density.sql").read_text())
    assert db.execute("SELECT tokens_per_char FROM model_prefs").fetchone() == (None,)


async def test_a_short_chat_leaves_the_default_alone(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, client, _ = chat_app
    conn = (await client.get("/api/connections")).json()[0]["id"]

    async def ask(text: str) -> float | None:
        chat = await client.post(
            "/api/chats", json={"connection_id": conn, "model_id": "fake-chat"}
        )
        sent = await client.post(
            f"/api/chats/{chat.json()['id']}/messages", json={"content": text, "web": False}
        )
        await app.state.runs.runs[sent.json()["run_id"]].task
        row = await app.state.store.one(
            "SELECT tokens_per_char FROM model_prefs WHERE model_id='fake-chat'"
        )
        return row["tokens_per_char"] if row else None

    assert await ask("Hello") is None
    assert await ask("word " * 3000) is not None
