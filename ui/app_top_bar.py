"""AppTopBar：自绘标题栏（无边框窗口的客户端装饰 / CSD）。

参考 VSCode / 飞书做法：窗口设 FramelessWindowHint 后，由本控件统一绘制
左侧应用图标 + 名称、右侧 AI 面板按钮、窗口控制按钮（最小化 / 最大化-还原 / 关闭）。
标题栏与窗体同色融合；空白区域支持拖动窗口、双击最大化 / 还原。

控件高度单一权威：窗口控制按钮用 ID 选择器钉死尺寸，不在父级 QSS 写裸规则。
"""
from __future__ import annotations

import os

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QWidget,
)

from ui.ai.ai_panel_button import AIPanelButton
from resource_path import get_resource_base
from ui.utils.icon_utils import tinted_svg_icon, tinted_svg_pixmap

_TITLE_BAR_HEIGHT = 32

_APP_ICON_SVG = os.path.join(get_resource_base(), "resources", "icons", "kk_lab.svg")
_COMPACT_ICON_SVG = os.path.join(
    get_resource_base(), "resources", "icons_svg", "window", "compact_view.svg"
)
_CAPTURE_ICON_SVG = os.path.join(
    get_resource_base(), "resources", "icons_svg", "window", "scissors.svg"
)
_PIN_ICON_SVG = os.path.join(
    get_resource_base(), "resources", "icons_svg", "window", "pin.svg"
)
_LABELS_ICON_SVG = os.path.join(
    get_resource_base(), "resources", "pages", "n6705c_power_analyzer_SVGs", "tag.svg"
)

_BAR_STYLE = """
QWidget#appTopBar {
    background-color: #1e232d;
    border: none;
}
QWidget#appTopBar QLabel {
    background: transparent;
    border: none;
}
QLabel#appTitleText {
    color: #d7dde8;
    font-size: 12px;
    font-weight: 600;
    letter-spacing: 1px;
    background: transparent;
    border: none;
}
QWidget#compactPageNav {
    background: transparent;
}
QPushButton#compactPageTab {
    color: #8ea3c7;
    font-size: 11px;
    font-weight: 600;
    min-height: 22px;
    max-height: 22px;
    padding: 0px 10px;
    border: 1px solid transparent;
    border-radius: 5px;
    background-color: transparent;
}
QPushButton#compactPageTab:hover {
    color: #e2e8f0;
    background-color: #252c3a;
}
QPushButton#compactPageTab:checked {
    color: #f8fafc;
    background-color: rgba(20, 184, 166, 46);
    border-color: transparent;
}
QPushButton#compactViewBtn {
    min-width: 28px;
    max-width: 28px;
    min-height: 28px;
    max-height: 28px;
    padding: 0px;
    border: none;
    border-radius: 6px;
    background-color: transparent;
}
QPushButton#compactViewBtn:hover {
    background-color: #252c3a;
}
QPushButton#compactViewBtn:checked {
    background-color: rgba(20, 184, 166, 46);
}
QPushButton#pinViewBtn {
    min-width: 28px;
    max-width: 28px;
    min-height: 28px;
    max-height: 28px;
    padding: 0px;
    border: none;
    border-radius: 6px;
    background-color: transparent;
}
QPushButton#pinViewBtn:hover {
    background-color: #252c3a;
}
QPushButton#pinViewBtn:checked {
    background-color: rgba(20, 184, 166, 46);
}
QPushButton#captureChartBtn {
    min-width: 28px;
    max-width: 28px;
    min-height: 28px;
    max-height: 28px;
    padding: 0px;
    border: none;
    border-radius: 6px;
    background-color: transparent;
}
QPushButton#captureChartBtn:hover {
    background-color: #252c3a;
}
QPushButton#captureChartBtn:pressed {
    background-color: rgba(20, 184, 166, 46);
}
QFrame#titleBarSeparator {
    background-color: #2a3140;
    border: none;
}
QPushButton#labelsToggleBtn {
    min-width: 28px;
    max-width: 28px;
    min-height: 28px;
    max-height: 28px;
    padding: 0px;
    border: none;
    border-radius: 6px;
    background-color: transparent;
}
QPushButton#labelsToggleBtn:hover {
    background-color: #252c3a;
}
QPushButton#labelsToggleBtn:checked {
    background-color: rgba(20, 184, 166, 46);
}
QPushButton#winCtrlBtn,
QPushButton#winCloseBtn {
    min-width: 46px;
    max-width: 46px;
    min-height: 32px;
    max-height: 32px;
    padding: 0px;
    border: none;
    border-radius: 0px;
    background-color: transparent;
}
QPushButton#winCtrlBtn:hover {
    background-color: #252c3a;
}
QPushButton#winCloseBtn:hover {
    background-color: #e81123;
}
"""


def _caption_icon(kind: str, color: str = "#c6d4f2", size: int = 12) -> QIcon:
    """绘制 TRAE / Windows 11 风格的窗口控制图标（细线条、1px 描边、无填充）。

    图形绘制在 size×size 画布的居中内框（四周留 1px 边距），保证 QIcon 在
    按钮内垂直 / 水平居中，不出现偏上 / 偏下。
    """
    from PySide6.QtCore import QRectF

    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, True)
    pen = QPen(QColor(color))
    pen.setWidthF(1.0)
    pen.setCosmetic(True)
    painter.setPen(pen)

    pad = 1.5
    x0 = pad
    y0 = pad
    x1 = size - pad
    y1 = size - pad
    cy = size / 2.0
    if kind == "min":
        painter.drawLine(QRectF(x0, cy, x1 - x0, 0).topLeft(),
                         QRectF(x1, cy, 0, 0).topLeft())
    elif kind == "max":
        painter.drawRect(QRectF(x0, y0, x1 - x0, y1 - y0))
    elif kind == "restore":
        off = 3.0
        rect_w = (x1 - x0) - off
        rect_h = (y1 - y0) - off
        painter.drawRect(QRectF(x0, y0 + off, rect_w, rect_h))
        painter.drawLine(QRectF(x0 + off, y0, 0, 0).topLeft(),
                         QRectF(x1, y0, 0, 0).topLeft())
        painter.drawLine(QRectF(x1, y0, 0, 0).topLeft(),
                         QRectF(x1, y1 - off, 0, 0).topLeft())
    elif kind == "close":
        painter.drawLine(QRectF(x0, y0, 0, 0).topLeft(),
                         QRectF(x1, y1, 0, 0).topLeft())
        painter.drawLine(QRectF(x1, y0, 0, 0).topLeft(),
                         QRectF(x0, y1, 0, 0).topLeft())
    painter.end()
    return QIcon(pixmap)


def _checkable_svg_icon(path: str, size: int = 16) -> QIcon:
    icon = QIcon()
    icon.addPixmap(
        tinted_svg_pixmap(path, "#a1abb9", size), QIcon.Normal, QIcon.Off
    )
    icon.addPixmap(
        tinted_svg_pixmap(path, "#2dd4bf", size), QIcon.Normal, QIcon.On
    )
    return icon


class AppTopBar(QWidget):
    """自绘标题栏。承载应用标识、AI 面板按钮、窗口控制按钮，并代理窗口拖动 / 最大化。"""

    compact_page_requested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("appTopBar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedHeight(_TITLE_BAR_HEIGHT)
        self.setStyleSheet(_BAR_STYLE)

        self._window = self.window()

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 0, 0, 0)
        layout.setSpacing(8)

        self._icon_label = QLabel()
        self._icon_label.setFixedSize(16, 16)
        if os.path.isfile(_APP_ICON_SVG):
            self._icon_label.setPixmap(tinted_svg_pixmap(_APP_ICON_SVG, "#14b8a6", 16))
        layout.addWidget(self._icon_label, 0, Qt.AlignVCenter)

        self._title_label = QLabel("KK LAB")
        self._title_label.setObjectName("appTitleText")
        layout.addWidget(self._title_label, 0, Qt.AlignVCenter)

        self.compact_page_nav = QWidget(self)
        self.compact_page_nav.setObjectName("compactPageNav")
        compact_nav_layout = QHBoxLayout(self.compact_page_nav)
        compact_nav_layout.setContentsMargins(0, 0, 0, 0)
        compact_nav_layout.setSpacing(2)
        self.compact_page_group = QButtonGroup(self)
        self.compact_page_group.setExclusive(True)
        self.compact_page_buttons = {}
        for key, text in (
            ("power_analyser", "Analyser"),
            ("oscilloscope", "Oscilloscope"),
        ):
            btn = QPushButton(text, self.compact_page_nav)
            btn.setObjectName("compactPageTab")
            btn.setCheckable(True)
            btn.setCursor(QCursor(Qt.PointingHandCursor))
            btn.setFocusPolicy(Qt.NoFocus)
            btn.setToolTip(f"Switch to {text}")
            btn.clicked.connect(
                lambda _checked=False, page_key=key: self.compact_page_requested.emit(page_key)
            )
            self.compact_page_group.addButton(btn)
            self.compact_page_buttons[key] = btn
            compact_nav_layout.addWidget(btn, 0, Qt.AlignVCenter)
        self.compact_page_nav.setVisible(False)
        layout.addWidget(self.compact_page_nav, 0, Qt.AlignVCenter)

        # 紧凑视图切换按钮：仅 N6705C Analyser / Oscilloscope 页显示（MainWindow
        # 控制可见性与 ToolTip），默认隐藏。checked = 最小视图。
        self.compact_view_button = self._make_compact_view_button()
        layout.addWidget(self.compact_view_button, 0, Qt.AlignVCenter)

        # 窗口置顶按钮：仅紧凑（最小）视图显示（MainWindow 控制可见性），
        # checked = 窗口置顶（WindowStaysOnTopHint）。
        self.pin_button = self._make_pin_button()
        layout.addWidget(self.pin_button, 0, Qt.AlignVCenter)

        layout.addStretch(1)

        # 一键截图按钮：当前页图表区域 → 系统剪贴板（MainWindow 连接处理槽）
        self.capture_chart_button = self._make_capture_chart_button()
        layout.addWidget(self.capture_chart_button, 0, Qt.AlignVCenter)

        # 分割线 + Custom Labels 展开/折叠按钮：仅 N6705C Datalog 页显示
        #（MainWindow 控制可见性与 checked 同步），默认隐藏
        self.labels_separator = QFrame(self)
        self.labels_separator.setObjectName("titleBarSeparator")
        self.labels_separator.setFixedSize(1, 16)
        self.labels_separator.setVisible(False)
        layout.addWidget(self.labels_separator, 0, Qt.AlignVCenter)

        self.labels_button = self._make_labels_button()
        layout.addWidget(self.labels_button, 0, Qt.AlignVCenter)

        self.ai_panel_button = AIPanelButton(self)
        layout.addWidget(self.ai_panel_button, 0, Qt.AlignVCenter)

        layout.addSpacing(6)

        caption_layout = QHBoxLayout()
        caption_layout.setContentsMargins(0, 0, 0, 0)
        caption_layout.setSpacing(0)

        self._min_btn = self._make_caption_button("winCtrlBtn", "min", "Minimize", self._on_minimize)
        caption_layout.addWidget(self._min_btn, 0, Qt.AlignVCenter)

        self._max_btn = self._make_caption_button("winCtrlBtn", "max", "Maximize", self._on_toggle_max)
        caption_layout.addWidget(self._max_btn, 0, Qt.AlignVCenter)

        self._close_btn = self._make_caption_button("winCloseBtn", "close", "Close", self._on_close)
        caption_layout.addWidget(self._close_btn, 0, Qt.AlignVCenter)
        layout.addLayout(caption_layout)

        self._interactive_widgets = [
            *self.compact_page_buttons.values(),
            self.compact_view_button,
            self.pin_button,
            self.capture_chart_button,
            self.labels_button,
            self.ai_panel_button,
            self._min_btn,
            self._max_btn,
            self._close_btn,
        ]

    def set_compact_mode(self, compact, current_page):
        self._icon_label.setVisible(True)
        self._title_label.setVisible(True)
        self.compact_page_nav.setVisible(compact)
        if compact:
            self.set_current_compact_page(current_page)

    def set_current_compact_page(self, key):
        btn = self.compact_page_buttons.get(key)
        if btn is not None and not btn.isChecked():
            btn.setChecked(True)

    def _make_capture_chart_button(self):
        btn = QPushButton(self)
        btn.setObjectName("captureChartBtn")
        btn.setCursor(QCursor(Qt.PointingHandCursor))
        btn.setFocusPolicy(Qt.NoFocus)
        btn.setToolTip("Capture chart area to clipboard")
        if os.path.isfile(_CAPTURE_ICON_SVG):
            btn.setIcon(tinted_svg_icon(_CAPTURE_ICON_SVG, "#c6d4f2", 16))
            btn.setIconSize(QSize(16, 16))
        return btn

    def _make_labels_button(self):
        btn = QPushButton(self)
        btn.setObjectName("labelsToggleBtn")
        btn.setCheckable(True)
        btn.setCursor(QCursor(Qt.PointingHandCursor))
        btn.setFocusPolicy(Qt.NoFocus)
        btn.setToolTip("Custom Labels")
        if os.path.isfile(_LABELS_ICON_SVG):
            btn.setIcon(_checkable_svg_icon(_LABELS_ICON_SVG))
            btn.setIconSize(QSize(16, 16))
        btn.setVisible(False)
        return btn

    def _make_compact_view_button(self):
        btn = QPushButton(self)
        btn.setObjectName("compactViewBtn")
        btn.setCheckable(True)
        btn.setCursor(QCursor(Qt.PointingHandCursor))
        btn.setFocusPolicy(Qt.NoFocus)
        btn.setToolTip("Compact View (Quick Setup)")
        if os.path.isfile(_COMPACT_ICON_SVG):
            btn.setIcon(_checkable_svg_icon(_COMPACT_ICON_SVG))
            btn.setIconSize(QSize(16, 16))
        btn.setVisible(False)
        return btn

    def _make_pin_button(self):
        btn = QPushButton(self)
        btn.setObjectName("pinViewBtn")
        btn.setCheckable(True)
        btn.setCursor(QCursor(Qt.PointingHandCursor))
        btn.setFocusPolicy(Qt.NoFocus)
        btn.setToolTip("Always on Top")
        if os.path.isfile(_PIN_ICON_SVG):
            btn.setIcon(_checkable_svg_icon(_PIN_ICON_SVG))
            btn.setIconSize(QSize(16, 16))
        btn.setVisible(False)
        return btn

    def _make_caption_button(self, object_name, kind, tooltip, slot):
        btn = QPushButton(self)
        btn.setObjectName(object_name)
        btn.setIcon(_caption_icon(kind))
        btn.setIconSize(QSize(12, 12))
        btn.setCursor(QCursor(Qt.ArrowCursor))
        btn.setToolTip(tooltip)
        btn.setFocusPolicy(Qt.NoFocus)
        btn.clicked.connect(slot)
        return btn

    def sync_max_icon(self):
        if self._window is not None and self._window.isMaximized():
            self._max_btn.setIcon(_caption_icon("restore"))
            self._max_btn.setToolTip("Restore")
        else:
            self._max_btn.setIcon(_caption_icon("max"))
            self._max_btn.setToolTip("Maximize")

    def _on_minimize(self):
        if self._window is not None:
            self._window.showMinimized()

    def _on_toggle_max(self):
        if self._window is None:
            return
        if self._window.isMaximized():
            self._window.showNormal()
        else:
            self._window.showMaximized()
        self.sync_max_icon()

    def _on_close(self):
        if self._window is not None:
            self._window.close()

    def is_caption_window_point(self, win_x, win_y, dpr) -> bool:
        """判断窗口内物理偏移坐标是否落在标题栏可拖动区域（不在交互控件上）。

        win_x / win_y 为相对宿主窗口左上角的物理像素偏移，与宿主窗口
        WM_NCHITTEST 中使用的坐标系完全一致，避免高 DPI 下的换算偏移。
        返回 True 时，宿主窗口将该点报告为 HTCAPTION。
        """
        dpr = dpr or 1.0
        window = self.window()
        for widget in self._interactive_widgets:
            if widget is None or not widget.isVisible():
                continue
            top_left = widget.mapTo(window, widget.rect().topLeft())
            left = top_left.x() * dpr
            top = top_left.y() * dpr
            right = left + widget.width() * dpr
            bottom = top + widget.height() * dpr
            if left <= win_x <= right and top <= win_y <= bottom:
                return False
        return True
