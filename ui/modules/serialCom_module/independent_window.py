# -*- coding: utf-8 -*-
"""_IndependentSerialWindow — 独立串口浮窗（原 serialCom_module_frame.py 拆出）。"""

import os
import re

from datetime import datetime
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtGui import QAction
from PySide6.QtCore import (
    QSize,
    QThread,
    QTimer,
    Qt,
    Signal,
)
from debug_config import DEBUG_MOCK
from log_config import get_logger
from resource_path import get_resource_base
from core.serial_io import SerialReadWorker as _SerialReadWorker
from core.serial_io.serial_backend import list_serial_ports, open_serial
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
    _CLR_TEXT_BTN_LOG,
    _UI_FONT,
    SerialDarkComboBox,
    _serial_connect_style,
    _serial_disconnect_style,
    add_serial_port_item,
    filter_input_style,
    log_icon_button_style,
    send_button_style,
    status_label_style,
)
from ui.utils.icon_utils import tinted_svg_icon
from ui.modules.serialCom_module.dialogs.save_dialog import _SerialSaveDialog
from ui.modules.serialCom_module.file_dialog_memory import last_dir, remember_dir

logger = get_logger(__name__)

class _IndependentSerialWindow(QWidget):

    connection_changed = Signal()

    def __init__(self, config: dict, parent=None):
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
            notify_on_copy_export=True,
        )
        self._save_handle = None
        self._save_path = None
        self._save_keep_timestamp = True
        self._panel.save_toggled.connect(self._on_save_toggle)
        self._panel.raw_appended.connect(self._write_save_line)

        self._port_combo = SerialDarkComboBox()
        self._port_combo.setEditable(True)
        self._port_combo.setFixedSize(116, 28)
        self._port_combo.setToolTip("Serial port")
        self._reload_port_list()
        self._port_combo.activated.connect(self._on_connection_controls_changed)
        self._port_combo.lineEdit().editingFinished.connect(self._on_connection_controls_changed)
        self._panel.add_toolbar_leading(self._port_combo)

        self._baud_combo = SerialDarkComboBox()
        self._baud_combo.setEditable(True)
        self._baud_combo.setFixedSize(148, 28)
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

        send_row = QHBoxLayout()
        send_row.setSpacing(8)
        self._send_input = QLineEdit()
        self._send_input.setFixedHeight(34)
        self._send_input.setPlaceholderText("Enter command...")
        self._send_input.setStyleSheet(filter_input_style() + """
            QLineEdit { min-height: 24px; max-height: 24px; }
        """)
        self._send_input.returnPressed.connect(self._on_send)
        send_row.addWidget(self._send_input, 1)
        self._send_btn = QPushButton("Send")
        self._send_btn.setCursor(Qt.PointingHandCursor)
        self._send_btn.setMinimumWidth(92)
        self._send_btn.setStyleSheet(send_button_style() + """
            QPushButton { min-height: 28px; max-height: 28px; }
        """)
        send_icon = tinted_svg_icon(
            os.path.join(get_resource_base(), "resources", "modules", "SVG_Serial", "send.svg"),
            _CLR_BG_MAIN,
            11,
        )
        if not send_icon.isNull():
            self._send_btn.setIcon(send_icon)
        self._send_btn.clicked.connect(self._on_send)
        send_row.addWidget(self._send_btn)
        root.addLayout(send_row)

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
        menu.setStyleSheet(f"""
            QMenu {{
                background-color: {_CLR_BG_CARD}; border: 1px solid {_CLR_BORDER_HOVER};
                border-radius: 6px; padding: 4px 0px;
            }}
            QMenu::item {{
                padding: 6px 20px; color: {_CLR_INPUT_TEXT}; font-size: 12px; font-family: {_UI_FONT};
            }}
            QMenu::item:selected {{
                background-color: {_CLR_BORDER}; color: #ffffff;
            }}
            QMenu::separator {{
                height: 1px; background: {_CLR_BORDER}; margin: 4px 8px;
            }}
        """)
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

    def _on_pin_toggled(self, checked):
        self._config["always_on_top"] = bool(checked)
        self._update_pin_icon()
        flags = self.windowFlags()
        if checked:
            flags |= Qt.WindowStaysOnTopHint
        else:
            flags &= ~Qt.WindowStaysOnTopHint
        if flags == self.windowFlags():
            return
        geometry = self.geometry()
        was_visible = self.isVisible()
        was_maximized = self.isMaximized()
        self.setWindowFlags(flags)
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
            databit = int(self._config.get("databit", 8))
            flow = self._config.get("flow", "None")
            conn = open_serial(
                port=port, baudrate=baudrate, bytesize=databit,
                stopbits=str(self._config.get("stopbit", "1")),
                parity=self._config.get("parity", "None"),
                xonxoff=(flow == "XON/XOFF"), rtscts=(flow == "RTS/CTS"),
                timeout=0.1,
            )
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
        text = self._send_input.text()
        if not text:
            return
        data = (text + "\r\n").encode("utf-8")

        if DEBUG_MOCK:
            self._panel.add_tx_bytes(len(data))
            self._panel.append_log(f"[TX] {text}")
            return

        if self._conn is None or not self._conn.is_open:
            self._append_system("[ERROR] Not connected")
            return
        try:
            self._conn.write(data)
            self._panel.add_tx_bytes(len(data))
            self._panel.append_log(f"[TX] {text}")
        except Exception as e:
            self._append_system(f"[ERROR] Send failed: {e}")

    def _start_read(self):
        if self._conn is None:
            return
        worker = _SerialReadWorker(self._conn)
        thread = QThread(self)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.data_received.connect(self._on_data_received)
        worker.error.connect(lambda err: self._append_system(f"[ERROR] {err}"))
        # quit() 线程安全；DirectConnection 避免主线程阻塞时队列 quit 无法送达
        worker.finished.connect(thread.quit, Qt.DirectConnection)
        thread.finished.connect(worker.deleteLater)
        self._read_thread = thread
        self._read_worker = worker
        thread.start()

    def _stop_read(self):
        """停止读线程；返回 True 表示线程已退出（主线程可安全 close 句柄）。"""
        from core.serial_io.read_worker import retire_read_thread
        worker = self._read_worker
        thread = self._read_thread
        if worker:
            worker.stop()
        if thread and thread.isRunning():
            thread.quit()
            if not thread.wait(3000):
                # 超时（设备拔出阻塞驱动调用）：句柄交 worker 退出前关闭，引用保活防跨线程析构
                retire_read_thread(thread, worker)
                self._read_thread = None
                self._read_worker = None
                return False
        self._read_thread = None
        self._read_worker = None
        return True

    def _on_data_received(self, data: bytes):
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
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        title_safe = re.sub(r'[^\w\-.]', '_', str(self._config.get("title", "") or "window"))
        dlg = _SerialSaveDialog(
            self,
            default_dir=last_dir("save_log"),
            default_name=f"serial_log_{title_safe}_{ts}.txt",
            keep_timestamp=self._save_keep_timestamp,
        )
        if dlg.exec() != QDialog.Accepted:
            return False
        cfg = dlg.get_config()
        save_dir = cfg["directory"]
        name = cfg["name"]
        keep_ts = cfg["keep_timestamp"]
        if not name:
            name = f"serial_log_{title_safe}_{ts}.txt"
        if not name.lower().endswith(".txt"):
            name += ".txt"
        if not save_dir:
            self._append_system("[ERROR] Save: no directory selected")
            return False
        try:
            os.makedirs(save_dir, exist_ok=True)
        except OSError as exc:
            logger.error("Save: cannot create directory %s", save_dir, exc_info=True)
            QMessageBox.warning(self, "Save", f"Cannot create directory:\n{exc}")
            return False
        file_path = os.path.join(save_dir, name)
        if os.path.exists(file_path):
            reply = QMessageBox.question(
                self, "Save",
                f"File already exists:\n{file_path}\n\nOverwrite it?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            )
            if reply != QMessageBox.Yes:
                return False
        try:
            handle = open(file_path, "w", encoding="utf-8")
        except OSError as exc:
            logger.error("Save: cannot open file %s", file_path, exc_info=True)
            QMessageBox.warning(self, "Save", f"Cannot open file:\n{exc}")
            return False

        self._save_keep_timestamp = keep_ts
        try:
            for raw, _html, _no in self._panel.all_logs:
                out = raw if keep_ts else self._strip_timestamp(raw)
                handle.write(out + "\n")
            handle.flush()
        except OSError:
            logger.error("Save: failed writing buffer to %s", file_path, exc_info=True)
            try:
                handle.close()
            except OSError:
                pass
            QMessageBox.warning(self, "Save", "Failed to write existing buffer.")
            return False

        self._save_handle = handle
        self._save_path = file_path
        remember_dir("save_log", save_dir)
        self._append_system(f"[INFO] Save started: {file_path}")
        return True

    def _stop_save(self):
        if self._save_handle is None:
            return
        try:
            self._save_handle.flush()
            self._save_handle.close()
        except OSError:
            pass
        self._save_handle = None
        if self._save_path:
            self._append_system(f"[INFO] Save stopped: {self._save_path}")
        self._save_path = None
        btn = self._panel.save_btn
        if btn is not None and btn.isChecked():
            btn.setChecked(False)

    def _write_save_line(self, raw: str):
        if self._save_handle is None:
            return
        line = raw if self._save_keep_timestamp else self._strip_timestamp(raw)
        try:
            self._save_handle.write(line + "\n")
            self._save_handle.flush()
        except OSError:
            try:
                self._save_handle.close()
            except OSError:
                pass
            self._save_handle = None
            self._save_path = None
            btn = self._panel.save_btn
            if btn is not None:
                btn.setChecked(False)

    def closeEvent(self, event):
        self._stop_save()
        self._do_disconnect()
        super().closeEvent(event)
