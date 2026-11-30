#!/usr/bin/env bash
# The resolved configuration as CI_* shell assignments, for the workflow
# steps that need one value before the suite can run (the Python floor).
set -eu
here=$(cd "$(dirname "$0")" && pwd)
root=$(git rev-parse --show-toplevel 2>/dev/null || printf '%s' "$here/..")
py=${CI_PYTHON:-python3}
export PYTHONPATH="$here/tools${PYTHONPATH:+:$PYTHONPATH}"
exec "$py" -m ci_tools config env --root "$root" --suite "$here"
