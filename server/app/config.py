"""Deployment settings; product settings belong in SQLite."""

import json
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

APP_NAME: str = str(
    json.loads((Path(__file__).parents[2] / "shared/config.json").read_text())["APP_NAME"]
)
VERSION = "1.0.0-alpha.0"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="WORKBENCH_", extra="ignore", populate_by_name=True
    )
    data_dir: Path = Path.home() / ".local/share/workbench/data"
    host: str = "127.0.0.1"
    port: int = 8787
    allowed_hosts: str = Field(
        default="",
        validation_alias=AliasChoices("WORKBENCH_ALLOWED_HOSTS", "AGENTICRAG_ALLOWED_HOSTS"),
    )
    tailscale_owner: str = ""
    dev: bool = False
    log_level: str = "INFO"
    web_fixtures: Path | None = None
    legacy_db: Path = Path.home() / ".local/share/agenticrag/.data/workbench-chats.db"
    transcribe_home: Path | None = None
    image_home: Path | None = None
    # The full editors (`make craft`); they're beside the data if nothing else is said.
    craft_home: Path | None = None
    # Aether's browser shows a window on the Mac; tests and Linux run it headless.
    browser_headless: bool | None = None
    # Opt-in: drive the browser in the Aether app on the Mac instead of Aether's own. The app
    # writes this file while it runs (on a Mac: ~/Library/Application Support/Aether
    # Desktop/aether-desktop.json). Empty, the default: Aether runs a Chromium of its own,
    # seen the same way from every device (Jake's choice, 11 Dec).
    browser_desktop: Path | None = None

    @property
    def hosts(self) -> set[str]:
        return {"localhost", "127.0.0.1", "::1"} | {
            value.strip().lower() for value in self.allowed_hosts.split(",") if value.strip()
        }
