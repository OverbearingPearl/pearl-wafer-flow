#!/usr/bin/env bash
# `make test`: the test gate. pytest is the runner; a failure fails the run.
# CI_TEST_PATHS narrows a shard to a few test files, CI_TEST_ONLY narrows it
# to the stories matching a `-k` expression. Empty means the whole suite.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$HERE/lib/util.sh"
ROOT="$(ci_repo_root)"
PY="$(ci_python)" || exit 2
ci_tools_env "$HERE"

if ! "$PY" -c 'import pytest' >/dev/null 2>&1; then
    printf 'test: pytest is not installed.\n' >&2
    printf '  install: %s -m pip install pytest  (or: ci/deps.sh)\n' "$PY" >&2
    exit 2
fi

TEST_DIR="$("$PY" -m ci_tools config get --root "$ROOT" --suite "$HERE" test-dir)"

ARGS=()
if [ -n "${CI_TEST_PATHS:-}" ]; then
    # A shard names the files it owns, relative to the repository root.
    for path in $CI_TEST_PATHS; do
        ARGS+=("$ROOT/$path")
    done
else
    if [ ! -d "$ROOT/$TEST_DIR" ]; then
        # pytest would say "no such directory" and exit 4, which reads as a
        # broken command rather than as a missing setting.
        printf 'test: %s does not exist.\n' "$TEST_DIR" >&2
        printf '  test-dir names where the tests live: create it, or set it in\n' >&2
        printf '  config/ci.toml\n' >&2
        exit 4
    fi
    ARGS+=("$ROOT/$TEST_DIR")
fi

if [ -n "${CI_TEST_ONLY:-}" ]; then
    ARGS+=(-k "$CI_TEST_ONLY")
fi

# --continue-on-collection-errors: one unimportable module must not hide the
# stories in the others; its own failure is still a failure.
exec "$PY" -m pytest "${ARGS[@]}" --continue-on-collection-errors
