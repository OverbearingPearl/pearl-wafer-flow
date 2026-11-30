"""One test per check: the violation it names, and the clean case it allows.

The checks are pure functions of (root, policy, file list), so a test is a
repository written to disk and the findings read back. Every assertion names
the check and the file, because a check that fires on the wrong file is as
wrong as one that does not fire.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from ci_tools import files as f
from ci_tools.checks import CHECKS, Context
from ci_tools.config import CLASSES, load

SUITE = Path(__file__).resolve().parents[1]

CLEAN_MODULE = '''"""app --- what this module is for."""

VALUE = 1
'''


def findings(root: Path, name: str, wanted: list[str] | None = None):
    """Run one check over a repository and return its findings."""
    cfg = load(root, SUITE)
    chosen = wanted or f.files_of(root, cfg, set(CLASSES))
    return CHECKS[name](Context(root, cfg, chosen))


def check_ids(records) -> set[tuple[str, str]]:
    """The (check, file) pairs a run reported, for readable assertions."""
    return {(item.check, item.file) for item in records}


def test_docstring_asks_every_public_symbol(repo) -> None:
    root = repo(
        {
            "app/__init__.py": CLEAN_MODULE,
            "app/cli.py": '''"""app.cli --- entry."""


class Widget:
    def render(self):
        return 1


def _helper():
    return 2


def main():
    return 3
''',
        },
        config='main-package = "app"\n',
    )
    messages = [item.message for item in findings(root, "docstring")]
    assert "public class `Widget` has no docstring" in messages
    assert "public method `render` has no docstring" in messages
    assert "public function `main` has no docstring" in messages
    assert not any("_helper" in message for message in messages)


def test_docstring_leaves_test_double_methods_alone(repo) -> None:
    root = repo(
        {
            "app/__init__.py": CLEAN_MODULE,
            "tests/test_engine.py": (
                '"""tests.test_engine --- the engine tests."""\n\n'
                "\n"
                "class FakeMachine:\n"
                '    """A machine that records instead of running."""\n'
                "\n"
                "    def decide(self):\n"
                "        return []\n"
            ),
        },
        config='main-package = "app"\n',
    )
    assert findings(root, "docstring") == []


def test_docstring_exempts_test_functions(repo) -> None:
    suite_test = (
        '"""test_suite --- tests for the suite itself."""\n\n'
        "\n"
        "def test_self():\n"
        "    assert True\n"
    )
    root = repo(
        {
            "tests/test_cli.py": (
                '"""tests --- the tests."""\n\n'
                "\n"
                "def test_runs():\n"
                "    assert True\n"
            ),
            # The suite's own tests sit under ci/, which is tooling, and they
            # are still tests: the exemption follows the filename.
            "ci/tests/test_suite.py": suite_test,
            "ci/tools/helper.py": (
                '"""helper --- a tool."""\n\n\n'
                "def untested():\n"
                "    return 1\n"
            ),
        },
    )
    found = findings(root, "docstring")
    # A test function is exempt; the tool beside it is not.
    assert [item.message for item in found] == [
        "public function `untested` has no docstring"
    ]


def test_build_reports_a_syntax_error(repo) -> None:
    root = repo({"app/__init__.py": CLEAN_MODULE, "app/broken.py": "def oops(:\n"})
    found = findings(root, "build")
    assert ("build", "app/broken.py") in check_ids(found)
    assert any(item.line == 1 for item in found)


def test_blank_lines_flags_the_leading_line_and_the_run_of_three(repo) -> None:
    root = repo(
        {
            "app/__init__.py": CLEAN_MODULE,
            "app/lead.py": '\n"""app.lead --- entry."""\n',
            "app/gap.py": '"""app.gap --- entry."""\na = 1\n\n\n\nb = 2\n',
        },
        config='main-package = "app"\n',
    )
    found = findings(root, "blank-lines")
    assert ("blank-lines", "app/lead.py") in check_ids(found)
    assert ("blank-lines", "app/gap.py") in check_ids(found)


def test_module_docstring_is_required_for_business_code(repo) -> None:
    root = repo(
        {
            "app/__init__.py": CLEAN_MODULE,
            "app/cli.py": "VALUE = 1\n",
            "app/core/__init__.py": '"""app.core --- internals."""\n',
            "app/core/engine.py": "VALUE = 2\n",
            "tests/test_x.py": "import os\n",
        },
        config='main-package = "app"\n',
    )
    found = findings(root, "module-docstring")
    assert ("module-docstring", "app/cli.py") in check_ids(found)
    assert ("module-docstring", "app/core/engine.py") in check_ids(found)
    assert not any(item.file == "app/core/__init__.py" for item in found)


def test_module_docstring_accepts_a_comment_where_it_is_optional(repo) -> None:
    root = repo(
        {
            "tests/test_x.py": "# the comment a script opens with\nimport os\n",
            "tests/__init__.py": "",
            "README.md": "# Title\n",
        },
    )
    assert findings(root, "module-docstring") == []


def test_comment_width_leaves_urls_alone(repo) -> None:
    long_comment = "# " + "word " * 20
    root = repo(
        {
            "app/__init__.py": CLEAN_MODULE,
            "app/wide.py": '"""app.wide --- entry."""\n%s\nURL = "x"\n' % long_comment,
            "app/link.py": '"""app.link --- entry."""\n# see https://example.com/%s\n'
            % ("a" * 100),
        },
        config='main-package = "app"\n',
    )
    found = findings(root, "comment-width")
    assert ("comment-width", "app/wide.py") in check_ids(found)
    assert not any(item.file == "app/link.py" for item in found)


def test_banned_construct_reads_the_policy(repo) -> None:
    root = repo(
        {
            "app/__init__.py": CLEAN_MODULE,
            "app/cli.py": '"""app.cli --- entry."""\nprint("hi")\n',
        },
        config='main-package = "app"\n'
        '[[banned]]\npattern = "\\\\bprint\\\\s*\\\\("\n'
        'suggestion = "use the logger"\n',
    )
    messages = [item.message for item in findings(root, "banned-construct")]
    assert any("use the logger" in message for message in messages)


def test_meta_info_requires_the_project_metadata(repo) -> None:
    root = repo(
        {
            "pyproject.toml": '[project]\nname = "app"\nrequires-python = ">=3.11"\n',
        },
    )
    messages = sorted(item.message for item in findings(root, "meta-info"))
    assert "[project] is missing `version`" in messages
    assert "[project] is missing `description`" in messages
    assert "[project] is missing `license`" in messages


def test_meta_info_ignores_a_pyproject_without_a_project_table(repo) -> None:
    root = repo({"pyproject.toml": "[tool.ruff]\nline-length = 100\n"})
    assert findings(root, "meta-info") == []


def test_module_name_wants_lower_snake_case(repo) -> None:
    root = repo(
        {
            "app/__init__.py": CLEAN_MODULE,
            "app/BadName.py": '"""app.BadName --- entry."""\n',
        },
        config='main-package = "app"\n',
    )
    assert ("module-name", "app/BadName.py") in check_ids(
        findings(root, "module-name")
    )


def test_package_prefix_names_every_top_level_package(repo) -> None:
    root = repo(
        {
            "app/__init__.py": CLEAN_MODULE,
            "other/__init__.py": '"""other --- a stray package."""\n',
        },
        config='main-package = "app"\npackage-prefix = "app"\n',
    )
    messages = [item.message for item in findings(root, "package-prefix")]
    assert any("other" in message for message in messages)


def test_naming_flags_a_class_that_is_not_camel_case(repo) -> None:
    root = repo(
        {
            "app/__init__.py": CLEAN_MODULE,
            "app/cli.py": '''"""app.cli --- entry."""


class lower_case:
    """A class."""


def UpperCase():
    """A function."""
''',
        },
        config='main-package = "app"\n',
    )
    messages = [item.message for item in findings(root, "naming")]
    assert "class `lower_case` is not CamelCase" in messages
    assert "function `UpperCase` is not snake_case" in messages


def test_test_suffix_keeps_tests_out_of_the_shipped_package(repo) -> None:
    root = repo(
        {
            "app/__init__.py": CLEAN_MODULE,
            "app/test_thing.py": '"""app.test_thing --- ships with the package."""\n',
            "tests/test_ok.py": '"""tests.test_ok --- in its place."""\n',
        },
        config='main-package = "app"\n',
    )
    found = findings(root, "test-suffix")
    assert ("test-suffix", "app/test_thing.py") in check_ids(found)
    assert not any(item.file == "tests/test_ok.py" for item in found)


def test_dependency_direction_reads_the_profiles(repo) -> None:
    root = repo(
        {
            "app/__init__.py": CLEAN_MODULE,
            "app/cli.py": '"""app.cli --- entry."""\nfrom app.core import engine\n',
            "app/core/__init__.py": '"""app.core --- internals."""\n',
            "app/core/engine.py": '"""app.core.engine --- work."""\n',
            "tools/script.py": '"""tools.script --- a script."""\n'
            "from app.core import engine\n",
        },
        config='main-package = "app"\n',
    )
    found = findings(root, "dependency-direction")
    assert ("dependency-direction", "tools/script.py") in check_ids(found)
    assert not any(item.file == "app/cli.py" for item in found)


def test_requires_python_may_not_undercut_the_suite(repo) -> None:
    root = repo(
        {"pyproject.toml": '[project]\nname = "app"\nrequires-python = ">=3.9,<4"\n'}
    )
    messages = [item.message for item in findings(root, "requires-python")]
    assert any("3.11" in message for message in messages)


def test_target_version_must_match_the_configured_interpreter(repo) -> None:
    root = repo(
        {"pyproject.toml": '[tool.ruff]\ntarget-version = "py39"\n'},
    )
    messages = [item.message for item in findings(root, "target-version")]
    assert any("py311" in message for message in messages)


def test_text_hygiene_reads_every_tracked_file(repo) -> None:
    root = repo(
        {
            "app/__init__.py": CLEAN_MODULE,
            "app/crlf.py": '"""app.crlf --- entry."""\r\nVALUE = 1\r\n',
            "app/trailing.py": '"""app.trailing --- entry."""\nVALUE = 1  \n',
        },
        config='main-package = "app"\n',
    )
    found = findings(root, "text-hygiene")
    assert ("text-hygiene", "app/crlf.py") in check_ids(found)
    assert ("text-hygiene", "app/trailing.py") in check_ids(found)


def test_policy_reports_a_configuration_that_contradicts_itself(repo) -> None:
    root = repo(
        {
            "app/__init__.py": CLEAN_MODULE,
            "config/ci.toml": 'main-package = "app"\n\n[[banned]]\npattern = "("\n',
        },
    )
    found = findings(root, "policy")
    assert any("does not compile" in item.message for item in found)


def test_policy_reports_a_layer_naming_no_package(repo) -> None:
    root = repo(
        {
            "app/__init__.py": CLEAN_MODULE,
            "config/ci.toml": '[layers]\norder = ["core"]\n'
            '[layers.members]\ncore = ["app.missing"]\n',
        },
    )
    messages = [item.message for item in findings(root, "policy")]
    assert any("app.missing" in message for message in messages)


def test_project_neutral_keeps_the_suite_generic(repo) -> None:
    root = repo(
        {
            "app/__init__.py": CLEAN_MODULE,
            "ci/tools/helper.py": '"""ci.tools.helper --- a tool."""\nNAME = "app"\n',
            "ci/templates/ci.toml": '# package-prefix = "app"\n',
        },
        config='main-package = "app"\npackage-prefix = "app"\n',
    )
    found = findings(root, "project-neutral")
    assert ("project-neutral", "ci/tools/helper.py") in check_ids(found)
    assert not any(item.file == "ci/templates/ci.toml" for item in found)


def test_doc_links_resolve_paths_and_anchors(repo) -> None:
    root = repo(
        {
            "README.md": "# Title\n\n[a](docs/missing.md)\n[b](docs/page.md#nowhere)\n"
            "[c](docs/page.md#what-it-is)\n",
            "docs/page.md": "# Page\n\n## What it is\n",
        },
    )
    messages = [item.message for item in findings(root, "doc-links")]
    assert any("broken link target `docs/missing.md`" in message for message in messages)
    assert any("broken anchor `#nowhere`" in message for message in messages)
    assert not any("what-it-is" in message for message in messages)


def test_docstring_name_matches_the_module_it_sits_in(repo) -> None:
    root = repo(
        {
            "app/__init__.py": CLEAN_MODULE,
            "app/cli.py": '"""app.other --- entry."""\n',
        },
        config='main-package = "app"\n',
    )
    messages = [item.message for item in findings(root, "docstring-name")]
    assert any("names `app.other`" in message for message in messages)


def test_adr_format_wants_options_and_a_cost(repo) -> None:
    root = repo(
        {
            "docs/decisions/0001-first.md": "# 1. First\n\nDate: 2026-01-01\n\n"
            "## Status\n\nAccepted\n\n## Context\n\nWhy.\n\n## Decision\n\nThis.\n\n"
            "## Consequences\n\nThat.\n",
            "docs/decisions/0000-template.md": "# Template\n",
        },
    )
    messages = [item.message for item in findings(root, "adr-format")]
    assert any("`## Options considered`" in message for message in messages)
    assert any("Cost:" in message for message in messages)
    assert not any("0000-" in item.file for item in findings(root, "adr-format"))


def test_layer_order_reads_the_stack_bottom_up(repo) -> None:
    root = repo(
        {
            "app/__init__.py": CLEAN_MODULE,
            "app/core/__init__.py": '"""app.core --- the bottom layer."""\n',
            "app/core/kernel.py": '"""app.core.kernel --- work."""\n',
            "app/ui/__init__.py": '"""app.ui --- the top layer."""\n'
            "from app.core import kernel\n",
            "app/core/back.py": '"""app.core.back --- work."""\n'
            "from app.ui import view\n",
            "app/ui/view.py": '"""app.ui.view --- a view."""\n',
        },
        config='main-package = "app"\n\n[layers]\norder = ["core", "ui"]\n'
        '[layers.members]\ncore = ["app.core"]\nui = ["app.ui"]\n',
    )
    found = findings(root, "layer-order")
    assert ("layer-order", "app/core/back.py") in check_ids(found)
    assert not any(item.file == "app/ui/__init__.py" for item in found)


def test_layer_order_lets_a_declared_package_cover_its_subpackages(repo) -> None:
    root = repo(
        {
            "app/__init__.py": CLEAN_MODULE,
            "app/core/__init__.py": '"""app.core --- the bottom layer."""\n',
            "app/ui/__init__.py": '"""app.ui --- the top layer."""\n',
            "app/ui/sections/__init__.py": '"""app.ui.sections --- panels."""\n',
            "app/ui/sections/page.py": (
                '"""app.ui.sections.page --- a page."""\n'
                "from app.core import kernel\n"
            ),
        },
        config='main-package = "app"\n\n[layers]\norder = ["core", "ui"]\n'
        '[layers.members]\ncore = ["app.core"]\nui = ["app.ui"]\n',
    )
    found = findings(root, "layer-order")
    assert not any("sections" in item.message for item in found)


def test_dependency_direction_allows_the_package_face(repo) -> None:
    root = repo(
        {
            "app/__init__.py": '"""app --- what this module is for."""\n\nVERSION = "1"\n',
            "app/cli.py": '"""app.cli --- entry."""\n',
            "app/feature/__init__.py": '"""app.feature --- a feature."""\n',
            "app/feature/page.py": (
                '"""app.feature.page --- a page."""\n'
                "from app import VERSION\n"
            ),
        },
        config='main-package = "app"\n',
    )
    assert findings(root, "dependency-direction") == []


def test_dependency_direction_still_refuses_the_entry_module(repo) -> None:
    root = repo(
        {
            "app/__init__.py": '"""app --- what this module is for."""\n',
            "app/cli.py": '"""app.cli --- entry."""\n\n\ndef main():\n    return 1\n',
            "app/feature/__init__.py": '"""app.feature --- a feature."""\n',
            "app/feature/page.py": (
                '"""app.feature.page --- a page."""\n'
                "from app.cli import main\n"
            ),
        },
        config='main-package = "app"\n',
    )
    messages = [item.message for item in findings(root, "dependency-direction")]
    assert messages == [
        "module `app/feature/page.py` (business) may not import "
        "`app.cli` (main)"
    ]


def test_layer_order_wants_every_package_placed(repo) -> None:
    root = repo(
        {
            "app/__init__.py": CLEAN_MODULE,
            "app/core/__init__.py": '"""app.core --- the bottom layer."""\n',
            "app/core/engine.py": '"""app.core.engine --- work."""\n',
            "app/loose/__init__.py": '"""app.loose --- placed nowhere."""\n',
            "app/loose/thing.py": '"""app.loose.thing --- work."""\n',
        },
        config='main-package = "app"\n\n[layers]\norder = ["core"]\n'
        '[layers.members]\ncore = ["app.core"]\n',
    )
    messages = [item.message for item in findings(root, "layer-order")]
    assert any("`app.loose` is in no layer" in message for message in messages)


def test_stub_orphans_finds_the_leftover_raise(repo) -> None:
    root = repo(
        {
            "app/__init__.py": CLEAN_MODULE,
            "app/core/__init__.py": '"""app.core --- internals."""\n',
            "app/core/engine.py": '"""app.core.engine --- work."""\n'
            "def run():\n"
            '    """Run it."""\n'
            "    raise NotImplementedError\n",
        },
        config='main-package = "app"\n',
    )
    assert ("stub-orphans", "app/core/engine.py") in check_ids(
        findings(root, "stub-orphans")
    )


@pytest.mark.skipif(shutil.which("ruff") is None, reason="ruff is not installed")
def test_ruff_reports_the_projects_own_diagnostics(repo) -> None:
    root = repo(
        {
            "pyproject.toml": '[tool.ruff]\nline-length = 88\n',
            "app/__init__.py": CLEAN_MODULE,
            "app/cli.py": '"""app.cli --- entry."""\nimport os\n',
        },
        config='main-package = "app"\n',
    )
    messages = [item.message for item in findings(root, "ruff")]
    assert any("F401" in message for message in messages)
