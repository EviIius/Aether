"""TH1: palette and greeting preferences are stored on the Mac and validated."""

import re
from pathlib import Path
from typing import Any

import pytest

# Every palette the web app offers, read from its own list, so the two can't drift apart
# again (Industrial was offered but refused: "Couldn't save preferences").
PALETTES = re.findall(
    r'"([a-z]+)"',
    re.search(
        r"PALETTE_IDS = \[(.*?)\]",
        (Path(__file__).parents[2] / "web/src/lib/palettes.ts").read_text(),
        re.S,
    ).group(1),  # type: ignore[union-attr]
)


def test_the_web_app_offers_the_palettes_the_server_takes() -> None:
    assert len(PALETTES) == 9 and "industrial" in PALETTES


@pytest.mark.parametrize("palette", PALETTES)
async def test_palette_and_greeting_round_trip_with_other_appearance(
    chat_app: Any, palette: str
) -> None:
    _, client, _ = chat_app
    body = {
        "appearance.theme": "dark",
        "appearance.palette": palette,
        "appearance.greeting": "surprise",
        "appearance.font": "serif",
    }
    response = await client.patch("/api/settings", json=body)
    assert response.status_code == 200
    saved = (await client.get("/api/bootstrap")).json()["settings"]
    assert {key: saved[key] for key in body} == body


@pytest.mark.parametrize(
    "body",
    [
        {"appearance.palette": "neon"},
        {"appearance.palette": None},
        {"appearance.greeting": "klingon"},
    ],
)
async def test_unknown_palette_or_greeting_is_rejected_without_saving(
    chat_app: Any, body: dict[str, Any]
) -> None:
    _, client, _ = chat_app
    response = await client.patch("/api/settings", json=body)
    assert response.status_code == 422
    assert not set(body) & set((await client.get("/api/settings")).json())
