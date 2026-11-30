# ci-python manual

Everything the README only summarises, in the order someone meets it: how the
suite gets into a project, what bootstrap touches, what each configuration key
means, what each check actually asks, and what to do when one of them is wrong
in a specific project.

The manual describes the suite as it behaves, not as it was meant to behave.
Where a rule has an exception, the exception is stated with the reason for it.

## Contents

1. [Installing the suite](#installing-the-suite)
2. [What bootstrap writes](#what-bootstrap-writes)
3. [Layout](#layout)
4. [Configuration](#configuration)
5. [Classes and profiles](#classes-and-profiles)
6. [The checks](#the-checks)
7. [Commands and scripts](#commands-and-scripts)
8. [Git hooks](#git-hooks)
9. [Continuous integration](#continuous-integration)
10. [Releases](#releases)
11. [Adding a check](#adding-a-check)
12. [Troubleshooting](#troubleshooting)

## Installing the suite

The suite is a subtree, not a dependency and not a package:

```sh
git subtree add --prefix=ci https://github.com/OverbearingPearl/ci-python.git main --squash
sh ci/bootstrap.sh
```

`git subtree pull --prefix=ci https://github.com/OverbearingPearl/ci-python.git main --squash`
takes later versions. A subtree keeps the suite's history separate from the
project's, so a project reading its own `git log` never sees the suite's
commits, and a project that stops tracking the suite keeps working: the code
is in the tree, not in a registry.

`bootstrap.sh` is idempotent. It writes what the project does not have, keeps
what the project owns, and prints one line per file saying which it did. It
takes `--force` for the few files where replacing is the intended meaning (the
hook configuration, `.github/`, and the report), and refuses to replace a file
with uncommitted changes even then: a project that would lose work to a
bootstrap is better off getting an error.

Python 3.11 or newer is required wherever the suite runs. That is not a
project constraint; it is the suite's own, because reading `pyproject.toml`
needs `tomllib`. A project may declare any floor at or above it — one below it
fails `requires-python`, on the reasoning that the suite cannot honestly test
an interpreter it cannot run on.

## What bootstrap writes

| path | owner | replaced by bootstrap |
| --- | --- | --- |
| `Makefile` | project | no (only when absent) |
| `config/ci.toml` | project | never |
| `.pre-commit-config.yaml` | project | `--force` |
| `.pi/ai-git-commit.json` | project | never |
| `.gitattributes` | project | no (only when absent) |
| `.gitignore` | project | no (only when absent) |
| `.github/` | project | `--force` |

The `Makefile` is the project's from the moment it exists: bootstrap writes it
once, and a project that adds its own targets keeps them. `config/ci.toml`
starts out fully commented, so taking a default back means deleting a key, not
remembering what it was.

`bootstrap.sh` finishes by running `make lint` and reporting what it found.
On a project that has never been linted this is a long list, and the script
says so before printing it: findings at this point are the suite doing its job,
not a failed install.

## Layout

```
ci/
  bootstrap.sh          write the project-side files
  config.toml           suite defaults, generic by policy
  config-export.sh      resolved configuration as CI_* assignments
  deps.sh               install the tools the suite shells out to
  run-checks.sh         the lint gate
  run-tests.sh          pytest
  run-coverage.sh       the coverage report
  run-perf.sh           benchmarks, and the budget gate
  run-size.sh           the size report
  test-shards.sh        the test matrix, as JSON
  build-dist.sh         wheel and sdist
  check-version-tag.sh  tag against pyproject version
  check-commit-message.sh  the message rules, run from the hook
  checks/NN-name.sh     one check per file
  lib/                  shell glue, shared by every script
  tools/ci_tools/       the standard-library helper the scripts call
  templates/            what bootstrap copies, with placeholders resolved
  tests/                the suite's own tests
```

Nothing in `ci/` is generated. The check wrappers are a dozen lines each and
are meant to be read; the helper is one package, not a build artifact.

## Configuration

`ci/config.toml` holds the defaults; `config/ci.toml` in the project holds the
overrides. The project file is deep-merged over the suite's, so a table in the
project file extends the default table rather than replacing it. Every key is
optional.

| key | default | what it decides |
| --- | --- | --- |
| `py-version` | `"3.11"` | the interpreter the suite targets; `requires-python` and `target-version` are judged against it |
| `src-dir` | `"."` | where packages live: `"."` for a flat layout, `"src"` for a src layout |
| `test-dir` | `"tests"` | where pytest is pointed, and where a test module is allowed to live |
| `tooling-dir` | `"ci"` | the suite's own directory, and the class prefix for scripts |
| `vendor-dir` | `"vendor"` | third-party code: exempt from style, sealed off from the project's imports |
| `comment-width` | taken from `[tool.ruff] line-length`, else 88 | how wide a `#` comment may be |
| `package-prefix` | `""` | the prefix every top-level package must carry; empty disables the check |
| `main-package` | `""` | the package whose direct modules are the entry surface |
| `[layers] order` | `[]` | layer names, bottom-up; empty disables `layer-order` |
| `[layers.members]` | `{}` | layer name → dotted package paths |
| `[layers.may-import]` | `{}` | layer name → the layers it may import, overriding the prefix rule |
| `[profiles.*]` | see below | class → what reaches it |
| `[[banned]]` | `[]` | `pattern` (a regex) and `suggestion` |
| `[size]` | `"."`, window 4, large 300, shown 20 | what the size report measures |
| `[coverage] directories` | `[]` | what `make coverage` instruments; empty means the main package, else `src-dir` |
| `[perf."node"]` | `{}` | pytest-benchmark node → `max` / `min` in nanoseconds |

`comment-width` is read from the project's own ruff configuration when the
project sets `line-length`, because a project that raised ruff's limit did so
on purpose and stating the number twice invites the two from drifting apart.

`ci/config-export.sh` prints the resolved values as shell assignments
(`CI_PY_VERSION='3.11'` …), which is how CI installs the right interpreter
before the suite can run.

The suite's own `py-version` is not overridable by a project: a project file
that sets it is rejected by `policy`, because a project cannot lower the floor
of the tool that judges it.

## Classes and profiles

Every tracked file gets a class, decided by its path and never by its
contents:

| class | what it means | how a path gets it |
| --- | --- | --- |
| `main` | the entry surface | a `.py` file directly inside `main-package` |
| `business` | the code that is the project | any other `.py` under the source root |
| `test` | tests | `conftest.py`, `test_*.py`, `*_test.py`, anything under a `tests/` or `test/` segment |
| `tooling` | scripts that serve the project | a root-level `.py`, or anything under `tooling-dir` or `tools/` |
| `vendor` | third-party code | anything under `vendor-dir` |

The profile says what reaches a class:

| class | may import | module docstring |
| --- | --- | --- |
| `main` | `main`, `business` | required |
| `business` | `business` | required |
| `test` | `main`, `business`, `test`, `vendor` | optional (a comment may open the file) |
| `tooling` | `tooling` | optional |
| `vendor` | `vendor` | optional |

`main` may import `business` because the entry surface is above the code, not
beside it; `business` may not import `main` because that would make the entry
surface a dependency. `tooling` is sealed: a build script that imports the
project is coupled to the project's internals, and the next refactor breaks a
script nobody was thinking about.

`ci/run-checks.sh --explain src/app/cli.py` prints the class of one file, the
profile it gets, and the imports it is allowed to make — the fastest way to
settle "why is this file being judged like that".

## The checks

The checks run in filename order. Each writes `file:line: [check] message`
records, and `run-checks.sh` fails iff there is at least one `ERROR`; `WARN`
records are printed and counted but do not fail the pass. A check that cannot
run at all (no `ruff`, no `git`) says so and exits 2, which is different from
a failure and is reported differently.

### 00 `docstring`

Every public class, method and function has a docstring, read from the AST
rather than by grepping. Public means the name does not start with `_`, which
exempts the dunder protocol methods (`__init__`, `__repr__`) along with the
private helpers. In a test module, `test_*` functions and the methods of a test
double are exempt as well: a test's name is the sentence, and a fake's methods
are named after the interface they fake. The class itself still says what it
is.

### 01 `ruff`

`ruff check --output-format=json` over the whole project, with the project's
own `pyproject.toml` or `ruff.toml`: the suite does not carry an opinion about
rules, only the requirement that a project has one. Every diagnostic is an
error. A missing `ruff` is an error naming `ci/deps.sh`, not a silent pass —
a lint gate that skips itself when its tool is absent is a gate that
eventually always skips itself.

### 02 `build`

Every tracked `.py` file outside `vendor/` is compiled in process with
`compile()`. This is what catches a syntax error in a file no test imports,
which is exactly the file that reaches the user. Duplicating ruff's job here
is deliberate: `ruff` may be pinned to an older parser than the interpreter
running the tests.

### 03 `blank-lines`

No file starts with a blank line, and no file has three consecutive blank
lines. Both are things nobody writes on purpose and nobody notices in review.

### 04 `module-docstring`

A module in a class whose profile requires one opens with a docstring; where
the profile leaves it optional, a leading `#` comment satisfies it, because a
script's first line is often the invocation. Empty `__init__.py` files are
exempt: they are markers, and a marker has nothing to say.

### 05 `comment-width`

`#` comments fit `comment-width` columns. A comment containing a URL is
exempt: a link that wraps is a link that no longer works.

### 06 `banned-construct`

Each `[[banned]]` pattern is a Python regex searched over every line of Python
outside `vendor/`. A match is an error carrying the configured `suggestion`,
so the finding tells the reader what to write instead. This is the mechanism
for the rules a project has and the suite cannot know: `print` in a library, a
subprocess without `check=True`, a `datetime.utcnow`.

### 07 `meta-info`

`pyproject.toml`'s `[project]` table carries `name`, `version`,
`description`, `requires-python`, and either `license` or `license-files`. A
`pyproject.toml` with no `[project]` table at all is ignored: a project that
has not adopted the standard metadata has not made a claim to be wrong about.

### 08 `module-name`

A module's filename is `[a-z_][a-z0-9_]*.py`. Import names are identifiers,
and a filename that is not one forces an import system workaround.

### 09 `package-prefix`

When `package-prefix` is set, every top-level package in the tracked tree is
named exactly it. This is what keeps an installed distribution from colliding
with another one; a project that sets the key has decided its name, and this
is where that decision is enforced.

### 10 `naming`

A class is CamelCase and a function is snake_case, read from the AST. Names
that are all-caps are left alone: a module-level constant is its own
convention.

### 11 `test-suffix`

A test module may not live inside the package that ships. Shipping a test
module means the wheel carries code that imports `pytest`, and the first user
who runs `import app.test_thing` in production finds out. Everything under the
test directory is fine; anywhere else, the class says `test` and this check
says where it belongs.

### 12 `dependency-direction`

An import of first-party code must land in a class the importer's profile
admits. Resolution is first-party by module index, so `import yaml` is nobody's
business and `from app.core import engine` is this check's. Absolute imports
are taken as written; relative ones (`from . import x`, `from ..core import y`)
are resolved against the importer's package first, so `from . import x` inside
`app/core/engine.py` means `app.core`.

The main package's own `__init__.py` is the one exception on the importing
side: it is the package's face (a version string, re-exports), not the entry
point, so `from app import __version__` is not a business module reaching into
the command line. The modules beside it — `cli.py`, `__main__.py`, anything
else directly under the main package — stay off limits, which is the import
that actually hurts.

### 13 `requires-python`

The lower bound of `[project] requires-python` is at least the suite's
`py-version`, and a specifier that is not a simple lower bound is reported
rather than silently accepted. The floor is a promise to users; the suite will
not let a project promise an interpreter the suite cannot run on.

### 14 `target-version`

`[tool.ruff] target-version` equals `py-version` spelled the way ruff spells it
(`py311`). Two places naming the interpreter is one place too many to let
disagree.

### 15 `text-hygiene`

Every tracked text file ends with exactly one newline, uses LF, and has no
trailing whitespace. A tab is a warning in Python and nothing elsewhere, since
a `Makefile` needs its tabs. Binary files are skipped by looking for a NUL byte
in the first block, not by trusting an extension list.

### 16 `policy`

The configuration is checked against itself and against the tree: every class
has a profile, every `may-import` name is a real class, every layer names a
layer in `order`, every layer member is a package that exists, every banned
pattern compiles, `py-version` parses, and a project may not override the
suite's floor. Configuration errors are the ones that otherwise show up as
mysterious silence.

### 17 `project-neutral`

The suite may not name the project it serves. Every occurrence of the
project's `package-prefix` inside `ci/`'s own Python and TOML — outside the
templates, which exist to show the placeholder — is an error. This is what
makes the suite a suite: the same tree serves the next project.

### 18 `doc-links`

A relative Markdown link resolves to a file that exists, and a `#anchor`
resolves to a heading in the target file, slugged the way GitHub slugs it.
Links to URLs and to `mailto:` addresses are not this check's business.

### 19 `docstring-name`

A module's docstring starts with the module's own dotted name followed by a
dash-separated summary (`app.core.engine --- what it does`), matching the stem
and, for `__init__.py`, the directory. A docstring that names the wrong module
is a copy-paste that survived review.

### 20 `adr-format`

Every `docs/decisions/NNNN-*.md` outside `0000-` carries a title heading, a
`Date:`, and the sections `Status`, `Context`, `Options considered`, `Decision`
and `Consequences`, plus one `Cost:` line. The cost line is the part people
skip; a decision record without a stated cost reads as an advertisement.

### 21 `layer-order`

With `[layers] order` declared, every `main`/`business` package appears in a
layer, and a package may import only packages in its own layer or one earlier
in `order`. The `main` package is exempt: it is the entry surface, above the
stack rather than part of it. A declared member covers the packages beneath it: declaring `app.ui` also places
`app.ui.sections`, since a subpackage is part of the thing that was placed.
An explicit `[layers.may-import]` entry replaces
the prefix rule for that layer, which is how a project expresses "the
persistence layer may import the domain layer, and this one exception is
deliberate".

### 22 `stub-orphans`

`raise NotImplementedError` does not survive in `main` or `business` code. In
an abstract base method that is what `abc.abstractmethod` is for; anywhere
else it is a stub that shipped.

## Commands and scripts

All of these run from the repository root and work the same whether invoked as
`ci/run-checks.sh` or through `make`.

| command | what it does | exit status |
| --- | --- | --- |
| `make lint` | the checks | 1 on any error |
| `make test` | pytest over `test-dir`, honouring `CI_TEST_PATHS` and `CI_TEST_ONLY` | pytest's |
| `make coverage` | pytest with `--cov` per configured directory | always 0, by design |
| `make perf` | pytest with `--benchmark-json`, then print the mean per benchmark | pytest's |
| `make perf-check` | the same, then compare against `[perf]` budgets | 1 over budget |
| `make size` | significant lines, large modules, duplicate windows | 0 |
| `make dist` | `python -m build` | build's, or 0 with a hint when `build` is absent |
| `make release-check` | `check-version-tag.sh` and a clean tree | 1 when they disagree |
| `make hooks` | install the git hooks | 0 |

Useful direct invocations:

```sh
ci/run-checks.sh --list            # the check table
ci/run-checks.sh --files           # every tracked file and its class
ci/run-checks.sh --explain FILE    # one file's class, profile and allowance
ci/run-checks.sh                   # the lint pass
ci/config-export.sh                # resolved configuration as CI_* values
ci/test-shards.sh                  # the test matrix as JSON
ci/check-commit-message.sh FILE    # the message rules
```

`run-checks.sh` and `run-perf.sh` write a GitHub annotation for every finding,
so a pull request shows them inline rather than only in a log.

`test-shards.sh` groups the test modules into shards of `CI_TEST_SHARD_SIZE`
files (default: two files per shard, so a small suite is two jobs rather than
one per module), so the Windows job can be a matrix without maintaining a list
of halves by hand. It prints the JSON GitHub wants
(`{"shard": [{"name": …, "paths": …}]}`), so the workflow does not need `jq`
and the answer is the same locally as in CI.

Without `CI_PYTHON` the scripts use `./.venv/bin/python` when the repository has
one, and `python3` otherwise: an unactivated virtualenv is the normal state of a
uv-managed project, and a git hook does not inherit the shell you activated it
in. A workflow sets `CI_PYTHON` explicitly, so the fallback never decides which
interpreter CI tests.

`deps.sh` installs `ruff`, `pytest`, `pytest-cov`, `pytest-benchmark`, `build`
and `pre-commit` into the current interpreter, or reports what is missing with
`--check`. It is the only place the tool versions live, and it installs into
whatever interpreter is active rather than creating its own: the suite judges
the environment the project runs in.

## Git hooks

`make hooks` installs three hooks through `pre-commit`, so the tool the
project may already use is the only one that has to know about hook stages:

- `pre-commit` runs `make lint`. Lint is fast enough to be the price of a
  commit, and it is the pass most likely to catch what was just written.
- `commit-msg` runs `check-commit-message.sh`, which reads `.pi/ai-git-commit.json`
  when the project has one and otherwise enforces the suite's default: a
  subject line under 72 characters, an imperative mood, and no trailing period.
- `pre-push` runs `make test`. A push is the point where a rough commit stops
  being local, and the tests are the part that is too slow for every commit.

`bootstrap.sh` writes `.pre-commit-config.yaml` with those three hooks as
`repo: local` entries calling `make` and `ci/`, and installs them when
`pre-commit` is on PATH (`deps.sh` installs it). A project that already had the
file keeps it: bootstrap says so and sets nothing, and `--force` replaces it.
A project that already had its own `.git/hooks` keeps those too, and gets no
config either.

## Continuous integration

`.github/workflows/ci.yml` runs, on every push and pull request:

- `lint` on Ubuntu, macOS and Windows. Windows is there because path handling
  and case-insensitive filesystems are where a Python project quietly differs;
  running the lint pass there finds it without spending test time.
- `test` on Ubuntu and macOS.
- `floor` lints on the interpreter named by `py-version`, installed
  explicitly. A project's floor goes stale silently otherwise; testing on the
  floor is the only way it fails loudly.
- `test-shards`, which turns `ci/test-shards.sh` into a matrix, then
  `test-windows`, which is that matrix run on Windows. Sharding exists for
  exactly this: Windows runners are the slow ones, and splitting the test
  modules across them costs one line instead of a hand-maintained list.
- `coverage`, `perf` and `size` as reports. They run, they publish the number,
  and they do not decide whether the branch is good.

`perf.yml` runs nightly: the benchmarks against `[perf]` budgets, and the size
report as a comment. `release.yml` runs on a `v*` tag and builds the artifacts
on all three platforms, because a wheel is only as portable as the platform it
was built on.

Every job's last step is `notify-failure`, which writes a summary line and
mails when the SMTP secrets are set. A failed notification never fails a build.

## Releases

```sh
make release-check        # version, tag and tree must agree
git tag -a v1.2.3 -m "v1.2.3"
git push origin v1.2.3
```

The tag starts `release.yml`, which builds `dist/*` on Ubuntu, macOS and
Windows, renames each file to `<name>-<tag>-<target><ext>`, and attaches them
to the GitHub release. `check-version-tag.sh` reads the version from
`pyproject.toml` with `tomllib` and refuses a tag that disagrees with it: a tag
and a metadata version that differ is a wheel nobody can install, published
under a name nobody can find.

`make dist` alone is enough for a local check: it writes `dist/` and prints
what it built.

## Adding a check

A check is one file in `ci/checks/`, named `NN-name.sh` so the order is the
filename order. Two things are needed: the same sentence in four places (the
`--meta` row, the description in `checks.py`, this manual), and a name that
matches the `CHECKS` table. The wrapper is the same for every check:

```sh
#!/usr/bin/env bash
# <one sentence: what a finding means, and what to do about it>
set -euo pipefail
if [ "${1:-}" = "--meta" ]; then
    printf 'name-here\tfile\tmain business test tooling\tthe sentence\n'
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
exec "$TOOLS" -m ci_tools check name-here --root "$ROOT" --suite "$SUITE" \
    ${FILES[@]+"${FILES[@]}"}
```

The `--meta` line is `name`, tab, `scope` (`file` or `global`), tab, the
classes it runs on, tab, the sentence. `--list` reads it and so does
`run-checks.sh`, which is why the fields cannot drift between the wrapper and
the table. The check function itself goes in `checks.py` with the same name
spelled with underscores, and the registry exports `CHECKS` already.

The scope is `file` (the shell passes the files the class admits) or `global`
(the check reads the tree itself and gets no file list). The implementation
goes in `tools/ci_tools/checks.py` as a function returning `Finding` records,
registered in `CHECKS`; the helper's contract is that findings are printed as
TSV and the shell owns the exit status.

Add a test in `ci/tests/test_checks.py` in the same commit: one repository
that breaks the rule, one that does not. The check's value is the second one —
a rule that fires on correct code is worse than no rule.

The suite's own `tests/` run against the suite, not against the project, and
`ci/tests/test_config_and_files.py` covers classification and configuration
merging. `ci/deps.sh && python3 -m pytest ci/tests` runs them; they are not
part of the project's pass, since the project does not own them.

## Troubleshooting

**"the suite needs Python 3.11 or newer"** — the interpreter on `PATH` is too
old. Set `CI_PYTHON` to a newer one, or activate the project's virtualenv:
`ci_python` honours it and the error names it.

**"ruff is not installed"** — the suite looks beside the running interpreter
first (`sys.executable`'s directory), then on `PATH`, so an activated venv is
enough. `ci/deps.sh` installs into the active interpreter.

**A check fires on code that is deliberate.** Fix the check's configuration
first: `banned-construct` and `layers` exist to be configured. If the rule is
wrong for every project, the check is wrong, not the project. The report from
`--explain` says which class a file was given; most surprises are a file
classified by a directory name nobody expected (`tools/foo.py` is tooling even
when it is a helper the tests import).

**The pass is slow.** `git ls-files` and one interpreter start per check is the
design; 23 check scripts shell out 23 times. On a large tree, the cost is
dominated by `ruff` and the per-file AST walks, and the file list is passed to
each check rather than rediscovered.

**A check reports nothing and should.** Run the helper directly to see the
records the shell receives:

```sh
PYTHONPATH=ci/tools python3 -m ci_tools check naming --root . --suite ci
```

An empty result with a nonzero `$?` means the check crashed and the shell
turned the traceback into a single line on stderr.

**Bootstrap printed "kept" for a file the project wanted replaced.** That is
what `--force` is for, and the refusal is the default on purpose: bootstrap
cannot know whether a `Makefile` is stale or local work. A file with
uncommitted changes is refused even with `--force`; commit or stash it first.
