#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Module Test Option A 主题适配冒烟。

校验：
1. module_dark_tokens() 采用 Option A 冷黑曜石 + Precision Teal（不影响 dark_tokens()）；
2. module_dark.qss 渲染无残留占位符、含结果表表头与右侧分割线规则；
3. ModuleTestUI 实例化后顶层/子页合并注入 controls + table + module_dark，控件结构不变。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from ui.theme.theme import load_qss
from ui.theme.tokens import dark_tokens, module_dark_tokens


def check_tokens() -> None:
    d, m = dark_tokens(), module_dark_tokens()
    assert m.name == "module_dark"
    assert m.surface_page == "#0b0e14"
    assert m.surface_card == "#121720"
    assert m.accent_default == "#15d1a3"
    assert m.table_row_h == 34 and d.table_row_h == 26
    assert d.surface_page == "#050b1a" and d.accent_default == "#5b3df5"
    print("[OK] module_dark_tokens 为 Option A 冷黑曜石 + Precision Teal（全局 dark_tokens 不受影响）")


def check_qss_render() -> None:
    from ui.pages.module_test._sections.module_theme import (
        _OVERRIDES, _icon_overrides)
    text = load_qss("module_dark", module_dark_tokens(),
                    **_OVERRIDES, **_icon_overrides())
    assert "$" not in text, "存在未替换占位符"
    assert "#0b0e14" in text and "#15d1a3" in text
    assert "#ModuleTestShell" in text
    assert "#resultTablePanel QHeaderView::section" in text
    assert "QSplitter#moduleRightSplitter" in text
    print("[OK] module_dark.qss 渲染完整、无占位残留")


def check_page_build() -> None:
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    _ = app
    from ui.pages.module_test.module_test_ui import ModuleTestUI
    w = ModuleTestUI()
    assert w.objectName() == "ModuleTestShell"
    assert "CommandBar" in w.styleSheet(), "顶层缺 module_dark 顶栏规则"
    assert "QFrame#Toast" in w.styleSheet(), "顶层缺 controls 共享规则"
    w.set_current_test("dcdc")
    for sub, name in ((w.ldo_test_ui, "ldo"), (w.dcdc_test_ui, "dcdc")):
        assert sub.objectName() == "ModuleTestSubPage", name
        assert "#ModuleTestSubPage" in sub.styleSheet(), name
        assert "#resultTablePanel QHeaderView::section" in sub.styleSheet(), name
        assert "QLineEdit[invalid=\"true\"]" in sub.styleSheet(), name
    assert w.stack.count() == 4 and w.command_bar is not None
    print("[OK] ModuleTestUI 实例化：顶层/子页样式合并注入完整，控件结构不变")


if __name__ == "__main__":
    check_tokens()
    check_qss_render()
    check_page_build()
    print("[PASS] Module Test Option A 主题冒烟全部通过")
