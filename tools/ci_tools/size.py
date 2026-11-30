"""The size report: significant lines, large modules, and copy-paste runs.

A number is information, not a verdict. Nothing here fails a run.
"""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

from . import files as f
from .config import Config


def significant(path: Path, skip: list[re.Pattern[str]]) -> int:
    """Count lines that carry a decision: not blank, not boilerplate."""
    total = 0
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return 0
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if any(regex.search(stripped) for regex in skip):
            continue
        total += 1
    return total


def report(root: Path, cfg: Config) -> int:
    """Print the size report for the configured directories."""
    patterns = []
    for pattern in cfg.size.skip:
        try:
            patterns.append(re.compile(pattern))
        except re.error:
            continue
    sizes: dict[str, int] = {}
    for rel in f.tracked(root):
        if not rel.endswith(".py"):
            continue
        if not any(
            directory in ("", ".") or rel == directory or rel.startswith(directory + "/")
            for directory in cfg.size.directories
        ):
            continue
        if f.classify(rel, cfg) in (None, "tooling", "vendor"):
            # The report is about the project's code; the suite itself and
            # anything vendored have their own size, nobody's decision.
            continue
        sizes[rel] = significant(root / rel, patterns)
    print("size report (significant lines, report-only)")
    print("  files: %d   significant lines: %d" % (len(sizes), sum(sizes.values())))
    print()
    print("large modules (>= %d significant lines):" % cfg.size.large)
    large = sorted(
        ((count, rel) for rel, count in sizes.items() if count >= cfg.size.large),
        reverse=True,
    )
    if large:
        for count, rel in large[: cfg.size.shown]:
            print("  %6d  %s" % (count, rel))
    else:
        print("  none")
    print()
    print("shared runs (>= %d consecutive lines in two files):" % cfg.size.window)
    window = max(2, cfg.size.window)
    runs: dict[str, list[str]] = defaultdict(list)
    for rel in sizes:
        try:
            text = (root / rel).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        lines = text.splitlines()
        for start in range(max(0, len(lines) - window + 1)):
            chunk = lines[start : start + window]
            if any(not line.strip() for line in chunk):
                continue
            key = "\n".join(chunk)
            if rel not in runs[key]:
                runs[key].append(rel)
    shared = sorted(
        ((len(names), key) for key, names in runs.items() if len(names) > 1),
        reverse=True,
    )
    if not shared:
        print("  none")
        return 0
    printed = 0
    seen: set[tuple[str, str]] = set()
    for _count, key in shared:
        names = runs[key]
        pairs = []
        for index, first in enumerate(names):
            for second in names[index + 1 :]:
                pair = tuple(sorted((first, second)))
                if pair not in seen:
                    seen.add(pair)
                    pairs.append(pair)
        for first, second in pairs:
            print("  %s <-> %s  (%d+ lines)" % (first, second, window))
            printed += 1
            if printed >= cfg.size.shown:
                return 0
    return 0
