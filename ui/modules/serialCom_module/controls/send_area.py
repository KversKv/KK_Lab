# -*- coding: utf-8 -*-
"""主面板与独立浮窗共用的发送区、历史记录和载荷编码。"""

import os

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QWidget

from ui.modules.serialCom_module.serial_style import (
    _CLR_BG_MAIN,
    _SVG_SERIAL_DIR,
    SerialHistoryComboBox,
    send_button_style,
)
from ui.utils.icon_utils import tinted_svg_icon


def encode_send_text(text, *, tx_hex=False, line_ending="\r\n", line_by_line=False):
    """返回 [(bytes, display_text)]；HEX 非法时由调用方统一提示。"""
    lines = text.split("\\n") if line_by_line else [text]
    payloads = []
    for line in lines:
        if tx_hex:
            data = bytes.fromhex(line.replace(" ", ""))
            display = data.hex(" ")
        else:
            data = (line + line_ending).encode("utf-8")
            display = line
        payloads.append((data, display))
    return payloads


class SerialSendArea(QWidget):
    """仅负责输入、发送按钮和 50 条 MRU；实际写入由宿主路由。"""

    def __init__(self, history=None, parent=None):
        super().__init__(parent)
        self.history = history if history is not None else []
        self._hist_nav_idx = -1
        self._hist_nav_stash = ""

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.history_combo = SerialHistoryComboBox()
        self.history_combo.setEditable(True)
        self.history_combo.setInsertPolicy(SerialHistoryComboBox.NoInsert)
        self.history_combo.setFixedHeight(34)
        self.send_input = self.history_combo.lineEdit()
        self.send_input.setPlaceholderText(
            "Inject command... (Use ↑/↓ arrow keys for command history)"
        )
        self.send_input.setClearButtonEnabled(False)
        self.send_input.installEventFilter(self)
        self.history_combo.installEventFilter(self)
        self.send_input.textEdited.connect(self.reset_history_navigation)
        layout.addWidget(self.history_combo, 1)

        self.send_btn = QPushButton("Send")
        self.send_btn.setObjectName("serialSendButton")
        self.send_btn.setCursor(Qt.PointingHandCursor)
        self.send_btn.setMinimumWidth(92)
        icon = tinted_svg_icon(os.path.join(_SVG_SERIAL_DIR, "send.svg"), _CLR_BG_MAIN, 11)
        if not icon.isNull():
            self.send_btn.setIcon(icon)
        self.send_btn.setStyleSheet(
            send_button_style()
            + "QPushButton#serialSendButton { min-height: 28px; max-height: 28px; }"
        )
        layout.addWidget(self.send_btn)
        self.sync_history()

    def set_history(self, history):
        self.history = history
        self.sync_history()
        self.reset_history_navigation()

    def sync_history(self, select_latest=True):
        self.history_combo.blockSignals(True)
        self.history_combo.clear()
        self.history_combo.addItems(self.history)
        self.history_combo.setCurrentIndex(0 if select_latest and self.history else -1)
        self.history_combo.blockSignals(False)

    def record_history(self, text):
        if text in self.history:
            self.history.remove(text)
        self.history.insert(0, text)
        del self.history[50:]
        self.sync_history()
        self.reset_history_navigation()

    def reset_history_navigation(self, *_args):
        self._hist_nav_idx = -1
        self._hist_nav_stash = ""

    def move_history(self, older):
        if not self.history:
            return
        if older:
            if self._hist_nav_idx < 0:
                self._hist_nav_stash = self.send_input.text()
                new_idx = 0
            else:
                new_idx = min(self._hist_nav_idx + 1, len(self.history) - 1)
            self._hist_nav_idx = new_idx
            self.send_input.setText(self.history[new_idx])
        else:
            if self._hist_nav_idx < 0:
                return
            new_idx = self._hist_nav_idx - 1
            if new_idx < 0:
                text = self._hist_nav_stash
                self.reset_history_navigation()
                self.send_input.setText(text)
            else:
                self._hist_nav_idx = new_idx
                self.send_input.setText(self.history[new_idx])
        self.send_input.end(False)

    def eventFilter(self, obj, event):
        if obj in (self.send_input, self.history_combo):
            if event.type() == QEvent.KeyPress and event.key() in (Qt.Key_Up, Qt.Key_Down):
                if self.history_combo.view().isVisible():
                    return False
                self.move_history(older=event.key() == Qt.Key_Up)
                return True
            return False
        return super().eventFilter(obj, event)
