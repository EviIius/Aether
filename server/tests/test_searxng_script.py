"""The SearXNG installer's pure parts: settings, the launchd job, and Aether's order."""

import importlib.util
import plistlib
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/searxng.py"


def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("searxng_script", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_settings_keep_searxng_local_with_json_and_more_engines(tmp_path: Path) -> None:
    sx = script()
    text = sx.settings_text("a" * 64)
    assert 'bind_address: "127.0.0.1"' in text and "port: 8888" in text
    assert "limiter: false" in text and "public_instance: false" in text
    assert "    - json\n" in text  # Aether reads SearXNG's JSON API.
    for engine in ("google", "bing", "duckduckgo", "wikipedia", "mojeek"):
        assert f"  - name: {engine}\n    disabled: false\n" in text
    # Brave scrambles its web links, so its rows can't be opened: off.
    assert "  - name: brave\n    disabled: true\n" in text
    # Live weather for the weather tool: Apple's data through DuckDuckGo, and Open-Meteo.
    for engine in ("duckduckgo weather", "openmeteo"):
        assert f"  - name: {engine}\n    disabled: false\n" in text
    assert "inactive: false" in text.split("name: mojeek")[1]
    # Re-running keeps the secret key; the placeholder never counts as one.
    path = tmp_path / "settings.yml"
    path.write_text(text)
    assert sx.existing_secret(path) == "a" * 64
    path.write_text('server:\n  secret_key: "ultrasecretkey"\n')
    assert sx.existing_secret(path) is None
    assert sx.existing_secret(tmp_path / "missing.yml") is None


def test_the_service_runs_granian_on_localhost_and_restarts(tmp_path: Path) -> None:
    sx = script()
    where = sx.paths(tmp_path)
    job = plistlib.loads(plistlib.dumps(sx.service(where, "/usr/bin:/bin")))
    assert job["Label"] == "dev.agenticrag.searxng"
    assert job["ProgramArguments"] == [str(where["venv"] / "bin/granian"), "searx.webapp:app"]
    env = job["EnvironmentVariables"]
    assert env["GRANIAN_HOST"] == "127.0.0.1" and env["GRANIAN_PORT"] == "8888"
    assert env["SEARXNG_SETTINGS_PATH"] == str(where["settings"])
    assert job["KeepAlive"] is True and job["RunAtLoad"] is True
    assert where["plist"] == tmp_path / "Library/LaunchAgents/dev.agenticrag.searxng.plist"
    assert str(where["base"]).startswith(str(tmp_path / ".local/share/workbench"))


def test_searxng_goes_first_and_the_rest_keep_their_order() -> None:
    sx = script()
    assert sx.first(["ollama", "searxng", "exa", "ddgs", "brave"]) == [
        "searxng",
        "ollama",
        "exa",
        "ddgs",
        "brave",
    ]


def test_it_only_installs_on_a_mac(monkeypatch: pytest.MonkeyPatch) -> None:
    sx = script()
    monkeypatch.setattr(sx.sys, "platform", "linux")
    monkeypatch.setattr(sx.sys, "argv", ["searxng.py"])
    with pytest.raises(SystemExit, match="run it on the Mac"):
        sx.main()
