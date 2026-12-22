#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""冒烟：紧凑视图（最小视图）切换功能。

复现用户真实场景：从 main.py 启动 MainWindow（默认首页即 N6705C，不显式
切页）→ 验证按钮可见 → 触发紧凑视图 → 断言高度仅随可见 Quick Setup
收缩且无裁切 / 页面区块可见性 / 导航隐藏 →
退出紧凑 → 断言还原 → 紧凑态下程序切页（datalog）→ 断言自动退出紧凑
并还原全窗口。
运行：python tests/diag_compact_view.py
"""

import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import resource_path
from core.instruments import InstrumentManager

_DIAG_USER_DATA = tempfile.TemporaryDirectory(prefix="kk_lab_compact_diag_")


def _isolated_user_data_dir(*parts):
    path = os.path.join(_DIAG_USER_DATA.name, *parts)
    os.makedirs(path, exist_ok=True)
    return path


resource_path.get_user_data_dir = _isolated_user_data_dir
InstrumentManager.connect_async = lambda self, *args, **kwargs: None

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from ui.main_window import MainWindow, _COMPACT_VIEW_SIZE

FAILURES = []


def check(name, cond, detail=""):
    status = "PASS" if cond else "FAIL"
    print(f"[{status}] {name} {detail}")
    if not cond:
        FAILURES.append(name)


def check_full_view(win):
    page = win.n6705c_analyser_ui
    check("页面完整：top_bar", page.top_bar.isVisible())
    check("页面完整：channel 区", page.channel_interaction_frame.isVisible())
    check("页面完整：Quick Setup", page.batch_tools_panel.isVisible())
    check("页面完整：consumption 区", page.consumption_test_panel.isVisible())
    check("左导航可见", win.left_nav.isVisible())
    check("主顶栏图标可见", win.top_bar._icon_label.isVisible())
    check("主顶栏 KK LAB 可见", win.top_bar._title_label.isVisible())
    check("套件切换栏可见", win.n6705c_suite_ui._title_bar.isVisible())
    check("套件切换栏分割线可见", win.n6705c_suite_ui._title_bar_separator.isVisible())


def check_compact_view(win):
    page = win.n6705c_analyser_ui
    btn = win.top_bar.compact_view_button
    check("按钮选中", btn.isChecked())
    # 窗口级 hint 包含隐藏 Datalog 页；紧凑高度须只跟随可见 Quick Setup。
    page_min_h = page.minimumSizeHint().height()
    print(f"  [尺寸] h={win.height()} pageMin_h={page_min_h} w={win.width()}")
    if page.batch_collapsed:
        check("未连接紧凑空态高度不塌陷", 90 <= win.height() <= 180,
              f"实际 h={win.height()}")
        check("未连接紧凑空态英文提示可见", page._compact_empty_label.isVisible())
    else:
        check("已连接高度收缩到可见内容区间（约200px）", 190 <= win.height() <= 260,
              f"实际 h={win.height()}")
    check("当前 Analyser 页无纵向裁切", page.height() >= page_min_h,
          f"实际 page_h={page.height()} pageMin_h={page_min_h}")
    check("主顶栏完整未裁切", win.top_bar.geometry().bottom() < win.height(),
          f"top_bottom={win.top_bar.geometry().bottom()} window_h={win.height()}")
    check("宽度保持紧凑下限（双设备列不压缩）", win.width() >= _COMPACT_VIEW_SIZE[0],
          f"实际 w={win.width()}")
    check("页面仅 Quick Setup：top_bar 隐藏", not page.top_bar.isVisible())
    check("页面仅 Quick Setup：channel 区隐藏", not page.channel_interaction_frame.isVisible())
    check("页面仅 Quick Setup：Quick Setup 可见", page.batch_tools_panel.isVisible())
    if page.batch_toggle_btn.isEnabled():
        check("Quick Setup 已连接时展开", not page.batch_collapsed)
    else:
        check("Quick Setup 未连接时保持折叠", page.batch_collapsed)
    check("页面仅 Quick Setup：consumption 区隐藏", not page.consumption_test_panel.isVisible())
    check("左导航隐藏", not win.left_nav.isVisible())
    check("主顶栏图标保留", win.top_bar._icon_label.isVisible())
    check("主顶栏 KK LAB 保留", win.top_bar._title_label.isVisible())
    check("套件 Analyser/Datalog 切换栏隐藏", not win.n6705c_suite_ui._title_bar.isVisible())
    check("套件切换栏分割线隐藏", not win.n6705c_suite_ui._title_bar_separator.isVisible())


def run(win):
    page = win.n6705c_analyser_ui
    btn = win.top_bar.compact_view_button
    geo_before = win.geometry()

    print("=== 初始（N6705C Analyser 页，全窗口视图） ===")
    check("按钮可见", btn.isVisible())
    check("按钮未选中", not btn.isChecked())
    check_full_view(win)
    print(f"  窗口 geometry: {geo_before}")

    print("=== 触发紧凑视图 ===")
    btn.setChecked(True)

    def after_in():
        check_compact_view(win)

        print("=== 退出紧凑视图 ===")
        btn.setChecked(False)

        def after_out():
            check("窗口还原尺寸", win.geometry().size() == geo_before.size(),
                  f"实际 {win.geometry()} vs 期望 {geo_before}")
            check_full_view(win)
            check("按钮未选中", not btn.isChecked())

            print("=== 紧凑态下程序切页（datalog）===")
            btn.setChecked(True)

            def after_in2():
                check_compact_view(win)
                win.n6705c_suite_ui.switch_page("datalog")

                def after_away():
                    check("切离后按钮隐藏", not btn.isVisible())
                    check("切离后自动退出紧凑态", not win._compact_view)
                    check("切离后窗口恢复全窗口尺寸", win.geometry().size() == geo_before.size(),
                          f"实际 {win.geometry()} vs 期望 {geo_before}")
                    check("切离后左导航还原", win.left_nav.isVisible())
                    # 切回 analyser 验证页面区块已随紧凑退出同步还原
                    win.n6705c_suite_ui.switch_page("analyser")

                    def after_back():
                        check_full_view(win)
                        print(f"\n结果: {'全部通过' if not FAILURES else '失败项 ' + str(FAILURES)}")
                        QApplication.instance().quit()

                    QTimer.singleShot(150, after_back)

                QTimer.singleShot(150, after_away)

            QTimer.singleShot(150, after_in2)

        QTimer.singleShot(150, after_out)

    QTimer.singleShot(150, after_in)


def main():
    app = QApplication(sys.argv)
    win = MainWindow(with_ai=False)
    win.show()
    # 不显式切页：默认首页即 N6705C Analyser（复现 main.py 真实场景）
    QTimer.singleShot(1500, lambda: run(win))
    app.exec()
    win.close()
    app.processEvents()
    os._exit(1 if FAILURES else 0)


if __name__ == "__main__":
    main()
