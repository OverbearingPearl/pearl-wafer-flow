"""Fixtures the suite's own tests build repositories with.

Every test asks for a repository it describes in full: the files, the policy,
and nothing else. A temporary git repository is the smallest thing that looks
like a project to the suite, since discovery reads `git ls-files`.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

SUITE = Path(__file__).resolve().parents[1]


def write(root: Path, files: dict[str, str]) -> None:
    """Write each path with the given text, creating directories."""
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def init(root: Path) -> Path:
    """Make a directory a git repository; discovery needs nothing else."""
    root.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=str(root), check=True)
    return root


@pytest.fixture
def repo(tmp_path: Path):
    """A factory: repo({path: text}, config="...") -> project root."""

    def make(files: dict[str, str], config: str = "") -> Path:
        root = init(tmp_path / "project")
        write(root, files)
        if config:
            write(root, {"config/ci.toml": config})
        subprocess.run(["git", "add", "-A"], cwd=str(root), check=True)
        return root

    return make
