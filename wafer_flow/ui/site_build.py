"""静态演示站的构建 —— 把仿真内核打包成浏览器能加载的 zip，配上网页。

产物是一个纯静态目录：GitHub Actions 把它发布成 GitHub Pages，页面里的
Pyodide 解压 pkg.zip 后直接 import 项目自身的模块，所以站点跑的是同一份
引擎，而不是一份复制品。运行方式：`python -m wafer_flow.ui.site_build`。

刻意不打包 UI 层里依赖 Streamlit 与 Plotly 的部分：静态页面自己排版，
只借用 animator 的播放器模板。构建时会检查一遍模块顶层导入，防止哪天
有人顺手在顶层 import 了 streamlit，把整站拖成"加载失败"；函数内按需
导入仍然允许——animator 正是这样做到既能被页面复用，又只在 Streamlit
里才真的需要组件库。
"""

from __future__ import annotations

import argparse
import ast
import shutil
import sys
import zipfile
from pathlib import Path

from wafer_flow import __version__

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web"
INCLUDE = "wafer_flow/**/*.py"
SKIP = (
    "wafer_flow/cli.py",
    "wafer_flow/ui/app.py",
    "wafer_flow/ui/sections/*.py",
    "wafer_flow/ui/site_build.py",
    "wafer_flow/ui/theme.py",
    "wafer_flow/ui/components/gantt.py",
)
FORBIDDEN = frozenset({"streamlit", "plotly"})
NESTED = (ast.If, ast.Try, ast.With, ast.AsyncWith, ast.ClassDef, ast.For, ast.While)
# 固定时间戳：同样的源码产出同样的 zip，构建可复现，diff 也不抖动。
EPOCH = (1980, 1, 1, 0, 0, 0)


def sources() -> list[Path]:
    """要打进 pkg.zip 的模块，按路径排序。"""
    found = [
        path
        for path in sorted(ROOT.glob(INCLUDE))
        if not any(path.relative_to(ROOT).as_posix() == pat or path.match(pat) for pat in SKIP)
    ]
    return found


def _label(path: Path) -> str:
    """报错信息里的短路径：仓库内的相对路径，仓库外只给文件名。"""
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return path.name


def _top_level_imports(node: ast.AST) -> list[tuple[str, int]]:
    """模块导入时就会执行的导入：(模块根名, 行号)。函数体里的不算。"""
    found: list[tuple[str, int]] = []
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.Import):
            found.extend((alias.name.split(".")[0], child.lineno) for alias in child.names)
        elif isinstance(child, ast.ImportFrom):
            if child.module and child.level == 0:
                found.append((child.module.split(".")[0], child.lineno))
        elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            continue
        elif isinstance(child, NESTED):
            found.extend(_top_level_imports(child))
    return found


def check_imports(files: list[Path]) -> None:
    """拒绝在模块顶层拉进浏览器里装不下的 UI 库。"""
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for name, line in _top_level_imports(tree):
            if name in FORBIDDEN:
                raise SystemExit(
                    f"site_build: {_label(path)}:{line} imports {name} at module level; "
                    "the bundled engine must load in the browser without it"
                )


def build(out: Path) -> None:
    """把 web/ 与 pkg.zip 写进 out，并把版本号注入首页。"""
    files = sources()
    check_imports(files)

    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    for name in ("index.html", "style.css", "app.js"):
        text = (WEB / name).read_text(encoding="utf-8")
        (out / name).write_text(text.replace("__VERSION__", __version__), encoding="utf-8")

    # pkg.zip 里装的是源码，Apache-2.0 第 4 条要求许可证随作品一起交到接收者手上，
    # 所以网页边上必须有一份 LICENSE；有 NOTICE 的项目同理。
    for name in ("LICENSE", "NOTICE"):
        if (ROOT / name).is_file():
            shutil.copyfile(ROOT / name, out / name)

    pkg = out / "pkg.zip"
    with zipfile.ZipFile(pkg, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            rel = path.relative_to(ROOT).as_posix()
            info = zipfile.ZipInfo(rel, date_time=EPOCH)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, path.read_bytes())

    total = sum(p.stat().st_size for p in out.iterdir())
    print(f"site_build: {len(files)} modules -> {_label(pkg)}")
    print(f"site_build: {_label(out)}/ ready ({total / 1024:.0f} KiB)")


def main(argv: list[str] | None = None) -> int:
    """命令行入口：`python -m wafer_flow.ui.site_build [--out DIR]`。"""
    parser = argparse.ArgumentParser(description="build the GitHub Pages demo")
    parser.add_argument("--out", default="build/site", help="output directory (default: build/site)")
    args = parser.parse_args(argv)
    build(ROOT / args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
