"""Live weather for the agent, through SearXNG's weather engines on this Mac.

SearXNG's weather category asks keyless services from this Mac and returns structured
answers: DuckDuckGo's weather, which is Apple WeatherKit data (what Apple's Weather app
shows); Open-Meteo, a blend of national weather models; and wttr.in. Aether reads those
answers, so a temperature comes from a named service at a known time, not from a page
snippet that may be hours old. Services use different stations and models; when two answer
for the same place, both readings are shown.

What SearXNG 2026.12 actually returns (checked on the Mac, 6 December 2026):
- DuckDuckGo's engine labels WeatherKit's wind speed mi/h, but WeatherKit reports km/h.
- DuckDuckGo's country code follows the search language and its "timezone" is the place
  name. Open-Meteo and wttr.in give the real country and an IANA time zone.
- DuckDuckGo's forecast times are UTC; Open-Meteo's and wttr.in's are the place's local time.
- wttr.in sends its numbers as text.
"""

from __future__ import annotations

from collections import Counter
from datetime import UTC, date, datetime, timedelta, timezone, tzinfo
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx

from ..schemas import BriefHour, BriefWeather, Sky

COMPASS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
APPLE = "duckduckgo weather"
# SearXNG's service name -> (how the answer names it, short name for the Activity line).
SERVICES = {
    APPLE: ("Apple Weather (via DuckDuckGo)", "Apple Weather"),
    "open-meteo": ("Open-Meteo", "Open-Meteo"),
    "wttr.in": ("wttr.in", "wttr.in"),
}
# Apple first: it matches the Weather app on Jake's iPhone. Then the model blend, then wttr.in.
RANK = {APPLE: 0, "open-meteo": 1, "wttr.in": 2}
TO_KMH = {"km/h": 1.0, "m/s": 3.6, "mi/h": 1.609344, "mph": 1.609344, "kn": 1.852, "kt": 1.852}
FAHRENHEIT = {"US", "LR", "MM", ""}  # Unknown counts as US: Aether runs on a Mac in the US.


def key(answer: dict[str, Any]) -> str:
    return str(answer.get("service") or "").strip().lower()


def service(answer: dict[str, Any], short: bool = False) -> str:
    names = SERVICES.get(key(answer))
    if names:
        return names[1 if short else 0]
    return str(answer.get("service") or "").strip() or "Weather service"


def number(value: Any) -> float | None:
    """A SearXNG measurement's value, which may arrive as a number or as text."""
    if isinstance(value, dict):
        value = value.get("val")
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    return None


def celsius(value: Any) -> float | None:
    """A SearXNG temperature ({"val": 18.4, "unit": "°C"}) in °C."""
    val = number(value) if isinstance(value, dict) else None
    if val is None:
        return None
    unit = str(value.get("unit") or "°C").strip()
    if unit in ("°F", "F"):
        return (val - 32) * 5 / 9
    if unit == "K":
        return val - 273.15
    return val


def temperature(value: Any, fahrenheit_first: bool) -> str | None:
    c = celsius(value)
    if c is None:
        return None
    f = c * 9 / 5 + 32
    return f"{f:.0f} °F ({c:.0f} °C)" if fahrenheit_first else f"{c:.0f} °C ({f:.0f} °F)"


def wind(speed: Any, direction: Any, source: str = "") -> str | None:
    val = number(speed) if isinstance(speed, dict) else None
    if val is None:
        return None
    unit = str(speed.get("unit") or "km/h").strip()
    if source == APPLE:
        unit = "km/h"  # WeatherKit reports km/h; SearXNG's DuckDuckGo engine says mi/h.
    factor = TO_KMH.get(unit)
    if factor is None:
        text = f"{val:g} {unit}"
    else:
        kmh = val * factor
        text = f"{kmh / 1.609344:.0f} mph ({kmh:.0f} km/h)"
    degrees = number(direction)
    if degrees is not None:
        text += " from " + COMPASS[round(degrees / 45) % 8]
    elif isinstance(direction, dict) and str(direction.get("val") or "").strip():
        text += " from " + str(direction["val"]).strip()
    return text


def location(answer: dict[str, Any]) -> dict[str, Any]:
    current = answer.get("current")
    found = current.get("location") if isinstance(current, dict) else None
    return found if isinstance(found, dict) else {}


def zone(place: dict[str, Any]) -> tzinfo | None:
    """The place's IANA time zone, when the service gave a real one."""
    name = place.get("timezone")
    if not isinstance(name, str) or "/" not in name:
        return None
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return None


def near(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Whether two services found the same place (within about 50 km); unknown counts."""
    points = [number(p.get(k)) for p in (a, b) for k in ("latitude", "longitude")]
    if any(p is None for p in points):
        return True
    lat_a, lon_a, lat_b, lon_b = (float(p or 0) for p in points)
    return abs(lat_a - lat_b) <= 0.5 and abs(lon_a - lon_b) <= 0.5


def clock(moment: datetime) -> str:
    return moment.strftime("%I:%M %p").lstrip("0")


def moment(item: dict[str, Any], place_zone: tzinfo) -> datetime | None:
    stamp = item.get("datetime")
    if isinstance(stamp, dict):
        stamp = stamp.get("datetime")
    if not isinstance(stamp, str) or not stamp.strip():
        return None
    try:
        parsed = datetime.fromisoformat(stamp.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    # UTC times (DuckDuckGo) move to the place's time; local ones (the others) stay put.
    return parsed.astimezone(place_zone) if parsed.tzinfo else parsed.replace(tzinfo=place_zone)


def days(
    forecasts: list[dict[str, Any]], fahrenheit_first: bool, place_zone: tzinfo, now: datetime
) -> list[str]:
    """Highs and lows for today and the next two days, in the place's own time."""
    today = now.astimezone(place_zone).date()
    by_day: dict[date, list[tuple[datetime, float, str]]] = {}
    for item in forecasts:
        at = moment(item, place_zone) if isinstance(item, dict) else None
        c = celsius(item.get("temperature")) if at else None
        if at is None or c is None or at.date() < today:
            continue
        by_day.setdefault(at.date(), []).append((at, c, str(item.get("condition") or "")))
    lines = []
    for day in sorted(by_day)[:3]:
        rows = by_day[day]
        values = [c for _, c, _ in rows]
        high = temperature({"val": max(values), "unit": "°C"}, fahrenheit_first)
        low = temperature({"val": min(values), "unit": "°C"}, fahrenheit_first)
        daytime = [sky for at, _, sky in rows if sky and 9 <= at.hour <= 18]
        skies = daytime or [sky for _, _, sky in rows if sky]
        if day == today:
            name = "Today" if min(at.hour for at, _, _ in rows) <= 6 else "Rest of today"
        elif day == today + timedelta(days=1):
            name = "Tomorrow"
        else:
            name = day.strftime("%A")
        line = f"{name} ({day:%a} {day.day} {day:%b}): high {high}, low {low}"
        lines.append(line + (f", {Counter(skies).most_common(1)[0][0]}" if skies else ""))
    return lines


def units(answers: list[dict[str, Any]]) -> tuple[tzinfo | None, bool]:
    """The place's time zone and whether it reads °F first, from a service that knows."""
    known = next((location(a) for a in answers if zone(location(a))), None)
    country = str((known or location(answers[0]) if answers else {}).get("country_code") or "")
    return (zone(known) if known else None), country.upper() in FAHRENHEIT


def describe(answers: list[dict[str, Any]], fetched: datetime) -> str:
    """The text the model reads: each service's current reading, then the forecast."""
    place = location(answers[0])
    place_zone, fahrenheit_first = units(answers)
    if place_zone is None:
        # No service gave a time zone: estimate it from the longitude, or use this Mac's.
        longitude = number(place.get("longitude"))
        place_zone = (
            timezone(timedelta(hours=round(longitude / 15)))
            if longitude is not None
            else fetched.tzinfo or UTC
        )
    name = str(place.get("name") or "the place")
    country = str(place.get("country_code") or "")
    if "," not in name and country and zone(place):
        name += ", " + country
    there = fetched.astimezone(place_zone)
    when = f"fetched {clock(fetched)} on this Mac"
    if there.utcoffset() != fetched.utcoffset():
        when += f" ({clock(there)} there)"
    lines = [f"Live weather for {name}, {when}:"]
    for answer in answers[:2]:
        current = answer.get("current") or {}
        parts = [temperature(current.get("temperature"), fahrenheit_first) or "temperature unknown"]
        if current.get("condition"):
            parts.append(str(current["condition"]))
        feels = temperature(current.get("feels_like"), fahrenheit_first)
        if feels:
            parts.append(f"feels like {feels}")
        humidity = number(current.get("humidity"))
        if humidity is not None:
            parts.append(f"humidity {humidity:.0f} %")
        breeze = wind(current.get("wind_speed"), current.get("wind_from"), key(answer))
        if breeze:
            parts.append(f"wind {breeze}")
        lines.append(f"- {service(answer)} now: " + "; ".join(parts))
    for answer in answers:
        forecast = days(answer.get("forecasts") or [], fahrenheit_first, place_zone, fetched)
        if forecast:
            lines.append(f"Forecast from {service(answer)}, local time:")
            lines.extend(f"- {line}" for line in forecast)
            break
    lines.append(
        "Say which service the numbers are from. Phone apps and websites use other "
        "stations and models, so readings a few degrees apart are normal."
    )
    return "\n".join(lines)


SKIES: list[tuple[str, Sky]] = [  # First match wins: "light rain and thunder" is a storm.
    ("thunder", "storm"),
    ("snow", "snow"),
    ("sleet", "sleet"),
    ("rain", "rain"),
    ("drizzle", "rain"),
    ("fog", "fog"),
    ("partly", "partly"),
    ("fair", "partly"),
    ("cloud", "cloud"),
    ("clear", "sun"),
    ("sun", "sun"),
]
WET: dict[Sky, str] = {"rain": "Rain", "storm": "Storms", "sleet": "Sleet", "snow": "Snow"}


def sky(condition: str) -> Sky:
    words = condition.lower()
    return next((kind for word, kind in SKIES if word in words), "cloud")


def hour_name(moment: datetime) -> str:
    return moment.strftime("%I %p").lstrip("0")


def outlook(hours: list[tuple[datetime, float, Sky]]) -> str:
    """What changes in the rest of the day, in a few words: "Snow until 2 PM", "Rain from 3 PM"."""
    if not hours:
        return ""
    if hours[0][2] in WET:
        word = WET[hours[0][2]]
        for index, (at, _, kind) in enumerate(hours):
            # One dry hour in between isn't the end of it.
            if kind not in WET and all(k not in WET for _, _, k in hours[index : index + 2]):
                return f"{word} until {hour_name(at)}"
        return f"{word} all day" if hours[0][0].hour < 12 else f"{word} for the rest of the day"
    first = next(((at, kind) for at, _, kind in hours if kind in WET), None)
    return f"{WET[first[1]]} from {hour_name(first[0])}" if first else ""


def card(answers: list[dict[str, Any]], fetched: datetime) -> BriefWeather | None:
    """The first service's reading and the rest of its day, for the daily brief."""
    if not answers:
        return None
    place_zone, fahrenheit_first = units(answers)
    where = location(answers[0])
    if place_zone is None:
        longitude = number(where.get("longitude"))
        place_zone = (
            timezone(timedelta(hours=round(longitude / 15)))
            if longitude is not None
            else fetched.tzinfo or UTC
        )
    current = answers[0].get("current") or {}
    now = celsius(current.get("temperature"))
    if now is None:
        return None
    there = fetched.astimezone(place_zone)
    hours: list[tuple[datetime, float, Sky]] = []
    for entry in answers[0].get("forecasts") or []:
        at = moment(entry, place_zone) if isinstance(entry, dict) else None
        degrees = celsius(entry.get("temperature")) if at else None
        if at is not None and degrees is not None and at > there - timedelta(hours=1):
            hours.append((at, degrees, sky(str(entry.get("condition") or ""))))
    hours.sort(key=lambda hour: hour[0])
    today = [hour for hour in hours if hour[0].date() == there.date()]
    degrees_today = [now, *(d for _, d, _ in today)]
    condition = str(current.get("condition") or "")
    kind = sky(condition)
    # The reading is what it's doing now; the first hour of the forecast can lag behind it.
    now_hour = (there, now, kind)
    later: list[tuple[datetime, float, Sky]] = []
    for hour in hours:
        if hour[0] > there and (not later or hour[0] - later[-1][0] >= timedelta(hours=3)):
            later.append(hour)
    return BriefWeather(
        place=str(where.get("name") or ""),
        source=service(answers[0], short=True),
        fahrenheit=fahrenheit_first,
        now=round(now, 1),
        feels=round(feels, 1)
        if (feels := celsius(current.get("feels_like"))) is not None
        else None,
        high=round(max(degrees_today), 1) if today else None,
        low=round(min(degrees_today), 1) if today else None,
        condition=condition,
        sky=kind,
        note=outlook([now_hour, *(h for h in today if h[0] > there)]),
        hours=[
            BriefHour(at=at.strftime("%Y-%m-%dT%H:%M"), celsius=round(d, 1), sky=k)
            for at, d, k in later[:5]
        ],
    )


def summary(answers: list[dict[str, Any]]) -> str:
    """The Activity line's result, such as "64 °F · Apple Weather + Open-Meteo"."""
    _, fahrenheit_first = units(answers)
    reading = temperature((answers[0].get("current") or {}).get("temperature"), fahrenheit_first)
    names = " + ".join(service(a, short=True) for a in answers[:2])
    return f"{reading.split(' (')[0]} · {names}" if reading else names


async def lookup(base_url: str, place: str, seconds: float = 12.0) -> list[dict[str, Any]]:
    """Weather answers from SearXNG's weather category for one place, Apple's first.

    Raises ValueError when SearXNG refuses and httpx errors when it can't be reached.
    """
    async with httpx.AsyncClient(timeout=seconds, trust_env=False) as client:
        response = await client.get(
            base_url.rstrip("/") + "/search",
            params={"q": place, "format": "json", "categories": "weather", "language": "en"},
        )
    if response.status_code == 403:
        raise ValueError("SearXNG JSON output is disabled (add json to search.formats)")
    if response.status_code != 200:
        raise ValueError(f"SearXNG answered HTTP {response.status_code}")
    answers = response.json().get("answers") or []
    found: dict[str, dict[str, Any]] = {}
    for answer in answers:
        if (
            isinstance(answer, dict)
            and isinstance(answer.get("current"), dict)
            and celsius(answer["current"].get("temperature")) is not None
        ):
            found.setdefault(key(answer), answer)
    ranked = sorted(found.values(), key=lambda a: RANK.get(key(a), len(RANK)))
    # Services can pick different towns of the same name: keep those that agree with the first.
    return [a for a in ranked if near(location(ranked[0]), location(a))] if ranked else []
