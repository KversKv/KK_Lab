"""AI 面板开关按钮（顶栏右侧，checkable）。

控件高度单一权威：用 ID 选择器 #aiPanelButton 钉死 min-height: 22px，
不在页面父级 QSS 写裸 QPushButton{min-height}。
"""
from __future__ import annotations

import os

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QCursor, QIcon
from PySide6.QtWidgets import QPushButton

from resource_path import get_resource_base
from ui.utils.icon_utils import tinted_svg_pixmap

_AI_SVG_DIR = os.path.join(get_resource_base(), "resources", "icons_svg", "ai")
_PANEL_ICON = os.path.join(_AI_SVG_DIR, "ai_panel.svg")

_STYLE = """
QPushButton#aiPanelButton {
    min-width: 28px;
    max-width: 28px;
    min-height: 28px;
    max-height: 28px;
    padding: 0px;
    border: none;
    border-radius: 6px;
    background-color: transparent;
}
QPushButton#aiPanelButton:hover {
    background-color: #252c3a;
}
QPushButton#aiPanelButton:checked {
    background-color: rgba(20, 184, 166, 46);
}
"""


class AIPanelButton(QPushButton):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("aiPanelButton")
        self.setCheckable(True)
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setFocusPolicy(Qt.NoFocus)
        self.setToolTip("Open / close AI Assistant panel")
        self.setStyleSheet(_STYLE)
        if os.path.isfile(_PANEL_ICON):
            icon = QIcon()
            icon.addPixmap(
                tinted_svg_pixmap(_PANEL_ICON, "#a1abb9", 16),
                QIcon.Normal,
                QIcon.Off,
            )
            icon.addPixmap(
                tinted_svg_pixmap(_PANEL_ICON, "#2dd4bf", 16),
                QIcon.Normal,
                QIcon.On,
            )
            self.setIcon(icon)
            self.setIconSize(QSize(16, 16))
