#!/usr/bin/env bash
# ruff target-version matches the configured Python version.
set -euo pipefail
if [ "${1:-}" = "--meta" ]; then
    printf 'target-version\tglobal\tmain business\truff target-version matches the configured Python version\n'
    exit 0
fi
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SUITE="$(cd "$HERE/.." && pwd)"
TOOLS="${CI_PYTHON:-python3}"
ROOT="."
FILES=()
while [ $# -gt 0 ]; do
    case "$1" in
        --tools) TOOLS="$2"; shift 2 ;;
        --root) ROOT="$2"; shift 2 ;;
        --suite) SUITE="$2"; shift 2 ;;
        *) FILES+=("$1"); shift ;;
    esac
done
export PYTHONPATH="$SUITE/tools${PYTHONPATH:+:$PYTHONPATH}"
exec "$TOOLS" -m ci_tools check target-version --root "$ROOT" --suite "$SUITE" \
    ${FILES[@]+"${FILES[@]}"}
