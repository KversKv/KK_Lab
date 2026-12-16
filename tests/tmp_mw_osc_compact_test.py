# -*- coding: utf-8 -*-
"""临时冒烟：MainWindow 最小视图顶栏双向切页、状态迁移及切离自动退出。"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("KK_LAB_WITH_AI", "0")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer

app = QApplication([])

from ui.main_window import MainWindow

mw = MainWindow(with_ai=False)
mw.show()
app.processEvents()

# 故意让 suite 停在 Datalog，验证最小视图切回 Analyser 不会误退出紧凑态。
mw.n6705c_suite_ui.switch_page("datalog")
app.processEvents()
mw._create_oscilloscope_ui()
app.processEvents()
btn = mw.top_bar.compact_view_button
assert btn.isVisible(), "compact button should be visible on oscilloscope page"
page = mw.oscilloscope_ui

btn.setChecked(True)
app.processEvents()
assert mw._compact_view is True
assert page._compact_view_active is True
assert mw._compact_active_page is page
assert mw.top_bar.compact_page_nav.isVisible()
assert mw.top_bar._icon_label.isVisible()
assert mw.top_bar._title_label.isVisible()
assert mw.top_bar.compact_page_buttons["oscilloscope"].isChecked()


def phase2():
    assert mw.isFixedSize() if hasattr(mw, "isFixedSize") else True
    w, h = mw.width(), mw.height()
    print("compact window size:", w, h)
    assert h < 200, h

    mw.top_bar.compact_page_buttons["power_analyser"].click()
    app.processEvents()
    analyser = mw.n6705c_analyser_ui
    assert mw.current_instrument_ui == "power_analyser"
    assert mw._compact_view is True
    assert btn.isChecked()
    assert page._compact_view_active is False
    assert analyser._compact_view_active is True
    assert mw._compact_active_page is analyser
    assert mw.top_bar.compact_page_buttons["power_analyser"].isChecked()

    mw.top_bar.compact_page_buttons["oscilloscope"].click()
    app.processEvents()
    assert mw.current_instrument_ui == "oscilloscope"
    assert mw._compact_view is True
    assert analyser._compact_view_active is False
    assert page._compact_view_active is True
    assert mw._compact_active_page is page
    assert mw.top_bar.compact_page_buttons["oscilloscope"].isChecked()

    # 切到不支持最小视图的页面仍自动退出。
    mw._create_thermal_chamber_ui()
    app.processEvents()
    assert not btn.isChecked(), "button should auto-uncheck on page switch"
    assert mw._compact_view is False
    assert page._compact_view_active is False
    assert not mw.top_bar.compact_page_nav.isVisible()
    assert mw.top_bar._title_label.isVisible()
    assert page._capture_header_layout.indexOf(page.capture_btn) == 3
    print("MW OSC COMPACT TEST PASS")
    mw.close()
    app.quit()


QTimer.singleShot(200, phase2)
QTimer.singleShot(8000, lambda: (print("TIMEOUT FAIL"), app.exit(1)))
app.exec()
