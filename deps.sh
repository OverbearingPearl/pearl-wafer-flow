#!/usr/bin/env bash
# Install the external tools the suite shells out to. Network is touched here,
# once; afterwards the suite runs offline. Every install is idempotent -- an
# already-present tool is left alone.
#
#   ruff              lint (make lint)
#   pytest            test gate (make test)
#   pytest-cov        coverage report (make coverage)
#   pytest-benchmark  perf report and budgets (make perf)
#   build             source archive and wheel (make dist)
#   pre-commit        the hooks (make hooks)
#
# Usage: ci/deps.sh [--check]   --check only reports what is missing.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$HERE/lib/util.sh"
PY="$(ci_python)" || exit 2

CHECK=0
[ "${1:-}" = "--check" ] && CHECK=1

rc=0

need_module() {
    local module="$1" package="$2"
    if "$PY" -c "import $module" >/dev/null 2>&1; then
        printf '  ok      %s\n' "$package"
        return 0
    fi
    if [ "$CHECK" = "1" ]; then
        printf '  missing %s  (%s -m pip install %s)\n' "$package" "$PY" "$package"
        return 1
    fi
    printf '  install %s ...\n' "$package"
    "$PY" -m pip install --upgrade "$package"
}

need_binary() {
    local binary="$1" package="$2"
    if ci_have "$binary"; then
        printf '  ok      %s\n' "$binary"
        return 0
    fi
    if [ "$CHECK" = "1" ]; then
        printf '  missing %s  (%s -m pip install %s)\n' "$binary" "$PY" "$package"
        return 1
    fi
    printf '  install %s ...\n' "$package"
    "$PY" -m pip install --upgrade "$package"
}

printf 'external tools (interpreter: %s):\n' "$PY"
need_binary ruff ruff || rc=1
need_binary pytest pytest || rc=1
need_module pytest_cov pytest-cov || rc=1
need_module pytest_benchmark pytest-benchmark || rc=1
need_module build build || rc=1
need_binary pre-commit pre-commit || rc=1

printf 'ci-tools:\n'
if [ -f "$HERE/tools/ci_tools/__main__.py" ]; then
    printf '  ok      ci_tools (pure Python, no build step)\n'
else
    printf '  missing ci_tools\n'
    rc=1
fi

exit "$rc"
