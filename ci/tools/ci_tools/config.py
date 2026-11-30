"""Load the suite policy, deep-merged with the project's own overrides.

The suite's config.toml is the generic default. A project keeps its own
config/ci.toml, written once by bootstrap.sh, and that file is merged on top:
tables merge recursively, leaves overwrite. A key the project does not set is
the suite's answer.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

CLASSES = ("main", "business", "test", "tooling", "vendor")


@dataclass
class Profile:
    """What reaches one class of file, and what it may import."""

    may_import: list[str] = field(default_factory=list)
    module_docstring: bool = False


@dataclass
class Banned:
    """A pattern the policy bans and the suggestion shown when it matches."""

    pattern: str
    suggestion: str = ""


@dataclass
class Layers:
    """Package layers, bottom-up, and the overrides a project may declare."""

    order: list[str] = field(default_factory=list)
    members: dict[str, list[str]] = field(default_factory=dict)
    may_import: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class Budget:
    """A performance budget in nanoseconds, read by `make perf-check`."""

    max: float | None = None
    min: float | None = None


@dataclass
class SizeCfg:
    """Where the size report looks and what counts as a significant line."""

    directories: list[str] = field(default_factory=lambda: ["."])
    window: int = 4
    large: int = 300
    shown: int = 20
    skip: list[str] = field(default_factory=list)


@dataclass
class CoverageCfg:
    """Which directories `make coverage` instruments."""

    directories: list[str] = field(default_factory=list)


@dataclass
class Config:
    """The resolved policy for one repository."""

    py_version: str = "3.11"
    src_dir: str = "."
    test_dir: str = "tests"
    tooling_dir: str = "ci"
    vendor_dir: str = "vendor"
    comment_width: int = 88
    package_prefix: str = ""
    main_package: str = ""
    layers: Layers = field(default_factory=Layers)
    profiles: dict[str, Profile] = field(default_factory=dict)
    banned: list[Banned] = field(default_factory=list)
    size: SizeCfg = field(default_factory=SizeCfg)
    coverage: CoverageCfg = field(default_factory=CoverageCfg)
    perf: dict[str, Budget] = field(default_factory=dict)

    def layer_of(self, package: str) -> str | None:
        """Return the layer that names a package, or None when unplaced.

        A declared member covers everything beneath it, so declaring
        `app.ui` also places `app.ui.sections`: a subpackage is part of the
        thing that was placed, not a new decision to make.
        """
        for name, members in self.layers.members.items():
            for member in members:
                if package == member or package.startswith(member + "."):
                    return name
        return None

    def allowed_layers(self, layer: str) -> list[str]:
        """Layers a package in `layer` may import: its own and earlier ones."""
        override = self.layers.may_import.get(layer)
        if override is not None:
            return override
        try:
            index = self.layers.order.index(layer)
        except ValueError:
            return [layer]
        return self.layers.order[: index + 1]

    def profile(self, name: str) -> Profile:
        """The profile for a class, or an empty one when undeclared."""
        return self.profiles.get(name, Profile())


def deep_merge(base: dict, overlay: dict) -> dict:
    """Merge overlay on base: tables recursively, every other leaf wins."""
    merged = dict(base)
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _load_toml(path: Path) -> dict:
    if not path.is_file():
        return {}
    with path.open("rb") as handle:
        return tomllib.load(handle)


def _profiles(raw: dict) -> dict[str, Profile]:
    profiles: dict[str, Profile] = {}
    for name, table in raw.items():
        profiles[name] = Profile(
            may_import=list(table.get("may-import", [])),
            module_docstring=bool(table.get("module-docstring", False)),
        )
    return profiles


def _layers(raw: dict) -> Layers:
    return Layers(
        order=list(raw.get("order", [])),
        members={key: list(value) for key, value in raw.get("members", {}).items()},
        may_import={
            key: list(value) for key, value in raw.get("may-import", {}).items()
        },
    )


def _size(raw: dict) -> SizeCfg:
    default = SizeCfg()
    return SizeCfg(
        directories=list(raw.get("directories", default.directories)),
        window=int(raw.get("window", default.window)),
        large=int(raw.get("large", default.large)),
        shown=int(raw.get("shown", default.shown)),
        skip=list(raw.get("skip", default.skip)),
    )


def _coverage(raw: dict) -> CoverageCfg:
    return CoverageCfg(directories=list(raw.get("directories", [])))


def _banned(raw: list[dict]) -> list[Banned]:
    return [
        Banned(pattern=item.get("pattern", ""), suggestion=item.get("suggestion", ""))
        for item in raw
    ]


def _perf(raw: dict) -> dict[str, Budget]:
    budgets: dict[str, Budget] = {}
    for name, table in raw.items():
        budgets[name] = Budget(max=table.get("max"), min=table.get("min"))
    return budgets


def _ruff_line_length(root: Path) -> int | None:
    """The project's own ruff line length, when it declares one.

    Comments and the code beside them share one width; a project that raised
    ruff's limit did so on purpose, so the comment rule follows it instead of
    making the project state the same number twice.
    """
    raw = _load_toml(root / "pyproject.toml")
    length = raw.get("tool", {}).get("ruff", {}).get("line-length")
    return length if isinstance(length, int) and length > 0 else None


def load(root: Path, suite: Path) -> Config:
    """Resolve the suite's config with the project's config/ci.toml on top."""
    base = _load_toml(suite / "config.toml")
    project = _load_toml(root / "config" / "ci.toml")
    merged = deep_merge(base, project)
    width = merged.get("comment-width")
    if "comment-width" not in project:
        width = _ruff_line_length(root) or width
    # The floor is the suite's: a project that lowered it would be lowering
    # the floor of the tool judging it, so the project file cannot move it.
    floor = str(base.get("py-version", "3.11"))
    return Config(
        py_version=floor,
        src_dir=str(merged.get("src-dir", ".")),
        test_dir=str(merged.get("test-dir", "tests")),
        tooling_dir=str(merged.get("tooling-dir", "ci")),
        vendor_dir=str(merged.get("vendor-dir", "vendor")),
        comment_width=int(width or 88),
        package_prefix=str(merged.get("package-prefix", "")),
        main_package=str(merged.get("main-package", "")),
        layers=_layers(merged.get("layers", {})),
        profiles=_profiles(merged.get("profiles", {})),
        banned=_banned(merged.get("banned", [])),
        size=_size(merged.get("size", {})),
        coverage=_coverage(merged.get("coverage", {})),
        perf=_perf(merged.get("perf", {})),
    )


def get(config: Config, key: str) -> str:
    """Render one configuration key for shell callers."""
    scalars = {
        "py-version": config.py_version,
        "src-dir": config.src_dir,
        "test-dir": config.test_dir,
        "tooling-dir": config.tooling_dir,
        "vendor-dir": config.vendor_dir,
        "comment-width": str(config.comment_width),
        "package-prefix": config.package_prefix,
        "main-package": config.main_package,
    }
    if key in scalars:
        return scalars[key]
    if key == "coverage-dirs":
        return " ".join(config.coverage.directories)
    if key == "size-dirs":
        return " ".join(config.size.directories)
    if key.startswith("perf."):
        budget = config.perf.get(key[len("perf.") :])
        if budget is None:
            raise KeyError(key)
        parts = []
        if budget.max is not None:
            parts.append("max=%s" % budget.max)
        if budget.min is not None:
            parts.append("min=%s" % budget.min)
        return " ".join(parts)
    raise KeyError(key)


def shell_quote(value: str) -> str:
    """Quote one value for a POSIX shell assignment."""
    return "'" + value.replace("'", "'\\''") + "'"


def env(config: Config) -> str:
    """Resolved configuration as CI_* shell assignments, one per line."""
    values = {
        "CI_PY_VERSION": config.py_version,
        "CI_SRC_DIR": config.src_dir,
        "CI_TEST_DIR": config.test_dir,
        "CI_TOOLING_DIR": config.tooling_dir,
        "CI_VENDOR_DIR": config.vendor_dir,
        "CI_COMMENT_WIDTH": str(config.comment_width),
        "CI_PACKAGE_PREFIX": config.package_prefix,
        "CI_MAIN_PACKAGE": config.main_package,
        "CI_COVERAGE_DIRS": " ".join(config.coverage.directories),
        "CI_SIZE_DIRS": " ".join(config.size.directories),
    }
    return "\n".join("%s=%s" % (key, shell_quote(value)) for key, value in values.items())


def py_tag(version: str) -> str:
    """Turn a dotted version into ruff's target-version spelling."""
    parts = version.split(".")
    return "py%s%s" % (parts[0], parts[1] if len(parts) > 1 else "")


def version_tuple(text: str) -> tuple[int, ...]:
    """Parse a dotted version into comparable integers, ignoring extras."""
    pieces: list[int] = []
    for piece in text.split("."):
        digits = ""
        for char in piece:
            if not char.isdigit():
                break
            digits += char
        if digits == "":
            break
        pieces.append(int(digits))
    return tuple(pieces)
