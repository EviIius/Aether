"""Updating the Mac's image tool: invented interpreters, never a model or a download."""

import json
import os
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from app.images.engine import Engine
from tests.test_photo_release_preparation import script

SERVER = Path(__file__).resolve().parents[1]
# Stands for an environment's Python: says which packages it has, prepares a photo for real,
# and draws a plain picture the way the workers do, from the request they'd accept.
PYTHON = """#!{python}
import json, os, runpy, sys
sys.path[:0] = [{server!r}]
from pathlib import Path
if sys.argv[1] == "-c":
    print(json.dumps({{"mflux": {mflux!r}, "transformers": "5", "pillow": "13"}}))
    raise SystemExit
name = os.path.basename(sys.argv[1])
sys.path.insert(0, os.path.dirname(sys.argv[1]))
if name == "reference_codec.py":
    sys.argv = sys.argv[1:]
    runpy.run_path(sys.argv[0], run_name="__main__")
    raise SystemExit
manifest, model, folder = map(Path, sys.argv[2:])
request = json.loads(manifest.read_text())
if name == "edit_worker.py":
    from reference_contract import load_request
    load_request(manifest, folder)
elif set(request) != {{"prompt", "seed"}}:
    raise SystemExit(1)
if {broken}:
    raise SystemExit(1)
from tests.test_images import output
print(json.dumps({{"type": "initializing"}}), flush=True)
for step in range(5):
    print(json.dumps({{"type": "denoising", "completed_steps": step}}), flush=True)
output(folder, request)
print(json.dumps({{"type": "finished"}}), flush=True)
"""


def interpreter(folder: Path, mflux: str, broken: bool = False) -> Path:
    python = folder / "bin/python"
    python.parent.mkdir(parents=True)
    python.write_text(
        PYTHON.format(python=sys.executable, server=str(SERVER), mflux=mflux, broken=broken)
    )
    python.chmod(0o700)
    return python


@pytest.fixture
def tool(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    module = script("update_image_tool")
    base = tmp_path / "workbench"
    home = base / "image-worker/product"
    home.mkdir(parents=True)
    (base / "data").mkdir()
    model = base / "e7b7dc27f91deacad38e78976d1f2b499d76a294"
    model.mkdir()
    old = interpreter(base / "image-worker/i0/venv", "0.22.0")
    (home / ".python").write_text(f"{old}\n")
    (home / "config.json").write_text(json.dumps({"model_path": str(model)}))
    (home / "worker.py").write_text("the worker before")
    monkeypatch.setattr(module, "BASE", base)
    monkeypatch.setattr(module, "HOME", home)
    monkeypatch.setattr(module, "release_chat_models", lambda: None)

    async def nothing(*_: Any) -> list[dict[str, Any]]:
        return []

    async def swap(_: Engine) -> float:
        return 0.0

    monkeypatch.setattr(Engine, "loaded", nothing)
    monkeypatch.setattr(Engine, "healthy", nothing)
    monkeypatch.setattr(Engine, "swap", swap)
    # The runner gives its child a bare environment; the stand-in needs none of it.
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
    return module


def files(module: ModuleType) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in module.HOME.iterdir()}


def test_it_draws_and_edits_before_it_switches(
    tool: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    made = []

    def build(folder: Path) -> Path:
        made.append(folder)
        return interpreter(folder, tool.engine())

    monkeypatch.setattr(tool, "build", build)
    monkeypatch.setattr(sys, "argv", ["update_image_tool.py"])
    old = (tool.HOME / ".python").read_text()
    assert tool.main() == 0, capsys.readouterr().err
    said = capsys.readouterr().out
    assert "Drawing an invented picture" in said and "Changing it" in said
    assert made == [tool.BASE / f"image-worker/mflux-{tool.engine()}/venv"]
    new = (tool.HOME / ".python").read_text().strip()
    assert new == str(made[0] / "bin/python")
    assert (tool.HOME / tool.BEFORE).read_text() == old
    worker = tool.ROOT / "image_worker/product/worker.py"
    assert (tool.HOME / "worker.py").read_bytes() == worker.read_bytes()
    assert not list((tool.BASE / "image-worker").glob("test-*"))

    # Again: nothing to do. And back: the earlier environment, with workers that accept it.
    assert tool.main() == 0
    assert "already has the reviewed packages" in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["update_image_tool.py", "--back"])
    assert tool.main() == 0
    assert (tool.HOME / ".python").read_text() == old
    assert 'ENGINE = "0.22.0"' in (tool.HOME / "worker.py").read_text()
    assert (tool.HOME / tool.BEFORE).read_text().strip() == new


@pytest.mark.parametrize("fault", ["packages", "drawing"])
def test_a_failed_test_changes_nothing(
    tool: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    fault: str,
) -> None:
    version = "0.1.0" if fault == "packages" else tool.engine()
    monkeypatch.setattr(
        tool, "build", lambda folder: interpreter(folder, version, broken=fault == "drawing")
    )
    monkeypatch.setattr(sys, "argv", ["update_image_tool.py"])
    before = files(tool)
    assert tool.main() == 1
    assert "Nothing was changed." in capsys.readouterr().err
    assert files(tool) == before


def test_a_mac_without_the_tool_has_nothing_to_update(
    tool: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    os.remove(tool.HOME / ".python")
    monkeypatch.setattr(sys, "argv", ["update_image_tool.py"])
    assert tool.main() == 0
    assert "isn't installed" in capsys.readouterr().out


def test_the_workers_and_the_lock_agree_on_the_engine() -> None:
    module = script("update_image_tool")
    lock = (module.ROOT / "image_worker/uv.lock").read_text()
    assert f'name = "mflux"\nversion = "{module.engine()}"' in lock
    from app.images.files import ENGINES

    assert module.engine() == ENGINES[-1]
    for name in ("worker.py", "edit_worker.py"):
        text = (module.ROOT / "image_worker/product" / name).read_text()
        assert f'ENGINE = "{module.engine()}"' in text
