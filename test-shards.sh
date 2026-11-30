#!/usr/bin/env bash
# Print the test matrix a slow platform runs as separate jobs. The files come
# from the suite's own file discovery, so a test module added tomorrow is a
# shard tomorrow with nothing edited by hand.
#
# CI_TEST_SHARD_SIZE groups that many files into one job when a project has
# many small test modules and the cold starts would cost more than the
# parallelism buys. Output is one line for $GITHUB_OUTPUT:
#   shards={"shard":[{"name":"...","paths":"..."},...]}
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$HERE/lib/util.sh"
ROOT="$(ci_repo_root)"
PY="$(ci_python)" || exit 2
ci_tools_env "$HERE"

SIZE="${CI_TEST_SHARD_SIZE:-1}"
case "$SIZE" in
    ''|*[!0-9]*) ci_die "CI_TEST_SHARD_SIZE must be a number, got: $SIZE" ;;
esac
[ "$SIZE" -ge 1 ] || SIZE=1

"$PY" - "$ROOT" "$HERE" "$SIZE" <<'PY'
import json
import sys
from pathlib import Path

from ci_tools import files
from ci_tools.config import load

root, suite, size = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])
cfg = load(root, suite)
def is_module(rel: str) -> bool:
    """A file pytest collects: test_*.py or *_test.py, not conftest.py."""
    stem = rel.rsplit("/", 1)[-1][: -len(".py")]
    return stem.startswith("test_") or stem.endswith("_test")


names = [rel for name, rel in files.discover(root, cfg)
         if name == "test" and rel.endswith(".py") and is_module(rel)]
shards = []
for start in range(0, len(names), size):
    chunk = names[start : start + size]
    label = chunk[0]
    if len(chunk) > 1:
        label = "%s+%d" % (chunk[0], len(chunk) - 1)
    shards.append({"name": label, "paths": " ".join(chunk)})
if not shards:
    # No test module yet: one job still runs the suite, so the report says
    # "no tests collected" instead of the matrix silently turning into none.
    shards = [{"name": "all", "paths": ""}]
print("shards=%s" % json.dumps({"shard": shards}, separators=(",", ":")))
PY
