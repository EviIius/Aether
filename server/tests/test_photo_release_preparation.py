"""PE1 installer/fallback tests use synthetic files and never start a model."""

import fcntl
import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]


def script(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location("pe1_" + name, ROOT / "scripts" / (name + ".py"))
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def selectors(tmp_path: Path) -> tuple[Path, Path, Path]:
    home = tmp_path / "worker"
    home.mkdir()
    python = tmp_path / "fake-python"
    python.write_text("#!/bin/sh\nexit 99\n")  # No test executes this file.
    python.chmod(0o700)
    model = tmp_path / "e7b7dc27f91deacad38e78976d1f2b499d76a294"
    model.mkdir()
    (home / ".python").write_text(str(python))
    (home / "config.json").write_text(json.dumps({"model_path": str(model)}))
    (home / "worker.py").write_bytes((ROOT / "image_worker/product/worker.py").read_bytes())
    return home, python, model


def test_installer_adds_only_reviewed_files_and_preserves_selectors(tmp_path: Path) -> None:
    module = script("install_image_worker")
    home, python, model = selectors(tmp_path)
    before = {p.name: p.read_bytes() for p in home.iterdir()}
    (home / "private-note").write_text("fake local configuration")
    module.install(home, python, model, lock=tmp_path / "native.lock")
    for name in module.FILES:
        assert (home / name).read_bytes() == (ROOT / "image_worker/product" / name).read_bytes()
        assert (home / name).stat().st_mode & 0o777 == 0o600
    assert (home / "worker.py").read_bytes() == before["worker.py"]
    for name in (".python", "config.json"):
        assert (home / name).read_bytes() == before[name]
    assert (home / "private-note").read_text() == "fake local configuration"
    assert list(model.iterdir()) == []


def test_installer_refuses_occupied_native_lease_without_changes(tmp_path: Path) -> None:
    module = script("install_image_worker")
    home, python, model = selectors(tmp_path)
    before = {p.name: p.read_bytes() for p in home.iterdir()}
    with (tmp_path / "native.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(ValueError, match="Native worker is active"):
            module.install(home, python, model, lock=tmp_path / "native.lock")
    assert {p.name: p.read_bytes() for p in home.iterdir()} == before


def test_installer_copy_failure_restores_previous_worker_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = script("install_image_worker")
    home, python, model = selectors(tmp_path)
    (home / "worker.py").write_text("fake previous worker")
    before = {p.name: p.read_bytes() for p in home.iterdir()}
    original = module.replace
    failed = False

    def fail_once(path: Path, raw: bytes) -> None:
        nonlocal failed
        if path.name == "reference_contract.py" and not failed:
            failed = True
            raise OSError("synthetic interrupted source copy")
        original(path, raw)

    monkeypatch.setattr(module, "replace", fail_once)
    with pytest.raises(OSError, match="synthetic interrupted"):
        module.install(home, python, model, lock=tmp_path / "native.lock")
    assert {p.name: p.read_bytes() for p in home.iterdir()} == before


def test_installer_refuses_selector_change_or_symlink(tmp_path: Path) -> None:
    module = script("install_image_worker")
    home, python, model = selectors(tmp_path)
    (home / ".python").write_text("/unapproved/runtime")
    with pytest.raises(ValueError, match="runtime change"):
        module.install(home, python, model, lock=tmp_path / "native.lock")
    (home / ".python").unlink()
    (home / ".python").symlink_to(python)
    with pytest.raises(ValueError, match="symlinks"):
        module.install(home, python, model, lock=tmp_path / "native.lock")
    assert not (home / "edit_worker.py").exists()
