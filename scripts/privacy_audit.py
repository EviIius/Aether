"""Scan everything Git would publish for secrets, private markers and personal data.

This repository is public. The audit covers every tracked and untracked (not ignored) file,
not just the changed ones, and fails on:
- audio files of any kind
- credential-shaped strings (API keys, tokens, Tailscale keys)
- Tailscale machine names other than documented placeholders
- anything under artifacts/ or the captured web fixtures, which must stay private
- lines from an optional local private-marker file (WORKBENCH_PRIVACY_MARKERS_FILE)
Images still need a human look; the audit only checks where they live.
"""

import gzip
import json
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUDIO = {
    ".wav", ".mp3", ".m4a", ".flac", ".aif", ".aiff", ".aac", ".amr", ".caf", ".mka",
    ".mov", ".mp4", ".oga", ".opus", ".ogg", ".wma",
}
IMAGES = {".png", ".jpg", ".jpeg", ".heic", ".heif", ".webp", ".gif"}
# desktop/icon.png is Aether for Mac's icon, drawn from web/public/icons/mark.svg.
IMAGE_HOMES = (
    "web/public/",
    "docs/images/",
    "server/tests/fixtures/",
    "web/tests/fixtures/",
    "desktop/icon.png",
)
PRIVATE_PATHS = ("artifacts/", "server/evals/web/fixtures/")
KEY = re.compile(
    r"(?<![A-Za-z0-9_])(?:"
    r"sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|"
    r"AKIA[A-Z0-9]{16}|AIza[A-Za-z0-9_-]{35}|"
    r"tskey-(?:api|auth|client)-[A-Za-z0-9_-]{10,}|"
    r"sk\.[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}|"
    r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"
    r")(?![A-Za-z0-9_-])"
)
OPEN_VSX_KEY = re.compile(
    r"""\b(?:OVSX_PAT|OPENVSX_(?:USER_)?PAT)\b["']?\s*[:=]\s*["']?"""
    r"[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}\b",
    re.IGNORECASE,
)
TAILNET_NAME = re.compile(r"\b[a-z0-9-]+\.[a-z0-9-]+\.ts\.net\b", re.IGNORECASE)
HOME_PATH = re.compile(r"/Users/(?!example/|ollama/|you/|USER/|runner/|Shared/)[A-Za-z0-9._-]+/")
TAILNET_PLACEHOLDER = re.compile(r"example|tailnet-name|your-|tail1234|tailxxxx|placeholder", re.IGNORECASE)
TEXT = {
    ".md", ".py", ".ts", ".tsx", ".js", ".cjs", ".mjs", ".css", ".json", ".txt", ".sql",
    ".sh", ".toml", ".yaml", ".yml", ".html", ".plist", ".cfg", ".ini", ".lock",
}


def scan_text(path: Path) -> str | None:
    if path.name.endswith((".page.bin.gz", ".html.gz")):
        return gzip.decompress(path.read_bytes()).decode("utf-8", errors="replace")
    if path.suffix.lower() in TEXT or path.name.endswith(".page.bin") or not path.suffix:
        try:
            return path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return None
    return None


def publishable() -> list[str]:
    out = subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=ROOT, text=True
    )
    return sorted(set(out.splitlines()))


def main() -> None:
    marker_file = os.environ.get("WORKBENCH_PRIVACY_MARKERS_FILE")
    markers = [m for m in Path(marker_file).read_text().splitlines() if m] if marker_file else []
    failures: list[dict[str, str]] = []
    names = publishable()
    for name in names:
        path = ROOT / name
        if not path.is_file():
            continue
        suffix = path.suffix.lower()
        if name.startswith(PRIVATE_PATHS):
            failures.append({"path": name, "reason": "private evidence or captured pages"})
            continue
        if suffix in AUDIO:
            failures.append({"path": name, "reason": "audio must not be committed"})
            continue
        if suffix in IMAGES and not name.startswith(IMAGE_HOMES):
            failures.append({"path": name, "reason": "image outside the reviewed image folders"})
        try:
            text = scan_text(path)
        except (EOFError, OSError):
            failures.append({"path": name, "reason": "unable to read for privacy audit"})
            continue
        if text is None or name == "scripts/privacy_audit.py":
            continue
        if KEY.search(text) or OPEN_VSX_KEY.search(text):
            failures.append({"path": name, "reason": "credential-shaped string"})
        for match in TAILNET_NAME.finditer(text):
            if not TAILNET_PLACEHOLDER.search(match.group(0)):
                failures.append({"path": name, "reason": "Tailscale machine name"})
                break
        if HOME_PATH.search(text):
            failures.append({"path": name, "reason": "personal home folder path"})
        if any(marker in text for marker in markers):
            failures.append({"path": name, "reason": "private marker"})
    print(
        json.dumps(
            {
                "scanned": len(names),
                "failures": failures,
                "limits": "Whole publishable tree. Images still need human review.",
            },
            indent=2,
        )
    )
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
