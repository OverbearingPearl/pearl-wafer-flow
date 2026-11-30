#!/usr/bin/env bash
# `make size`: what each module costs and repeats. A number, not a fault:
# this prints and never fails, and the directories and run length come from
# the [size] table of config/ci.toml when a project sets one.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$HERE/lib/util.sh"
ROOT="$(ci_repo_root)"
PY="$(ci_python)" || exit 2
ci_tools_env "$HERE"
exec "$PY" -m ci_tools size --root "$ROOT" --suite "$HERE"
