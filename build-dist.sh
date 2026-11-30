#!/usr/bin/env bash
# `make dist`: build a source archive and a wheel into dist/, using the
# project's declared build backend. Report what landed; never publish.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$HERE/lib/util.sh"
ROOT="$(ci_repo_root)"
PY="$(ci_python)" || exit 2
DIST="$ROOT/dist"
mkdir -p "$DIST"

if [ ! -f "$ROOT/pyproject.toml" ]; then
    printf 'dist: no pyproject.toml at the root; nothing to build.\n'
    exit 0
fi

if ! "$PY" -c 'import build' >/dev/null 2>&1; then
    printf 'dist: the `build` package is not installed.\n'
    printf '  install: %s -m pip install build  (or: ci/deps.sh)\n' "$PY"
    printf '  nothing was built; dist/ is unchanged.\n'
    exit 0
fi

(cd "$ROOT" && "$PY" -m build --outdir "$DIST")

printf 'dist artifacts:\n'
if ls -1 "$DIST" >/dev/null 2>&1; then
    ls -1 "$DIST" | sed 's/^/  /'
else
    printf '  (none)\n'
fi
