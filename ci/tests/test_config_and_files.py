"""How the suite reads the project: policy merge, and what a file is."""

from __future__ import annotations

from pathlib import Path

from ci_tools import files as f
from ci_tools.config import env, get, load, py_tag, version_tuple

SUITE = Path(__file__).resolve().parents[1]


def write(root: Path, files: dict[str, str]) -> None:
    """Write each path with the given text, creating directories."""
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def test_suite_defaults_apply_when_the_project_says_nothing(tmp_path: Path) -> None:
    cfg = load(tmp_path, SUITE)
    assert cfg.py_version == "3.11"
    assert cfg.src_dir == "."
    assert cfg.main_package == ""
    assert cfg.profile("test").may_import == [
        "main",
        "business",
        "test",
        "vendor",
    ]
    assert cfg.profile("main").module_docstring is True
    assert cfg.profile("test").module_docstring is False


def test_project_config_is_merged_table_by_table(tmp_path: Path) -> None:
    write(
        tmp_path,
        {
            "config/ci.toml": """
main-package = "app"
comment-width = 100

[profiles.main]
may-import = ["main", "business"]

[layers]
order = ["core", "ui"]

[size]
large = 500
""",
        },
    )
    cfg = load(tmp_path, SUITE)
    assert cfg.main_package == "app"
    assert cfg.comment_width == 100
    assert cfg.profile("main").may_import == ["main", "business"]
    # Untouched keys keep the suite's answer.
    assert cfg.size.large == 500
    assert cfg.size.window == 4
    assert cfg.layers.order == ["core", "ui"]


def test_comment_width_follows_the_projects_ruff_line_length(tmp_path: Path) -> None:
    write(
        tmp_path,
        {
            "pyproject.toml": '[tool.ruff]\nline-length = 100\n',
            "config/ci.toml": 'main-package = "app"\n',
        },
    )
    assert load(tmp_path, SUITE).comment_width == 100


def test_an_explicit_comment_width_wins_over_ruff(tmp_path: Path) -> None:
    write(
        tmp_path,
        {
            "pyproject.toml": "[tool.ruff]\nline-length = 100\n",
            "config/ci.toml": "comment-width = 72\n",
        },
    )
    assert load(tmp_path, SUITE).comment_width == 72


def test_get_and_env_render_every_shell_reader(tmp_path: Path) -> None:
    write(tmp_path, {"config/ci.toml": 'main-package = "app"\n'})
    cfg = load(tmp_path, SUITE)
    assert get(cfg, "main-package") == "app"
    assert get(cfg, "py-version") == "3.11"
    rendered = env(cfg)
    assert "CI_MAIN_PACKAGE='app'" in rendered
    assert "CI_SRC_DIR='.'" in rendered


def test_py_tag_and_version_tuple_spell_versions() -> None:
    assert py_tag("3.11") == "py311"
    assert py_tag("3.9") == "py39"
    assert version_tuple("3.11.2") == (3, 11, 2)
    assert version_tuple("3.11") < version_tuple("3.12.0")


def test_flat_layout_classifies_main_and_business(repo) -> None:
    root = repo(
        {
            "app/__init__.py": '"""The package."""\n',
            "app/cli.py": '"""Entry."""\n',
            "app/core/__init__.py": '"""Core."""\n',
            "app/core/engine.py": '"""Engine."""\n',
            "tests/test_cli.py": '"""Tests."""\n',
            "tools/build.py": '"""Tooling."""\n',
            "vendor/lib.py": '"""Vendored."""\n',
            "setup.py": '"""Root script."""\n',
        },
        config='main-package = "app"\n',
    )
    cfg = load(root, SUITE)
    got = {rel: name for name, rel in f.discover(root, cfg)}
    assert got["app/cli.py"] == "main"
    assert got["app/core/engine.py"] == "business"
    assert got["tests/test_cli.py"] == "test"
    assert got["tools/build.py"] == "tooling"
    assert got["vendor/lib.py"] == "vendor"
    assert got["setup.py"] == "tooling"


def test_src_layout_is_classified_under_the_source_root(repo) -> None:
    root = repo(
        {
            "src/app/__init__.py": '"""The package."""\n',
            "src/app/cli.py": '"""Entry."""\n',
            "src/app/deep/__init__.py": '"""Deep."""\n',
            "src/app/deep/engine.py": '"""Engine."""\n',
            "tests/test_deep.py": '"""Tests."""\n',
        },
        config='src-dir = "src"\nmain-package = "app"\n',
    )
    cfg = load(root, SUITE)
    got = {rel: name for name, rel in f.discover(root, cfg)}
    assert got["src/app/cli.py"] == "main"
    assert got["src/app/deep/engine.py"] == "business"
    assert f.module_name("src/app/deep/engine.py", cfg) == "app.deep.engine"
    assert f.unit_of("src/app/deep/engine.py", f.package_dirs(root, cfg), cfg) == "app.deep"


def test_import_index_names_every_module_including_packages(repo) -> None:
    root = repo(
        {
            "app/__init__.py": '"""The package."""\n',
            "app/cli.py": '"""Entry."""\n',
            "app/core/__init__.py": '"""Core."""\n',
        },
        config='main-package = "app"\n',
    )
    cfg = load(root, SUITE)
    index = f.module_index(root, cfg)
    assert index["app"] == "app/__init__.py"
    assert index["app.core"] == "app/core/__init__.py"
    assert index["app.cli"] == "app/cli.py"
    assert f.package_names(root, cfg) == ["app"]
