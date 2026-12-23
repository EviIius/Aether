import json
import re
from typing import Any
from urllib.parse import urlsplit

from ..browser import sites as browser_sites
from .core import Store

DEFAULTS: dict[str, Any] = {
    "default_preset_id": None,
    "default_connection_id": None,
    "default_model_id": None,
    "new_chat_model": "last_used",
    "default_system_prompt": "You are a helpful assistant.",
    "include_current_date": True,
    "auto_title": True,
    "utility_model": None,
    "user_name": "",
    "transcription.block_web": True,
    "transcription.keep_audio": False,
    "web.provider_order": ["ollama", "searxng", "exa", "ddgs"],
    "web.ollama_api_key": None,
    "web.searxng_url": "http://127.0.0.1:8888",
    "web.brave_api_key": None,
    "web.default_on": False,
    "web.reader_fallback": True,
    "agent.enabled": True,
    "agent.library": True,
    "agent.transcripts": True,
    "memory.enabled": True,
    "memory.requires_local": True,
    "mcp.enabled": True,
    "push.answers": True,
    "push.routines": True,
    "push.notes": True,
    "push.badge": True,
    "notes.auto": False,
    "notes.terms": "",
    # Answers read aloud: whose voice (none chosen: the best there is), and how fast.
    "speech.voice": "",
    "speech.rate": 1.0,
    "speech.own": [],  # The voices he made (speech/own.py).
    "browser.enabled": False,
    "browser.sites": [],
    # Off: Aether's browser runs without a window and is seen in Aether (Show the page).
    "browser.show_window": False,
    "web.max_sources": 6,
    "web.embedding": None,
    "library.embedding": None,
    "library.max_sources": 6,
    "library.requires_local": True,
    "library.query_prefix": "",
    "library.document_prefix": "",
    "web.page_cache_days": 7,
    "web.blocked_domains": [
        "pinterest.com",
        "facebook.com",
        "instagram.com",
        "tiktok.com",
        "x.com",
        "twitter.com",
    ],
}


PROVIDERS = ("ollama", "searxng", "exa", "ddgs", "brave")
RATES = (0.8, 1.0, 1.2, 1.5, 1.75, 2.0)  # How fast answers are read aloud.


async def get(store: Store, public: bool = False) -> dict[str, Any]:
    values = {
        **DEFAULTS,
        **{
            str(r["key"]): json.loads(str(r["value_json"]))
            for r in await store.rows("SELECT * FROM settings")
        },
    }
    # Every service has a place in the order, so a key saved for one is used.
    order = list(values["web.provider_order"])
    values["web.provider_order"] = order + [p for p in PROVIDERS if p not in order]
    if public:
        values["web.has_brave_api_key"] = bool(values.pop("web.brave_api_key", None))
        values["web.has_ollama_api_key"] = bool(values.pop("web.ollama_api_key", None))
    return values


async def patch(store: Store, values: dict[str, Any]) -> None:
    allowed = set(DEFAULTS) | {
        "appearance.theme",
        "appearance.palette",
        "appearance.greeting",
        "appearance.font",
        "appearance.size",
        "appearance.reduce_motion",
    }
    if set(values) - allowed:
        raise ValueError("Unknown setting")
    for key, options in {
        "new_chat_model": ("last_used", "fixed"),
        "appearance.theme": ("system", "light", "dark"),
        # TH1: keep in step with PALETTE_IDS and GREETING_MODES in the web app.
        "appearance.palette": (
            "cobalt",
            "industrial",
            "lime",
            "paper",
            "ember",
            "orchid",
            "midnight",
            "mono",
            "aero",
        ),
        "appearance.greeting": ("languages", "surprise", "english"),
        "appearance.font": ("serif", "sans"),
        "appearance.size": ("S", "M", "L"),
        "appearance.reduce_motion": ("system", "always"),
    }.items():
        if key in values and values[key] not in options:
            raise ValueError("Invalid preference value")
    if "web.max_sources" in values and values["web.max_sources"] not in (4, 6, 8):
        raise ValueError("Sources must be 4, 6 or 8")
    if "web.page_cache_days" in values and values["web.page_cache_days"] not in (1, 7, 30):
        raise ValueError("Cache days must be 1, 7 or 30")
    if "web.provider_order" in values and (set(values["web.provider_order"]) - set(PROVIDERS)):
        raise ValueError("Unknown search provider")
    for key in (
        "auto_title",
        "include_current_date",
        "web.default_on",
        "web.reader_fallback",
        "agent.enabled",
        "agent.library",
        "agent.transcripts",
        "mcp.enabled",
        "push.answers",
        "memory.enabled",
        "memory.requires_local",
        "push.routines",
        "push.notes",
        "push.badge",
        "notes.auto",
        "transcription.block_web",
        "transcription.keep_audio",
        "library.requires_local",
        "browser.enabled",
        "browser.show_window",
    ):
        if key in values and not isinstance(values[key], bool):
            raise ValueError("Expected a boolean setting")
    for key in (
        "default_system_prompt",
        "user_name",
        "web.searxng_url",
        "library.query_prefix",
        "library.document_prefix",
        "notes.terms",
        "speech.voice",
    ):
        if key in values and not isinstance(values[key], str):
            raise ValueError("Expected a text setting")
    if "speech.voice" in values and len(values["speech.voice"]) > 80:
        raise ValueError("Choose one of the voices")
    if "speech.rate" in values and values["speech.rate"] not in RATES:
        raise ValueError("Choose one of the speeds")
    if "browser.sites" in values and (why := browser_sites.problem(values["browser.sites"])):
        raise ValueError(why)
    if "notes.terms" in values and len(values["notes.terms"]) > 20_000:
        raise ValueError("Names and terms can be up to 20,000 characters")
    if "web.provider_order" in values and (
        not isinstance(values["web.provider_order"], list)
        or len(values["web.provider_order"]) != len(set(values["web.provider_order"]))
    ):
        raise ValueError("Provider order must be a list without duplicates")
    if "web.blocked_domains" in values and (
        not isinstance(values["web.blocked_domains"], list)
        or any(
            not isinstance(d, str) or not re.fullmatch(r"[a-zA-Z0-9.-]{1,253}", d)
            for d in values["web.blocked_domains"]
        )
    ):
        raise ValueError("Blocked sites must be domains, one per line")
    if values.get("web.searxng_url"):
        parsed = urlsplit(values["web.searxng_url"])
        if (
            parsed.scheme not in ("http", "https")
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            raise ValueError("Search URL must be HTTP or HTTPS without credentials")
    for key in ("web.brave_api_key", "web.ollama_api_key"):
        if (
            key in values
            and values[key] is not None
            and (not isinstance(values[key], str) or any(c in values[key] for c in "\r\n"))
        ):
            raise ValueError("API key must be text without line breaks")
    for key in ("utility_model", "web.embedding"):
        if values.get(key) is not None and (
            not isinstance(values[key], dict)
            or set(values[key]) != {"connection_id", "model_id"}
            or any(not isinstance(v, str) or not v for v in values[key].values())
        ):
            raise ValueError("Choose a connection and model")
    if "default_preset_id" in values and values["default_preset_id"] is not None:
        identifier = values["default_preset_id"]
        if not isinstance(identifier, str) or not await store.one(
            "SELECT id FROM presets WHERE id=?", (identifier,)
        ):
            raise ValueError("Choose an existing preset")
    if "library.max_sources" in values and values["library.max_sources"] not in (4, 6, 8):
        raise ValueError("Choose 4, 6 or 8 sources")
    if "speech.own" in values:
        raise ValueError("Make a voice in Settings › Voice")
    if "library.embedding" in values:
        raise ValueError("Choose the embedding model in Library")
    for key in ("library.query_prefix", "library.document_prefix"):
        if key in values and len(values[key]) > 1000:
            raise ValueError("Embedding prefixes can be up to 1,000 characters")
    if values.get("web.brave_api_key") and "web.provider_order" not in values:
        row = await store.one("SELECT value_json FROM settings WHERE key='web.provider_order'")
        stored = json.loads(str(row["value_json"])) if row else DEFAULTS["web.provider_order"]
        if "brave" not in stored:
            values = {**values, "web.provider_order": ["brave", *stored]}
    await store.batch(
        [
            (
                "INSERT INTO settings VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value_j"
                "son=excluded.value_json",
                (k, json.dumps(v)),
            )
            for k, v in values.items()
        ]
    )
