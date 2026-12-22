# -*- coding: utf-8 -*-
"""左侧导航 Hover Intent、子菜单与 Pin 交互回归（独立 offscreen 进程）。"""

import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["KK_LAB_WITH_AI"] = os.environ.get("SMOKE_AI", "0")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import resource_path
from core.instruments import InstrumentManager

_SMOKE_USER_DATA = tempfile.TemporaryDirectory(prefix="kk_lab_hover_smoke_")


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

from PySide6.QtCore import QAbstractAnimation, QEvent, QPoint, QSettings, Qt
from PySide6.QtGui import QColor, QCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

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


def move_cursor_outside():
    QTest.mouseMove(
        win.right_content, QPoint(win.right_content.width() - 20, 20)
    )


def hover_overlay():
    QTest.mouseMove(overlay, overlay.rect().center())
    QApplication.sendEvent(overlay, QEvent(QEvent.Enter))


def leave_overlay():
    move_cursor_outside()
    QApplication.sendEvent(overlay, QEvent(QEvent.Leave))


def expand_direct():
    nav._animate_sidebar(True)
    return wait_until(lambda: overlay.width() == SIDEBAR_EXPANDED_WIDTH)


win = MainWindow(with_ai=os.environ["KK_LAB_WITH_AI"] not in ("0", "false", "off", "no"))
win.show()
app.processEvents()
win._page_switch_geometry = None
win.setGeometry(0, 0, 1200, 900)
app.processEvents()
nav = win.nav
overlay = win.left_nav_overlay
left_nav = win.left_nav

check("默认导航视口 52px", overlay.width() == SIDEBAR_COLLAPSED_WIDTH)
check("实体导航固定 187px", left_nav.width() == SIDEBAR_EXPANDED_WIDTH)
check("splitter 窄占位 52px",
      win.main_splitter.sizes()[0] == SIDEBAR_COLLAPSED_WIDTH)
logo = left_nav.findChild(QLabel, "navLogo")
check("收起采用自然裁切而非隐藏文字",
      not nav.pmu_test_btn.text_widget.isHidden() and logo.text() == "NAVIGATION")
nav_text_left = nav.pmu_test_btn.text_widget.mapTo(overlay, QPoint(0, 0)).x()
logo_text_left = logo.mapTo(overlay, QPoint(0, 0)).x()
check("收起视口外无导航或顶部文字残片",
      nav_text_left >= SIDEBAR_COLLAPSED_WIDTH
      and logo_text_left >= SIDEBAR_COLLAPSED_WIDTH,
      f"nav_text={nav_text_left} logo={logo_text_left} rail={overlay.width()}")
headers = left_nav.findChildren(SidebarGroupHeader)
check("分组头固定 16px 且不显隐跳高",
      len(headers) == 4 and all(header.height() == 16 and header.isVisible() for header in headers))
check("Help 保持左图标右文本语义", win.status_panel.help_btn.text() == "Help")

win.status_panel._add_instrument_status("sidebar_smoke", "Power Control MY56006098")
app.processEvents()
status_label = win.status_panel._instrument_status_labels["sidebar_smoke"]
status_dot = win.status_panel._instrument_status_dots["sidebar_smoke"]
icon_center = nav.pmu_test_btn.icon_label.mapTo(overlay, nav.pmu_test_btn.icon_label.rect().center())
dot_center = status_dot.mapTo(overlay, status_dot.rect().center())
status_text_left = status_label.mapTo(overlay, QPoint(0, 0)).x()
check("状态点对齐且收起态无状态文字残片",
      abs(icon_center.x() - dot_center.x()) <= 1 and not status_label.isHidden()
      and status_text_left >= SIDEBAR_COLLAPSED_WIDTH,
      f"icon={icon_center.x()} dot={dot_center.x()} text={status_text_left}")

selected_button = nav.n6705c_power_analyzer_btn
button_x = selected_button.mapTo(overlay, QPoint(0, 0)).x()
button_right = button_x + selected_button._visible_rail_width
help_x = win.status_panel.help_btn.mapTo(overlay, QPoint(0, 0)).x()
help_right = help_x + win.status_panel.help_btn._visible_rail_width
border_x = overlay.width() - 1
button_y = selected_button.mapTo(overlay, QPoint(0, selected_button.height() // 2)).y()
help_y = win.status_panel.help_btn.mapTo(
    overlay, QPoint(0, win.status_panel.help_btn.height() // 2)
).y()
app.processEvents()
overlay_image = overlay.grab().toImage()
border_color = QColor("#2a3140")
check("收起胶囊与 Help 左右留白对称且不压盖右边框",
      button_x == 6 and border_x - button_right == 6
      and help_x == 6 and border_x - help_right == 6
      and overlay_image.pixelColor(border_x, button_y) == border_color
      and overlay_image.pixelColor(border_x, help_y) == border_color,
      f"button={button_x}/{button_right} help={help_x}/{help_right} border={border_x}")

hover_overlay()
QTest.qWait(20)
check("90ms Hover Intent 期间尚未展开", overlay.width() == SIDEBAR_COLLAPSED_WIDTH)
leave_overlay()
QTest.qWait(160)
check("意图延迟内离开不会误展开",
      overlay.width() == SIDEBAR_COLLAPSED_WIDTH
      and nav._sidebar_animation.state() != QAbstractAnimation.Running,
      f"width={overlay.width()} target={nav._sidebar_target_expanded} "
      f"expand_timer={nav._sidebar_expand_timer.isActive()} cursor={QCursor.pos()} "
      f"hit={QApplication.widgetAt(QCursor.pos())}")

QTest.mouseMove(overlay, QPoint(2, overlay.height() // 2))
QApplication.sendEvent(overlay, QEvent(QEvent.Enter))
QTest.qWait(240)
check("最左 6px 缩放边带不触发展开", overlay.width() == SIDEBAR_COLLAPSED_WIDTH)
leave_overlay()
QTest.qWait(180)

osc_icon_pos = nav.oscilloscope_btn.icon_label.mapTo(
    overlay, nav.oscilloscope_btn.icon_label.rect().center()
)
for x in (2, 8, 16, osc_icon_pos.x()):
    QTest.mouseMove(overlay, QPoint(x, osc_icon_pos.y()))
    QTest.qWait(10)
check("从缩放边带连续滑入无子菜单按钮可展开",
      wait_until(lambda: overlay.width() == SIDEBAR_EXPANDED_WIDTH),
      f"width={overlay.width()} hit={QApplication.widgetAt(QCursor.pos())}")
leave_overlay()
wait_until(lambda: overlay.width() == SIDEBAR_COLLAPSED_WIDTH)
QTest.qWait(220)

splitter_sizes = win.main_splitter.sizes()
right_geometry = win.right_content.geometry()
hover_overlay()
check("90ms 后 Hover 展开 187px", wait_until(lambda: overlay.width() == SIDEBAR_EXPANDED_WIDTH),
      f"width={overlay.width()} window={win.geometry()} overlay={overlay.mapToGlobal(QPoint(0, 0))} "
      f"cursor={QCursor.pos()} hit={QApplication.widgetAt(QCursor.pos())}")
check("展开不创建 QGraphicsDropShadowEffect", overlay.graphicsEffect() is None)
check("展开不改变主内容布局",
      win.main_splitter.sizes() == splitter_sizes
      and win.right_content.geometry() == right_geometry)
check("覆盖展开显示自绘阴影条", nav._sidebar_shadow.isVisible())

leave_overlay()
QTest.qWait(80)
check("150ms Leave 延迟内保持展开", overlay.width() == SIDEBAR_EXPANDED_WIDTH)
check("Leave 后自动收起", wait_until(lambda: overlay.width() == SIDEBAR_COLLAPSED_WIDTH))
QTest.qWait(220)

nav._animate_sidebar(True)
QTest.qWait(35)
animation = nav._sidebar_animation
before_time = animation.currentTime()
before_duration = animation.duration()
hover_overlay()
check("动画中途重复 Enter 不 stop/start 重置",
      nav._sidebar_animation is animation
      and animation.duration() == before_duration
      and animation.currentTime() >= before_time)
check("幂等动画稳定展开", wait_until(lambda: overlay.width() == SIDEBAR_EXPANDED_WIDTH))
leave_overlay()
check("反向动画稳定收起", wait_until(lambda: overlay.width() == SIDEBAR_COLLAPSED_WIDTH))
QTest.qWait(220)

check("直接展开完成", expand_direct())
nav.n6705c_power_analyzer_btn.click()
check("Unpinned 点击无子菜单按钮后自动收起",
      wait_until(lambda: overlay.width() == SIDEBAR_COLLAPSED_WIDTH))
leave_overlay()
QTest.qWait(220)

pmu_icon_pos = nav.pmu_test_btn.icon_label.mapTo(
    nav.pmu_test_btn, nav.pmu_test_btn.icon_label.rect().center()
)
QTest.mouseMove(nav.pmu_test_btn, pmu_icon_pos)
QApplication.sendEvent(overlay, QEvent(QEvent.Enter))
QApplication.sendEvent(nav.pmu_test_btn, QEvent(QEvent.Enter))
check("子菜单等待展开到位后显示",
      wait_until(lambda: overlay.width() == SIDEBAR_EXPANDED_WIDTH and nav.pmu_submenu.isVisible()),
      f"width={overlay.width()} visible={nav.pmu_submenu.isVisible()} "
      f"pending={nav._pending_submenu} target={nav._sidebar_target_expanded} "
      f"expand_timer={nav._sidebar_expand_timer.isActive()} hit={QApplication.widgetAt(QCursor.pos())}")
visible_panel_left = nav.pmu_submenu.panel.mapToGlobal(nav.pmu_submenu.panel.rect().topLeft()).x()
overlay_right = overlay.mapToGlobal(QPoint(overlay.width(), 0)).x()
check("子菜单可见面板距覆盖层右缘 4px", visible_panel_left == overlay_right + 4,
      f"panel={visible_panel_left} overlay={overlay_right}")
screen = QApplication.screenAt(nav.pmu_test_btn.mapToGlobal(pmu_icon_pos))
if screen is not None:
    available = screen.availableGeometry()
    panel_top_left = nav.pmu_submenu.panel.mapToGlobal(nav.pmu_submenu.panel.rect().topLeft())
    panel_bottom_right = nav.pmu_submenu.panel.mapToGlobal(nav.pmu_submenu.panel.rect().bottomRight())
    check("PMU 八项子菜单钳制在屏幕可用区域",
          available.contains(panel_top_left) and available.contains(panel_bottom_right))
QTest.mouseMove(
    nav.pmu_submenu.buttons["output_voltage"],
    nav.pmu_submenu.buttons["output_voltage"].rect().center(),
)
nav.pmu_submenu.item_clicked.emit("output_voltage")
check("Unpinned 子菜单切页后立即收起",
      wait_until(lambda: overlay.width() == SIDEBAR_COLLAPSED_WIDTH)
      and not nav.pmu_submenu.isVisible())
leave_overlay()
QTest.qWait(220)

if getattr(win, "with_ai", False):
    win.resize(1280, 800)
    win.top_bar.ai_panel_button.setChecked(True)
    app.processEvents()

nav.pin_button.click()
app.processEvents()
check("Pin 切换固定展开与 splitter 187px",
      nav._sidebar_pinned and overlay.width() == SIDEBAR_EXPANDED_WIDTH
      and win.left_nav_slot.width() == SIDEBAR_EXPANDED_WIDTH
      and win.main_splitter.sizes()[0] == SIDEBAR_EXPANDED_WIDTH)
check("Pin 持久化且禁用覆盖阴影",
      win._main_window_settings().value("sidebar/pinned", False, type=bool)
      and not nav._sidebar_shadow.isVisible())
if getattr(win, "with_ai", False):
    expected_ai = win._effective_ai_panel_width(win.outer_splitter.width())
    check("Pin 后 AI 面板宽度预算同步",
          win.ai_panel.width() == expected_ai and win.right_content.width() >= 640,
          f"ai={win.ai_panel.width()} expected={expected_ai} right={win.right_content.width()}")

move_cursor_outside()
nav.pmu_submenu.force_hide()
QTest.keyClick(win, Qt.Key_4, Qt.ControlModifier)
app.processEvents()
check("Pinned 模式 Ctrl+4 不弹出子菜单",
      nav._sidebar_pinned and not nav.pmu_submenu.isVisible())

QTest.keyClick(win, Qt.Key_B, Qt.ControlModifier)
app.processEvents()
check("Ctrl+B Unpin 恢复 52px",
      not nav._sidebar_pinned and overlay.width() == SIDEBAR_COLLAPSED_WIDTH
      and win.left_nav_slot.width() == SIDEBAR_COLLAPSED_WIDTH)
QTest.keyClick(win, Qt.Key_B, Qt.ControlModifier)
app.processEvents()
check("Ctrl+B 再次 Pin", nav._sidebar_pinned and overlay.width() == SIDEBAR_EXPANDED_WIDTH)

win.top_bar.compact_view_button.setChecked(True)
QTest.qWait(120)
check("紧凑视图隐藏导航并停止动画",
      not overlay.isVisible() and not win.left_nav_slot.isVisible()
      and nav._sidebar_animation.state() != QAbstractAnimation.Running)
win.top_bar.compact_view_button.setChecked(False)
app.processEvents()
check("退出紧凑恢复 Pinned 状态",
      nav._sidebar_pinned and overlay.width() == SIDEBAR_EXPANDED_WIDTH
      and win.left_nav_slot.width() == SIDEBAR_EXPANDED_WIDTH)
check("退出紧凑恢复 966x640 最小约束",
      win.minimumWidth() == 966 and win.minimumHeight() == 640)

nav.pin_button.click()
app.processEvents()
check("测试结束恢复 Unpinned",
      not nav._sidebar_pinned and overlay.width() == SIDEBAR_COLLAPSED_WIDTH)
if getattr(win, "with_ai", False):
    win.top_bar.ai_panel_button.setChecked(False)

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
