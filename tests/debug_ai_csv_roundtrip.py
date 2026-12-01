#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""临时调试：combined CSV 导出(有效时间+TIME_OFFSETS元数据)再导入是否双重应用时差。"""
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


out_dir = os.path.join(os.path.dirname(__file__), os.pardir, "Temp_Docs", "tests")
os.makedirs(out_dir, exist_ok=True)
std_path = os.path.abspath(os.path.join(out_dir, "roundtrip_std.csv"))
combined_path = os.path.abspath(os.path.join(out_dir, "roundtrip_combined.csv"))

with open(std_path, "w", encoding="utf-8") as f:
    f.write("Time_CH1 I(s),CH1 I\n")
    for i in range(100):
        f.write(f"{i * 0.001:.6f},{10.0 + (i % 10) * 0.5:.9f}\n")

ui = _NoConnectUI()
ui._import_csv(std_path)
print("S1 imported keys:", list(ui.datalog_data.keys()))
ui._file_time_offsets["F1"] = 5.0
ui._refresh_plot()
res = ui.export_combined_csv_to_path(combined_path)
print("export:", res.get("ok"), res.get("message"))

ui2 = _NoConnectUI()
ui2._import_csv(combined_path)
print("S2 imported keys:", list(ui2.datalog_data.keys()))
print("file offsets restored:", ui2._file_time_offsets)
for lbl, ch in ui2.datalog_data.items():
    off = ui2._get_total_time_offset(lbl)
    print(f"  {lbl}: raw=[{ch['time'][0]:.3f},{ch['time'][-1]:.3f}] off={off} "
          f"effective=[{ch['time'][0]+off:.3f},{ch['time'][-1]+off:.3f}]")
print("期望（与导出前一致）: effective=[5.000, 5.099]")
print("DONE")