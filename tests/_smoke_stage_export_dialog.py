# -*- coding: utf-8 -*-
"""Stage Resample 导出对话框冒烟（offscreen，临时调试用）：第 4 选项 + stage log 行联动。"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialog, QLineEdit, QPushButton, QRadioButton

from ui.pages.power_analyzer.datalog.datalog_ui import N6705CDatalogUI


def main():
    app = QApplication.instance() or QApplication([])
    w = N6705CDatalogUI()
    n = 500
    w.datalog_data = {
        "CH1 I": {"time": list(np.arange(n) * 20.48e-6), "values": [5000.0] * n}
    }
    w._refresh_plot()
    # 无仪器连接时通道门禁不建 checkbox，冒烟直接桩掉可见通道集
    w._get_visible_keys = lambda: {"CH1 I"}
    result = {}

    def drive():
        dlg = app.activeModalWidget()
        try:
            assert isinstance(dlg, QDialog), dlg
            radios = dlg.findChildren(QRadioButton)
            assert len(radios) == 4, len(radios)
            stage = [r for r in radios if "Stage Resample" in r.text()][0]
            assert stage.isEnabled()
            edits = dlg.findChildren(QLineEdit)
            assert edits and not edits[0].isEnabled()
            stage.setChecked(True)
            assert edits[0].isEnabled()
            result["ok"] = True
            ok_btn = [b for b in dlg.findChildren(QPushButton)
                      if b.text() == "Continue"][0]
            ok_btn.click()
        except Exception:
            dlg.reject()
            raise

    QTimer.singleShot(300, drive)
    mode = w._show_export_dialog()
    print("dialog result:", mode, "ok:", result.get("ok"))
    assert result.get("ok") and mode == ("stage", "")
    w.close()
    print("EXPORT DIALOG SMOKE OK")


if __name__ == "__main__":
    main()