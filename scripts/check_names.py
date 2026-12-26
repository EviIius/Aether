"""Finds files whose names differ only in capital letters.

A Mac takes those for one. For what's imported as "./Tools" it finds tools.ts before Tools.tsx, so
names are compared without their endings, and folders with files.
"""

import subprocess
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]


def alike(names: Iterable[str]) -> list[list[str]]:
    """The groups of names that a Mac can't tell apart."""
    found: dict[str, set[str]] = defaultdict(set)
    for name in names:
        path = PurePosixPath(name)
        for one in (path.with_suffix(""), *path.parents):
            found[str(one).lower()].add(str(one))
    return sorted(sorted(some) for some in found.values() if len(some) > 1)


def main() -> None:
    listed = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    groups = alike(name for name in listed if (ROOT / name).exists())
    for some in groups:
        print("a Mac can't tell these apart:", ", ".join(some))
    if groups:
        raise SystemExit(1)
    print(f"check_names: {len(listed)} files, all told apart on a Mac")


if __name__ == "__main__":
    main()
