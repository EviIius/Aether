"""Live weather through SearXNG's weather engines: parsing, wording and the agent tool.

The fixtures follow what SearXNG 2026.12 returned on the Mac, with invented places and
numbers: DuckDuckGo's engine (Apple WeatherKit data) gives UTC forecast times, a wind speed
labelled mi/h that is really km/h, and a country code taken from the search language;
Open-Meteo gives local times and an IANA zone; wttr.in sends numbers as text.
"""

from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx
from fastapi import FastAPI

from app.search import weather
from tests.test_agent import ask, model_calls
from tests.test_chat import chat_app, finish  # noqa: F401

NEW_YORK = ZoneInfo("America/New_York")
FETCHED = datetime(2026, 12, 6, 12, 15, tzinfo=NEW_YORK)


def place(name: str, lat: float, lon: float, country: str, zone: str) -> dict[str, Any]:
    return {
        "name": name,
        "latitude": lat,
        "longitude": lon,
        "elevation": 0,
        "country_code": country,
        "timezone": zone,
    }


def item(where: dict[str, Any], temp: Any, sky: str, wind: Any, unit: str) -> dict[str, Any]:
    return {
        "location": where,
        "temperature": {"val": temp, "unit": "°C"},
        "condition": sky,
        "datetime": None,
        "feels_like": {"val": temp, "unit": "°C"},
        "humidity": {"val": 91},
        "wind_from": {"val": 148, "unit": "°"},
        "wind_speed": {"val": wind, "unit": unit},
    }


def apple(where: dict[str, Any] | None = None, now: float = 17.67) -> dict[str, Any]:
    """DuckDuckGo's weather: 15 °C every hour except a 5 °C dip at 22:00 local on day one."""
    where = where or place("Synthetic City, XY", 40.0, -75.0, "US", "Synthetic City, XY")
    start = datetime(2026, 12, 6, 17, tzinfo=UTC)  # 12:00 in New York
    forecasts = []
    for hour in range(72):
        at = start + timedelta(hours=hour)
        temp = 5.0 if at == datetime(2026, 12, 7, 3, tzinfo=UTC) else 15.0
        sky = "cloudy" if 14 <= at.hour <= 23 else "rain"  # 9:00 to 18:00 local is cloudy
        forecasts.append(
            {
                **item(where, temp, sky, 9.79, "mi/h"),
                "datetime": {"datetime": at.isoformat().replace("+00:00", "Z")},
            }
        )
    return {
        "service": "duckduckgo weather",
        "current": item(where, now, "cloudy", 9.79, "mi/h"),
        "forecasts": forecasts,
    }


def meteo(where: dict[str, Any] | None = None, now: float = 16.1) -> dict[str, Any]:
    where = where or place("Synthetic City", 40.01, -75.02, "US", "America/New_York")
    forecasts = [
        {
            **item(where, 14.0, "fog", 10.2, "km/h"),
            "datetime": {"datetime": f"2026-12-0{6 + (13 + h) // 24}T{(13 + h) % 24:02d}:00:00"},
        }
        for h in range(59)
    ]
    return {
        "service": "Open-meteo",
        "current": item(where, now, "fog", 8.8, "km/h"),
        "forecasts": forecasts,
    }


def wttr() -> dict[str, Any]:
    where = place("Synthetic City", 40.0, -75.0, "US", "America/New_York")
    return {
        "service": "wttr.in",
        "current": item(where, "12", "fair", "5", "km/h"),
        "forecasts": [
            {
                **item(where, str(8 + h % 4), "rain", "9", "km/h"),
                "datetime": {"datetime": f"2026-12-0{6 + h // 8}T{(h % 8) * 3 + 1:02d}:00:00"},
            }
            for h in range(24)
        ],
    }


def test_apple_leads_and_its_utc_forecast_is_read_in_local_time() -> None:
    text = weather.describe([apple(), meteo()], FETCHED)
    lines = text.splitlines()
    assert lines[0] == "Live weather for Synthetic City, XY, fetched 12:15 PM on this Mac:"
    assert lines[1] == (
        "- Apple Weather (via DuckDuckGo) now: 64 °F (18 °C); cloudy; feels like 64 °F (18 °C); "
        "humidity 91 %; wind 6 mph (10 km/h) from SE"  # WeatherKit's km/h, despite "mi/h"
    )
    assert lines[2].startswith("- Open-Meteo now: 61 °F (16 °C); fog;")
    assert lines[2].endswith("wind 5 mph (9 km/h) from SE")
    assert lines[3] == "Forecast from Apple Weather (via DuckDuckGo), local time:"
    # 03:00 UTC on the 7th is 22:00 on the 6th in New York, so the dip is tonight's low.
    assert lines[4] == "- Rest of today (Sun 6 Dec): high 59 °F (15 °C), low 41 °F (5 °C), cloudy"
    assert lines[5] == "- Tomorrow (Mon 7 Dec): high 59 °F (15 °C), low 59 °F (15 °C), cloudy"
    assert lines[6].startswith("- Tuesday (Tue 8 Dec): high")
    assert "readings a few degrees apart are normal" in lines[-1]
    assert weather.summary([apple(), meteo()]) == "64 °F · Apple Weather + Open-Meteo"


def test_without_a_time_zone_the_longitude_stands_in() -> None:
    text = weather.describe([apple()], FETCHED)
    assert "Rest of today (Sun 6 Dec): high 59 °F (15 °C), low 41 °F (5 °C)" in text
    assert "Open-Meteo" not in text and weather.summary([apple()]) == "64 °F · Apple Weather"


def test_abroad_reads_celsius_first_with_the_local_time() -> None:
    lyon = place("Lyon", 45.75, 4.85, "FR", "Europe/Paris")
    # DuckDuckGo says "US" for Lyon (its country follows the search language); Open-Meteo knows.
    duck = apple(place("Lyon, France", 45.77, 4.83, "US", "Lyon, France"), now=2.12)
    text = weather.describe([duck, meteo(lyon, now=1.9)], FETCHED)
    assert text.startswith("Live weather for Lyon, France, fetched 12:15 PM on this Mac (6:15 PM")
    assert "Apple Weather (via DuckDuckGo) now: 2 °C (36 °F)" in text
    assert weather.summary([duck, meteo(lyon)]) == "2 °C · Apple Weather + Open-Meteo"


def test_wttr_numbers_arrive_as_text_and_a_whole_day_is_today() -> None:
    text = weather.describe([wttr()], FETCHED)
    assert text.startswith("Live weather for Synthetic City, US, fetched 12:15 PM")
    assert "- wttr.in now: 54 °F (12 °C); fair; feels like 54 °F (12 °C)" in text
    assert "wind 3 mph (5 km/h) from SE" in text
    assert "- Today (Sun 6 Dec): high 52 °F (11 °C), low 46 °F (8 °C), rain" in text


def test_small_parts() -> None:
    assert weather.celsius({"val": 300.0, "unit": "K"}) == pytest.approx(26.85)
    assert weather.celsius({"val": "68", "unit": "°F"}) == pytest.approx(20.0)
    assert weather.celsius({"val": "hot"}) is None and weather.celsius(18) is None
    assert weather.number({"val": True}) is None
    assert weather.wind({"val": 10, "unit": "km/h"}, {"val": "NE"}) == "6 mph (10 km/h) from NE"
    assert weather.wind({"val": 4, "unit": "furlongs"}, None) == "4 furlongs"
    assert weather.wind({"val": 10, "unit": "mi/h"}, {"val": 0}) == "10 mph (16 km/h) from N"
    assert weather.zone({"timezone": "Denver, CO"}) is None
    assert weather.zone({"timezone": "Not/AZone"}) is None
    assert weather.near({"latitude": 1}, {})
    assert not weather.near(
        {"latitude": 40.0, "longitude": -75.0}, {"latitude": 37.2, "longitude": -93.3}
    )


@respx.mock
async def test_lookup_ranks_apple_first_and_drops_another_town() -> None:
    elsewhere = meteo(place("Synthetic City", 37.2, -93.3, "US", "America/Chicago"))
    broken = {"service": "wttr.in", "current": {"temperature": {"val": "n/a"}}}
    route = respx.get("http://searx.test/search").mock(
        return_value=httpx.Response(
            200,
            json={"answers": [broken, wttr(), {"answer": "text"}, meteo(), apple(), apple()]},
        )
    )
    found = await weather.lookup("http://searx.test/", "Synthetic City")
    assert [a["service"] for a in found] == ["duckduckgo weather", "Open-meteo", "wttr.in"]
    params = route.calls[0].request.url.params
    assert params["categories"] == "weather" and params["q"] == "Synthetic City"
    route.mock(return_value=httpx.Response(200, json={"answers": [apple(), elsewhere]}))
    assert [a["service"] for a in await weather.lookup("http://searx.test", "x")] == [
        "duckduckgo weather"
    ]
    route.mock(return_value=httpx.Response(200, json={"answers": []}))
    assert await weather.lookup("http://searx.test", "x") == []
    respx.get("http://searx.down/search").mock(return_value=httpx.Response(403))
    with pytest.raises(ValueError, match="JSON output is disabled"):
        await weather.lookup("http://searx.down", "x")
    respx.get("http://searx.err/search").mock(return_value=httpx.Response(500))
    with pytest.raises(ValueError, match="HTTP 500"):
        await weather.lookup("http://searx.err", "x")


async def test_the_agent_checks_live_weather_through_searxng(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    await client.patch("/api/settings", json={"web.searxng_url": "http://searx.test"})
    with respx.mock(assert_all_called=False) as mock:
        mock.get("http://searx.test/search").mock(
            return_value=httpx.Response(200, json={"answers": [meteo(), apple()]})
        )
        mock.route(host="127.0.0.1").pass_through()
        run = await finish(app, await ask(client, "#agent:weather weather now?"))
    names = [t["function"]["name"] for t in model_calls(runtime)[-1]["tools"]]
    assert names[:3] == ["web_search", "read_page", "weather"]
    agent = run.message.agent
    assert agent and [(s.kind, s.status, s.detail, s.result) for s in agent.steps] == [
        ("weather", "done", "Synthetic City", "64 °F · Apple Weather + Open-Meteo")
    ]
    tool_message = [m for m in model_calls(runtime)[-1]["messages"] if m["role"] == "tool"][0]
    assert "Apple Weather (via DuckDuckGo) now: 64 °F (18 °C)" in tool_message["content"]
    assert run.message.content.startswith("Synthetic answer: 64 °F")

    # Nothing answering is a failed step that points the model at web_search.
    with respx.mock(assert_all_called=False) as mock:
        mock.get("http://searx.test/search").mock(return_value=httpx.Response(200, json={}))
        mock.route(host="127.0.0.1").pass_through()
        run = await finish(app, await ask(client, "#agent:weather weather now?"))
    assert run.message.agent and run.message.agent.steps[0].status == "failed"
    assert run.message.agent.steps[0].result == "Place not found"
    with respx.mock(assert_all_called=False) as mock:
        mock.get("http://searx.test/search").mock(side_effect=httpx.ConnectError("refused"))
        mock.route(host="127.0.0.1").pass_through()
        run = await finish(app, await ask(client, "#agent:weather weather now?"))
    assert run.message.agent and run.message.agent.steps[0].result == "No answer"
