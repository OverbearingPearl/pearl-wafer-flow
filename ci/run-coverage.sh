#!/usr/bin/env bash
# `make coverage`: a report, never a gate. pytest-cov is the tool; without it
# the script says how to get it and exits zero. Instrumentation can make a
# timing-sensitive suite red for a reason that is not a fault, so the test
# gate owns correctness and this file owns the number.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$HERE/lib/util.sh"
ROOT="$(ci_repo_root)"
PY="$(ci_python)" || exit 2
ci_tools_env "$HERE"

if ! "$PY" -c 'import pytest_cov' >/dev/null 2>&1; then
    printf 'coverage: pytest-cov is not installed.\n'
    printf '  install: %s -m pip install pytest-cov  (or: ci/deps.sh)\n' "$PY"
    exit 0
fi

TEST_DIR="$("$PY" -m ci_tools config get --root "$ROOT" --suite "$HERE" test-dir)"
DIRS="$("$PY" -m ci_tools config get --root "$ROOT" --suite "$HERE" coverage-dirs)"
if [ -z "$DIRS" ]; then
    # Unconfigured, the project's own package is what a number is worth
    # having about; tests instrumenting themselves is a number nobody reads.
    DIRS="$("$PY" -m ci_tools config get --root "$ROOT" --suite "$HERE" main-package)"
fi
[ -n "$DIRS" ] || DIRS="$("$PY" -m ci_tools config get --root "$ROOT" --suite "$HERE" src-dir)"

ARGS=(--cov-report=term-missing)
for dir in $DIRS; do
    ARGS+=("--cov=$ROOT/$dir")
done

set +e
"$PY" -m pytest "$ROOT/$TEST_DIR" --continue-on-collection-errors "${ARGS[@]}"
status=$?
set -e
if [ "$status" -ne 0 ]; then
    printf 'coverage: the test run exited %d; the numbers above may be partial.\n' \
        "$status" >&2
fi
exit 0
