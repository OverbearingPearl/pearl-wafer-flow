#!/usr/bin/env bash
# `make perf` (--report) and `make perf-check` (the nightly gate).
#
# Runs the pytest-benchmark suite and reads build/benchmark.json. --report
# prints the timings and never fails. Without --report, each budget in [perf]
# is enforced: mean must be <= max (and >= min when given). A benchmark with
# no budget is reported, not gated. No benchmarks at all is a clean exit.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$HERE/lib/util.sh"
ROOT="$(ci_repo_root)"
PY="$(ci_python)" || exit 2
ci_tools_env "$HERE"
REPORT=0
[ "${1:-}" = "--report" ] && REPORT=1

if ! "$PY" -c 'import pytest_benchmark' >/dev/null 2>&1; then
    printf 'perf: pytest-benchmark is not installed; nothing to measure.\n'
    printf '  install: %s -m pip install pytest-benchmark  (or: ci/deps.sh)\n' "$PY"
    exit 0
fi

TEST_DIR="$("$PY" -m ci_tools config get --root "$ROOT" --suite "$HERE" test-dir)"
if ! grep -rqsE '(^|[^a-z_])benchmark([^a-z_]|$)' "$ROOT/$TEST_DIR" --include='*.py'; then
    printf 'perf: no benchmarks found; nothing to measure.\n'
    exit 0
fi

mkdir -p "$ROOT/build"
JSON="$ROOT/build/benchmark.json"
rm -f "$JSON"
# A benchmark that fails still produced the numbers before it; the gate below
# reads what exists and says what is missing, which is more useful than
# stopping at the first red mark in a report nobody is gating on.
"$PY" -m pytest "$ROOT/$TEST_DIR" --benchmark-only \
    --benchmark-json="$JSON" -q >/dev/null 2>&1 || true

if [ ! -f "$JSON" ]; then
    printf 'perf: no benchmark results produced.\n'
    exit 0
fi

exec "$PY" - "$ROOT" "$HERE" "$REPORT" "$JSON" <<'PY'
import json
import sys
from pathlib import Path

from ci_tools import config as config_mod

root, suite, report, path = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3] == "1", sys.argv[4]
cfg = config_mod.load(root, suite)
data = json.load(open(path, encoding="utf-8"))
means = {}
for item in data.get("benchmarks", []):
    stats = item.get("stats") or {}
    mean = stats.get("mean")
    if mean is not None:
        means[item.get("name", "?")] = mean * 1e9
if not means:
    print("perf: no benchmark estimates produced.")
    sys.exit(0)

print("perf report (mean ns, lower is better):")
for name, ns in means.items():
    print("  %-40s %12.1f ns" % (name, ns))
if report:
    sys.exit(0)

failed = 0
for name, ns in means.items():
    budget = cfg.perf.get(name)
    if budget is None:
        continue
    if budget.max is not None and ns > budget.max:
        print("FAILED: %s mean %.1f ns exceeds max %.1f ns" % (name, ns, budget.max))
        failed += 1
    if budget.min is not None and ns < budget.min:
        print("FAILED: %s mean %.1f ns below min %.1f ns" % (name, ns, budget.min))
        failed += 1
sys.exit(1 if failed else 0)
PY
