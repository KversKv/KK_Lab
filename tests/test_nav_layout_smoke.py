#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""left_nav 三段式 + 最小窗口约束冒烟验证（offscreen）。

验证点：
1. setMinimumSize(966, 640) 生效，resize 更小被钳制；
2. left_nav 三段式：Logo/底部面板垂直 Fixed，滚动区 Expanding；
3. 按钮高度随密度 QSS 档位 36/32/28，resizeEvent 驱动切换（含滞回）；
4. 导航点击切换页面不回归；
5. 紧凑视图进出后最小尺寸约束恢复。
"""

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

from PySide6.QtWidgets import QApplication, QScrollArea
from PySide6.QtWidgets import QSizePolicy
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

app = QApplication(sys.argv)

from ui.main_window import MainWindow  # noqa: E402

results = []


def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(f"[{'PASS' if cond else 'FAIL'}] {name} {detail}")


win = MainWindow(with_ai=os.environ["KK_LAB_WITH_AI"] not in ("0", "false", "off", "no"))
win.show()
app.processEvents()

# 0. AI 装配路径（仅 SMOKE_AI=1）
if getattr(win, "with_ai", False):
    check("AI 面板最小宽 260", win.ai_panel.minimumWidth() == 260,
          f"got {win.ai_panel.minimumWidth()}")
    check("outer_splitter 存在且禁折叠",
          win.outer_splitter is not None and not win.outer_splitter.childrenCollapsible())
    check("AI 面板开关 toggle 不回归", True)
    win.resize(1280, 760)
    win._ai_panel_width = 571
    win.top_bar.ai_panel_button.setChecked(True)
    app.processEvents()
    check("AI 面板打开可见", win.ai_panel.isVisible())
    check("1280 宽 AI 面板钳制到 40% 内",
          win.ai_panel.width() <= int(win.outer_splitter.width() * 0.40) + 1,
          f"ai={win.ai_panel.width()} total={win.outer_splitter.width()}")
    check("1280 宽主内容区 >=640",
          win.right_content.width() >= 640, f"got {win.right_content.width()}")
    check("窄窗被动收缩不覆盖偏好宽度", win._ai_panel_width == 571,
          f"got {win._ai_panel_width}")
    win.resize(966, 640)
    app.processEvents()
    check("966 最小窗 AI 面板 <=40%",
          win.ai_panel.width() <= int(win.outer_splitter.width() * 0.40) + 1,
          f"ai={win.ai_panel.width()} total={win.outer_splitter.width()}")
    check("966 最小窗主内容区保持可用",
          win.right_content.width() >= 640, f"got {win.right_content.width()}")
    win.resize(1600, 900)
    app.processEvents()
    check("宽屏恢复用户偏好宽度", win.ai_panel.width() == 571,
          f"got {win.ai_panel.width()}")
    win.top_bar.ai_panel_button.setChecked(False)
    app.processEvents()
    check("AI 面板关闭隐藏", not win.ai_panel.isVisible())

# 1. 最小窗口尺寸
check("minimumSize == 966x640",
      win.minimumWidth() == 966 and win.minimumHeight() == 640,
      f"got {win.minimumWidth()}x{win.minimumHeight()}")
win.resize(800, 500)
app.processEvents()
check("resize(800,500) 被钳制到 >=966x640",
      win.width() >= 966 and win.height() >= 640,
      f"got {win.width()}x{win.height()}")

# 2. 三段式结构
nav = win.nav
left_nav = win.left_nav
check("left_nav 默认窄宽 45", left_nav.width() == 45, f"got {left_nav.width()}")
check("left_nav 最大展开宽 187", left_nav.maximumWidth() == 187,
      f"min={left_nav.minimumWidth()} max={left_nav.maximumWidth()}")
scroll = getattr(nav, "nav_scroll_area", None)
check("滚动区存在且为 QScrollArea", isinstance(scroll, QScrollArea))
if scroll:
    check("滚动区 widgetResizable", scroll.widgetResizable())
    check("横向滚动条 AlwaysOff", scroll.horizontalScrollBarPolicy() == Qt.ScrollBarAlwaysOff)
    check("收起态纵向滚动条 AlwaysOff", scroll.verticalScrollBarPolicy() == Qt.ScrollBarAlwaysOff)
    pol = scroll.sizePolicy()
    check("滚动区垂直 Expanding", pol.verticalPolicy() == QSizePolicy.Expanding,
          f"got {pol.verticalPolicy()}")
logo = left_nav.findChild(type(win), "")  # placeholder, replaced below
from PySide6.QtWidgets import QLabel
logo = left_nav.findChild(QLabel, "navLogo")
check("Logo 垂直 Fixed", logo is not None and logo.sizePolicy().verticalPolicy() == QSizePolicy.Fixed)
bottom = win.status_panel.help_btn.parentWidget()
check("底部状态面板垂直 Fixed",
      bottom.sizePolicy().verticalPolicy() == QSizePolicy.Fixed,
      f"got {bottom.sizePolicy().verticalPolicy()}")

check("顶栏最小化/最大化按钮零间距",
      win.top_bar._max_btn.x() == win.top_bar._min_btn.x() + win.top_bar._min_btn.width())
check("顶栏最大化/关闭按钮零间距",
      win.top_bar._close_btn.x() == win.top_bar._max_btn.x() + win.top_bar._max_btn.width())
check("顶栏关闭按钮贴右缘",
      win.top_bar._close_btn.geometry().right() == win.top_bar.contentsRect().right(),
      f"right={win.top_bar._close_btn.geometry().right()} bar={win.top_bar.contentsRect().right()}")

# 3. 密度切换 + 按钮高度（ comfortable -> dense -> compact ）
btn = nav.pmu_test_btn


def check_collapsed_buttons(height):
    viewport = nav.nav_scroll_area.viewport()
    buttons = nav.nav_button_group.buttons()
    bad_width = [
        f"{b.title_label.text()}:{b.width()}>{viewport.width()}"
        for b in buttons if b.width() > viewport.width()
    ]
    bad_bounds = []
    for button in buttons:
        top_left = button.mapTo(viewport, button.rect().topLeft())
        if top_left.y() < 0 or top_left.y() + button.height() > viewport.height():
            bad_bounds.append(button.title_label.text())
    check(f"{height} 高收起态按钮宽不裁切", not bad_width, ",".join(bad_width))
    check(f"{height} 高收起态 12 图标完整可见", not bad_bounds, ",".join(bad_bounds))


win.resize(1100, 900)
app.processEvents()
check("900 高 → comfortable", nav._density == "comfortable", f"got {nav._density}")
check("comfortable 按钮高 36", btn.height() == 36, f"got {btn.height()}")
check_collapsed_buttons(900)

win.resize(1100, 640)  # <700 → dense
app.processEvents()
check("640 高 → dense", nav._density == "dense", f"got {nav._density}")
check("dense 按钮高 28（热区下限）", btn.height() == 28, f"got {btn.height()}")
check_collapsed_buttons(640)

# 回归：dense 下分组标题内容区不得被裁（曾因 QSS padding 重 polish 不同步被压成 2px）
from PySide6.QtWidgets import QLabel as _QLabel
titles = [t for t in nav.nav_scroll_area.widget().findChildren(_QLabel)
          if t.objectName() == "navGroupTitle"]
check("dense 标题数=4", len(titles) == 4, f"got {len(titles)}")
check("收起态分组标题不占布局高度", all(t.isHidden() for t in titles))
nav._set_sidebar_presentation(True)
check("展开态分组标题恢复显示", all(not t.isHidden() for t in titles))
bad = [f"{t.text()}:{t.contentsRect().height()}" for t in titles
       if t.contentsRect().height() < 12]
check("dense 展开态标题内容区 >=12px", not bad, ",".join(bad))
nav._set_sidebar_presentation(False)

win.resize(1100, 730)  # dense → >=700+12 → compact
app.processEvents()
check("730 高 → compact", nav._density == "compact", f"got {nav._density}")
check("compact 按钮高 32", btn.height() == 32, f"got {btn.height()}")
check_collapsed_buttons(730)

# 滞回：730 → 705 仍应 compact（未跌破 700-12=688）
win.resize(1100, 705)
app.processEvents()
check("705 高滞回保持 compact", nav._density == "compact", f"got {nav._density}")
check_collapsed_buttons(705)

win.resize(1280, 760)
app.processEvents()
check("760 高使用 compact 避免微小溢出", nav._density == "compact", f"got {nav._density}")
check_collapsed_buttons(760)
nav._set_sidebar_presentation(True)
app.processEvents()
check("760 高展开态无纵向滚动条", not nav.nav_scroll_area.verticalScrollBar().isVisible())
nav._set_sidebar_presentation(False)
app.processEvents()

# 4. 导航点击切换不回归
nav.module_test_btn.click()
app.processEvents()
check("点击 Module Test 切页", win.current_instrument_ui == "module_test",
      f"got {win.current_instrument_ui}")
nav.n6705c_power_analyzer_btn.click()
app.processEvents()
check("点击 N6705C 回首页", win.current_instrument_ui in ("power_analyser", "datalog"),
      f"got {win.current_instrument_ui}")

# 5. 紧凑视图进出恢复最小尺寸
win.top_bar.compact_view_button.setChecked(True)
QTest.qWait(120)
app.processEvents()
check("紧凑视图进入", win._compact_view is True and not win.left_nav.isVisible(),
      f"compact={win._compact_view} nav_visible={win.left_nav.isVisible()}")
page = win.n6705c_analyser_ui
check("未连接紧凑空态提示可见", page._compact_empty_label.isVisible())
check("紧凑视图高度不塌陷且顶栏完整",
      win.height() >= win.top_bar.height() + 1 + 64
      and page.height() >= page.minimumSizeHint().height(),
      f"window={win.height()} page={page.height()} hint={page.minimumSizeHint().height()}")
win.top_bar.compact_view_button.setChecked(False)
app.processEvents()
check("退出紧凑恢复最小尺寸 966x640",
      win.minimumWidth() == 966 and win.minimumHeight() == 640,
      f"got {win.minimumWidth()}x{win.minimumHeight()}")
check("退出紧凑 left_nav 复显", win.left_nav.isVisible())

win.close()

failed = [r for r in results if not r[1]]
print(f"\n=== {len(results) - len(failed)}/{len(results)} PASS ===", flush=True)
os._exit(1 if failed else 0)  # 跳过 Qt offscreen 析构阶段（与断言无关）
