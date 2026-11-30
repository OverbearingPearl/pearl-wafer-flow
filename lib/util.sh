#!/usr/bin/env bash
# Shared shell helpers. Bash 3.2 compatible (macOS ships it): no associative
# arrays, no mapfile. Parsing-heavy work lives in tools/ci_tools; this file is
# only the glue every script sources.

# The suite directory: where these scripts live, regardless of the caller.
ci_suite_dir() {
    local src="${BASH_SOURCE[0]}"
    cd "$(dirname "$src")/.." && pwd
}

# The consumer repository root.
ci_repo_root() {
    git rev-parse --show-toplevel 2>/dev/null || pwd
}

# The Python interpreter, verified to be new enough for the suite (tomllib).
ci_python() {
    local py="${CI_PYTHON:-}"
    if [ -z "$py" ]; then
        # An unactivated virtualenv is the normal state of a uv project, and a
        # git hook runs with the shell's PATH rather than the developer's. Use
        # the repository's own environment when it has one; CI_PYTHON still
        # wins, which is how a workflow names its interpreter.
        if [ -x "$(ci_repo_root)/.venv/bin/python" ]; then
            py="$(ci_repo_root)/.venv/bin/python"
        else
            py=python3
        fi
    fi
    if ! command -v "$py" >/dev/null 2>&1; then
        printf 'ci: %s is not installed; set CI_PYTHON to an interpreter\n' "$py" >&2
        return 2
    fi
    if ! "$py" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'; then
        printf 'ci: the suite needs Python 3.11 or newer (%s is older)\n' "$py" >&2
        return 2
    fi
    printf '%s\n' "$py"
}

# Put the suite's tool package on the import path for one shell.
ci_tools_env() {
    local suite="$1"
    export PYTHONPATH="$suite/tools${PYTHONPATH:+:$PYTHONPATH}"
}

# A scratch directory cleaned on exit. Caller sets CI_TMP.
ci_mktemp() {
    CI_TMP="$(mktemp -d "${TMPDIR:-/tmp}/ci-python.XXXXXX")"
    trap 'rm -rf "$CI_TMP"' EXIT
}

# Print a fatal message and exit 2: the suite could not run, the code is not
# being judged.
ci_die() {
    printf 'ci: %s\n' "$*" >&2
    exit 2
}

# Is a command available?
ci_have() {
    command -v "$1" >/dev/null 2>&1
}
