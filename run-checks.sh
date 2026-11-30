#!/usr/bin/env bash
# The lint gate: discover checks/, run each over the files its class admits,
# print file:line: [check] message, and fail iff there is an ERROR record.
#
# usage: ci/run-checks.sh [--list | --files | --explain FILE | -h]
#   --list        the generated check table
#   --files       discovered files, grouped by class
#   --explain F   the class of one file and what reaches it
#   -h, --help    this text
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$HERE/lib/util.sh"
. "$HERE/lib/report.sh"
. "$HERE/lib/registry.sh"
ROOT="$(ci_repo_root)"

case "${1:-}" in
    --list) ci_registry_list "$HERE"; exit 0 ;;
    -h|--help) sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
esac

PY="$(ci_python)" || exit 2
ci_tools_env "$HERE"

case "${1:-}" in
    --files) exec "$PY" -m ci_tools files --root "$ROOT" --suite "$HERE" ;;
    --explain)
        [ $# -ge 2 ] || ci_die "--explain needs a file"
        exec "$PY" -m ci_tools explain --root "$ROOT" --suite "$HERE" "$2" ;;
esac

ci_mktemp
FINDINGS="$CI_TMP/findings.tsv"
: > "$FINDINGS"
for check in "$HERE"/checks/*.sh; do
    [ -e "$check" ] || continue
    ci_run_check "$check" "$PY" "$ROOT" "$HERE" >> "$FINDINGS"
done

ci_report_human < "$FINDINGS"
ci_report_github < "$FINDINGS"
if [ "${CI_ERRORS:-0}" -gt 0 ]; then
    printf 'FAILED: %d error(s), %d warning(s)\n' \
        "$CI_ERRORS" "${CI_WARNS:-0}" >&2
    exit 1
fi
printf 'OK: %d warning(s)\n' "${CI_WARNS:-0}"
