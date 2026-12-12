"""Deployment settings; product settings belong in SQLite."""

import json
import sys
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
    # Aether's browser shows a window on the Mac; tests and Linux run it headless.
    browser_headless: bool | None = None
    # Where the Aether app on the Mac says how to reach its browser (it writes this file
    # while it runs). Set on the Mac by default: Aether's browser lives in that app. Empty
    # (or not on a Mac) means Aether starts a Chromium of its own instead.
    browser_desktop: Path | None = (
        Path.home() / "Library/Application Support/Aether Desktop/aether-desktop.json"
        if sys.platform == "darwin"
        else None
    )

    @property
    def hosts(self) -> set[str]:
        return {"localhost", "127.0.0.1", "::1"} | {
            value.strip().lower() for value in self.allowed_hosts.split(",") if value.strip()
        }
