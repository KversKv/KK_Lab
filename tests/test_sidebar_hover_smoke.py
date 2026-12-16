# -*- coding: utf-8 -*-
"""左侧导航 Hover 覆盖展开交互回归（独立 offscreen 进程）。"""

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["KK_LAB_WITH_AI"] = os.environ.get("SMOKE_AI", "0")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QEvent, QPoint
from PySide6.QtGui import QCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFrame, QLabel

app = QApplication(sys.argv)

from ui.main_window import MainWindow  # noqa: E402

results = []


def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(f"[{'PASS' if cond else 'FAIL'}] {name} {detail}")


def wait_until(predicate, timeout=1000):
    for _ in range(timeout // 20):
        if predicate():
            return
        QTest.qWait(20)


win = MainWindow(with_ai=os.environ["KK_LAB_WITH_AI"] not in ("0", "false", "off", "no"))
win.show()
app.processEvents()

nav = win.nav
overlay = win.left_nav_overlay
left_nav = win.left_nav
logo = left_nav.findChild(QLabel, "navLogo")
check("默认导航视口 45px", overlay.width() == 45, f"got {overlay.width()}")
check("实体导航同步为 45px", left_nav.width() == 45, f"got {left_nav.width()}")
check("splitter 窄占位 45px", win.main_splitter.sizes()[0] == 45,
      f"got {win.main_splitter.sizes()}")
check("折叠态隐藏按钮文字", nav.pmu_test_btn.text_widget.isHidden())
check("折叠态隐藏 Logo 与分组文字",
      not logo.text() and all(not t.text() for t in left_nav.findChildren(QLabel, "navGroupTitle")))
dividers = left_nav.findChildren(QFrame, "navGroupDivider")
check("折叠态显示三条板块分割线",
      len(dividers) == 3 and all(d.isVisible() for d in dividers),
      f"count={len(dividers)} visible={[d.isVisible() for d in dividers]}")
check("折叠 Help 仅显示问号", win.status_panel.help_btn.text() == "?")
win.status_panel._add_instrument_status("sidebar_smoke", "Power Control MY56006098")
app.processEvents()
status_row = win.status_panel.instrument_status_items["sidebar_smoke"]
status_label = win.status_panel._instrument_status_labels["sidebar_smoke"]
status_dot = win.status_panel._instrument_status_dots["sidebar_smoke"]
check("折叠仪器状态仅保留居中状态点",
      status_label.isHidden()
      and abs(status_dot.geometry().center().x() - status_row.rect().center().x()) <= 1,
      f"dot={status_dot.geometry().center().x()} row={status_row.rect().center().x()}")

splitter_sizes = win.main_splitter.sizes()
right_geometry = win.right_content.geometry()
icon_center = nav.pmu_test_btn.icon_label.mapTo(left_nav, QPoint(9, 9)).x()
QCursor.setPos(overlay.mapToGlobal(overlay.rect().center()))
QApplication.sendEvent(overlay, QEvent(QEvent.Enter))
wait_until(lambda: overlay.width() == 187 and nav._sidebar_presentation_expanded)
check("Hover 后展开 187px", overlay.width() == 187 and left_nav.width() == 187,
      f"overlay={overlay.width()} nav={left_nav.width()}")
check("展开后恢复按钮文字与 Logo",
      not nav.pmu_test_btn.text_widget.isHidden() and logo.text() == "LabControl Pro")
check("展开后恢复 Help 与仪器状态",
      win.status_panel.help_btn.text() == "? Help" and not status_label.isHidden())
check("展开态保留三条板块分割线",
      len(dividers) == 3 and all(d.isVisible() for d in dividers))
check("展开不改变主内容布局",
      win.main_splitter.sizes() == splitter_sizes and win.right_content.geometry() == right_geometry)
check("展开前后 SVG 图标横坐标稳定",
      nav.pmu_test_btn.icon_label.mapTo(left_nav, QPoint(9, 9)).x() == icon_center,
      f"collapsed={icon_center} expanded={nav.pmu_test_btn.icon_label.mapTo(left_nav, QPoint(9, 9)).x()}")

QCursor.setPos(win.right_content.mapToGlobal(QPoint(win.right_content.width() - 20, 20)))
QApplication.sendEvent(overlay, QEvent(QEvent.Leave))
QTest.qWait(100)
check("Leave 延迟内保持展开", overlay.width() == 187, f"got {overlay.width()}")
QTest.qWait(600)
check("Leave 后自动收起", overlay.width() == 45,
      f"got {overlay.width()} cursor={QCursor.pos()} "
      f"hit={QApplication.widgetAt(QCursor.pos())} "
      f"target={nav._sidebar_target_expanded} timer={nav._sidebar_collapse_timer.isActive()}")

QCursor.setPos(nav.pmu_test_btn.mapToGlobal(nav.pmu_test_btn.rect().center()))
QApplication.sendEvent(nav.pmu_test_btn, QEvent(QEvent.Enter))
wait_until(lambda: overlay.width() == 187 and nav._sidebar_presentation_expanded)
check("子菜单等待导航展开后显示",
      overlay.width() == 187 and nav.pmu_submenu.isVisible(),
      f"width={overlay.width()} submenu={nav.pmu_submenu.isVisible()}")
QCursor.setPos(win.right_content.mapToGlobal(QPoint(win.right_content.width() - 20, 20)))
QApplication.sendEvent(nav.pmu_test_btn, QEvent(QEvent.Leave))
QApplication.sendEvent(overlay, QEvent(QEvent.Leave))
QTest.qWait(700)
check("离开导航与子菜单后全部收起",
      overlay.width() == 45 and not nav.pmu_submenu.isVisible(),
      f"width={overlay.width()} submenu={nav.pmu_submenu.isVisible()}")

QCursor.setPos(overlay.mapToGlobal(overlay.rect().center()))
QApplication.sendEvent(overlay, QEvent(QEvent.Enter))
QTest.qWait(60)
check("动画中实体导航与覆盖层宽度同步", left_nav.width() == overlay.width(),
      f"overlay={overlay.width()} nav={left_nav.width()}")
QCursor.setPos(win.right_content.mapToGlobal(QPoint(win.right_content.width() - 20, 20)))
QApplication.sendEvent(overlay, QEvent(QEvent.Leave))
QTest.qWait(280)
QCursor.setPos(overlay.mapToGlobal(overlay.rect().center()))
QApplication.sendEvent(overlay, QEvent(QEvent.Enter))
wait_until(lambda: overlay.width() == 187 and nav._sidebar_presentation_expanded)
check("快速往返从当前宽度反向并稳定展开", overlay.width() == 187,
      f"got {overlay.width()}")
QCursor.setPos(win.right_content.mapToGlobal(QPoint(win.right_content.width() - 20, 20)))
QApplication.sendEvent(overlay, QEvent(QEvent.Leave))
QTest.qWait(700)
check("Hover 全程主内容几何保持稳定",
      overlay.width() == 45
      and left_nav.width() == 45
      and win.main_splitter.sizes() == splitter_sizes
      and win.right_content.geometry() == right_geometry,
      f"width={overlay.width()} sizes={splitter_sizes}->{win.main_splitter.sizes()} "
      f"right={right_geometry}->{win.right_content.geometry()}")

win.close()

failed = [r for r in results if not r[1]]
print(f"\n=== {len(results) - len(failed)}/{len(results)} PASS ===", flush=True)
os._exit(1 if failed else 0)  # 跳过 Qt offscreen 析构阶段（与断言无关）
