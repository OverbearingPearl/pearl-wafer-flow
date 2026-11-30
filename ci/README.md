# ci-python

One lint pass, one test pass, one release procedure, for Python projects that
would otherwise each invent their own.

The suite lives in `ci/` inside the project it serves. It is a git subtree, so
a project copies it once, updates it with `git subtree pull`, and never merges
it by hand. Everything the project owns sits beside it: `config/ci.toml`, the
`Makefile`, the git hooks.

```sh
git subtree add --prefix=ci https://github.com/OverbearingPearl/ci-python.git main --squash
sh ci/bootstrap.sh
make lint
```

`bootstrap.sh` writes what the suite needs and refuses to overwrite anything
the project already owns. `make lint` then tells the truth about the project as
it stands; a project mid-flight will have findings, and that is the point of
running it before there is more code to fix.

Requires Python 3.11 or newer on the machine running the suite. The suite has
no dependencies of its own: the one helper it ships is standard library only,
and it runs straight from `ci/tools`, so there is nothing to build and nothing
to go stale.

## What it checks

Twenty-three checks, each one file in `ci/checks/`, each one thing a reviewer
would otherwise have to remember. `ci/run-checks.sh --list` prints the table.

| check | what it asks |
| --- | --- |
| `docstring` | every public class, method and function says what it is for |
| `ruff` | the project's own ruff configuration finds nothing |
| `build` | every Python file compiles |
| `blank-lines` | no leading blank line, no run of three |
| `module-docstring` | a module opens with its docstring where that class requires one |
| `comment-width` | comments fit the project's width |
| `banned-construct` | the patterns `config/ci.toml` bans do not appear |
| `meta-info` | `pyproject.toml` carries name, version, description, license, floor |
| `module-name` | module filenames are lowercase snake case |
| `package-prefix` | top-level packages carry the project's prefix |
| `naming` | classes are CamelCase, functions snake_case |
| `test-suffix` | test modules live outside the package that ships |
| `dependency-direction` | a module imports only from classes its class may import |
| `requires-python` | the declared floor is not below the suite's |
| `target-version` | ruff targets the interpreter the project runs on |
| `text-hygiene` | LF, final newline, no trailing space, no tabs in Python |
| `policy` | the configuration agrees with itself and with the tree |
| `project-neutral` | nothing in the suite names the project it serves |
| `doc-links` | relative links and anchors in Markdown resolve |
| `docstring-name` | a module docstring names the module it sits in |
| `adr-format` | decision records keep their sections and their cost |
| `layer-order` | imports follow the declared layer stack, bottom-up |
| `stub-orphans` | no `raise NotImplementedError` left in shipped code |

The classes are `main`, `business`, `test`, `tooling` and `vendor`. A file's
class decides which checks reach it and what it may import, and a project can
change either in `config/ci.toml`. `ci/run-checks.sh --explain src/app/cli.py`
says what the suite thinks a file is.

## What it runs

```sh
make lint      # the checks above
make test      # pytest
make perf      # benchmarks, with the budgets from config/ci.toml
make coverage  # a report, never a gate
make size      # significant lines and copy-paste candidates
make dist      # a wheel and an sdist
make release-check   # version, tag and cleanliness must agree
```

`make hooks` installs three hooks through `pre-commit`: lint before a commit,
the message rules before the message exists, and the tests before a push. The
CI workflow runs the same `make` targets, so a hook that passes locally and a
job that fails in CI cannot disagree.

## Configuration

`config/ci.toml` is the project's, not the suite's: bootstrap writes it once
and never replaces it, and every default comes from `ci/config.toml`. The file
starts out entirely commented, because a project that sets nothing should
still work. See `MANUAL.md` for each key and the checks it feeds.

## CI

`bootstrap.sh` writes `.github/workflows/ci.yml`, which runs the same `make`
targets on Linux, macOS and Windows. It installs the interpreter named by
`ci/config-export.sh`, so the declared floor is the one under test. Nothing
about the workflow is project-specific: the shard count, the test paths and
the coverage directories all come from the configuration.

## License

MIT, see `LICENSE`.
