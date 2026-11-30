"""The checks that read the project instead of shelling out to a tool.

Each check takes a context, returns findings, and never decides the gate. The
rules are the suite's; what they are allowed to complain about is the project's
policy in config/ci.toml.
"""

from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

from . import files as f
from .config import CLASSES, Config, py_tag, version_tuple
from .findings import Finding, error, warn

PYTEST_DOCSTRING_EXEMPT = ("test_",)


@dataclass
class Context:
    """What every check is given: the root, the policy, and its file list."""

    root: Path
    cfg: Config
    files: list[str]


def _text(ctx: Context, rel: str) -> str | None:
    """Read a file as UTF-8, or None when it cannot be decoded."""
    try:
        return (ctx.root / rel).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _tree(ctx: Context, rel: str) -> ast.Module | None:
    """Parse a file, or None when it does not parse (build reports that)."""
    text = _text(ctx, rel)
    if text is None:
        return None
    try:
        return ast.parse(text, filename=rel)
    except SyntaxError:
        return None


def _lines(text: str) -> list[str]:
    """Split text into lines, dropping a trailing CR from each."""
    return [line.rstrip("\r") for line in text.splitlines()]


def _is_vendor(rel: str, cfg: Config) -> bool:
    """Is a path inside the vendor directory?"""
    return rel.split("/", 1)[0] == cfg.vendor_dir


# -- tool translations ------------------------------------------------------


def _ruff_exe() -> str | None:
    """The ruff for this interpreter: beside it first, then on PATH.

    A virtualenv's bin directory is only on PATH while the environment is
    active, so an interpreter that has ruff installed would otherwise be told
    ruff is missing.
    """
    beside = Path(sys.executable).with_name("ruff")
    if beside.is_file() and os.access(str(beside), os.X_OK):
        return str(beside)
    return shutil.which("ruff")


def ruff(ctx: Context) -> list[Finding]:
    """Run the project's own ruff configuration over the repository."""
    found: list[Finding] = []
    exe = _ruff_exe()
    if exe is None:
        return [error("ruff", ".", 1, "ruff is not installed; run ci/deps.sh")]
    result = subprocess.run(
        [exe, "check", "--output-format=json", "--force-exclude", "."],
        cwd=str(ctx.root),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode not in (0, 1):
        detail = (result.stderr or result.stdout).strip().splitlines()
        message = detail[0] if detail else "ruff exited %d" % result.returncode
        return [error("ruff", ".", 1, message)]
    try:
        diagnostics = json.loads(result.stdout or "[]")
    except ValueError as exc:
        return [error("ruff", ".", 1, "could not read ruff output: %s" % exc)]
    for item in diagnostics:
        name = item.get("filename", "")
        try:
            rel = os.path.relpath(name, str(ctx.root))
        except ValueError:
            rel = name
        if _is_vendor(rel, ctx.cfg):
            continue
        line = int(item.get("location", {}).get("row", 1) or 1)
        code = item.get("code") or "ruff"
        found.append(error("ruff", rel, line, "%s: %s" % (code, item.get("message", ""))))
    return found


def build(ctx: Context) -> list[Finding]:
    """Every Python file compiles; a syntax error is the first thing to fix."""
    found: list[Finding] = []
    for name, rel in f.python_files(ctx.root, ctx.cfg):
        if name == "vendor":
            continue
        try:
            raw = (ctx.root / rel).read_bytes()
        except OSError as exc:
            found.append(error("build", rel, 1, "cannot read file: %s" % exc))
            continue
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            found.append(error("build", rel, 1, "file is not valid UTF-8"))
            continue
        try:
            compile(text, rel, "exec")
        except SyntaxError as exc:
            found.append(error("build", rel, exc.lineno or 1, exc.msg))
    return found


# -- structural checks ------------------------------------------------------


def blank_lines(ctx: Context) -> list[Finding]:
    """No leading blank line, and never three consecutive blank lines."""
    found: list[Finding] = []
    for rel in ctx.files:
        text = _text(ctx, rel)
        if text is None:
            continue
        lines = _lines(text)
        if lines and lines[0].strip() == "":
            found.append(error("blank-lines", rel, 1, "file opens with a blank line"))
        run = 0
        for number, line in enumerate(lines, 1):
            if line.strip() == "":
                run += 1
                if run == 3:
                    found.append(
                        error("blank-lines", rel, number, "three consecutive blank lines")
                    )
            else:
                run = 0
    return found


def module_docstring(ctx: Context) -> list[Finding]:
    """A business module opens with a docstring, not a plain comment."""
    found: list[Finding] = []
    for rel in ctx.files:
        if not rel.endswith(".py"):
            # A docstring is a Python object; a Makefile or a licence has no
            # module to document, and 15-text-hygiene already reads the bytes.
            continue
        name = f.classify(rel, ctx.cfg)
        if name is None or name == "vendor":
            continue
        text = _text(ctx, rel)
        if text is None or not text.strip():
            # An empty __init__.py is the ordinary way to mark a package.
            continue
        required = ctx.cfg.profile(name).module_docstring
        first = next((line for line in _lines(text) if line.strip()), "")
        has_docstring = False
        tree = _tree(ctx, rel)
        if tree is not None and tree.body:
            first_node = tree.body[0]
            has_docstring = (
                isinstance(first_node, ast.Expr)
                and isinstance(first_node.value, ast.Constant)
                and isinstance(first_node.value.value, str)
            )
        if required:
            if not has_docstring:
                found.append(
                    error(
                        "module-docstring",
                        rel,
                        1,
                        "a %s module opens with a module docstring" % name,
                    )
                )
        elif not (has_docstring or first.lstrip().startswith("#")):
            found.append(
                error(
                    "module-docstring",
                    rel,
                    1,
                    "file opens with neither a docstring nor a comment",
                )
            )
    return found


def comment_width(ctx: Context) -> list[Finding]:
    """Comment lines stay within the configured column budget."""
    found: list[Finding] = []
    limit = ctx.cfg.comment_width
    for rel in ctx.files:
        text = _text(ctx, rel)
        if text is None:
            continue
        for number, line in enumerate(_lines(text), 1):
            stripped = line.lstrip()
            if not stripped.startswith("#"):
                continue
            if len(line) <= limit:
                continue
            if "http://" in line or "https://" in line:
                continue
            found.append(
                error(
                    "comment-width",
                    rel,
                    number,
                    "comment is %d columns, limit is %d" % (len(line), limit),
                )
            )
    return found


def banned_construct(ctx: Context) -> list[Finding]:
    """No line matches a pattern the project's policy bans."""
    found: list[Finding] = []
    patterns = []
    for item in ctx.cfg.banned:
        try:
            patterns.append((re.compile(item.pattern), item.suggestion))
        except re.error:
            continue
    if not patterns:
        return found
    for rel in ctx.files:
        text = _text(ctx, rel)
        if text is None:
            continue
        for number, line in enumerate(_lines(text), 1):
            for regex, suggestion in patterns:
                if regex.search(line):
                    found.append(
                        error(
                            "banned-construct",
                            rel,
                            number,
                            "banned construct: %s" % (suggestion or regex.pattern),
                        )
                    )
    return found


def meta_info(ctx: Context) -> list[Finding]:
    """Every [project] table carries the metadata a package is judged by."""
    found: list[Finding] = []
    required = ("name", "version", "description", "requires-python")
    for rel in f.tracked(ctx.root):
        if rel.rsplit("/", 1)[-1] != "pyproject.toml":
            continue
        text = _text(ctx, rel)
        if text is None:
            continue
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            found.append(
                error("meta-info", rel, 1, "pyproject.toml does not parse: %s" % exc)
            )
            continue
        project = data.get("project")
        if not isinstance(project, dict):
            continue
        for key in required:
            if not project.get(key):
                found.append(
                    error("meta-info", rel, 1, "[project] is missing `%s`" % key)
                )
        if not (project.get("license") or project.get("license-files")):
            found.append(error("meta-info", rel, 1, "[project] is missing `license`"))
    return found


def module_name(ctx: Context) -> list[Finding]:
    """A Python file's name is importable: lower snake_case."""
    found: list[Finding] = []
    for rel in ctx.files:
        if not rel.endswith(".py"):
            continue
        stem = rel.rsplit("/", 1)[-1][: -len(".py")]
        if not re.fullmatch(r"[a-z_][a-z0-9_]*", stem):
            found.append(
                error(
                    "module-name",
                    rel,
                    1,
                    "module file name `%s` is not lower snake_case" % stem,
                )
            )
    return found


def package_prefix(ctx: Context) -> list[Finding]:
    """Every top-level package name starts with the configured prefix."""
    found: list[Finding] = []
    prefix = ctx.cfg.package_prefix
    if not prefix:
        return found
    for name in f.package_names(ctx.root, ctx.cfg):
        if not name.startswith(prefix):
            found.append(
                error(
                    "package-prefix",
                    "%s/__init__.py" % name,
                    1,
                    "package `%s` does not start with the configured prefix `%s`"
                    % (name, prefix),
                )
            )
    return found


def naming(ctx: Context) -> list[Finding]:
    """Classes are CamelCase, functions are snake_case."""
    found: list[Finding] = []
    class_rx = re.compile(r"^[A-Z][A-Za-z0-9]*$")
    function_rx = re.compile(r"^[a-z_][a-z0-9_]*$")
    for rel in ctx.files:
        if _is_vendor(rel, ctx.cfg):
            continue
        tree = _tree(ctx, rel)
        if tree is None:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                if not class_rx.fullmatch(node.name):
                    found.append(
                        error(
                            "naming",
                            rel,
                            node.lineno,
                            "class `%s` is not CamelCase" % node.name,
                        )
                    )
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not (
                function_rx.fullmatch(node.name)
            ):
                found.append(
                    error(
                        "naming",
                        rel,
                        node.lineno,
                        "function `%s` is not snake_case" % node.name,
                    )
                )
    return found


def test_suffix(ctx: Context) -> list[Finding]:
    """A test module is not shipped: it lives outside the import root's package."""
    found: list[Finding] = []
    for rel in ctx.files:
        stem = rel.rsplit("/", 1)[-1][: -len(".py")] if rel.endswith(".py") else ""
        if not (stem.startswith("test_") or stem.endswith("_test")):
            continue
        if f.classify(rel, ctx.cfg) != "test":
            found.append(
                error(
                    "test-suffix",
                    rel,
                    1,
                    "a test module is not in the test class",
                )
            )
            continue
        if _under_package(rel, ctx.cfg):
            found.append(
                error(
                    "test-suffix",
                    rel,
                    1,
                    "a test module inside the package ships with it; "
                    "move it under %s" % ctx.cfg.test_dir,
                )
            )
    return found


def docstring_name(ctx: Context) -> list[Finding]:
    """A `name --- description` docstring header names this module."""
    found: list[Finding] = []
    rx = re.compile(r"^([A-Za-z0-9_.]+)\s+---\s+")
    for rel in ctx.files:
        tree = _tree(ctx, rel)
        if tree is None:
            continue
        doc = ast.get_docstring(tree)
        if not doc:
            continue
        header = doc.splitlines()[0].strip()
        match = rx.match(header)
        if not match:
            continue
        stem = rel.rsplit("/", 1)[-1][: -len(".py")]
        expected = stem
        if stem == "__init__":
            expected = rel.split("/")[-2] if "/" in rel else stem
        if match.group(1) not in (stem, expected):
            found.append(
                error(
                    "docstring-name",
                    rel,
                    1,
                    "docstring names `%s` but the file is `%s`"
                    % (match.group(1), expected),
                )
            )
    return found


def stub_orphans(ctx: Context) -> list[Finding]:
    """No NotImplementedError stub left in business code."""
    found: list[Finding] = []
    rx = re.compile(r"\braise\s+NotImplementedError\b")
    for rel in ctx.files:
        text = _text(ctx, rel)
        if text is None:
            continue
        for number, line in enumerate(_lines(text), 1):
            if rx.search(line):
                found.append(
                    error(
                        "stub-orphans",
                        rel,
                        number,
                        "a `raise NotImplementedError` stub is left in shipped "
                        "code; implement it or make the method abstract",
                    )
                )
    return found


def docstring(ctx: Context) -> list[Finding]:
    """Public classes and functions say what they are for."""
    found: list[Finding] = []
    for rel in ctx.files:
        name = f.classify(rel, ctx.cfg)
        if name is None or name == "vendor":
            continue
        tree = _tree(ctx, rel)
        if tree is None:
            continue
        # A test function is exempt by name wherever it lives: the suite's own
        # tests sit under ci/, which is tooling, and they are still tests.
        stem = rel.rsplit("/", 1)[-1]
        is_test = (
            name == "test"
            or stem == "conftest.py"
            or stem.startswith("test_")
            or stem.endswith("_test.py")
        )
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                if node.name.startswith("_"):
                    continue
                if ast.get_docstring(node) is None:
                    found.append(
                        error(
                            "docstring",
                            rel,
                            node.lineno,
                            "public class `%s` has no docstring" % node.name,
                        )
                    )
                for child in node.body:
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        if child.name.startswith("_"):
                            continue
                        if is_test:
                            # A test double's methods are named after the
                            # interface they fake; the class says why it exists.
                            continue
                        if ast.get_docstring(child) is None:
                            found.append(
                                error(
                                    "docstring",
                                    rel,
                                    child.lineno,
                                    "public method `%s` has no docstring" % child.name,
                                )
                            )
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name.startswith("_"):
                    continue
                if is_test and node.name.startswith(PYTEST_DOCSTRING_EXEMPT):
                    continue
                if ast.get_docstring(node) is None:
                    found.append(
                        error(
                            "docstring",
                            rel,
                            node.lineno,
                            "public function `%s` has no docstring" % node.name,
                        )
                    )
    return found


def _under_package(rel: str, cfg: Config) -> bool:
    """Does a path sit inside the package the project ships?"""
    pieces = rel.split("/")
    root = f.source_root(cfg)
    if root and pieces and pieces[0] == root:
        pieces = pieces[1:]
    return bool(cfg.main_package) and len(pieces) > 1 and pieces[0] == cfg.main_package


# -- project-wide checks ----------------------------------------------------


def text_hygiene(ctx: Context) -> list[Finding]:
    """LF endings, one final newline, no trailing whitespace, no tabs in code."""
    found: list[Finding] = []
    for rel in f.tracked(ctx.root):
        if _is_vendor(rel, ctx.cfg):
            continue
        path = ctx.root / rel
        try:
            raw = path.read_bytes()
        except OSError:
            continue
        if b"\0" in raw[:8192]:
            continue
        if b"\r" in raw:
            found.append(error("text-hygiene", rel, 1, "file has CRLF line endings"))
        if raw and not raw.endswith(b"\n"):
            found.append(
                error("text-hygiene", rel, 1, "file does not end with a newline")
            )
        if raw.endswith(b"\n\n"):
            found.append(
                error("text-hygiene", rel, 1, "file ends with more than one newline")
            )
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            continue
        for number, line in enumerate(text.splitlines(), 1):
            if line != line.rstrip():
                found.append(
                    error("text-hygiene", rel, number, "trailing whitespace")
                )
            if "\t" in line and rel.endswith(".py"):
                found.append(
                    warn(
                        "text-hygiene",
                        rel,
                        number,
                        "tab character (Python uses spaces)",
                    )
                )
    return found


def policy(ctx: Context) -> list[Finding]:
    """The configuration is self-consistent before any code is read."""
    found: list[Finding] = []
    origin = "config/ci.toml"
    for name in CLASSES:
        if name not in ctx.cfg.profiles:
            found.append(
                error("policy", origin, 1, "class `%s` has no profile" % name)
            )
            continue
        for target in ctx.cfg.profiles[name].may_import:
            if target not in CLASSES:
                found.append(
                    error(
                        "policy",
                        origin,
                        1,
                        "profile `%s` names unknown class `%s`" % (name, target),
                    )
                )
    for layer in ctx.cfg.layers.order:
        if layer not in ctx.cfg.layers.members:
            found.append(
                error(
                    "policy",
                    origin,
                    1,
                    "layer `%s` is in order but names no members" % layer,
                )
            )
    for layer in ctx.cfg.layers.may_import:
        if layer not in ctx.cfg.layers.members:
            found.append(
                error(
                    "policy",
                    origin,
                    1,
                    "may-import override names layer `%s`, which has no members" % layer,
                )
            )
    available = {
        rel.replace("/", ".") for rel in f.package_dirs(ctx.root, ctx.cfg)
    }
    if available:
        for layer, members in ctx.cfg.layers.members.items():
            for member in members:
                if member not in available:
                    found.append(
                        error(
                            "policy",
                            origin,
                            1,
                            "layer `%s` names `%s`, which is not a package"
                            % (layer, member),
                        )
                    )
    for item in ctx.cfg.banned:
        try:
            re.compile(item.pattern)
        except re.error as exc:
            found.append(
                error(
                    "policy",
                    origin,
                    1,
                    "banned pattern `%s` does not compile: %s" % (item.pattern, exc),
                )
            )
    if not version_tuple(ctx.cfg.py_version):
        found.append(
            error(
                "policy",
                origin,
                1,
                "py-version `%s` is not a version" % ctx.cfg.py_version,
            )
        )
    project = ctx.root / origin
    if project.is_file():
        try:
            data = tomllib.loads(project.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
            data = {}
        if "py-version" in data:
            found.append(
                error(
                    "policy",
                    origin,
                    1,
                    "py-version belongs to the suite; a project cannot lower the "
                    "floor of the tool that judges it",
                )
            )
    return found


def project_neutral(ctx: Context) -> list[Finding]:
    """The suite's own source names no project."""
    found: list[Finding] = []
    prefix = ctx.cfg.package_prefix
    if not prefix:
        return found
    for rel in f.tracked(ctx.root):
        first = rel.split("/", 1)[0]
        if first not in (ctx.cfg.tooling_dir, "tools"):
            continue
        if "/templates/" in rel:
            # A template shows a project what to write; naming an example
            # package there is the template doing its job.
            continue
        if not rel.endswith((".py", ".sh", ".toml")):
            continue
        text = _text(ctx, rel)
        if text is None:
            continue
        if prefix in text:
            found.append(
                error(
                    "project-neutral",
                    rel,
                    1,
                    "the suite names the project prefix `%s`; keep it generic"
                    % prefix,
                )
            )
    return found


def _slug(heading: str) -> str:
    """The GitHub anchor a Markdown heading is reachable by."""
    lowered = heading.strip().lower()
    kept = "".join(
        char for char in lowered if char.isalnum() or char in (" ", "-", "_")
    )
    return kept.replace(" ", "-")


def _headings(text: str) -> set[str]:
    """Every anchor a Markdown file declares."""
    anchors = set()
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        match = re.match(r"^(#{1,6})\s+(.*?)\s*#*\s*$", line)
        if match:
            anchors.add(_slug(match.group(2)))
    return anchors


LINK_RX = re.compile(r"\[[^\]]*\]\(([^)]+)\)")


def doc_links(ctx: Context) -> list[Finding]:
    """Relative Markdown links and their anchors resolve."""
    found: list[Finding] = []
    for rel in f.tracked(ctx.root):
        if not rel.endswith(".md"):
            continue
        text = _text(ctx, rel)
        if text is None:
            continue
        for number, line in enumerate(_lines(text), 1):
            for target in LINK_RX.findall(line):
                target = target.strip()
                if target.startswith(("http://", "https://", "mailto:")):
                    continue
                path, _, anchor = target.partition("#")
                if path == "":
                    resolved = ctx.root / rel
                else:
                    resolved = (ctx.root / rel).parent / path
                if not resolved.exists():
                    found.append(
                        error(
                            "doc-links",
                            rel,
                            number,
                            "broken link target `%s`" % target,
                        )
                    )
                    continue
                if not anchor or resolved.is_dir():
                    continue
                try:
                    page = resolved.read_text(encoding="utf-8")
                except (OSError, UnicodeDecodeError):
                    continue
                if anchor not in _headings(page):
                    found.append(
                        error(
                            "doc-links",
                            rel,
                            number,
                            "broken anchor `#%s` in `%s`" % (anchor, target),
                        )
                    )
    return found


ADR_SECTIONS = (
    "## Status",
    "## Context",
    "## Options considered",
    "## Decision",
    "## Consequences",
)


def adr_format(ctx: Context) -> list[Finding]:
    """Decision records keep the shape: options, decision, consequences, cost."""
    found: list[Finding] = []
    rx = re.compile(r"^docs/decisions/(\d{4})-")
    for rel in f.tracked(ctx.root):
        match = rx.match(rel)
        if not match:
            continue
        number = match.group(1)
        if number == "0000":
            continue
        text = _text(ctx, rel)
        if text is None:
            continue
        lines = _lines(text)
        wanted = str(int(number))
        heading = next((line for line in lines if line.startswith("# ")), "")
        if not re.match(r"^# %s\.\s+\S" % re.escape(wanted), heading):
            found.append(
                error(
                    "adr-format",
                    rel,
                    1,
                    "first heading is not `# %s. Title`" % wanted,
                )
            )
        if not any(line.startswith("Date:") for line in lines):
            found.append(error("adr-format", rel, 1, "record has no `Date:` line"))
        for section in ADR_SECTIONS:
            if section not in lines:
                found.append(
                    error("adr-format", rel, 1, "record has no `%s` section" % section)
                )
        if not any(line.startswith("Cost:") for line in lines):
            found.append(
                error("adr-format", rel, 1, "record has no line beginning `Cost:`")
            )
    return found


def _resolve_import(
    rel: str, node: ast.stmt, cfg: Config, index: dict[str, str]
) -> list[tuple[str, int, str]]:
    """Resolve one import statement to first-party (file, line, dotted) triples."""
    candidates: list[tuple[str, int]] = []
    if isinstance(node, ast.Import):
        for alias in node.names:
            candidates.append((alias.name, node.lineno))
    elif isinstance(node, ast.ImportFrom):
        if node.level:
            # `from . import x` is relative to the package this module sits
            # in: a module's package is its parent, a package's is itself.
            base = f.module_name(rel, cfg) or ""
            if not rel.endswith("__init__.py") and "." in base:
                base = base.rsplit(".", 1)[0]
            pieces = base.split(".") if base else []
            drop = node.level - 1
            if drop:
                pieces = pieces[:-drop] if drop <= len(pieces) else []
            base = ".".join(pieces)
            module = ".".join(part for part in (base, node.module or "") if part)
        else:
            # `from app.core import engine` already names a dotted path from
            # the import root; adding the importer's package would invent
            # `app.app.core`.
            module = node.module or ""
        if module:
            candidates.append((module, node.lineno))
        for alias in node.names:
            if alias.name != "*" and module:
                candidates.append((module + "." + alias.name, node.lineno))
    resolved = []
    for dotted, line in candidates:
        top = dotted.split(".", 1)[0]
        if top not in {name.split(".", 1)[0] for name in index}:
            continue
        pieces = dotted.split(".")
        for end in range(len(pieces), 0, -1):
            probe = ".".join(pieces[:end])
            if probe in index:
                resolved.append((index[probe], line, dotted))
                break
    return resolved


def _imports(ctx: Context) -> list[tuple[str, str, int, str]]:
    """Every first-party import as (importer, target file, line, dotted)."""
    index = f.module_index(ctx.root, ctx.cfg)
    found = []
    for _name, rel in f.python_files(ctx.root, ctx.cfg):
        tree = _tree(ctx, rel)
        if tree is None:
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                for target, line, dotted in _resolve_import(rel, node, ctx.cfg, index):
                    if target != rel:
                        found.append((rel, target, line, dotted))
    return found


def _is_package_face(rel: str, cfg: Config) -> bool:
    """True for the `__init__.py` of the main package itself.

    The face of the package is metadata and re-exports, not the entry point:
    `from app import __version__` is not a business module reaching into the
    command line. The modules beside it (cli.py, __main__.py) stay off limits.
    """
    if not cfg.main_package:
        return False
    # module_name drops the __init__.py, so the face is the file whose dotted
    # name is the package itself, under a flat layout or a src/ one.
    return f.module_name(rel, cfg) == cfg.main_package


def dependency_direction(ctx: Context) -> list[Finding]:
    """A module imports only from classes its own class may import."""
    found: list[Finding] = []
    seen: set[tuple[str, str]] = set()
    for rel, target, line, dotted in _imports(ctx):
        source = f.classify(rel, ctx.cfg)
        destination = f.classify(target, ctx.cfg)
        if source is None or destination is None:
            continue
        allowed = ctx.cfg.profile(source).may_import
        if destination in allowed:
            continue
        if destination == "main" and _is_package_face(target, ctx.cfg):
            # The face is metadata; only the entry modules are off limits.
            continue
        if (rel, target) in seen:
            continue
        seen.add((rel, target))
        found.append(
            error(
                "dependency-direction",
                rel,
                line,
                "module `%s` (%s) may not import `%s` (%s)"
                % (rel, source, dotted, destination),
            )
        )
    return found


def requires_python(ctx: Context) -> list[Finding]:
    """The declared Python floor is at or above the suite's."""
    found: list[Finding] = []
    rel = "pyproject.toml"
    text = _text(ctx, rel)
    if text is None:
        return found
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return found
    spec = (data.get("project") or {}).get("requires-python", "")
    if not spec:
        return found
    floor = version_tuple(ctx.cfg.py_version)
    lower = None
    for piece in str(spec).split(","):
        piece = piece.strip()
        if piece.startswith(">="):
            lower = version_tuple(piece[2:].strip())
            break
    if lower is None:
        return found
    if lower < floor:
        found.append(
            error(
                "requires-python",
                rel,
                1,
                "requires-python `%s` allows Python %s, below the suite floor %s"
                % (
                    spec,
                    ".".join(str(item) for item in lower),
                    ctx.cfg.py_version,
                ),
            )
        )
    return found


def target_version(ctx: Context) -> list[Finding]:
    """Ruff analyses the same language version the suite targets."""
    found: list[Finding] = []
    rel = "pyproject.toml"
    text = _text(ctx, rel)
    if text is None:
        return found
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return found
    declared = (data.get("tool") or {}).get("ruff", {}).get("target-version")
    if not declared:
        return found
    expected = py_tag(ctx.cfg.py_version)
    if declared != expected:
        found.append(
            error(
                "target-version",
                rel,
                1,
                "ruff target-version is `%s`, but the suite targets `%s`"
                % (declared, expected),
            )
        )
    return found


def _is_entry(unit: str, cfg: Config) -> bool:
    """Whether a unit is the main package, which no layer can contain."""
    return bool(cfg.main_package) and unit == cfg.main_package


def layer_order(ctx: Context) -> list[Finding]:
    """Imports follow the declared layer stack, bottom-up."""
    found: list[Finding] = []
    if not ctx.cfg.layers.order:
        return found
    directories = f.package_dirs(ctx.root, ctx.cfg)
    grouped: dict[str, str] = {}
    unplaced: dict[str, str] = {}
    for _name, rel in f.python_files(ctx.root, ctx.cfg):
        source = f.classify(rel, ctx.cfg)
        if source not in ("main", "business"):
            continue
        unit = f.unit_of(rel, directories, ctx.cfg)
        if unit is None or _is_entry(unit, ctx.cfg):
            # The main package is the entry surface, the way src/main.rs is:
            # it sits above the stack, so it is neither placed nor constrained.
            continue
        if ctx.cfg.layer_of(unit) is None:
            # Placement is a property of the package, not of an import: a
            # package nobody placed is reported even when it imports nothing.
            unplaced.setdefault(unit, rel)
    for rel, target, line, dotted in _imports(ctx):
        source = f.classify(rel, ctx.cfg)
        if source not in ("main", "business"):
            continue
        unit = f.unit_of(rel, directories, ctx.cfg)
        if unit is None or _is_entry(unit, ctx.cfg):
            continue
        layer = ctx.cfg.layer_of(unit)
        if layer is None:
            continue
        target_unit = f.unit_of(target, directories, ctx.cfg)
        if target_unit is None:
            continue
        target_layer = ctx.cfg.layer_of(target_unit)
        if target_layer is None:
            continue
        if target_layer in ctx.cfg.allowed_layers(layer):
            continue
        grouped["%s|%s|%s|%d|%s" % (rel, unit, target_unit, line, dotted)] = layer
    for unit in sorted(unplaced):
        found.append(
            error(
                "layer-order",
                unplaced[unit],
                1,
                "package `%s` is in no layer; an undeclared module is one nobody placed"
                % unit,
            )
        )
    for key in sorted(grouped):
        rel, unit, target_unit, line, dotted = key.split("|", 4)
        layer = ctx.cfg.layer_of(unit) or "?"
        target_layer = ctx.cfg.layer_of(target_unit) or "?"
        found.append(
            error(
                "layer-order",
                rel,
                int(line),
                "package `%s` (layer %s) may not import `%s` (layer %s)"
                % (unit, layer, dotted, target_layer),
            )
        )
    return found


CHECKS = {
    "ruff": ruff,
    "build": build,
    "blank-lines": blank_lines,
    "module-docstring": module_docstring,
    "comment-width": comment_width,
    "banned-construct": banned_construct,
    "meta-info": meta_info,
    "module-name": module_name,
    "package-prefix": package_prefix,
    "naming": naming,
    "test-suffix": test_suffix,
    "dependency-direction": dependency_direction,
    "requires-python": requires_python,
    "target-version": target_version,
    "text-hygiene": text_hygiene,
    "policy": policy,
    "project-neutral": project_neutral,
    "doc-links": doc_links,
    "docstring-name": docstring_name,
    "adr-format": adr_format,
    "layer-order": layer_order,
    "stub-orphans": stub_orphans,
    "docstring": docstring,
}


def run(name: str, ctx: Context) -> list[Finding]:
    """Dispatch one check by name."""
    function = CHECKS.get(name)
    if function is None:
        raise KeyError("unknown check: %s" % name)
    return function(ctx)
