"""分层守卫（根 AGENTS.md 硬红线 #2）：机器校验依赖方向，防止回归。

- `core/` 与 `instruments/` 禁 import `PySide6.QtWidgets`
- `core/` 与 `instruments/` 禁 import `ui`
- `ui/models/` 仅 QtCore/QtGui，禁 import `QtWidgets`

解析失败的文件跳过（语法错误由 ruff E9 负责）。
"""
from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {"__pycache__"}

QT_WIDGETS_FREE = ("core", "instruments")
UI_FREE = ("core", "instruments")
MODEL_DIR = "ui/models"


def _iter_py(top: str) -> list[Path]:
    base = ROOT / top
    if not base.is_dir():
        return []
    return [
        p
        for p in sorted(base.rglob("*.py"))
        if not any(part in SKIP_DIRS for part in p.relative_to(ROOT).parts)
    ]


def _imported_names(path: Path) -> set[str]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    except SyntaxError:
        return set()
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if module:
                names.add(module)
            for alias in node.names:
                names.add(f"{module}.{alias.name}" if module else alias.name)
    return names


def _violations(tops: tuple[str, ...], forbidden: tuple[str, ...]) -> list[str]:
    problems: list[str] = []
    for top in tops:
        for path in _iter_py(top):
            rel = path.relative_to(ROOT).as_posix()
            for name in sorted(_imported_names(path)):
                for bad in forbidden:
                    if name == bad or name.startswith(f"{bad}."):
                        problems.append(f"{rel}: import {name}")
                        break
    return problems


def test_core_and_instruments_do_not_import_qtwidgets() -> None:
    problems = _violations(QT_WIDGETS_FREE, ("PySide6.QtWidgets",))
    assert not problems, "core/ 与 instruments/ 禁依赖 QtWidgets：\n" + "\n".join(problems)


def test_core_and_instruments_do_not_import_ui() -> None:
    problems = _violations(UI_FREE, ("ui",))
    assert not problems, "core/ 与 instruments/ 禁依赖 ui/：\n" + "\n".join(problems)


def test_ui_models_do_not_import_qtwidgets() -> None:
    problems = _violations((MODEL_DIR,), ("PySide6.QtWidgets",))
    assert not problems, "ui/models/ 仅 QtCore/QtGui：\n" + "\n".join(problems)
