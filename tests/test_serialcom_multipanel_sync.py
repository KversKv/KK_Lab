#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""多串口同步回归：独立浮窗按钮/行为 与 主窗口顶部控制跟随聚焦。

覆盖：
1. _IndependentSerialWindow 补齐 Filter/Copy/Export/Clear/Auto-scroll 按钮，
   auto-scroll 支持按钮开关 + 用户滚动检测（离底暂停 / 回底恢复），
   Clear 重置滚动锁，Filter 过滤/还原。
2. 主窗口顶部 Connect/Pause/Stop 跟随 _sc_active_log_panel_index：
   聚焦额外面板时控制面板连接/显示暂停/丢弃接收，焦点切换时按钮文本/勾选同步。
   Pause=冻结显示但保留数据；Stop=保持连接丢弃 RX 且可恢复；Disconnect=断连串口。

可独立运行：
    python tests/test_serialcom_multipanel_sync.py
也可被 pytest 收集：
    pytest tests/test_serialcom_multipanel_sync.py
"""

import os
import sys
import time
import traceback

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget
from PySide6.QtCore import Qt, Signal


def _ensure_app():
    return QApplication.instance() or QApplication([])


def test_independent_window_buttons_and_autoscroll():
    from ui.modules.serialCom_module.independent_window import _IndependentSerialWindow

    app = _ensure_app()
    win = _IndependentSerialWindow({"title": "T", "port": "COM1", "baudrate": 115200})
    win.resize(500, 240)
    win.show()
    app.processEvents()

    panel = win._panel
    assert panel.filter_btn.isCheckable(), "Filter 按钮缺失/不可勾选"
    assert panel.scroll_lock_btn.isCheckable() and panel.scroll_lock_btn.isChecked(), "Auto-scroll 按钮初始态错误"

    for i in range(80):
        panel.append_log(f"[RX] line {i}")
    panel.flush_pending()
    app.processEvents()
    assert len(panel.all_logs) == 80, "all_logs 未记录"

    sb = panel.log_edit.verticalScrollBar()
    assert sb is not None and sb.maximum() > 0, "滚动条无有效范围"

    # 用户上滚 -> 暂停自动滚动
    panel._user_scroll_input_ts = time.monotonic()
    panel._on_user_scroll(0)
    assert panel.auto_scroll is False and not panel.scroll_lock_btn.isChecked(), "上滚未暂停 auto-scroll"
    # 回到底部 -> 恢复
    panel._user_scroll_input_ts = time.monotonic()
    panel._on_user_scroll(sb.maximum())
    assert panel.auto_scroll is True and panel.scroll_lock_btn.isChecked(), "回底未恢复 auto-scroll"
    # 按钮关闭 -> 停止跟随
    panel.scroll_lock_btn.click()
    app.processEvents()
    assert panel.auto_scroll is False, "按钮关闭未生效"
    # 贴底关闭后来数据 -> 不得复活且画面冻结（Qt 钉底对抗）
    frozen_value = sb.value()
    panel.append_log("[RX] while off")
    panel.flush_pending()
    app.processEvents()
    assert panel.auto_scroll is False and not panel.scroll_lock_btn.isChecked(), "关闭后被新数据复活"
    assert sb.value() == frozen_value, "关闭后画面未冻结"
    # 用户真实回底 -> 恢复
    panel._user_scroll_input_ts = time.monotonic()
    sb.setValue(sb.maximum())
    app.processEvents()
    assert panel.auto_scroll is True and panel.scroll_lock_btn.isChecked(), "真实回底未恢复"
    panel._on_scroll_btn_clicked(True)
    assert panel.auto_scroll is True, "按钮开启未生效"

    # 过滤：'line 1' 命中 line 1 + line 10..19 共 11 行
    panel.filter_input.setText("line 1")
    panel.apply_filter()
    assert panel.filter_match_label.text() == "Matched: 11 lines", f"过滤计数错误: {panel.filter_match_label.text()}"
    panel.set_filter_visible(False)
    assert panel.filter_match_label.text() == "", "关闭过滤未清空计数"

    # Clear 重置滚动锁与缓存
    panel.clear_logs()
    assert panel.auto_scroll is True and panel.scroll_lock_btn.isChecked(), "Clear 未重置 auto-scroll"
    assert not panel.all_logs, "Clear 未清空 all_logs"

    win.close()
    win.deleteLater()
    app.processEvents()


def test_independent_window_serial_controls_settings_and_pin():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QDialog

    import ui.modules.serialCom_module.independent_window as isw
    import ui.modules.serialCom_module.dialogs.panel_dialogs as panel_dialogs
    from ui.modules.serialCom_module.serial_style import (
        _serial_connect_style,
        _serial_disconnect_style,
        send_button_style,
    )

    old_mock = isw.DEBUG_MOCK
    old_dialog = panel_dialogs._PanelSettingsDialog
    isw.DEBUG_MOCK = True
    app = _ensure_app()
    win = isw._IndependentSerialWindow({
        "title": "Controls", "port": "COM4", "baudrate": 921600,
        "databit": 8, "stopbit": "1", "parity": "None", "flow": "None",
        "auto_connect": False,
    })
    try:
        win.show()
        app.processEvents()
        assert win._port_combo.currentText() == "COM4"
        assert win._baud_combo.currentText() == "921600"
        baud_edit = win._baud_combo.lineEdit()
        assert baud_edit.width() >= baud_edit.fontMetrics().horizontalAdvance("921600"), "波特率首字符会被截断"
        assert win._port_combo.width() == 92 and win._baud_combo.width() == 124
        assert win._port_combo.height() == win._baud_combo.height() == win._connect_btn.height()
        assert win._panel._toolbar.itemAt(0).widget() is win._port_combo
        assert win._panel._toolbar.itemAt(1).widget() is win._baud_combo
        assert win._connect_btn.styleSheet() == _serial_connect_style()
        assert win._panel.status_bar.height() == 32
        assert win._panel.status_port_label.text() == "\u2022 Port: Unconnected"
        assert win._panel.status_baud_label.text() == "Baud rate (bps): -"
        assert win._panel.status_rx_label is not None and win._panel.status_tx_label is not None
        assert send_button_style() in win._send_btn.styleSheet()
        assert win._send_btn.height() == win._send_input.height() == 34

        menu = win._new_context_menu()
        win._fill_context_menu(menu)
        assert "Settings..." in [action.text() for action in menu.actions()]
        menu.deleteLater()

        win._do_connect()
        assert win.is_connected()
        assert win._connect_btn.styleSheet() == _serial_disconnect_style()
        assert win._panel.status_port_label.text() == "\u2022 Port: COM4"
        assert win._panel.status_baud_label.text() == "Baud rate (bps): 921600"
        win._send_input.setText("AT+KEEP")
        win._send_btn.click()
        assert win._send_input.text() == "AT+KEEP", "独立浮窗发送后不应清空输入"
        win._port_combo.setEditText("COM8")
        win._baud_combo.setEditText("115200")
        win._on_connection_controls_changed()
        assert win._config["port"] == "COM8"
        assert win._config["baudrate"] == 115200
        assert win.is_connected(), "连接中切换参数后未自动重连"
        assert win._panel.status_port_label.text() == "\u2022 Port: COM8"
        assert win._panel.status_baud_label.text() == "Baud rate (bps): 115200"

        class _FakeSettingsDialog:
            def __init__(self, current_config, parent=None):
                assert parent is win
                assert current_config["port"] == "COM8"

            def exec(self):
                return QDialog.Accepted

            def get_config(self):
                return {
                    "title": "Updated", "port": "COM12", "baudrate": 57600,
                    "databit": 7, "stopbit": "2", "parity": "Even",
                    "flow": "RTS/CTS", "auto_connect": True,
                    "rx_hex": True, "show_timestamp": False, "tx_hex": True,
                    "line_ending": "\n", "show_send": False, "line_by_line": True,
                }

        panel_dialogs._PanelSettingsDialog = _FakeSettingsDialog
        win._open_settings()
        assert win.windowTitle() == "Serial Console - Updated"
        assert win._port_combo.currentText() == "COM12"
        assert win._baud_combo.currentText() == "57600"
        assert win._config["databit"] == 7
        assert win._config["parity"] == "Even"
        assert win.is_connected(), "Settings 应用后未按选项重连"
        assert win._panel.show_timestamp is False
        win._on_data_received(b"\x01A")
        win._panel.flush_pending()
        assert win._panel.all_logs[-1][0] == "[RX] 01 41"

        native_calls = []
        win._set_native_always_on_top = lambda checked: native_calls.append(checked) or True
        window_id = int(win.winId())

        def _unexpected_window_flag(*_args):
            raise AssertionError("运行期置顶切换不应重建原生窗口")

        win.setWindowFlag = _unexpected_window_flag
        geometry = win.geometry()
        win._pin_btn.click()
        app.processEvents()
        assert win._config["always_on_top"] is True
        assert native_calls == [True]
        assert int(win.winId()) == window_id
        assert win.isVisible() and win.geometry() == geometry
        win._pin_btn.click()
        app.processEvents()
        assert win._config["always_on_top"] is False
        assert native_calls == [True, False]
        assert int(win.winId()) == window_id
        assert win.isVisible() and win.geometry() == geometry
        assert bool(win.windowFlags() & Qt.WindowCloseButtonHint), "取消置顶后关闭按钮被禁用"
        assert win.close() and not win.isVisible()
    finally:
        win.close()
        win.deleteLater()
        panel_dialogs._PanelSettingsDialog = old_dialog
        isw.DEBUG_MOCK = old_mock
        app.processEvents()


def test_panel_settings_rx_tx_config():
    from ui.modules.serialCom_module.dialogs.panel_dialogs import _PanelSettingsDialog

    app = _ensure_app()
    parent = QWidget()
    dlg = _PanelSettingsDialog({
        "title": "RX TX", "port": "COM7", "baudrate": 115200,
        "rx_hex": True, "show_timestamp": False, "tx_hex": True,
        "line_ending": "\n", "show_send": False, "line_by_line": True,
    }, parent=parent)
    assert dlg._rx_hex_toggle.value() == "HEX"
    assert not dlg._show_time_cb.isChecked()
    assert dlg._tx_hex_toggle.value() == "HEX"
    assert dlg._ending_combo.currentData() == "\n"
    assert not dlg._show_send_cb.isChecked()
    assert dlg._line_by_line_cb.isChecked()
    assert dlg.height() == 500
    assert dlg._settings_scroll is not None
    dlg.show()
    app.processEvents()
    assert dlg._settings_scroll.widget().sizeHint().height() > dlg._settings_scroll.viewport().height()

    dlg._rx_hex_toggle.set_value("ASCII")
    dlg._show_time_cb.setChecked(True)
    dlg._tx_hex_toggle.set_value("ASCII")
    dlg._ending_combo.setCurrentIndex(dlg._ending_combo.findData("\r"))
    dlg._show_send_cb.setChecked(True)
    dlg._line_by_line_cb.setChecked(False)
    cfg = dlg.get_config()
    assert cfg["rx_hex"] is False and cfg["show_timestamp"] is True
    assert cfg["tx_hex"] is False and cfg["line_ending"] == "\r"
    assert cfg["show_send"] is True and cfg["line_by_line"] is False

    name_only = _PanelSettingsDialog({"title": "Primary"}, parent=parent, name_only=True)
    assert not hasattr(name_only, "_rx_hex_toggle")
    assert name_only._settings_scroll is None
    name_only.adjustSize()
    assert name_only.height() < 500
    assert name_only.get_config()["title"] == "Primary"
    dlg.deleteLater()
    name_only.deleteLater()
    parent.deleteLater()
    app.processEvents()


def test_top_controls_follow_focus():
    import ui.modules.serialCom_module.independent_window as isw
    import ui.modules.serialCom_module.dialogs.panel_dialogs as panel_dlg
    import ui.modules.serialCom_module.mixins.log_panel_mixin as lpm
    import ui.modules.serialCom_module.mixins.connection_mixin as cm

    isw.DEBUG_MOCK = True
    panel_dlg.DEBUG_MOCK = True
    lpm.DEBUG_MOCK = True
    cm.DEBUG_MOCK = True

    from ui.modules.serialCom_module.serialCom_module_frame import MODE_FULL, SerialComMixin

    class _SmokeWidget(SerialComMixin, QWidget):
        serial_connection_changed = Signal(bool)
        serial_data_received = Signal(bytes)

        def append_log(self, msg):
            self._sc_append_system(msg, force_primary=True)

    app = _ensure_app()
    w = _SmokeWidget()
    w.init_serial_connection(mode=MODE_FULL, prefix="Smoke")
    root = QVBoxLayout(w)
    w.complete_serialComWidget(root)
    w.resize(900, 500)
    w.show()
    app.processEvents()

    # 未连接时 Pause/Stop 应禁用
    assert not w._sc_pause_btn.isEnabled() and not w._sc_stop_btn.isEnabled(), "启动未连接时 Pause/Stop 未禁用"

    config = {
        "title": "P2", "port": "COM5", "baudrate": 115200,
        "databit": 8, "stopbit": "1", "parity": "None", "flow": "None",
    }
    panel = w._build_extra_log_panel(config)
    w._sc_extra_log_panels.append(panel)
    w._sc_relayout_log_panels()

    # 聚焦额外面板 -> 顶部按钮反映面板状态（未连接）
    w._sc_on_log_panel_clicked(panel, None)
    assert w._sc_active_extra_panel() is panel, "聚焦面板解析失败"
    assert w._sc_connect_btn.text() == "Connect", "聚焦未连接面板时按钮应为 Connect"
    assert not w._sc_pause_btn.isEnabled() and not w._sc_stop_btn.isEnabled(), "聚焦未连接面板时 Pause/Stop 未禁用"

    # 顶部 Connect -> 连接聚焦面板（Mock）
    w._sc_on_connect_toggle()
    assert panel.get("session_id") is not None, "面板 Mock 连接未建立会话"
    assert w._sc_connect_btn.text() == "Disconnect", "面板连接后按钮未变 Disconnect"
    assert w._sc_pause_btn.isEnabled() and w._sc_stop_btn.isEnabled(), "面板连接后 Pause/Stop 未启用"

    # Pause 分发到面板且不影响主串口；新语义：冻结显示但保留数据
    w._sc_on_pause(True)
    assert panel["paused"] is True and w._sc_paused is False, "Pause 未分发到聚焦面板"
    assert panel["frame"].display_paused is True, "Pause 未同步到组件 display_paused"
    panel["frame"].flush_pending()  # 先冲掉 connect 期间残留的 [INFO]，建立空基线
    app.processEvents()
    rx_before = panel["frame"].rx_bytes
    logs_before = len(panel["frame"].all_logs)
    w._sc_extra_panel_on_data(panel, b"hello\n")
    assert panel["frame"].rx_bytes > rx_before, "Pause 应保留 RX 字节计数"
    assert len(panel["frame"].all_logs) > logs_before, "Pause 应保留 RX 数据到 all_logs"
    assert not panel["frame"].pending_html, "Pause 期间不应渲染到视图"

    # 切回主面板 -> 按钮恢复主串口状态
    w._sc_on_primary_panel_clicked()
    assert w._sc_active_extra_panel() is None, "主面板聚焦解析失败"
    assert w._sc_connect_btn.text() == "Connect", "切回主面板后按钮未恢复"
    assert not w._sc_pause_btn.isChecked(), "切回主面板后 Pause 勾选未恢复"

    # 再次聚焦面板 -> Pause 状态同步回按钮
    w._sc_on_log_panel_clicked(panel, None)
    assert w._sc_pause_btn.isChecked() and w._sc_pause_btn.text() == "Resume", "面板 Pause 状态未同步到按钮"

    # 恢复 Pause -> 全量重建，日志不丢失
    w._sc_on_pause(False)
    assert panel["frame"].display_paused is False, "Pause 恢复失败"
    assert not w._sc_pause_btn.isChecked() and w._sc_pause_btn.text() == "Pause", "Pause 恢复后按钮未同步"

    # Stop 新语义：保持连接但丢弃 RX；再次点击恢复接收
    w._sc_on_stop(True)
    assert panel["stopped"] is True, "Stop 未分发到聚焦面板"
    assert panel.get("session_id") is not None, "Stop 不应断开连接"
    assert w._sc_stop_btn.isChecked() and w._sc_stop_btn.text() == "Resume", "Stop 按钮状态未同步"
    rx_before = panel["frame"].rx_bytes
    w._sc_extra_panel_on_data(panel, b"dropped\n")
    assert panel["frame"].rx_bytes == rx_before, "Stop 期间应丢弃 RX 数据"
    w._sc_on_stop(False)
    assert panel["stopped"] is False and not w._sc_stop_btn.isChecked(), "Stop 恢复失败"
    w._sc_extra_panel_on_data(panel, b"resumed\n")
    assert panel["frame"].rx_bytes > rx_before, "Stop 恢复后应继续接收"

    # Pause/Stop 互斥（后点生效）：Stop 中点 Pause -> Stop 释放、Pause 生效
    w._sc_on_stop(True)
    assert panel["stopped"] is True, "前置 Stop 未生效"
    w._sc_on_pause(True)
    assert panel["paused"] is True and panel["stopped"] is False, "Pause 未互斥释放 Stop"
    assert w._sc_pause_btn.isChecked() and not w._sc_stop_btn.isChecked(), "互斥后按钮勾选状态错误"
    # Pause 中点 Stop -> Pause 释放、Stop 生效
    w._sc_on_stop(True)
    assert panel["stopped"] is True and panel["paused"] is False, "Stop 未互斥释放 Pause"
    assert w._sc_stop_btn.isChecked() and not w._sc_pause_btn.isChecked(), "互斥后按钮勾选状态错误"
    w._sc_on_stop(False)

    # 主面板互斥
    w._sc_on_primary_panel_clicked()
    w._sc_do_connect()
    w._sc_on_stop(True)
    w._sc_on_pause(True)
    assert w._sc_paused is True and w._sc_stopped is False, "主面板 Pause 未互斥释放 Stop"
    w._sc_on_stop(True)
    assert w._sc_stopped is True and w._sc_paused is False, "主面板 Stop 未互斥释放 Pause"
    w._sc_on_stop(False)
    w._sc_do_disconnect()
    w._sc_on_log_panel_clicked(panel, None)

    # Disconnect 断开聚焦面板
    w._sc_on_connect_toggle()
    assert w._sc_connect_btn.text() == "Connect", "Disconnect 后按钮未恢复 Connect"
    assert panel.get("session_id") is None, "Disconnect 后面板会话未移除"
    assert not w._sc_pause_btn.isEnabled() and not w._sc_stop_btn.isEnabled(), "Disconnect 后 Pause/Stop 未禁用"

    # 面板 auto-scroll：贴底关闭后来数据不得复活且画面冻结
    w._sc_on_primary_panel_clicked()
    for i in range(100):
        w._sc_extra_panel_append_log(panel, f"[RX] line {i}")
    panel["frame"].flush_pending()
    app.processEvents()
    psb = panel["log_edit"].verticalScrollBar()
    assert psb.value() == psb.maximum() > 0, "面板初始未跟随到底"
    panel["scroll_btn"].click()
    app.processEvents()
    assert panel["frame"].auto_scroll is False, "面板按钮关闭未生效"
    frozen = psb.value()
    w._sc_extra_panel_append_log(panel, "[RX] while off")
    panel["frame"].flush_pending()
    app.processEvents()
    assert panel["frame"].auto_scroll is False and not panel["scroll_btn"].isChecked(), "面板关闭后被新数据复活"
    assert psb.value() == frozen, "面板关闭后画面未冻结"
    panel["frame"]._user_scroll_input_ts = time.monotonic()
    psb.setValue(psb.maximum())
    app.processEvents()
    assert panel["frame"].auto_scroll is True and panel["scroll_btn"].isChecked(), "面板真实回底未恢复"

    w._sc_save_persisted_state()
    w.close_serial()
    w.deleteLater()
    app.processEvents()


def test_multipanel_layout_persist_restore():
    """多开串口的窗口记忆：额外面板 + 独立浮窗（几何/连接态）随配置保存并在重开时恢复。"""
    import json

    import ui.modules.serialCom_module.independent_window as isw
    import ui.modules.serialCom_module.dialogs.panel_dialogs as panel_dlg
    import ui.modules.serialCom_module.mixins.log_panel_mixin as lpm
    import ui.modules.serialCom_module.mixins.connection_mixin as cm

    isw.DEBUG_MOCK = True
    panel_dlg.DEBUG_MOCK = True
    lpm.DEBUG_MOCK = True
    cm.DEBUG_MOCK = True

    from ui.modules.serialCom_module.serialCom_module_frame import MODE_FULL, SerialComMixin

    class _SmokeWidget(SerialComMixin, QWidget):
        serial_connection_changed = Signal(bool)
        serial_data_received = Signal(bytes)

        def append_log(self, msg):
            self._sc_append_system(msg, force_primary=True)

    def _clear_multi(w):
        for p in list(w._sc_extra_log_panels):
            w._sc_remove_specific_panel(p)
        for win in list(getattr(w, "_sc_independent_windows", []) or []):
            win.close()
        app.processEvents()

    app = _ensure_app()

    # --- w1：构造 1 额外面板（已连接）+ 1 独立浮窗（自定义几何、已连接） ---
    w1 = _SmokeWidget()
    w1.init_serial_connection(mode=MODE_FULL, prefix="Persist1")
    root1 = QVBoxLayout(w1)
    w1.complete_serialComWidget(root1)
    w1.resize(900, 500)
    w1.show()
    app.processEvents()
    _clear_multi(w1)

    cfg_panel = {
        "title": "P2", "port": "COM5", "baudrate": 115200,
        "databit": 8, "stopbit": "1", "parity": "None", "flow": "None",
        "auto_connect": False,
    }
    panel = w1._build_extra_log_panel(cfg_panel)
    w1._sc_extra_log_panels.append(panel)
    w1._sc_relayout_log_panels()
    w1._sc_extra_panel_connect(panel)
    assert w1._sc_extra_panel_is_connected(panel), "w1 面板 Mock 连接失败"

    cfg_win = {
        "title": "W1", "port": "COM7", "baudrate": 921600,
        "databit": 8, "stopbit": "1", "parity": "None", "flow": "None",
        "auto_connect": False, "independent_window": True, "always_on_top": True,
        "send_history": ["W1_ONLY"],
    }
    w1._sc_open_independent_window(cfg_win)
    win1 = w1._sc_independent_windows[-1]
    avail = app.primaryScreen().availableGeometry()
    gx, gy = avail.x() + 10, avail.y() + 10
    gw, gh = min(640, avail.width() - 20), min(420, avail.height() - 20)
    win1.setGeometry(gx, gy, gw, gh)
    win1._do_connect()
    app.processEvents()
    assert win1.is_connected(), "w1 独立浮窗 Mock 连接失败"

    w1._sc_filter_before_spin.setValue(12)
    w1._sc_filter_after_spin.setValue(34)
    state = w1._sc_collect_persisted_state()
    json.dumps(state)  # 必须可 JSON 序列化
    assert state["ui"]["filter_before"] == 12
    assert state["ui"]["filter_after"] == 34
    assert len(state.get("extra_panels", [])) == 1, "未采集到额外面板"
    assert state["extra_panels"][0]["port"] == "COM5", "面板端口采集错误"
    assert state["extra_panels"][0]["connected"] is True, "面板连接态采集错误"
    assert len(state.get("independent_windows", [])) == 1, "未采集到独立浮窗"
    geo = state["independent_windows"][0].get("geometry")
    assert geo and (geo["x"], geo["y"], geo["width"], geo["height"]) == (gx, gy, gw, gh), "浮窗几何采集错误"
    assert state["independent_windows"][0]["connected"] is True, "浮窗连接态采集错误"
    assert state["independent_windows"][0]["always_on_top"] is True, "浮窗置顶状态未采集"
    assert state["independent_windows"][0]["send_history"] == ["W1_ONLY"], "浮窗独立发送历史未采集"

    w1.close_serial()
    for win in list(w1._sc_independent_windows):
        win.close()
    w1.deleteLater()
    app.processEvents()

    # --- w2：模拟重开，应用持久化状态 -> 面板/浮窗/几何/连接态恢复 ---
    w2 = _SmokeWidget()
    w2.init_serial_connection(mode=MODE_FULL, prefix="Persist2")
    root2 = QVBoxLayout(w2)
    w2.complete_serialComWidget(root2)
    w2.resize(900, 500)
    w2.show()
    app.processEvents()
    _clear_multi(w2)

    w2._sc_apply_persisted_state(state)
    app.processEvents()

    assert w2._sc_filter_before_spin.value() == 12
    assert w2._sc_filter_after_spin.value() == 34
    assert len(w2._sc_extra_log_panels) == 1, "额外面板未恢复"
    rp = w2._sc_extra_log_panels[0]
    assert rp["config"].get("port") == "COM5", "恢复面板端口错误"
    # 新语义：恢复仅还原布局与配置，不自动回连
    assert not w2._sc_extra_panel_is_connected(rp), "恢复面板不应自动回连"

    assert len(getattr(w2, "_sc_independent_windows", [])) == 1, "独立浮窗未恢复"
    rw = w2._sc_independent_windows[0]
    rgeo = rw.geometry()
    assert (rgeo.x(), rgeo.y(), rgeo.width(), rgeo.height()) == (gx, gy, gw, gh), (
        f"浮窗几何恢复错误: {(rgeo.x(), rgeo.y(), rgeo.width(), rgeo.height())} != {(gx, gy, gw, gh)}"
    )
    assert rw._config.get("auto_connect") is False, "浮窗不应在构造时自行连接"
    assert not rw.is_connected(), "恢复浮窗不应自动回连"
    assert rw._config.get("always_on_top") is True, "浮窗置顶状态未恢复"
    assert rw._send_area.history == ["W1_ONLY"], "浮窗独立发送历史未恢复"
    assert rw._send_area.history is not w2._sc_send_history, "浮窗不应引用主窗口发送历史"
    assert bool(rw.windowFlags() & Qt.WindowStaysOnTopHint), "恢复浮窗未应用窗口置顶标志"

    for win in list(w2._sc_independent_windows):
        win.close()
    w2.close_serial()
    w2.deleteLater()
    app.processEvents()


def test_filter_incremental_updates_and_fast_restore():
    from ui.modules.serialCom_module.serial_log_panel import SerialLogPanel

    def visible_text():
        lines = []
        block = panel.log_edit.document().firstBlock()
        while block.isValid():
            if block.isVisible():
                lines.append(block.text())
            block = block.next()
        return "\n".join(lines).replace("\u00a0", " ")

    app = _ensure_app()
    panel = SerialLogPanel()
    panel.show()
    app.processEvents()
    for i in range(120):
        panel.append_log(f"[RX] line {i} {'MATCH' if i % 2 == 0 else 'skip'}")
    while panel.pending_html:
        panel.flush_pending()
    app.processEvents()
    original_document = panel.log_edit.document()
    assert original_document.firstBlock().blockFormat().lineHeight() == 0

    panel.set_filter_visible(True)
    panel.filter_input.setText("MATCH")
    panel.apply_filter()
    assert "line 0 MATCH" in visible_text()
    assert "line 1 skip" not in visible_text()

    panel.append_log("[RX] new MATCH")
    panel.append_log("[RX] new skip")
    panel.flush_pending()
    assert "new MATCH" in visible_text()
    assert "new skip" not in visible_text()

    panel.set_display_paused(True)
    panel.append_log("[RX] paused MATCH")
    panel.set_display_paused(False)
    assert "paused MATCH" in visible_text()

    panel.set_filter_visible(False)
    assert panel.log_edit.document() is original_document
    assert panel.log_edit.document().blockCount() == len(panel.all_logs) == 123

    panel.set_filter_visible(True)
    panel.set_filter_visible(False)
    assert panel.log_edit.document() is original_document

    panel.set_filter_visible(True)
    panel.filter_input.setText("MATCH")
    panel.filter_highlight_only_cb.setChecked(True)
    panel.apply_filter()
    assert panel._unfiltered_document is None
    assert "line 1 skip" in visible_text()
    panel.set_filter_visible(False)

    panel.set_filter_visible(True)
    panel.filter_input.setText("line 0")
    panel.filter_highlight_only_cb.setChecked(False)
    panel.filter_before_spin.setValue(1)
    panel.filter_after_spin.setValue(1)
    panel.apply_filter()
    assert "line 0 MATCH" in visible_text()
    assert "line 1 skip" in visible_text()
    assert "line 2 MATCH" not in visible_text()
    panel.set_filter_visible(False)

    panel.set_filter_visible(True)
    panel.filter_input.setText("MATCH")
    panel.filter_before_spin.setValue(0)
    panel.filter_after_spin.setValue(0)
    panel.apply_filter()
    panel.clear_logs()
    panel.append_log("[RX] MATCH after clear")
    panel.flush_pending()
    panel.set_filter_visible(False)
    assert len(panel.all_logs) == 1
    assert panel.log_edit.document().blockCount() == 1
    assert "MATCH after clear" in panel.log_edit.toPlainText()

    panel.close()
    panel.deleteLater()
    app.processEvents()


def test_filter_updates_do_not_toggle_viewport_repainting():
    from ui.modules.serialCom_module.serial_log_panel import SerialLogPanel

    app = _ensure_app()
    for before, after in ((0, 0), (1, 1)):
        panel = SerialLogPanel(show_timestamp=False)
        panel.show()
        for i in range(120):
            suffix = "MATCH" if i % 2 == 0 else "skip"
            panel.append_log(f"[RX] line {i} {suffix}")
        while panel.pending_html:
            panel.flush_pending()
        panel.set_filter_visible(True)
        panel.filter_input.setText("MATCH")
        panel.filter_before_spin.setValue(before)
        panel.filter_after_spin.setValue(after)
        panel.apply_filter()
        app.processEvents()

        filtered_document = panel.log_edit.document()
        update_calls = []
        original_set_updates = panel.log_edit.setUpdatesEnabled

        def track_updates(enabled):
            update_calls.append(enabled)
            original_set_updates(enabled)

        panel.log_edit.setUpdatesEnabled = track_updates
        panel.append_log("[RX] new MATCH")
        panel.flush_pending()
        app.processEvents()

        assert update_calls == [], (
            f"Filter({before=}, {after=}) toggled viewport updates: {update_calls}"
        )
        if before == 0 and after == 0:
            assert panel.log_edit.document() is filtered_document
        assert "new MATCH" in panel.log_edit.toPlainText()
        panel.close()
        panel.deleteLater()
        app.processEvents()


def test_filter_context_return_applies():
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from ui.modules.serialCom_module.serial_log_panel import SerialLogPanel

    app = _ensure_app()
    panel = SerialLogPanel()
    panel.show()
    for i in range(12):
        suffix = "MATCH" if i % 2 == 0 else "skip"
        panel.append_log(f"[RX] line {i} {suffix}")
    while panel.pending_html:
        panel.flush_pending()
    panel.set_filter_visible(True)
    panel.filter_input.setText("MATCH")

    panel.filter_before_spin.setValue(1)
    QTest.keyClick(panel.filter_before_spin, Qt.Key_Return)
    app.processEvents()
    assert panel.filter_applied_before == 1
    assert panel.filter_applied_after == 0

    panel.filter_after_spin.setValue(2)
    QTest.keyClick(panel.filter_after_spin.lineEdit(), Qt.Key_Return)
    app.processEvents()
    assert panel.filter_applied_before == 1
    assert panel.filter_applied_after == 2

    panel.close()
    panel.deleteLater()
    app.processEvents()


def test_filter_preserves_font_scroll_and_context_values():
    from PySide6.QtCore import QPoint

    from ui.modules.serialCom_module.serial_log_panel import SerialLogPanel

    app = _ensure_app()
    panel = SerialLogPanel()
    panel.resize(720, 260)
    panel.set_display_font("Consolas", 13)
    panel.show()
    for i in range(120):
        suffix = "MATCH" if i % 2 == 0 else "skip"
        panel.append_log(f"[RX] line {i} {suffix}")
    while panel.pending_html:
        panel.flush_pending()
    app.processEvents()

    panel._on_scroll_btn_clicked(False)
    scrollbar = panel.log_edit.verticalScrollBar()
    scrollbar.setValue(scrollbar.maximum() // 2)
    app.processEvents()

    def top_state():
        cursor = panel.log_edit.cursorForPosition(QPoint(0, 0))
        return cursor.block().text(), panel.log_edit.cursorRect(cursor).y()

    expected_top = top_state()
    expected_doc_font = panel.log_edit.document().defaultFont()
    expected_edit_font = panel.log_edit.font()

    for before, after in ((0, 0), (12, 34)):
        panel.set_filter_visible(True)
        app.processEvents()
        panel.filter_before_spin.setValue(before)
        panel.filter_after_spin.setValue(after)
        assert panel.filter_before_spin.width() >= panel.filter_before_spin.sizeHint().width()
        assert panel.filter_after_spin.width() >= panel.filter_after_spin.sizeHint().width()

        panel.filter_input.setText("MATCH")
        panel.apply_filter()
        app.processEvents()
        assert panel.log_edit.document().defaultFont() == expected_doc_font
        assert panel.log_edit.font() == expected_edit_font

        panel.set_filter_visible(False)
        app.processEvents()
        assert top_state() == expected_top
        assert panel.filter_before_spin.value() == before
        assert panel.filter_after_spin.value() == after

    panel.close()
    panel.deleteLater()
    app.processEvents()


def test_custom_filter_auto_load_and_persistence(tmp_path):
    import json

    from ui.modules.serialCom_module.dialogs.settings_dialog import _SerialSettingsDialog
    from ui.modules.serialCom_module.serial_log_panel import SerialLogPanel
    from ui.modules.serialCom_module.serialCom_module_frame import MODE_FULL, SerialComMixin

    class _Widget(SerialComMixin, QWidget):
        serial_connection_changed = Signal(bool)
        serial_data_received = Signal(bytes)

    app = _ensure_app()
    old_history = list(SerialLogPanel.filter_history)
    old_auto_load = SerialLogPanel.filter_auto_load_latest
    widgets = []

    def make_widget():
        widget = _Widget()
        widget._sc_user_config_dir = lambda: str(tmp_path)
        widget._sc_fallback_dir = lambda: str(tmp_path / "fallback")
        widget.init_serial_connection(mode=MODE_FULL, prefix="FilterCustom")
        widget.complete_serialComWidget(QVBoxLayout(widget))
        widgets.append(widget)
        return widget

    try:
        parent = QWidget()
        dialog = _SerialSettingsDialog(parent)
        tab_titles = [dialog._tabs.tabText(i) for i in range(dialog._tabs.count())]
        assert "Custom" in tab_titles
        assert dialog.filter_auto_load_latest_cb.isChecked()
        dialog.close()
        dialog.deleteLater()
        parent.deleteLater()

        SerialLogPanel.filter_history[:] = ["latest filter", "older filter"]
        panel = SerialLogPanel()
        SerialLogPanel.filter_auto_load_latest = True
        panel.set_filter_visible(True)
        assert panel.filter_input.text() == "latest filter"
        assert not panel.is_filter_active()
        panel.set_filter_visible(False)
        SerialLogPanel.filter_auto_load_latest = False
        panel.set_filter_visible(True)
        assert panel.filter_input.text() == ""
        panel.close()
        panel.deleteLater()

        first = make_widget()
        first._sc_filter_auto_load_latest = False
        SerialLogPanel.filter_auto_load_latest = False
        state = first._sc_collect_persisted_state()
        assert state["ui"]["filter_auto_load_latest"] is False
        first._sc_save_persisted_state()
        saved = json.loads((tmp_path / first._SC_UNIFIED_FILENAME).read_text(encoding="utf-8"))
        assert saved["ui"]["filter_auto_load_latest"] is False

        second = make_widget()
        assert second._sc_filter_auto_load_latest is False
        assert SerialLogPanel.filter_auto_load_latest is False
        second._sc_log_panel.set_filter_visible(True)
        assert second._sc_filter_input.text() == ""
        second._sc_log_panel.set_filter_visible(False)

        state["ui"]["filter_auto_load_latest"] = True
        second._sc_apply_persisted_state(state)
        assert second._sc_filter_auto_load_latest is True
        assert SerialLogPanel.filter_auto_load_latest is True
        second._sc_log_panel.set_filter_visible(True)
        assert second._sc_filter_input.text() == "latest filter"
    finally:
        for widget in widgets:
            widget.close_serial()
            widget.deleteLater()
        SerialLogPanel.filter_history[:] = old_history
        SerialLogPanel.filter_auto_load_latest = old_auto_load
        app.processEvents()


def test_shared_send_encoding_history_and_show_send():
    import ui.modules.serialCom_module.independent_window as isw
    from ui.modules.serialCom_module.controls.send_area import encode_send_text

    assert encode_send_text(
        "01 02\\nAA", tx_hex=True, line_by_line=True
    ) == [(b"\x01\x02", "01 02"), (b"\xaa", "aa")]
    assert encode_send_text("AT", line_ending="\n") == [(b"AT\n", "AT")]

    old_mock = isw.DEBUG_MOCK
    isw.DEBUG_MOCK = True
    app = _ensure_app()
    main_history = ["MAIN_ONLY"]
    config = {
        "title": "Send", "port": "COM1", "baudrate": 115200,
        "tx_hex": True, "line_by_line": True, "show_send": False,
        "send_history": ["WINDOW_OLD"],
    }
    win = isw._IndependentSerialWindow(config)
    try:
        assert win._send_area.history == ["WINDOW_OLD"]
        assert win._send_area.history is not main_history
        win._send_input.setText("01 02\\nAA")
        win._on_send()
        assert win._panel.tx_bytes == 3
        assert not any("[TX]" in raw for raw, _html, _no in win._panel.all_logs)
        assert main_history == ["MAIN_ONLY"]
        assert win._send_area.history == ["01 02\\nAA", "WINDOW_OLD"]
        assert config["send_history"] == win._send_area.history

        win._config.update(tx_hex=False, line_by_line=False, show_send=True, line_ending="\n")
        win._send_input.setText("AT")
        win._on_send()
        assert win._panel.tx_bytes == 6
        assert any("[TX] AT" in raw for raw, _html, _no in win._panel.all_logs)
        assert win._send_input.text() == "AT"

        for index in range(60):
            win._send_area.record_history(f"CMD{index}")
        assert len(win._send_area.history) == 50
        assert win._send_area.history[0] == "CMD59" and win._send_area.history[-1] == "CMD10"
    finally:
        win.close()
        win.deleteLater()
        isw.DEBUG_MOCK = old_mock
        app.processEvents()


def test_display_settings_sync_to_all_panels_and_zoom_persists():
    import ui.modules.serialCom_module.independent_window as isw
    import ui.modules.serialCom_module.mixins.log_panel_mixin as lpm
    import ui.modules.serialCom_module.mixins.connection_mixin as cm

    isw.DEBUG_MOCK = True
    lpm.DEBUG_MOCK = True
    cm.DEBUG_MOCK = True
    from ui.modules.serialCom_module.serialCom_module_frame import MODE_FULL, SerialComMixin
    from PySide6.QtWidgets import QTextEdit

    class _DisplayWidget(SerialComMixin, QWidget):
        serial_connection_changed = Signal(bool)
        serial_data_received = Signal(bytes)

    app = _ensure_app()
    widget = _DisplayWidget()
    widget.init_serial_connection(mode=MODE_FULL, prefix="Display")
    widget.complete_serialComWidget(QVBoxLayout(widget))
    extra = widget._build_extra_log_panel({"title": "Extra", "port": "COM2"})
    widget._sc_extra_log_panels.append(extra)
    widget._sc_open_independent_window({"title": "Window", "port": "COM3"})
    win = widget._sc_independent_windows[-1]
    save_calls = []
    widget._sc_save_persisted_state = lambda: save_calls.append(True)
    try:
        widget._sc_apply_display_settings({
            "display_font": "Consolas", "display_font_size": 13,
            "word_wrap": False, "max_log_lines": 1200,
            "auto_scroll_default": False,
        }, persist=False)
        panels = [widget._sc_log_panel, extra["frame"], win._panel]
        for panel in panels:
            assert panel._display_font_size == 13
            assert panel.max_lines == 1200
            assert panel.log_edit.lineWrapMode() == QTextEdit.NoWrap
            assert panel.auto_scroll is False

        win._panel.zoom_display_font(1)
        assert save_calls
        assert widget._sc_display_font_size == 14
        assert all(panel._display_font_size == 14 for panel in panels)
    finally:
        win.close()
        widget.close_serial()
        widget.deleteLater()
        app.processEvents()


def test_shared_save_controller_and_connection_helpers(tmp_path):
    from PySide6.QtWidgets import QDialog
    from ui.modules.serialCom_module.controls import save_controller as save_module
    from ui.modules.serialCom_module.serial_log_panel import SerialLogPanel
    from core.serial_io import serial_backend

    app = _ensure_app()
    panel = SerialLogPanel(show_save_button=True)
    panel.all_logs.append(("12:00:00.000 [RX] buffered", "", 1))

    class _FakeSaveDialog:
        def __init__(self, *args, **kwargs):
            pass

        def exec(self):
            return QDialog.Accepted

        def get_config(self):
            return {"directory": str(tmp_path), "name": "shared", "keep_timestamp": False}

    old_dialog = save_module._SerialSaveDialog
    save_module._SerialSaveDialog = _FakeSaveDialog
    controller = save_module.SerialSaveController(None, panel, default_name="unused.txt")
    try:
        assert controller.start()
        controller.write("12:00:00.001 [RX] appended")
        controller.stop()
        content = (tmp_path / "shared.txt").read_text(encoding="utf-8")
        assert "[RX] buffered" in content and "[RX] appended" in content
        assert "12:00:00.000" not in content and "12:00:00.001" not in content
    finally:
        controller.stop()
        save_module._SerialSaveDialog = old_dialog
        panel.close()
        panel.deleteLater()
        app.processEvents()

    captured = {}
    old_open = serial_backend.open_serial

    def fake_open(**kwargs):
        captured.update(kwargs)
        return object()

    serial_backend.open_serial = fake_open
    try:
        serial_backend.open_serial_from_config({
            "port": "COM9", "baudrate": "921600", "databit": 7,
            "stopbit": "2", "parity": "Even", "flow": "RTS/CTS",
        })
        assert captured["port"] == "COM9" and captured["baudrate"] == 921600
        assert captured["bytesize"] == 7 and captured["stopbits"] == "2"
        assert captured["parity"] == "Even" and captured["rtscts"] is True
        assert captured["xonxoff"] is False
    finally:
        serial_backend.open_serial = old_open


def test_shared_read_thread_start_stop():
    from core.serial_io.read_worker import start_serial_read, stop_serial_read

    class _Connection:
        is_open = True
        in_waiting = 0

    app = _ensure_app()
    thread, worker = start_serial_read(_Connection(), lambda data: None, lambda error: None)
    assert thread.isRunning()
    assert stop_serial_read(thread, worker, timeout_ms=2000)
    assert not thread.isRunning()
    app.processEvents()


def _run_standalone():
    failed = False
    for name, fn in [
        ("test_independent_window_buttons_and_autoscroll", test_independent_window_buttons_and_autoscroll),
        ("test_independent_window_serial_controls_settings_and_pin", test_independent_window_serial_controls_settings_and_pin),
        ("test_panel_settings_rx_tx_config", test_panel_settings_rx_tx_config),
        ("test_top_controls_follow_focus", test_top_controls_follow_focus),
        ("test_multipanel_layout_persist_restore", test_multipanel_layout_persist_restore),
        ("test_filter_incremental_updates_and_fast_restore", test_filter_incremental_updates_and_fast_restore),
        ("test_filter_context_return_applies", test_filter_context_return_applies),
        ("test_filter_preserves_font_scroll_and_context_values", test_filter_preserves_font_scroll_and_context_values),
    ]:
        try:
            fn()
            print(f"  [PASS] {name}")
        except Exception:
            print(f"  [FAIL] {name}")
            print(traceback.format_exc()[:3000])
            failed = True
    return failed


if __name__ == "__main__":
    print("=== SerialCom Multi-Panel Sync Smoke (standalone) ===")
    sys.exit(1 if _run_standalone() else 0)
