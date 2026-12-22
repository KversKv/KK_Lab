import os

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QSizePolicy,
)
from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QPainter

from resource_path import get_resource_base
from ui.utils.icon_utils import tinted_svg_icon
from ui.widgets.rounded_paint import draw_rounded_frame
from ui.widgets.toast_notification import ToastNotification
from log_config import get_logger

logger = get_logger(__name__)

_DISPLAY_NAME_MAP = {
    "n6705c": "Power Control",
    "mso64b": "MSO64B",
    "dsox4034a": "DSOX4034A",
    "vt6002": "VT6002",
    "mt3065": "MT3065",
    "wt2040": "WT2040",
    "keysight53230a": "53230A",
    "serial_port": "Serial",
    "bes_usb_i2c": "USB-I2C",
}

_HIDDEN_SLOTS = ("default", "main_scope")
_HELP_ICON_SVG = os.path.join(
    get_resource_base(),
    "resources", "pages", "n6705c_power_analyzer_SVGs", "help-circle.svg",
)


class _HelpButton(QPushButton):
    def __init__(self):
        super().__init__("Help")
        self._visible_rail_width = 46
        self._icon = tinted_svg_icon(_HELP_ICON_SVG, "#a1abb9", 16)
        self.setObjectName("helpButton")
        self.setToolTip("Help")
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet("""
            QPushButton#helpButton {
                min-height: 32px;
                max-height: 32px;
                padding: 0px;
                background: transparent;
                border: none;
                text-align: left;
            }
            QPushButton#helpButton:hover,
            QPushButton#helpButton:pressed {
                background: transparent;
                border: none;
            }
        """)

    def set_visible_rail_width(self, width):
        self._visible_rail_width = max(0, int(width))
        self.update()

    def paintEvent(self, event):
        visible_width = max(0, min(self.width(), self._visible_rail_width))
        if visible_width <= 0:
            return
        background = "#252c3a" if self.underMouse() else QColor(255, 255, 255, 11)
        if self.isDown():
            background = "#1b202a"
        painter = QPainter(self)
        draw_rounded_frame(
            painter,
            QRectF(0.0, 0.0, float(visible_width), float(self.height())),
            background,
            "#303848",
            radius=6.0,
        )
        icon_y = (self.height() - 18) // 2
        self._icon.paint(painter, QRect(12, icon_y + 1, 16, 16))
        painter.setPen(QColor("#f3f6fc" if self.underMouse() else "#a1abb9"))
        painter.drawText(
            QRectF(46.0, 0.0, max(0.0, visible_width - 46.0), float(self.height())),
            Qt.AlignLeft | Qt.AlignVCenter,
            self.text(),
        )
        painter.end()


class _StatusDot(QWidget):
    def __init__(self, color):
        super().__init__()
        self._color = QColor(color)
        self.setFixedSize(18, 18)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(Qt.NoPen)
        painter.setBrush(self._color)
        painter.drawEllipse(QRectF(5.0, 5.0, 8.0, 8.0))
        painter.end()


class InstrumentStatusPanel:
    def __init__(self, host):
        self._host = host
        self._toast = ToastNotification()
        self._prev_instrument_keys: set = set()
        self.instrument_status_items: dict = {}
        self._instrument_status_labels: dict = {}
        self._instrument_status_dots: dict = {}
        self._nav_collapsed = False
        self._suppressed = False

    def create_bottom_widget(self):
        bottom_widget = QWidget()
        # 垂直 Fixed：不随 left_nav 高度不足被压缩，也不吃拉伸；高度 = 内容
        # sizeHint（空载约 47px = 分隔线1 + 间距12 + Help34），仪器连接行
        # 增减时经 sizeHint 自适应，常驻可见于滚动区之外。
        bottom_widget.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        bottom_widget.setStyleSheet("""
            QWidget {
                background: transparent;
                border: none;
            }
        """)
        bottom_layout = QVBoxLayout(bottom_widget)
        bottom_layout.setContentsMargins(0, 0, 0, 0)
        bottom_layout.setSpacing(12)

        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setStyleSheet("""
            QFrame {
                background-color: #2a3140;
                border: none;
            }
        """)
        bottom_layout.addWidget(divider)

        self.help_btn = _HelpButton()
        self.help_btn.setObjectName("helpButton")
        self.help_btn.setToolTip("Help")
        self.help_btn.setCursor(Qt.PointingHandCursor)
        self.help_btn.setStyleSheet("""
            QPushButton#helpButton {
                min-height: 32px;
                max-height: 32px;
                background-color: rgba(255, 255, 255, 11);
                color: #a1abb9;
                border: 1px solid #303848;
                border-radius: 6px;
                font-weight: 600;
                text-align: center;
                padding: 0 8px;
            }
            QPushButton#helpButton:hover {
                background-color: #252c3a;
                color: #f3f6fc;
            }
            QPushButton#helpButton:pressed {
                background-color: #1b202a;
            }
        """)
        bottom_layout.addWidget(self.help_btn)

        self.instrument_status_container = QWidget()
        self.instrument_status_container.setStyleSheet("""
            QWidget {
                background: transparent;
                border: none;
            }
        """)
        self.instrument_status_layout = QVBoxLayout(self.instrument_status_container)
        self.instrument_status_layout.setContentsMargins(0, 0, 0, 0)
        self.instrument_status_layout.setSpacing(4)
        bottom_layout.addWidget(self.instrument_status_container)

        return bottom_widget

    def set_nav_collapsed(self, collapsed):
        self._nav_collapsed = collapsed
        self.set_visible_rail_width(52 if collapsed else 187)

    def set_visible_rail_width(self, width):
        self.help_btn.set_visible_rail_width(width - 6)

    def _add_instrument_status(self, key: str, text: str, dot_color: str = "#00d38a"):
        if key in self.instrument_status_items:
            return
        widget = QWidget()
        widget.setStyleSheet("""
            QWidget {
                background: transparent;
                border: none;
            }
        """)
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(11, 0, 0, 0)
        layout.setSpacing(17)

        dot = _StatusDot(dot_color)
        dot.setStyleSheet(f"""
            QLabel {{
                color: {dot_color};
                font-size: 12px;
                border: none;
                background: transparent;
            }}
        """)
        dot.setSizePolicy(
            QSizePolicy.Expanding if self._nav_collapsed else QSizePolicy.Maximum,
            QSizePolicy.Fixed,
        )

        if "to:" in text:
            head, tail = text.split("to:", 1)
            display_text = f"{head}to:\n    {tail.strip()}"
        else:
            display_text = text

        label = QLabel(display_text)
        label.setWordWrap(True)
        widget.setToolTip(display_text)
        dot.setToolTip(display_text)
        label.setToolTip(display_text)
        label.setStyleSheet("""
            QLabel {
                color: #9fd3c7;
                font-size: 11px;
                border: none;
                background: transparent;
            }
        """)

        layout.addWidget(dot, 0, Qt.AlignTop)
        layout.addWidget(label, 1)

        self.instrument_status_layout.addWidget(widget)
        self.instrument_status_items[key] = widget
        self._instrument_status_labels[key] = label
        self._instrument_status_dots[key] = dot

    def _remove_instrument_status(self, key: str):
        self._instrument_status_labels.pop(key, None)
        self._instrument_status_dots.pop(key, None)
        widget = self.instrument_status_items.pop(key, None)
        if widget is not None:
            self.instrument_status_layout.removeWidget(widget)
            widget.deleteLater()

    def suppress_toasts(self):
        self._suppressed = True
        self._toast.force_close()

    def _format_snapshot_display(self, snapshot) -> str:
        type_name = _DISPLAY_NAME_MAP.get(snapshot.instrument_type, snapshot.instrument_type)
        slot = snapshot.slot
        if slot and slot not in _HIDDEN_SLOTS:
            label = f"{type_name}-{slot.upper()}"
        else:
            label = type_name

        status_suffix = ""
        if snapshot.disconnecting:
            status_suffix = " [Disconnecting...]"
        elif snapshot.busy:
            owner_part = f" by {snapshot.busy_owner}" if snapshot.busy_owner else ""
            status_suffix = f" [Busy{owner_part}]"

        model = snapshot.model or label
        if snapshot.serial:
            return f"{model} {snapshot.serial}{status_suffix}"
        return f"{model}{status_suffix}"

    def update_instrument_status(self):
        manager = getattr(self._host, "instrument_manager", None)
        if manager is None:
            return

        snapshots = manager.sessions()
        active_keys: set = set()

        for snap in snapshots:
            if not snap.connected and not snap.disconnecting:
                continue
            key = snap.session_id
            active_keys.add(key)
            display_text = self._format_snapshot_display(snap)
            if snap.disconnecting:
                dot_color = "#ff9800"
            elif snap.busy:
                dot_color = "#ffeb3b"
            else:
                dot_color = "#00d38a"
            self._remove_instrument_status(key)
            self._add_instrument_status(key, display_text, dot_color=dot_color)

        stale_keys = set(self.instrument_status_items.keys()) - active_keys
        for key in stale_keys:
            self._remove_instrument_status(key)

        current_keys = set(self.instrument_status_items.keys())
        newly_connected = current_keys - self._prev_instrument_keys
        newly_disconnected = self._prev_instrument_keys - current_keys

        if not self._suppressed:
            for key in newly_connected:
                parts = key.split(":")
                type_name = _DISPLAY_NAME_MAP.get(parts[0], parts[0]) if parts else key
                slot_part = f"-{parts[1].upper()}" if len(parts) > 1 and parts[1] not in _HIDDEN_SLOTS else ""
                self._toast.show_toast(
                    f"{type_name}{slot_part} Connected",
                    ToastNotification.TYPE_SUCCESS, self._host,
                )
            for key in newly_disconnected:
                parts = key.split(":")
                type_name = _DISPLAY_NAME_MAP.get(parts[0], parts[0]) if parts else key
                slot_part = f"-{parts[1].upper()}" if len(parts) > 1 and parts[1] not in _HIDDEN_SLOTS else ""
                self._toast.show_toast(
                    f"{type_name}{slot_part} Disconnected",
                    ToastNotification.TYPE_ERROR, self._host,
                )

        self._prev_instrument_keys = current_keys
