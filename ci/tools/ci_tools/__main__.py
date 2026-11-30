"""The parsing helper the shell scripts call.

Shell decides when a check runs and owns the exit status of a lint pass; this
program reads the project, renders the policy, and prints findings as TSV.
Usage: python3 -m ci_tools <config|files|explain|check|size> [options]
"""

from __future__ import annotations

import sys
from pathlib import Path

from . import config as config_mod
from . import files as files_mod
from . import findings
from . import size as size_mod
from .checks import CHECKS, Context

USAGE = """usage: ci-tools <command> [options]

  config get <key>        one resolved configuration value
  config env              resolved configuration as CI_* assignments
  files                   every classified file, grouped by class
  explain <file>          the class of one file and what reaches it
  check <name> [files]    run one check over the given files
  size                    the size report

Options: --root DIR (default .), --suite DIR (default ci)."""


def _split(argv: list[str], values: tuple[str, ...]) -> tuple[dict[str, str], list[str]]:
    """Split options that take a value from positional arguments."""
    options: dict[str, str] = {}
    rest: list[str] = []
    index = 0
    while index < len(argv):
        item = argv[index]
        if item in values:
            if index + 1 >= len(argv):
                raise SystemExit("ci-tools: %s needs a value" % item)
            options[item] = argv[index + 1]
            index += 2
            continue
        rest.append(item)
        index += 1
    return options, rest


def _rooted(options: dict[str, str]) -> tuple[Path, Path]:
    """The repository root and suite directory named by the options."""
    return (
        Path(options.get("--root", ".")).resolve(),
        Path(options.get("--suite", "ci")).resolve(),
    )


def run(argv: list[str]) -> int:
    """Dispatch one command; return the process exit status."""
    if not argv:
        print(USAGE, file=sys.stderr)
        return 2
    command = argv[0]
    options, rest = _split(argv[1:], ("--root", "--suite", "--class"))
    if command == "files":
        root, suite = _rooted(options)
        cfg = config_mod.load(root, suite)
        return files_mod.cli(root, cfg, argv[1:])
    if command == "explain":
        root, suite = _rooted(options)
        cfg = config_mod.load(root, suite)
        if not rest:
            print("ci-tools: explain needs a file", file=sys.stderr)
            return 2
        return files_mod.explain(root, cfg, rest[0])
    if command == "config":
        root, suite = _rooted(options)
        cfg = config_mod.load(root, suite)
        if not rest:
            print("ci-tools: config needs get or env", file=sys.stderr)
            return 2
        action = rest[0]
        if action == "env":
            print(config_mod.env(cfg))
            return 0
        if action == "get":
            if len(rest) < 2:
                print("ci-tools: config get needs a key", file=sys.stderr)
                return 2
            try:
                print(config_mod.get(cfg, rest[1]))
            except KeyError:
                print("ci-tools: no such key: %s" % rest[1], file=sys.stderr)
                return 1
            return 0
        print("ci-tools: unknown config action: %s" % action, file=sys.stderr)
        return 2
    if command == "check":
        root, suite = _rooted(options)
        cfg = config_mod.load(root, suite)
        if not rest:
            print("ci-tools: check needs a name", file=sys.stderr)
            return 2
        name = rest[0]
        if name not in CHECKS:
            print("ci-tools: unknown check: %s" % name, file=sys.stderr)
            return 2
        ctx = Context(root, cfg, rest[1:])
        findings.emit_all(CHECKS[name](ctx))
        return 0
    if command == "size":
        root, suite = _rooted(options)
        cfg = config_mod.load(root, suite)
        return size_mod.report(root, cfg)
    print("ci-tools: unknown subcommand: %s" % command, file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    """Entry point: turn an unexpected error into one readable line."""
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        return run(args)
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 - the shell wants one line, not a trace
        print("ci-tools: %s" % exc, file=sys.stderr)
        return 2

if __name__ == "__main__":
    sys.exit(main())
