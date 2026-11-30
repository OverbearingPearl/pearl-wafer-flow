"""Discover the files a project owns and give each one a class.

A class says what a file is, decided by where it lives and never by what it
says. It is the unit every per-file check runs on, and the unit the import
rules reason about.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from .config import CLASSES, Config

SOURCE_SUFFIX = ".py"


def tracked(root: Path) -> list[str]:
    """Every tracked or untracked-but-not-ignored file, relative and sorted."""
    result = subprocess.run(
        ["git", "-C", str(root), "ls-files", "--cached", "--others",
         "--exclude-standard"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError("git ls-files failed: %s" % result.stderr.strip())
    names = {line for line in result.stdout.splitlines() if line}
    return sorted(name for name in names if (root / name).is_file())


def _parts(rel: str) -> list[str]:
    return rel.split("/")


def _under(parts: list[str], directory: str) -> bool:
    """Is a path under a directory, with "." meaning the repository root?"""
    if not directory or directory == ".":
        return True
    return parts[0] == directory.rstrip("/")


def _is_test(parts: list[str], cfg: Config) -> bool:
    name = parts[-1]
    if name == "conftest.py":
        return True
    if name.startswith("test_") or name.endswith("_test.py"):
        return True
    if any(piece in ("tests", "test") for piece in parts[:-1]):
        return True
    return _under(parts, cfg.test_dir) and len(parts) > 1


def classify(rel: str, cfg: Config) -> str | None:
    """The class of a repository-relative path, or None when unclassified."""
    parts = _parts(rel)
    if len(parts) > 1 and _under(parts, cfg.vendor_dir):
        return "vendor"
    if len(parts) > 1 and (parts[0] == cfg.tooling_dir or parts[0] == "tools"):
        return "tooling"
    name = parts[-1]
    if not name.endswith(SOURCE_SUFFIX):
        return None
    if _is_test(parts, cfg):
        return "test"
    if len(parts) == 1:
        return "tooling"
    inner = parts[1:] if cfg.src_dir not in ("", ".") and parts[0] == cfg.src_dir else parts
    if cfg.main_package and inner and inner[0] == cfg.main_package:
        if len(inner) == 2:
            return "main"
        return "business"
    return "business"


def discover(root: Path, cfg: Config) -> list[tuple[str, str]]:
    """Every classified file as (class, path), sorted by path."""
    found = []
    for rel in tracked(root):
        name = classify(rel, cfg)
        if name is not None:
            found.append((name, rel))
    return sorted(found, key=lambda item: item[1])


def files_of(root: Path, cfg: Config, classes: set[str] | None = None) -> list[str]:
    """Classified files, optionally narrowed to a set of classes."""
    return [
        rel
        for name, rel in discover(root, cfg)
        if classes is None or name in classes
    ]


def python_files(root: Path, cfg: Config) -> list[tuple[str, str]]:
    """Classified Python files as (class, path)."""
    return [(name, rel) for name, rel in discover(root, cfg)
            if rel.endswith(SOURCE_SUFFIX)]


def source_root(cfg: Config) -> str:
    """The directory that holds importable code, "" when it is the root."""
    return "" if cfg.src_dir in ("", ".") else cfg.src_dir.rstrip("/")


def module_name(rel: str, cfg: Config) -> str | None:
    """The dotted import path of a Python file, or None when unimportable."""
    if not rel.endswith(SOURCE_SUFFIX):
        return None
    pieces = _parts(rel)
    root = source_root(cfg)
    if root and pieces and pieces[0] == root:
        pieces = pieces[1:]
    if not pieces:
        return None
    pieces[-1] = pieces[-1][: -len(SOURCE_SUFFIX)]
    if pieces[-1] == "__init__":
        pieces = pieces[:-1]
    if not pieces:
        return None
    return ".".join(pieces)


def package_dirs(root: Path, cfg: Config) -> set[str]:
    """Repository-relative directories that are importable packages."""
    found: set[str] = set()
    for _name, rel in discover(root, cfg):
        if rel.endswith("/__init__.py"):
            found.add(rel[: -len("/__init__.py")])
    return found


def package_names(root: Path, cfg: Config) -> list[str]:
    """Top-level importable packages, as directory names."""
    root_dir = source_root(cfg)
    base = root if not root_dir else root / root_dir
    if not base.is_dir():
        return []
    names = []
    for entry in sorted(base.iterdir()):
        if entry.is_dir() and (entry / "__init__.py").is_file():
            names.append(entry.name)
    return names


def module_index(root: Path, cfg: Config) -> dict[str, str]:
    """Map every first-party dotted module name to its file."""
    index: dict[str, str] = {}
    for _name, rel in python_files(root, cfg):
        dotted = module_name(rel, cfg)
        if dotted is None:
            continue
        index[dotted] = rel
    return index


def unit_of(rel: str, directories: set[str], cfg: Config) -> str | None:
    """The package a file belongs to: the nearest directory with __init__.py.

    The name is dotted from the import root, so it can be written in a layer
    table: `src/app/core/engine.py` belongs to `app.core`, not
    `src.app.core`, because `src` is where imports start.
    """
    pieces = _parts(rel)
    root = source_root(cfg)
    for end in range(len(pieces) - 1, 0, -1):
        candidate = "/".join(pieces[:end])
        if candidate in directories:
            dotted = candidate.replace("/", ".")
            if root and dotted.startswith(root.replace("/", ".") + "."):
                dotted = dotted[len(root) + 1 :]
            return dotted
    return None


def cli(root: Path, cfg: Config, args: list[str]) -> int:
    """`files`: print classified files, optionally one class, optionally TSV."""
    want = None
    if "--class" in args:
        try:
            want = args[args.index("--class") + 1]
        except IndexError:
            raise SystemExit("files: --class needs a value") from None
        if want not in CLASSES:
            raise SystemExit("unknown class: %s" % want)
    tsv = "--tsv" in args
    found = discover(root, cfg)
    if want is not None:
        found = [(name, rel) for name, rel in found if name == want]
    if tsv:
        for name, rel in found:
            print("%s\t%s" % (name, rel))
        return 0
    if want is not None:
        for _name, rel in found:
            print(rel)
        return 0
    current = None
    count = 0
    for name, rel in found:
        if name != current:
            if current is not None:
                print()
            count = sum(1 for item in found if item[0] == name)
            print("%s (%d):" % (name, count))
            current = name
        print("  %s" % rel)
    return 0


def explain(root: Path, cfg: Config, rel: str) -> int:
    """`explain`: say what class a file is and what reaches it."""
    name = classify(rel, cfg)
    if name is None:
        print("%s: not a classified module" % rel)
        return 0
    profile = cfg.profile(name)
    print("%s: class %s" % (rel, name))
    if name not in cfg.profiles:
        print("  no profile (the policy check reports this)")
        return 0
    print("  may import: %s" % ", ".join(profile.may_import) if profile.may_import
          else "  may import: nothing")
    print("  module docstring: %s" % ("required" if profile.module_docstring
                                     else "optional"))
    return 0
