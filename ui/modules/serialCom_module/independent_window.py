# -*- coding: utf-8 -*-
"""_IndependentSerialWindow — 独立串口浮窗（原 serialCom_module_frame.py 拆出）。"""

import ctypes
import os
import re
import sys

from ctypes import wintypes
from datetime import datetime
from PySide6.QtWidgets import (
    QDialog,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtGui import QAction
from PySide6.QtCore import (
    QSize,
    QTimer,
    Qt,
    Signal,
)
from debug_config import DEBUG_MOCK
from log_config import get_logger
from resource_path import get_resource_base
from core.serial_io.serial_backend import list_serial_ports, open_serial_from_config
from ui.modules.serialCom_module import serial_diag_log
from ui.modules.serialCom_module.serial_log_panel import SerialLogPanel
from ui.modules.serialCom_module.serial_style import (
    _CLR_BG_CARD,
    _CLR_BG_LOG,
    _CLR_BG_MAIN,
    _CLR_BLUE,
    _CLR_BORDER,
    _CLR_BORDER_HOVER,
    _CLR_INPUT_TEXT,
    _CLR_RX,
    _CLR_TEXT_BTN_LOG,
    _UI_FONT,
    SerialDarkComboBox,
    _serial_connect_style,
    _serial_disconnect_style,
    add_serial_port_item,
    log_icon_button_style,
    serial_menu_style,
    status_label_style,
)
from ui.utils.icon_utils import tinted_svg_icon

logger = get_logger(__name__)

class _IndependentSerialWindow(QWidget):

    connection_changed = Signal()
    display_font_zoomed = Signal(int)

    def __init__(self, config: dict, parent=None, display_settings=None):
        super().__init__(parent)
        self._config = config
        self._conn = None
        self._read_thread = None
        self._read_worker = None

        title = config.get("title", "Serial Log")
        self.setWindowTitle(f"Serial Console - {title}")
        self.setWindowFlag(Qt.WindowStaysOnTopHint, bool(config.get("always_on_top", False)))
        self.setMinimumSize(600, 400)
        self.resize(750, 500)
        self.setStyleSheet(f"background-color: {_CLR_BG_LOG}; color: {_CLR_INPUT_TEXT};")

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(4)

        # 统一日志面板（full 过滤 + Save + RX/TX 状态栏 + Copy/Export 通知）
        self._panel = SerialLogPanel(
            title=title,
            filter_mode="full",
            show_title=False,
            show_save_button=True,
            status_bar="primary",
            max_lines=5000,
            show_timestamp=bool(config.get("show_timestamp", True)),
            notify_on_copy_export=True,
        )
        self._save_handle = None
        self._save_path = None
        self._save_keep_timestamp = True
        self._panel.save_toggled.connect(self._on_save_toggle)
        self._panel.raw_appended.connect(self._write_save_line)

        self._port_combo = SerialDarkComboBox()
        self._port_combo.setEditable(True)
        self._port_combo.setFixedSize(92, 28)
        self._port_combo.setToolTip("Serial port")
        self._reload_port_list()
        self._port_combo.activated.connect(self._on_connection_controls_changed)
        self._port_combo.lineEdit().editingFinished.connect(self._on_connection_controls_changed)
        self._panel.add_toolbar_leading(self._port_combo)

        self._baud_combo = SerialDarkComboBox()
        self._baud_combo.setEditable(True)
        self._baud_combo.setFixedSize(124, 28)
        self._baud_combo.setToolTip("Baud rate")
        for baud in (
            "9600", "19200", "38400", "57600", "115200", "230400",
            "460800", "921600", "1152000", "2000000", "3000000",
        ):
            self._baud_combo.addItem(baud)
        self._baud_combo.setCurrentText(str(config.get("baudrate", 115200)))
        self._baud_combo.activated.connect(self._on_connection_controls_changed)
        self._baud_combo.lineEdit().editingFinished.connect(self._on_connection_controls_changed)
        self._panel.add_toolbar_leading(self._baud_combo)

        for combo, name in (
            (self._port_combo, "independentPortCombo"),
            (self._baud_combo, "independentBaudCombo"),
        ):
            combo.setObjectName(name)
            combo.setStyleSheet(combo.styleSheet() + f"""
                QComboBox#{name} {{ padding: 4px 16px 4px 4px; font-size: 12px; }}
                QComboBox#{name}::drop-down {{ width: 16px; }}
                QComboBox#{name} QLineEdit {{ font-size: 12px; }}
            """)

        self._connect_btn = QPushButton("Connect")
        self._connect_btn.setCursor(Qt.PointingHandCursor)
        self._connect_btn.setStyleSheet(_serial_connect_style())
        self._connect_btn.clicked.connect(self._toggle_connect)
        self._panel.add_toolbar_leading(self._connect_btn)

        self._pin_btn = QPushButton("")
        self._pin_btn.setCheckable(True)
        self._pin_btn.setChecked(bool(config.get("always_on_top", False)))
        self._pin_btn.setCursor(Qt.PointingHandCursor)
        self._pin_btn.setFocusPolicy(Qt.NoFocus)
        self._pin_btn.setToolTip("Always on Top\nKeep this window above other windows")
        self._pin_btn.setStyleSheet(log_icon_button_style(checked_variant="blue", padding="6px"))
        self._pin_btn.setIconSize(QSize(14, 14))
        self._update_pin_icon()
        self._pin_btn.toggled.connect(self._on_pin_toggled)
        self._panel.add_toolbar_leading(self._pin_btn)

        self._panel.context_menu_extra = self._fill_context_menu
        self._panel.setContextMenuPolicy(Qt.CustomContextMenu)
        self._panel.customContextMenuRequested.connect(self._on_panel_context_menu)

        root.addWidget(self._panel, 1)

        from ui.modules.serialCom_module.controls.send_area import SerialSendArea

        history = config.get("send_history", [])
        if not isinstance(history, list):
            history = []
        self._send_area = SerialSendArea(history=[str(item) for item in history][:50])
        self._send_input = self._send_area.send_input
        self._send_input.setFixedHeight(34)
        self._send_btn = self._send_area.send_btn
        self._send_input.returnPressed.connect(self._on_send)
        self._send_btn.clicked.connect(self._on_send)
        root.addWidget(self._send_area)
        self._panel.display_font_zoomed.connect(self.display_font_zoomed)
        self.apply_display_settings(display_settings or {})

        if config.get("auto_connect", False):
            QTimer.singleShot(200, self, self._do_connect)

    def _reload_port_list(self):
        current_port = str(self._config.get("port", "") or "").strip()
        self._port_combo.blockSignals(True)
        try:
            for port in list_serial_ports():
                add_serial_port_item(self._port_combo, f"{port.device} - {port.description}")
        except Exception:
            logger.warning("Failed to enumerate serial ports", exc_info=True)
        if current_port and self._port_combo.findText(current_port) < 0:
            self._port_combo.addItem(current_port)
        self._port_combo.setCurrentText(current_port)
        self._port_combo.blockSignals(False)

    def _sync_config_controls(self):
        port = str(self._config.get("port", "") or "")
        baud = str(self._config.get("baudrate", 115200))
        for combo, text in ((self._port_combo, port), (self._baud_combo, baud)):
            combo.blockSignals(True)
            if text and combo.findText(text) < 0:
                combo.addItem(text)
            combo.setCurrentText(text)
            combo.blockSignals(False)

    def _on_connection_controls_changed(self, *_args):
        port = self._port_combo.currentText().strip()
        if " - " in port:
            port = port.split(" - ", 1)[0].strip()
        old_port = str(self._config.get("port", "") or "")
        old_baud = self._config.get("baudrate", 115200)
        try:
            baud = int(self._baud_combo.currentText().strip())
            if baud <= 0:
                raise ValueError
        except ValueError:
            self._append_system(f"[ERROR] Invalid baud rate: {self._baud_combo.currentText().strip()}")
            self._sync_config_controls()
            return
        if not port or port.startswith("No "):
            self._append_system("[ERROR] No valid port selected")
            self._sync_config_controls()
            return
        if port == old_port and baud == old_baud:
            return

        was_connected = self.is_connected()
        if was_connected:
            self._do_disconnect()
        self._config["port"] = port
        self._config["baudrate"] = baud
        self._sync_config_controls()
        self._append_system(f"[INFO] Settings updated: {port} @ {baud}")
        if was_connected:
            self._do_connect()

    def _new_context_menu(self):
        menu = QMenu(self)
        menu.setStyleSheet(serial_menu_style())
        return menu

    def _fill_context_menu(self, menu):
        connect_act = QAction("Disconnect" if self.is_connected() else "Connect", self)
        connect_act.triggered.connect(self._toggle_connect)
        menu.addAction(connect_act)
        menu.addSeparator()
        settings_act = QAction("Settings...", self)
        settings_act.triggered.connect(
            lambda _checked=False: QTimer.singleShot(0, self, self._open_settings)
        )
        menu.addAction(settings_act)

    def _on_panel_context_menu(self, pos):
        menu = self._new_context_menu()
        self._fill_context_menu(menu)
        menu.exec(self._panel.mapToGlobal(pos))

    def _open_settings(self):
        from ui.modules.serialCom_module.dialogs.panel_dialogs import _PanelSettingsDialog

        dlg = _PanelSettingsDialog(self._config, parent=self)
        if dlg.exec() != QDialog.Accepted:
            return
        new_config = dlg.get_config()
        was_connected = self.is_connected()
        if was_connected:
            self._do_disconnect()
        self._config.update(new_config)
        self._config["independent_window"] = True
        self._sync_config_controls()
        self._panel.show_timestamp = bool(self._config.get("show_timestamp", True))
        self.setWindowTitle(f"Serial Console - {self._config.get('title', 'Serial Log')}")
        self._append_system(
            f"[INFO] Settings updated: {self._config.get('port', 'N/A')} @ "
            f"{self._config.get('baudrate', 'N/A')}"
        )
        if new_config.get("auto_connect", False):
            self._do_connect()

    def _update_pin_icon(self):
        color = _CLR_BLUE if self._pin_btn.isChecked() else _CLR_TEXT_BTN_LOG
        icon_path = os.path.join(get_resource_base(), "resources", "icons_svg", "window", "pin.svg")
        self._pin_btn.setIcon(tinted_svg_icon(icon_path, color, 14))

    def _set_native_always_on_top(self, enabled: bool) -> bool:
        try:
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            set_window_pos = user32.SetWindowPos
            set_window_pos.argtypes = [
                wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                ctypes.c_int, ctypes.c_int, wintypes.UINT,
            ]
            set_window_pos.restype = wintypes.BOOL
            inserted_after = wintypes.HWND(-1 if enabled else -2)
            result = set_window_pos(
                wintypes.HWND(int(self.winId())), inserted_after,
                0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010,
            )
            if not result:
                raise ctypes.WinError(ctypes.get_last_error())
            return True
        except OSError:
            logger.warning("Failed to change independent window topmost state", exc_info=True)
            return False

    def _on_pin_toggled(self, checked):
        self._config["always_on_top"] = bool(checked)
        self._update_pin_icon()
        if sys.platform == "win32" and self._set_native_always_on_top(bool(checked)):
            return
        if bool(self.windowFlags() & Qt.WindowStaysOnTopHint) == bool(checked):
            return
        geometry = self.geometry()
        was_visible = self.isVisible()
        was_maximized = self.isMaximized()
        self.setWindowFlag(Qt.WindowStaysOnTopHint, checked)
        self.setGeometry(geometry)
        if was_visible:
            if was_maximized:
                self.showMaximized()
            else:
                self.show()

    def _sync_connection_ui(self, connected):
        self._connect_btn.setText("Disconnect" if connected else "Connect")
        self._connect_btn.setStyleSheet(
            _serial_disconnect_style() if connected else _serial_connect_style()
        )
        if connected:
            self._panel.status_port_label.setText(f"\u2022 Port: {self._config.get('port', 'N/A')}")
            self._panel.status_port_label.setStyleSheet(status_label_style("ok", include_font=True))
            self._panel.status_baud_label.setText(
                f"Baud rate (bps): {self._config.get('baudrate', '-')}"
            )
        else:
            self._panel.status_port_label.setText("\u2022 Port: Unconnected")
            self._panel.status_port_label.setStyleSheet(status_label_style("error", include_font=True))
            self._panel.status_baud_label.setText("Baud rate (bps): -")

    def _toggle_connect(self):
        if DEBUG_MOCK and self._connect_btn.text() == "Disconnect":
            self._do_disconnect()
        elif self._conn is not None and self._conn.is_open:
            self._do_disconnect()
        else:
            self._do_connect()

    def is_connected(self) -> bool:
        if DEBUG_MOCK:
            return self._connect_btn.text() == "Disconnect"
        return self._conn is not None and self._conn.is_open

    def clear_logs(self):
        """供 Clear All 统一调用：清空本浮窗日志面板。"""
        self._panel.clear_logs()

    def set_show_raw_hex(self, enabled: bool):
        """供宿主 Show Raw HEX 开关统一驱动：ASCII 模式二进制段是否以 [RX(HEX)] 行显示。"""
        self._panel.show_raw_hex = bool(enabled)

    def _append_system(self, message: str):
        """系统行统一入口：显示 + 后台诊断日志（不含 RX/TX 数据行）。"""
        serial_diag_log.record_system(message)
        self._panel.append_log(message)

    def _do_connect(self):
        port = self._config.get("port", "")
        baudrate = self._config.get("baudrate", 115200)
        if not port:
            self._append_system("[ERROR] No port configured")
            return

        if DEBUG_MOCK:
            self._conn = None
            self._sync_connection_ui(True)
            self._append_system(f"[INFO] Mock connected: {port} @ {baudrate}")
            self.connection_changed.emit()
            return

        try:
            conn = open_serial_from_config(self._config)
            self._conn = conn
            self._sync_connection_ui(True)
            self._append_system(f"[INFO] Connected: {port} @ {baudrate}")
            self._start_read()
            self.connection_changed.emit()
        except Exception as e:
            self._append_system(f"[ERROR] Connection failed: {e}")

    def _do_disconnect(self):
        read_stopped = self._stop_read()
        try:
            if read_stopped and self._conn is not None and self._conn.is_open:
                self._conn.close()
        except Exception:
            pass
        self._conn = None
        self._sync_connection_ui(False)
        self._append_system("[INFO] Disconnected")
        self.connection_changed.emit()

    def disconnect_on_port_removed(self, port: str) -> bool:
        """热插拔移除当前连接端口时自动断开；返回是否真正触发了断开。"""
        if self._config.get("port") != port or not self.is_connected():
            return False
        self._append_system(f"[WARN] Port {port} removed, auto disconnected")
        self._do_disconnect()
        return True

    def _on_send(self):
        from ui.modules.serialCom_module.controls.send_area import encode_send_text

        text = self._send_input.text()
        if not text:
            return
        try:
            payloads = encode_send_text(
                text,
                tx_hex=bool(self._config.get("tx_hex", False)),
                line_ending=self._config.get("line_ending", "\r\n"),
                line_by_line=bool(self._config.get("line_by_line", False)),
            )
        except ValueError:
            self._append_system(f"[ERROR] Invalid HEX: {text}")
            return

        show_send = bool(self._config.get("show_send", True))
        for data, display in payloads:
            if DEBUG_MOCK:
                self._panel.add_tx_bytes(len(data))
                if show_send:
                    self._panel.append_log(f"[TX] {display}")
                continue
            if self._conn is None or not self._conn.is_open:
                self._append_system("[ERROR] Not connected")
                continue
            try:
                self._conn.write(data)
                self._panel.add_tx_bytes(len(data))
                if show_send:
                    self._panel.append_log(f"[TX] {display}")
            except Exception as e:
                self._append_system(f"[ERROR] Send failed: {e}")
        self._send_area.record_history(text)
        self._config["send_history"] = list(self._send_area.history)

    def apply_display_settings(self, settings):
        if "display_font" in settings or "display_font_size" in settings:
            self._panel.set_display_font(
                settings.get("display_font", self._panel._display_font_family),
                settings.get("display_font_size", self._panel._display_font_size),
            )
        if "word_wrap" in settings:
            self._panel.set_word_wrap(bool(settings["word_wrap"]))
        if "max_log_lines" in settings:
            self._panel.set_max_lines(int(settings["max_log_lines"]))
        if "auto_scroll_default" in settings:
            self._panel.set_auto_scroll(bool(settings["auto_scroll_default"]))

    def _start_read(self):
        from core.serial_io.read_worker import start_serial_read
        if self._conn is None:
            return
        thread, worker = start_serial_read(
            self._conn,
            self._on_data_received,
            lambda err: self._append_system(f"[ERROR] {err}"),
            parent=self,
        )
        self._read_thread = thread
        self._read_worker = worker

    def _stop_read(self):
        """停止读线程；返回 True 表示线程已退出（主线程可安全 close 句柄）。"""
        from core.serial_io.read_worker import stop_serial_read
        stopped = stop_serial_read(self._read_thread, self._read_worker)
        self._read_thread = None
        self._read_worker = None
        return stopped

    def _on_data_received(self, data: bytes):
        if self._config.get("rx_hex", False):
            self._panel.add_rx_bytes(len(data))
            display = data.hex(" ")
            if display:
                self._panel.append_log(f"[RX] {display}", _CLR_RX)
        else:
            self._panel.append_rx_data(data)

    # --- 保存到文件（与主面板语义一致：先写已有缓冲，再持续追加） ---

    @staticmethod
    def _strip_timestamp(raw: str) -> str:
        return re.sub(r'^\d{2}:\d{2}:\d{2}\.\d{3}\s', '', raw)

    def _on_save_toggle(self, checked: bool):
        if checked:
            if not self._start_save():
                btn = self._panel.save_btn
                if btn is not None:
                    btn.setChecked(False)
        else:
            self._stop_save()

    def _start_save(self) -> bool:
        from ui.modules.serialCom_module.controls.save_controller import SerialSaveController

        if getattr(self, "_save_controller", None) is None:
            def default_name():
                title_safe = re.sub(
                    r"[^\w\-.]", "_", str(self._config.get("title", "") or "window")
                )
                ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                return f"serial_log_{title_safe}_{ts}.txt"

            self._save_controller = SerialSaveController(
                self,
                self._panel,
                default_name=default_name,
                on_message=self._append_system,
            )
            self._save_controller.keep_timestamp = self._save_keep_timestamp
        started = self._save_controller.start()
        self._save_handle = self._save_controller.handle
        self._save_path = self._save_controller.path
        self._save_keep_timestamp = self._save_controller.keep_timestamp
        return started

    def _stop_save(self):
        controller = getattr(self, "_save_controller", None)
        if controller is not None:
            controller.stop()
        self._save_handle = None
        self._save_path = None

    def _write_save_line(self, raw: str):
        controller = getattr(self, "_save_controller", None)
        if controller is not None:
            controller.write(raw)
            self._save_handle = controller.handle
            self._save_path = controller.path

    def closeEvent(self, event):
        self._stop_save()
        self._do_disconnect()
        super().closeEvent(event)
