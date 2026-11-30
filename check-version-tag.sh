#!/usr/bin/env bash
# `make release-check`: the tag must agree with the version the project
# declares. A release tag vX.Y.Z is checked against [project].version in
# pyproject.toml. Fails when they disagree, so a tag is never published
# against a stale version.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$HERE/lib/util.sh"
ROOT="$(ci_repo_root)"
PY="$(ci_python)" || exit 2

TAG="${1:-$(git -C "$ROOT" describe --tags --exact-match 2>/dev/null || true)}"
[ -n "$TAG" ] || ci_die "no tag given and HEAD is not tagged"
VERSION="${TAG#v}"
MANIFEST="$ROOT/pyproject.toml"
[ -f "$MANIFEST" ] || ci_die "no pyproject.toml at $ROOT"

DECLARED="$("$PY" - "$MANIFEST" <<'PY'
import sys
import tomllib

with open(sys.argv[1], "rb") as handle:
    data = tomllib.load(handle)
print((data.get("project") or {}).get("version", ""))
PY
)"

if [ "$DECLARED" != "$VERSION" ]; then
    printf 'release-check: tag %s (version %s) does not match declared version %s in %s\n' \
        "$TAG" "$VERSION" "${DECLARED:-?}" "$MANIFEST" >&2
    exit 1
fi
printf 'release-check: %s matches declared version %s\n' "$TAG" "$DECLARED"
