#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""left_nav 固定实体宽度、密度与最小窗口约束冒烟验证（offscreen）。"""

import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["KK_LAB_WITH_AI"] = os.environ.get("SMOKE_AI", "0")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import resource_path
from core.instruments import InstrumentManager

_SMOKE_USER_DATA = tempfile.TemporaryDirectory(prefix="kk_lab_nav_smoke_")


def _isolated_user_data_dir(*parts):
    path = os.path.join(_SMOKE_USER_DATA.name, *parts)
    os.makedirs(path, exist_ok=True)
    return path


resource_path.get_user_data_dir = _isolated_user_data_dir
InstrumentManager.connect_async = lambda self, *args, **kwargs: None

from ui.widgets.config_memory import ConfigMemory

ConfigMemory.bind = lambda self, *args, **kwargs: None
ConfigMemory.watch = lambda self, *args, **kwargs: None
ConfigMemory.restore = lambda self: None
ConfigMemory.save_now = lambda self: None

from PySide6.QtCore import QAbstractAnimation, QEvent, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QScrollArea, QSizePolicy

QSettings.setDefaultFormat(QSettings.IniFormat)
QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, _SMOKE_USER_DATA.name)
app = QApplication(sys.argv)

from ui.main_window import MainWindow  # noqa: E402
from ui.nav_controller import (  # noqa: E402
    SIDEBAR_COLLAPSED_WIDTH,
    SIDEBAR_EXPANDED_WIDTH,
    SidebarGroupHeader,
)

_SMOKE_SETTINGS = QSettings(
    os.path.join(_SMOKE_USER_DATA.name, "main_window.ini"), QSettings.IniFormat
)
MainWindow._main_window_settings = lambda self: _SMOKE_SETTINGS

results = []


def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(f"[{'PASS' if cond else 'FAIL'}] {name} {detail}")


def wait_until(predicate, timeout=1500):
    for _ in range(timeout // 20):
        if predicate():
            return True
        QTest.qWait(20)
    return predicate()


def button_positions():
    return [
        button.mapTo(left_nav, button.rect().topLeft())
        for button in nav.nav_button_group.buttons()
    ]


def expand_sidebar():
    nav._animate_sidebar(True)
    return wait_until(
        lambda: overlay.width() == SIDEBAR_EXPANDED_WIDTH
        and nav._sidebar_animation.state() != QAbstractAnimation.Running
    )


def collapse_sidebar():
    nav._animate_sidebar(False)
    return wait_until(
        lambda: overlay.width() == SIDEBAR_COLLAPSED_WIDTH
        and nav._sidebar_animation.state() != QAbstractAnimation.Running
    )


win = MainWindow(with_ai=os.environ["KK_LAB_WITH_AI"] not in ("0", "false", "off", "no"))
win.show()
app.processEvents()
win._page_switch_geometry = None
win.setGeometry(0, 0, 1200, 900)
app.processEvents()
nav = win.nav
left_nav = win.left_nav
overlay = win.left_nav_overlay

if getattr(win, "with_ai", False):
    check("AI 面板最小宽 260", win.ai_panel.minimumWidth() == 260)
    check("outer_splitter 存在且禁折叠",
          win.outer_splitter is not None and not win.outer_splitter.childrenCollapsible())
    win.resize(1280, 760)
    win._ai_panel_width = 571
    win.top_bar.ai_panel_button.setChecked(True)
    app.processEvents()
    check("AI 面板打开可见", win.ai_panel.isVisible())
    check("1280 宽 AI 面板钳制到 40% 内",
          win.ai_panel.width() <= int(win.outer_splitter.width() * 0.40) + 1)
    check("1280 宽主内容区 >=640", win.right_content.width() >= 640,
          f"got {win.right_content.width()}")
    check("窄窗被动收缩不覆盖偏好宽度", win._ai_panel_width == 571)
    win.resize(966, 640)
    app.processEvents()
    check("966 最小窗 AI 面板 <=40%",
          win.ai_panel.width() <= int(win.outer_splitter.width() * 0.40) + 1)
    check("966 最小窗主内容区保持可用", win.right_content.width() >= 640,
          f"got {win.right_content.width()}")
    win.resize(1600, 900)
    app.processEvents()
    check("宽屏恢复用户偏好宽度", win.ai_panel.width() == 571,
          f"got {win.ai_panel.width()}")
    win.top_bar.ai_panel_button.setChecked(False)
    app.processEvents()

check("minimumSize == 966x640", win.minimumWidth() == 966 and win.minimumHeight() == 640)
win.resize(800, 500)
app.processEvents()
check("resize(800,500) 被钳制到 >=966x640",
      win.width() >= 966 and win.height() >= 640)

check("覆盖视口默认 52px", overlay.width() == SIDEBAR_COLLAPSED_WIDTH,
      f"got {overlay.width()}")
check("实体导航始终固定 187px",
      left_nav.width() == SIDEBAR_EXPANDED_WIDTH
      and left_nav.minimumWidth() == SIDEBAR_EXPANDED_WIDTH
      and left_nav.maximumWidth() == SIDEBAR_EXPANDED_WIDTH)
check("splitter 默认占位 52px",
      win.main_splitter.sizes()[0] == SIDEBAR_COLLAPSED_WIDTH,
      f"got {win.main_splitter.sizes()}")
scroll = nav.nav_scroll_area
check("滚动区存在且为 QScrollArea", isinstance(scroll, QScrollArea))
check("滚动区 widgetResizable", scroll.widgetResizable())
check("横向滚动条 AlwaysOff", scroll.horizontalScrollBarPolicy() == Qt.ScrollBarAlwaysOff)
check("滚动区垂直 Expanding", scroll.sizePolicy().verticalPolicy() == QSizePolicy.Expanding)
logo = left_nav.findChild(QLabel, "navLogo")
check("固定头部标题与 Pin 槽位",
      logo is not None and logo.text() == "NAVIGATION"
      and logo.parentWidget().height() == 28 and nav.pin_button.height() == 28)
bottom = win.status_panel.help_btn.parentWidget()
check("底部状态面板垂直 Fixed",
      bottom.sizePolicy().verticalPolicy() == QSizePolicy.Fixed)
headers = left_nav.findChildren(SidebarGroupHeader)
check("四个固定分组槽位", len(headers) == 4
      and all(header.height() == 16 and header.isVisible() for header in headers))

check("顶栏最小化/最大化按钮零间距",
      win.top_bar._max_btn.x() == win.top_bar._min_btn.x() + win.top_bar._min_btn.width())
check("顶栏最大化/关闭按钮零间距",
      win.top_bar._close_btn.x() == win.top_bar._max_btn.x() + win.top_bar._max_btn.width())
check("顶栏关闭按钮贴右缘",
      win.top_bar._close_btn.geometry().right() == win.top_bar.contentsRect().right())

collapsed_positions = button_positions()
splitter_sizes = win.main_splitter.sizes()
right_geometry = win.right_content.geometry()
check("展开动画完成", expand_sidebar())
app.processEvents()
check("展开前后 12 按钮 x/y 零跳变", button_positions() == collapsed_positions,
      f"before={collapsed_positions} after={button_positions()}")
check("展开不创建覆盖层高斯阴影", overlay.graphicsEffect() is None)
check("展开不改变 splitter 与主内容",
      win.main_splitter.sizes() == splitter_sizes
      and win.right_content.geometry() == right_geometry)
check("实体导航展开过程保持 187px", left_nav.width() == SIDEBAR_EXPANDED_WIDTH)
check("自绘渐变阴影仅在覆盖展开时显示", nav._sidebar_shadow.isVisible())
check("收起动画完成", collapse_sidebar())
check("收起后按钮坐标仍零跳变", button_positions() == collapsed_positions)


def check_density_icons(height):
    viewport = scroll.viewport()
    bad_bounds = []
    for button in nav.nav_button_group.buttons():
        icon = button.icon_label
        top_left = icon.mapTo(viewport, icon.rect().topLeft())
        if top_left.y() < 0 or top_left.y() + icon.height() > viewport.height():
            bad_bounds.append(button.title_label.text())
    check(f"{height} 高 12 图标完整可见", not bad_bounds, ",".join(bad_bounds))
    check(f"{height} 高分组槽位高度稳定",
          all(header.height() == 16 and header.isVisible() for header in headers))


win.resize(1100, 900)
app.processEvents()
check("900 高 → comfortable", nav._density == "comfortable")
check("comfortable 按钮高 36", nav.pmu_test_btn.height() == 36)
check_density_icons(900)

win.resize(1100, 640)
app.processEvents()
check("640 高 → dense", nav._density == "dense")
check("dense 按钮高 28", nav.pmu_test_btn.height() == 28)
check_density_icons(640)
dense_positions = button_positions()
check("dense 展开动画完成", expand_sidebar())
check("dense 展开前后坐标零跳变", button_positions() == dense_positions)
check("640 dense 展开无需滚动", not scroll.verticalScrollBar().isVisible())
check("dense 收起完成", collapse_sidebar())

win.resize(1100, 760)
app.processEvents()
check("760 高 → compact", nav._density == "compact", f"got {nav._density}")
check("compact 按钮高 32", nav.pmu_test_btn.height() == 32)
check_density_icons(760)
compact_positions = button_positions()
check("compact 展开动画完成", expand_sidebar())
check("compact 展开前后坐标零跳变", button_positions() == compact_positions)
check("760 compact 展开无需滚动", not scroll.verticalScrollBar().isVisible())
check("compact 收起完成", collapse_sidebar())

nav.module_test_btn.click()
app.processEvents()
check("点击 Module Test 切页", win.current_instrument_ui == "module_test")
nav.n6705c_power_analyzer_btn.click()
app.processEvents()
check("点击 N6705C 回首页", win.current_instrument_ui in ("power_analyser", "datalog"))
check("无子菜单点击后自动收起", collapse_sidebar())

win.top_bar.compact_view_button.setChecked(True)
QTest.qWait(120)
app.processEvents()
check("紧凑视图进入", win._compact_view is True and not win.left_nav.isVisible())
page = win.n6705c_analyser_ui
check("未连接紧凑空态提示可见", page._compact_empty_label.isVisible())
check("紧凑视图高度不塌陷且顶栏完整",
      win.height() >= win.top_bar.height() + 1 + 64
      and page.height() >= page.minimumSizeHint().height())
win.top_bar.compact_view_button.setChecked(False)
app.processEvents()
check("退出紧凑恢复最小尺寸 966x640",
      win.minimumWidth() == 966 and win.minimumHeight() == 640)
check("退出紧凑 left_nav 复显", win.left_nav.isVisible())
check("退出紧凑恢复 Unpinned 52px",
      not nav._sidebar_pinned and overlay.width() == SIDEBAR_COLLAPSED_WIDTH
      and win.left_nav_slot.width() == SIDEBAR_COLLAPSED_WIDTH)

nav.hide_all_submenus()
nav._sidebar_animation.stop()
nav._sidebar_expand_timer.stop()
nav._sidebar_collapse_timer.stop()
nav._submenu_hide_timer.stop()
win.close()
win.deleteLater()
app.processEvents()
QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
app.processEvents()
app.quit()
failed = [result for result in results if not result[1]]
print(f"\n=== {len(results) - len(failed)}/{len(results)} PASS ===", flush=True)
sys.exit(1 if failed else 0)
