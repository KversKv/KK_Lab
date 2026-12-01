#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""临时调试：验证 Datalog 页 AI 波形链路是否包含导入（F1- 前缀）波形。

运行: python tests/debug_ai_imported_waveform.py  (QT_QPA_PLATFORM=offscreen)
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir)))

from PySide6.QtWidgets import QApplication

app = QApplication(sys.argv)

from ui.pages.power_analyzer.datalog.datalog_ui import N6705CDatalogUI


class _NoConnectUI(N6705CDatalogUI):
    def _auto_connect_enabled_cards(self):
        pass

    def _add_default_saved_devices(self):
        pass

    def _add_default_debug_device(self):
        pass


def make_series(t0, n, period, base):
    return {
        "time": [t0 + i * period for i in range(n)],
        "values": [base + (i % 10) * 0.5 for i in range(n)],
    }


def digest_labels(digest):
    if digest is None:
        return None
    return [s.label for s in (digest.stats or [])]


ui = _NoConnectUI()

# 场景1：仅导入数据（F1- 前缀），无时差，全视图
ui.datalog_data = {
    "F1-CH1 I": make_series(0.0, 2000, 0.001, 10.0),
    "F1-CH1 V": make_series(0.0, 2000, 0.001, 3800.0),
}
ui._refresh_plot()
xr = ui.get_visible_x_range()
d = ui.build_waveform_digest(x_range=xr, marker=ui.get_marker_window())
print("S1 import-only full view: x_range=", xr, "labels=", digest_labels(d))

# 场景2：导入数据 + 缩放到中段
ui.plot_widget.setXRange(0.5, 1.0)
xr = ui.get_visible_x_range()
d = ui.build_waveform_digest(x_range=xr, marker=ui.get_marker_window())
print("S2 import-only zoomed: x_range=", xr, "labels=", digest_labels(d))
w = ui.get_waveform_data_windowed()
print("S2 windowed keys=", list(w.keys()) if w else None)

# 场景3：实时数据 + 导入数据（导入文件带时差 +5s，用户在有效时间轴上缩放看导入段）
ui.datalog_data = {
    "CH1 I": make_series(0.0, 2000, 0.001, 10.0),
    "F1-CH1 I": make_series(0.0, 2000, 0.001, 20.0),
}
ui._file_time_offsets = {"F1": 5.0}
ui._refresh_plot()
ui.plot_widget.setXRange(5.2, 6.0)  # 有效时间轴上的导入波形段
xr = ui.get_visible_x_range()
d = ui.build_waveform_digest(x_range=xr, marker=ui.get_marker_window())
print("S3 live+import(offset 5s) zoom to import: x_range=", xr, "labels=", digest_labels(d))
w = ui.get_waveform_data_windowed()
print("S3 windowed keys=", list(w.keys()) if w else None)

# 场景4：Marker 放在有效时间轴导入段上
ui.marker_a_pos = 5.3
ui.marker_b_pos = 5.8
d = ui.build_waveform_digest(x_range=None, marker=ui.get_marker_window())
ms = getattr(d, "marker_segment", None) if d else None
print("S4 marker on import region: marker_segment=",
      [(c["label"], c["point_count"]) for c in ms["per_channel"]] if ms else None)

# 场景5：B 槽时差（实时 B 机数据 + 时差）
ui._file_time_offsets = {}
ui.datalog_data = {
    "A CH1 I": make_series(0.0, 2000, 0.001, 10.0),
    "B CH1 I": make_series(0.0, 2000, 0.001, 20.0),
}
ui._b_time_offset = 5.0
ui._refresh_plot()
ui.plot_widget.setXRange(5.2, 6.0)
xr = ui.get_visible_x_range()
d = ui.build_waveform_digest(x_range=xr, marker=None)
print("S5 A+B(B offset 5s) zoom to B: x_range=", xr, "labels=", digest_labels(d))

print("DONE")