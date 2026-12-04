"""Deployment refuses unsafe states before touching the installed service."""

import importlib.util
import json
import plistlib
import sqlite3
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]


def deploy_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("deploy_guard", ROOT / "scripts/deploy.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def database(path: Path, version: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as db:
        db.execute(f"PRAGMA user_version={version}")


def test_installed_schema_reads_user_version(tmp_path: Path) -> None:
    module = deploy_module()
    assert module.installed_schema(tmp_path / "missing.db") == 0
    database(tmp_path / "workbench.db", 14)
    assert module.installed_schema(tmp_path / "workbench.db") == 14


def test_apply_refuses_a_database_older_than_schema_14(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = deploy_module()
    monkeypatch.setattr(module, "BASE", tmp_path)
    database(tmp_path / "data/workbench.db", 13)
    monkeypatch.setattr(sys, "argv", ["deploy.py", "--apply"])

    def forbidden() -> None:
        pytest.fail("Must refuse before inspecting or changing the installed service")

    monkeypatch.setattr(module, "existing_service", forbidden)
    with pytest.raises(RuntimeError, match="predates schema 14"):
        module.main()


def fake_service(tmp_path: Path, env: dict[str, str]) -> tuple[Path, dict[str, Any]]:
    data = {"Label": "dev.agenticrag.workbench", "EnvironmentVariables": env}
    plist = tmp_path / "service.plist"
    plist.write_bytes(plistlib.dumps(data))
    return plist, data


@pytest.mark.parametrize("apply", [False, True])
def test_missing_owner_stops_before_any_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, apply: bool
) -> None:
    module = deploy_module()
    monkeypatch.setattr(module, "BASE", tmp_path)
    database(tmp_path / "data/workbench.db", 14)
    monkeypatch.delenv("WORKBENCH_TAILSCALE_OWNER", raising=False)
    monkeypatch.setattr(
        module,
        "existing_service",
        lambda: fake_service(tmp_path, {"WORKBENCH_ALLOWED_HOSTS": "aether.example.ts.net"}),
    )
    calls: list[list[str]] = []

    def run(args: list[str], **_: object) -> SimpleNamespace:
        calls.append(args)
        return SimpleNamespace(stdout="https://aether.example.ts.net -> http://127.0.0.1:8787")

    monkeypatch.setattr(module, "run", run)
    monkeypatch.setattr(sys, "argv", ["deploy.py"] + (["--apply"] if apply else []))
    with pytest.raises(RuntimeError, match="WORKBENCH_TAILSCALE_OWNER is not set"):
        module.main()
    assert all("rsync" not in call and "launchctl" not in call for call in calls)


def test_owner_from_the_environment_allows_the_plan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    module = deploy_module()
    monkeypatch.setattr(module, "BASE", tmp_path)
    monkeypatch.setenv("WORKBENCH_TAILSCALE_OWNER", "owner@example.com")
    monkeypatch.setattr(
        module,
        "existing_service",
        lambda: fake_service(tmp_path, {"WORKBENCH_ALLOWED_HOSTS": "aether.example.ts.net"}),
    )
    monkeypatch.setattr(
        module,
        "run",
        lambda args, **_: SimpleNamespace(stdout="https://x -> http://127.0.0.1:8787"),
    )
    monkeypatch.setattr(sys, "argv", ["deploy.py"])
    module.main()
    assert '"owner_lock": true' in capsys.readouterr().out


def status(login: str, tags: list[str] | None = None) -> dict[str, Any]:
    node: dict[str, Any] = {"UserID": 7}
    if tags:
        node["Tags"] = tags
    return {"Self": node, "User": {"7": {"LoginName": login}}}


def test_tailscale_login_reads_this_macs_user() -> None:
    module = deploy_module()
    assert module.tailscale_login(status("owner@example.com")) == "owner@example.com"
    assert module.tailscale_login(status("owner@example.com", ["tag:server"])) == ""
    assert module.tailscale_login(status("tagged-devices")) == ""
    assert module.tailscale_login({}) == ""


def test_plan_uses_this_macs_tailscale_login_when_no_owner_is_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    module = deploy_module()
    monkeypatch.setattr(module, "BASE", tmp_path)
    monkeypatch.delenv("WORKBENCH_TAILSCALE_OWNER", raising=False)
    monkeypatch.setattr(
        module,
        "existing_service",
        lambda: fake_service(tmp_path, {"WORKBENCH_ALLOWED_HOSTS": "aether.example.ts.net"}),
    )

    def run(args: list[str], **_: object) -> SimpleNamespace:
        if args[1:] == ["status", "--json"]:
            return SimpleNamespace(stdout=json.dumps(status("owner@example.com")))
        return SimpleNamespace(stdout="https://x -> http://127.0.0.1:8787")

    monkeypatch.setattr(module, "run", run)
    monkeypatch.setattr(sys, "argv", ["deploy.py"])
    module.main()
    plan = json.loads(capsys.readouterr().out)
    assert plan["owner"] == "owner@example.com"
    assert plan["owner_source"] == "this Mac's Tailscale login"


def test_installed_owner_wins_over_detection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    module = deploy_module()
    monkeypatch.setattr(module, "BASE", tmp_path)
    monkeypatch.delenv("WORKBENCH_TAILSCALE_OWNER", raising=False)
    service_env = {
        "WORKBENCH_ALLOWED_HOSTS": "aether.example.ts.net",
        "WORKBENCH_TAILSCALE_OWNER": "installed@example.com",
    }
    monkeypatch.setattr(module, "existing_service", lambda: fake_service(tmp_path, service_env))

    def run(args: list[str], **_: object) -> SimpleNamespace:
        assert args[1:] != ["status", "--json"], "The installed owner should be used as-is"
        return SimpleNamespace(stdout="https://x -> http://127.0.0.1:8787")

    monkeypatch.setattr(module, "run", run)
    monkeypatch.setattr(sys, "argv", ["deploy.py"])
    module.main()
    plan = json.loads(capsys.readouterr().out)
    assert (plan["owner"], plan["owner_source"]) == ("installed@example.com", "installed service")


def test_removed_packages_do_not_linger_as_cache_folders(tmp_path: Path) -> None:
    module = deploy_module()
    root = tmp_path / "app"
    (root / "workflows/__pycache__").mkdir(parents=True)
    (root / "workflows/__pycache__/engine.cpython-313.pyc").write_bytes(b"stale")
    (root / "api/__pycache__").mkdir(parents=True)
    (root / "api/chats.py").write_text("")
    (root / "empty").mkdir()
    module.remove_stale_packages(root)
    assert not (root / "workflows").exists()
    assert (root / "api/chats.py").exists() and (root / "api/__pycache__").exists()
    assert (root / "empty").exists()
    module.remove_stale_packages(tmp_path / "missing")
