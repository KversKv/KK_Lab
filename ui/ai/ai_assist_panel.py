"""AIAssistPanel：右侧 AI 助手面板。

组成：标题栏 + ChatView + 输入框 + 发送/分析日志按钮。
通过 AIService 信号驱动 UI，自身不做阻塞 IO。
"""
from __future__ import annotations

import os
import re
from datetime import datetime
from typing import TYPE_CHECKING

from PySide6.QtCore import (
    QEasingCurve,
    QEventLoop,
    QObject,
    QPoint,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    QThread,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFontMetrics,
    QKeyEvent,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPlainTextEdit,
    QPushButton,
    QGraphicsDropShadowEffect,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core.ai.ai_service import AIService
from core.ai.context_builder import ContextOptions
from core.ai.sequence_diff import diff_sequences, format_sequence_diff
from core.ai.profiles import (
    fill_quick_action,
    get_quick_actions,
    quick_action_placeholders,
)
from core.ai.response_parser import ParsedResponse
from core.ai.schemas import CONFIG_DRAFT, SCRIPT_DRAFT
from ui.ai.chat_view import ChatView
from ui.ai.dialog_theme import (
    AI_COMBOBOX_STYLE,
    AIComboBox,
    apply_ai_dialog_theme,
)
from ui.ai.transcript_exporter import build_export_markdown
from resource_path import get_resource_base
from ui.utils.icon_utils import tinted_svg_icon, tinted_svg_pixmap
from log_config import get_logger

if TYPE_CHECKING:
    from core.ai.actions.dispatcher import ConfirmResult

logger = get_logger(__name__)

_NO_WAVEFORM_GUARD = (
    "[波形数据] 当前内存中无波形或所选范围内无数据点。"
    "请直接告知用户当前无波形数据并提示先采集或 Import 导入，不得编造任何数值。"
)

_NON_WAVEFORM_INTENT_RE = re.compile(
    r"(?i)(切到|切换.*页面|打开.*页|扫描.*仪器|连接.*仪器|断开.*仪器|仪器状态|"
    r"把\s*ch\d.*设|设置.*电压|设置.*电流|开启.*输出|关闭.*输出|输出.*开|输出.*关|"
    r"记忆|删除条目|定时|延迟.*执行|日志.*报错|open_page|connect_instrument|scan_instruments)"
)
_WAVEFORM_INTENT_RE = re.compile(
    r"(?i)(波形|数据|曲线|电流|电压|功率|尖峰|脉冲|平台|峰值|均值|平均|最大|最小|周期|频率|电荷|功耗|"
    r"异常|趋势|范围|阶段|分段|重采样|标定|导出|分析|解读|看看|总结|"
    r"marker|resample|stage|spike|peak|avg|min|max|waveform|datalog|csv|f1-|ch\d)"
)


def _should_auto_attach_waveform(text: str) -> bool:
    """判断 Datalog 页普通文本提问是否需要自动构建并注入波形摘要。

    保守策略：默认注入；仅当提问明确属于切页/连仪器/控通道/记忆运维等非波形操作，
    且未提及任何波形分析意图时跳过，避免无意义的后台构建与 ~1.5k+ token 开销。
    """
    content = (text or "").strip()
    if not content:
        return True
    if _NON_WAVEFORM_INTENT_RE.search(content) and not _WAVEFORM_INTENT_RE.search(content):
        return False
    return True

_AI_SVG_DIR = os.path.join(get_resource_base(), "resources", "icons_svg", "ai")
_SEND_ICON = os.path.join(_AI_SVG_DIR, "send.svg")
_SEND_UP_ICON = os.path.join(get_resource_base(), "resources", "modules", "SVG_Logs", "arrow-up.svg")
_STOP_ICON = os.path.join(get_resource_base(), "resources", "icons", "square.svg")
_PANEL_ICON = os.path.join(_AI_SVG_DIR, "ai_panel.svg")
_SPARKLES_ICON = os.path.join(_AI_SVG_DIR, "sparkles.svg")
_INSPECT_ICON = os.path.join(_AI_SVG_DIR, "inspect.svg")
_ATTACH_ICON = os.path.join(get_resource_base(), "resources", "icons", "plus.svg")
_ATTACHMENT_FILE_ICON = os.path.join(
    get_resource_base(), "resources", "icons", "file-text.svg"
)
_ATTACHMENT_SUFFIXES = {".txt", ".md", ".pdf"}
_MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024
_MAX_PDF_TEXT_BYTES = 500 * 1024
_ACTIVITY_ICON = os.path.join(_AI_SVG_DIR, "activity.svg")
_CODE_ICON = os.path.join(_AI_SVG_DIR, "code.svg")
_CLEAR_ICON = os.path.join(_AI_SVG_DIR, "clear.svg")
_SETTINGS_ICON = os.path.join(_AI_SVG_DIR, "settings.svg")
_EXPORT_ICON = os.path.join(_AI_SVG_DIR, "export.svg")
_CLOSE_ICON = os.path.join(_AI_SVG_DIR, "close.svg")


class _RoundedComposeBox(QFrame):
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        path = QPainterPath()
        inset_rect = QRectF(self.rect()).adjusted(0.75, 0.75, -0.75, -0.75)
        path.addRoundedRect(inset_rect, 8.0, 8.0)
        painter.fillPath(path, QColor("#1a1f29"))
        pen = QPen(QColor("#2f3747"), 1.5)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        painter.drawPath(path)
        painter.end()


_PANEL_STYLE = """
QFrame#aiAssistPanel, QFrame#aiAssistPanel * {
    font-family: "Segoe UI", "Microsoft YaHei UI", "Inter", system-ui, sans-serif;
}
QFrame#aiAssistPanel {
    background-color: #11141a;
    border: none;
    border-radius: 0px;
}
QFrame#aiHeaderBar {
    background-color: #171b23;
    border: none;
    border-radius: 0px;
}
QFrame#aiBottomBar {
    background-color: #11141a;
    border: none;
}
QFrame#aiInputArea {
    background-color: transparent;
    border: none;
}
QFrame#aiAttachmentsArea {
    background-color: transparent;
    border: none;
    padding: 0px;
}
QFrame#aiControlsArea {
    background-color: transparent;
    border: none;
    border-top: 1px solid #2a3140;
}
QLabel#aiPanelTitle {
    color: #e2e8f0;
    font-size: 14px;
    font-weight: 700;
    letter-spacing: 0.6px;
    background: transparent;
    border: none;
}
QLabel#aiPanelTitleIcon {
    background: transparent;
    border: none;
}
QLabel#aiHeaderSep {
    color: #2a3140;
    font-size: 14px;
    background: transparent;
    border: none;
}
QPushButton#aiIconBtn {
    min-width: 28px;
    min-height: 28px;
    max-width: 28px;
    max-height: 28px;
    padding: 0px;
    border: none;
    border-radius: 6px;
    background-color: transparent;
}
QPushButton#aiIconBtn:hover {
    background-color: #252c3a;
}
QPushButton#aiSettingsBtn {
    min-height: 22px;
    padding: 4px 10px;
    border: none;
    border-radius: 6px;
    background-color: #171c25;
    color: #cbd5e1;
    font-size: 12px;
    font-weight: 600;
}
QPushButton#aiSettingsBtn:hover {
    background-color: #252c3a;
    color: #e2e8f0;
}
QPushButton#aiCloseBtn {
    border: none;
    border-radius: 6px;
    background-color: transparent;
    color: #64748b;
    font-size: 16px;
    font-weight: 700;
}
QPushButton#aiCloseBtn:hover {
    background-color: #252c3a;
    color: #e2e8f0;
}
QPlainTextEdit#aiInput {
    background-color: transparent;
    color: #e2e8f0;
    border: none;
    border-radius: 0px;
    padding: 2px 2px;
    font-size: 13px;
    font-weight: 500;
}
QPlainTextEdit#aiInput:focus {
    border: none;
}
QFrame#aiAttachmentChip {
    min-width: 198px;
    min-height: 46px;
    max-width: 198px;
    max-height: 46px;
    padding: 0px;
    background-color: #171c25;
    border: 1px solid #2a3140;
    border-radius: 8px;
}
QFrame#aiAttachmentChip:hover {
    background-color: #252c3a;
    border-color: #3c4659;
}
QLabel#aiAttachmentIconWrap {
    background-color: rgba(20, 184, 166, 36);
    border: none;
    border-radius: 6px;
}
QLabel#aiAttachmentIconWrap[kind="pdf"] {
    background-color: #3f1d1d;
}
QLabel#aiAttachmentIconWrap[kind="md"] {
    background-color: rgba(20, 184, 166, 36);
}
QLabel#aiAttachmentName {
    background: transparent;
    border: none;
    color: #e2e8f0;
    font-size: 12px;
    font-weight: 500;
}
QLabel#aiAttachmentMeta {
    background: transparent;
    border: none;
    color: #94a3b8;
    font-size: 10px;
}
QPushButton#aiAttachmentRemove {
    min-width: 16px;
    min-height: 16px;
    max-width: 16px;
    max-height: 16px;
    padding: 0px;
    border: none;
    border-radius: 4px;
    background-color: transparent;
}
QPushButton#aiAttachmentRemove:hover {
    background-color: #252c3a;
}
QPushButton#aiSendBtn {
    min-width: 26px;
    min-height: 26px;
    max-width: 26px;
    max-height: 26px;
    padding: 0px;
    border: none;
    border-radius: 6px;
    background-color: #14b8a6;
    color: #031e1b;
    font-size: 12px;
    font-weight: 700;
}
QPushButton#aiSendBtn:hover {
    background-color: #2dd4bf;
}
QPushButton#aiSendBtn:disabled {
    background-color: #171c25;
    color: #64748b;
}
QPushButton#aiToolIconBtn {
    min-width: 26px;
    min-height: 26px;
    max-width: 26px;
    max-height: 26px;
    padding: 0px;
    border: none;
    border-radius: 6px;
    background-color: transparent;
}
QPushButton#aiToolIconBtn:hover {
    background-color: #252c3a;
}
QPushButton#aiToolIconBtn:disabled {
    background-color: transparent;
}
QPushButton#aiAnalyzeBtn {
    min-height: 28px;
    padding: 4px 12px;
    border: 1px solid #2a3140;
    border-radius: 6px;
    background-color: #171c25;
    color: #2dd4bf;
    font-size: 12px;
    font-weight: 700;
}
QPushButton#aiAnalyzeBtn:hover {
    background-color: #252c3a;
}
QPushButton#aiAnalyzeBtn:disabled {
    background-color: #11141a;
    color: #64748b;
    border: 1px solid #2a3140;
}
QPushButton#aiScriptBtn {
    min-height: 28px;
    padding: 4px 12px;
    border: 1px solid #2a3140;
    border-radius: 6px;
    background-color: #171c25;
    color: #2dd4bf;
    font-size: 12px;
    font-weight: 700;
}
QPushButton#aiScriptBtn:hover {
    background-color: #252c3a;
}
QPushButton#aiScriptBtn:disabled {
    background-color: #11141a;
    color: #64748b;
    border: 1px solid #2a3140;
}
QPushButton#aiExportBtn {
    min-height: 28px;
    padding: 4px 12px;
    border: 1px solid #2a3140;
    border-radius: 6px;
    background-color: #171c25;
    color: #94a3b8;
    font-size: 12px;
    font-weight: 600;
}
QPushButton#aiExportBtn:hover {
    background-color: #252c3a;
    color: #cbd5e1;
}
QLabel#aiRangeLabel {
    color: #64748b;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.4px;
    background: transparent;
    border: none;
}
QComboBox#aiLevelCombo {
    min-height: 22px;
    padding: 1px 6px;
    border: none;
    border-radius: 4px;
    background-color: transparent;
    color: #cbd5e1;
    font-size: 10px;
    font-weight: 700;
}
QComboBox#aiLevelCombo QAbstractItemView {
    background-color: #171c25;
    color: #cbd5e1;
    selection-background-color: #252c3a;
}
QSpinBox#aiLinesSpin {
    min-height: 15px;
    max-height: 15px;
    padding: 1px 4px;
    border: 1px solid #2a3140;
    border-radius: 4px;
    background-color: #11141a;
    color: #cbd5e1;
    font-size: 10px;
    font-weight: 700;
}
QComboBox#aiModelCombo {
    min-width: 66px;
    max-width: 66px;
    min-height: 26px;
    max-height: 26px;
    padding: 1px 2px 1px 6px;
    border: none;
    border-radius: 6px;
    background-color: transparent;
    color: #cbd5e1;
    font-size: 10px;
    font-weight: 700;
}
QComboBox#aiModelCombo:hover {
    background-color: #252c3a;
}
QComboBox#aiModelCombo::drop-down {
    border: none;
    width: 12px;
}
QComboBox#aiModelCombo QAbstractItemView {
    background-color: #171c25;
    color: #cbd5e1;
    border: 1px solid #2a3140;
    selection-background-color: #252c3a;
}
QPushButton#aiQuickBtn {
    min-height: 22px;
    padding: 4px 12px;
    border: 1px solid #2a3140;
    border-radius: 999px;
    background-color: #171c25;
    color: #94a3b8;
    font-size: 12px;
    font-weight: 500;
}
QPushButton#aiQuickBtn:hover {
    background-color: #252c3a;
    color: #cbd5e1;
}
QLabel#aiUsageLabel {
    color: #64748b;
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 0.4px;
    background: transparent;
    border: none;
    padding: 1px 2px;
}
QMenu {
    background-color: #171c25;
    border: 1px solid #2a3140;
    border-radius: 6px;
    padding: 4px;
    color: #cbd5e1;
    font-size: 12px;
}
QMenu::item {
    padding: 5px 14px;
    border-radius: 4px;
    background: transparent;
}
QMenu::item:selected {
    background-color: #252c3a;
    color: #e2e8f0;
}
"""

_LOG_LEVELS = ("DEBUG", "INFO", "WARN", "ERROR")
_MAX_LINES_CAP = 1000


def _format_token_count(value: int) -> str:
    if value >= 1_000_000:
        scaled, suffix = value / 1_000_000, "M"
    elif value >= 1_000:
        scaled, suffix = value / 1_000, "k"
    else:
        return str(value)
    return f"{scaled:.1f}".rstrip("0").rstrip(".") + suffix


_QUICK_PARAM_DIALOG_STYLE = """
QDialog {
    background-color: #070709;
}
QLabel {
    color: #cbd5e1;
    font-size: 12px;
    background: transparent;
    border: none;
}
QLabel#aiQuickParamTip {
    color: #e2e8f0;
    font-size: 13px;
    font-weight: 600;
    padding: 8px 10px;
    border: 1px solid #1e293b;
    border-radius: 8px;
    background-color: #0f172a;
}
QLineEdit {
    min-height: 22px;
    padding: 4px 8px;
    color: #e2e8f0;
    background-color: #04060f;
    border: 1px solid #1e293b;
    border-radius: 6px;
    font-size: 12px;
}
QLineEdit:focus {
    border: 1px solid #3b82f6;
}
QPushButton {
    min-height: 26px;
    padding: 4px 16px;
    border: 1px solid #1e293b;
    border-radius: 6px;
    background-color: #0f172a;
    color: #cbd5e1;
    font-size: 12px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #1e293b;
    border: 1px solid #334155;
}
QPushButton:default {
    background-color: #2563eb;
    border: 1px solid #2563eb;
    color: #ffffff;
}
QPushButton:default:hover {
    background-color: #1d4fd0;
}
"""


class _FlowLayout(QLayout):
    """自动换行的流式布局：宽度不足时把控件折到下一行，避免横向撑宽面板。"""

    def __init__(self, parent=None, margin: int = 0, spacing: int = 6):
        super().__init__(parent)
        if parent is not None:
            self.setContentsMargins(margin, margin, margin, margin)
        self.setSpacing(spacing)
        self._items: list = []

    def __del__(self):
        while self._items:
            self._items.pop()

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index):
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self):
        return Qt.Orientations(Qt.Orientation(0))

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._do_layout(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        size += QSize(
            margins.left() + margins.right(),
            margins.top() + margins.bottom(),
        )
        return size

    def _do_layout(self, rect, test_only):
        margins = self.contentsMargins()
        effective = rect.adjusted(
            margins.left(), margins.top(), -margins.right(), -margins.bottom()
        )
        spacing = self.spacing()
        x = effective.x()
        y = effective.y()
        line_height = 0
        line_items: list = []

        def place_line():
            if test_only:
                return
            for line_item, line_x, item_size in line_items:
                offset_y = y + (line_height - item_size.height()) // 2
                line_item.setGeometry(QRect(QPoint(line_x, offset_y), item_size))

        for item in self._items:
            item_size = item.sizeHint()
            next_x = x + item_size.width() + spacing
            if next_x - spacing > effective.right() and line_height > 0:
                place_line()
                line_items = []
                x = effective.x()
                y = y + line_height + spacing
                next_x = x + item_size.width() + spacing
                line_height = 0
            line_items.append((item, x, item_size))
            x = next_x
            line_height = max(line_height, item_size.height())
        place_line()
        return y + line_height - rect.y() + margins.bottom()


class _FlowWidget(QWidget):
    """承载 _FlowLayout 的容器：把流式布局的 heightForWidth 上报给父级垂直布局，
    避免按钮换行后该行真实高度未被预留、挤掉与下方控件间距的问题。"""

    def __init__(self, flow: "_FlowLayout", parent=None):
        super().__init__(parent)
        self._flow = flow
        self.setLayout(flow)
        policy = QSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._flow.heightForWidth(width)

    def sizeHint(self):
        return self._flow.sizeHint()

    def minimumSizeHint(self):
        return self._flow.minimumSize()


class _InputEdit(QPlainTextEdit):
    """Enter 发送，Shift+Enter 换行；高度随内容弹性自适应。"""

    submitted = Signal()

    _MIN_HEIGHT = 80
    _MAX_HEIGHT = 160

    def __init__(self, parent=None):
        super().__init__(parent)
        self._placeholder_text = ""
        self._ime_preedit_active = False
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFixedHeight(self._MIN_HEIGHT)

        self.document().documentLayout().documentSizeChanged.connect(
            self._adjust_height
        )
        self.textChanged.connect(self._sync_preedit_state)

    def setPlaceholderText(self, text: str) -> None:
        self._placeholder_text = text or ""
        self._sync_placeholder()

    def placeholderText(self) -> str:
        return self._placeholder_text

    def _has_layout_preedit(self) -> bool:
        layout = self.textCursor().block().layout()
        return bool(layout is not None and layout.preeditAreaText())

    def _sync_placeholder(self) -> None:
        visible_text = "" if self._ime_preedit_active else self._placeholder_text
        if super().placeholderText() != visible_text:
            super().setPlaceholderText(visible_text)

    def _sync_preedit_state(self) -> None:
        self._ime_preedit_active = self._has_layout_preedit()
        self._sync_placeholder()

    def _adjust_height(self) -> None:
        doc_height = int(self.document().size().height())
        target = max(self._MIN_HEIGHT, min(self._MAX_HEIGHT, doc_height + 18))
        if target != self.height():
            self.setFixedHeight(target)

    def inputMethodEvent(self, event) -> None:
        super().inputMethodEvent(event)
        self._ime_preedit_active = bool(event.preeditString()) or self._has_layout_preedit()
        self._sync_placeholder()
        self.viewport().update()

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self._sync_preedit_state()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not (
            event.modifiers() & Qt.ShiftModifier
        ):
            self.submitted.emit()
            return
        super().keyPressEvent(event)


class _AttachmentNameLabel(QLabel):
    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self._full_text = text
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def minimumSizeHint(self) -> QSize:
        return QSize(0, super().minimumSizeHint().height())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.width() > 0:
            self.setText(
                self.fontMetrics().elidedText(
                    self._full_text, Qt.ElideMiddle, self.width()
                )
            )


class _PressScaleButton(QPushButton):
    """按下时几何缩放至 95%、松开还原的微动效按钮（active:scale-95）。"""

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self._anim = QPropertyAnimation(self, b"geometry", self)
        self._anim.setDuration(90)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._base_geometry: QRect | None = None

    def _scaled_rect(self, factor: float) -> QRect:
        rect = self._base_geometry or self.geometry()
        new_w = int(rect.width() * factor)
        new_h = int(rect.height() * factor)
        dx = (rect.width() - new_w) // 2
        dy = (rect.height() - new_h) // 2
        return QRect(rect.x() + dx, rect.y() + dy, new_w, new_h)

    def mousePressEvent(self, event) -> None:
        self._base_geometry = self.geometry()
        self._anim.stop()
        self._anim.setStartValue(self.geometry())
        self._anim.setEndValue(self._scaled_rect(0.95))
        self._anim.start()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._base_geometry is not None:
            self._anim.stop()
            self._anim.setStartValue(self.geometry())
            self._anim.setEndValue(self._base_geometry)
            self._anim.start()
        super().mouseReleaseEvent(event)


class _DigestWorker(QObject):
    """后台线程构建波形摘要，避免在 UI 主线程做百万点级 CPU 计算导致卡死。"""

    finished = Signal(object)
    failed = Signal()

    def __init__(self, provider_cb, x_range=None, marker=None):
        super().__init__()
        self._provider_cb = provider_cb
        self._x_range = x_range
        self._marker = marker

    def run(self) -> None:
        try:
            digest = self._provider_cb(self._x_range, self._marker)
        except Exception:
            logger.error("后台构建波形摘要失败", exc_info=True)
            self.failed.emit()
            return
        self.finished.emit(digest)


class _AttachmentError(ValueError):
    pass


class _AttachmentWorker(QObject):
    finished = Signal(object)

    def __init__(self, paths: list[str]):
        super().__init__()
        self._paths = paths

    def run(self) -> None:
        results = []
        for path in self._paths:
            try:
                result = AIAssistPanel._read_attachment(path)
            except _AttachmentError as exc:
                result = {"path": path, "error": str(exc)}
            except Exception:
                logger.error("读取附件失败: %s", path, exc_info=True)
                name = os.path.basename(path)
                if path.lower().endswith(".pdf"):
                    message = (
                        f"Failed to extract text from PDF: {name}. "
                        "The file may be encrypted, corrupted, or unsupported."
                    )
                else:
                    message = (
                        f"Failed to read attachment: {name}. "
                        "Check that it is a UTF-8 or GB18030 text file."
                    )
                result = {"path": path, "error": message}
            results.append(result)
        self.finished.emit(results)


_TASK_TRAY_STYLE = """
QFrame#aiTaskTray {
    background-color: #171b23;
    border: none;
    border-bottom: 1px solid #2a3140;
}
QLabel#aiTaskTraySummary {
    color: #94a3b8;
    font-size: 11px;
    background: transparent;
}
QFrame#aiTaskTrayList {
    background-color: #171c25;
    border: 1px solid #2a3140;
    border-radius: 8px;
}
QLabel#aiTaskTrayRow {
    color: #cbd5e1;
    font-size: 11px;
    background: transparent;
}
QPushButton#aiTaskTrayBtn {
    color: #2dd4bf;
    background: transparent;
    border: none;
    font-size: 11px;
    padding: 0 4px;
}
QPushButton#aiTaskTrayBtn:hover { color: #5eead4; }
QPushButton#aiTaskTrayToggle {
    color: #94a3b8;
    background: transparent;
    border: none;
    font-size: 11px;
    text-align: left;
}
QPushButton#aiTaskTrayToggle:hover { color: #cbd5e1; }
"""


class _TaskTray(QFrame):
    """TaskTray：Header 与 ChatView 之间的任务托盘（S7）。

    展示当前会话「⏱ 待触发 M · ⟳ 进行中 N」摘要，可展开列表逐行查看；
    行内提供 [取消]（调度任务）/ [查看结果]（已完成异步任务）入口。
    无任务时整体 0 高（隐藏），不占用聊天空间。数据由面板按需 refresh 推入，
    本控件不直接持有 service（守 UI 不阻塞、单向数据流）。
    """

    cancel_requested = Signal(str)   # scheduled task_id
    view_requested = Signal(str)     # pending task_id
    stop_requested = Signal(str)     # 进行中后台任务 task_id（如测试序列）

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("aiTaskTray")
        self.setStyleSheet(_TASK_TRAY_STYLE)
        self._expanded = False
        self._scheduled: list[dict] = []
        self._pending: list[dict] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 8, 16, 8)
        root.setSpacing(6)

        self._toggle = QPushButton("")
        self._toggle.setObjectName("aiTaskTrayToggle")
        self._toggle.setCursor(QCursor(Qt.PointingHandCursor))
        self._toggle.clicked.connect(self._on_toggle)
        root.addWidget(self._toggle)

        self._list = QFrame()
        self._list.setObjectName("aiTaskTrayList")
        self._list_layout = QVBoxLayout(self._list)
        self._list_layout.setContentsMargins(10, 8, 10, 8)
        self._list_layout.setSpacing(6)
        self._list.setVisible(False)
        root.addWidget(self._list)

        self.setVisible(False)

    def set_tasks(self, scheduled: list[dict], pending: list[dict]) -> None:
        """更新数据源并刷新展示（S7-4：面板按需推入）。"""
        self._scheduled = [t for t in scheduled if t.get("status") == "pending"]
        # 仅展示进行中（pending）的异步任务，已完成走聊天卡片
        self._pending = [t for t in pending if t.get("status") == "pending"]
        m, n = len(self._scheduled), len(self._pending)
        if m == 0 and n == 0:
            self.setVisible(False)
            self._expanded = False
            self._list.setVisible(False)
            return
        self.setVisible(True)
        self._toggle.setText(f"Tasks · Scheduled {m} · Running {n}")
        if self._expanded:
            self._rebuild_list()
        self._list.setVisible(self._expanded)

    def _on_toggle(self) -> None:
        self._expanded = not self._expanded
        self.set_tasks(self._scheduled, self._pending)

    def _clear_list(self) -> None:
        while self._list_layout.count():
            item = self._list_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _rebuild_list(self) -> None:
        self._clear_list()
        for task in self._scheduled:
            self._add_row(task, scheduled=True)
        for task in self._pending:
            self._add_row(task, scheduled=False)

    def _add_row(self, task: dict, *, scheduled: bool) -> None:
        row = QFrame()
        row.setStyleSheet("background: transparent;")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        task_id = task.get("task_id", "")
        if scheduled:
            name = task.get("action", {}).get("name", "?")
            fire_at = task.get("fire_at", "")
            text = f"{name} @ {fire_at}".strip()
        else:
            text = f"{task.get('kind', 'Task')}  {task.get('title', '')}".strip()
        label = QLabel(text)
        label.setObjectName("aiTaskTrayRow")
        label.setWordWrap(True)
        layout.addWidget(label, 1)

        if scheduled:
            btn = QPushButton("Cancel")
            btn.setObjectName("aiTaskTrayBtn")
            btn.setCursor(QCursor(Qt.PointingHandCursor))
            btn.clicked.connect(lambda _=False, tid=task_id: self.cancel_requested.emit(tid))
            layout.addWidget(btn, 0)
        else:
            # 进行中的后台测试任务额外提供「停止」入口（问题2）。
            if task.get("kind") == "test_sequence":
                stop_btn = QPushButton("Stop")
                stop_btn.setObjectName("aiTaskTrayBtn")
                stop_btn.setCursor(QCursor(Qt.PointingHandCursor))
                stop_btn.clicked.connect(lambda _=False, tid=task_id: self.stop_requested.emit(tid))
                layout.addWidget(stop_btn, 0)
            btn = QPushButton("View Result")
            btn.setObjectName("aiTaskTrayBtn")
            btn.setCursor(QCursor(Qt.PointingHandCursor))
            btn.clicked.connect(lambda _=False, tid=task_id: self.view_requested.emit(tid))
            layout.addWidget(btn, 0)

        self._list_layout.addWidget(row)


class AIAssistPanel(QFrame):
    request_close = Signal()
    request_open = Signal()
    pick_requested = Signal()

    def __init__(self, service: AIService, parent=None):
        super().__init__(parent)
        self._service = service
        self._config_apply_cb = None
        self._script_apply_cb = None
        self._sequence_data_getter = None
        self._test_config_getter = None
        self._waveform_provider_cb = None
        self._waveform_range_getter = None
        self._waveform_marker_getter = None
        self._digest_thread = None
        self._digest_worker = None
        self._attachment_thread = None
        self._attachment_worker = None
        self._busy = False
        self._replayed_session_key: str | None = None
        self._pending_waveform_text = ""
        self._pending_waveform_via_button = False
        self._pending_picked_context = ""
        self._attachments: list[dict] = []
        self._transcript: list[dict] = []
        self._last_user_text = ""
        self._last_assistant_text = ""
        self._session_started_at = datetime.now()
        self.setObjectName("aiAssistPanel")
        self.setStyleSheet(_PANEL_STYLE + AI_COMBOBOX_STYLE)
        self.setMinimumWidth(240)
        self.setMaximumWidth(1200)
        self.setGraphicsEffect(self._build_panel_shadow())

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_header())

        # TaskTray：Header 与 ChatView 之间，无任务 0 高（S7-1）
        self._task_tray = _TaskTray()
        self._task_tray.cancel_requested.connect(self._on_task_cancel_requested)
        self._task_tray.view_requested.connect(self._on_task_view_requested)
        self._task_tray.stop_requested.connect(self._on_task_stop_requested)
        root.addWidget(self._task_tray)

        self._chat = ChatView()
        self._chat.feedback_submitted.connect(self._on_feedback)
        self._chat.curate_requested.connect(self._on_curate_requested)
        self._chat.manage_memory_requested.connect(self._on_manage_memory_requested)
        root.addWidget(self._chat, 1)

        bottom_bar = QFrame()
        bottom_bar.setObjectName("aiBottomBar")
        bottom_layout = QVBoxLayout(bottom_bar)
        bottom_layout.setContentsMargins(6, 5, 6, 5)
        bottom_layout.setSpacing(12)

        self._quick_row = self._build_quick_row()
        bottom_layout.addWidget(self._quick_row)

        compose_box = _RoundedComposeBox()
        compose_box.setObjectName("aiComposeBox")
        compose_layout = QVBoxLayout(compose_box)
        compose_layout.setContentsMargins(0, 0, 0, 0)
        compose_layout.setSpacing(0)

        input_area = QFrame()
        input_area.setObjectName("aiInputArea")
        input_layout = QVBoxLayout(input_area)
        input_layout.setContentsMargins(12, 6, 12, 6)
        input_layout.setSpacing(6)

        self._attachments_area = QFrame()
        self._attachments_area.setObjectName("aiAttachmentsArea")
        self._attachments_layout = _FlowLayout(spacing=6)
        self._attachments_layout.setContentsMargins(0, 0, 0, 0)
        self._attachments_area.setLayout(self._attachments_layout)
        input_layout.addWidget(self._attachments_area)
        self._attachments_area.setVisible(False)

        self._input = _InputEdit()
        self._input.setObjectName("aiInput")
        self._input.setPlaceholderText("Ask a question, Enter to send / Shift+Enter for new line")
        self._input.submitted.connect(self._on_send_clicked)
        input_layout.addWidget(self._input)
        compose_layout.addWidget(input_area)

        controls_area = QFrame()
        controls_area.setObjectName("aiControlsArea")
        controls_layout = QVBoxLayout(controls_area)
        controls_layout.setContentsMargins(12, 5, 6, 6)
        controls_layout.setSpacing(5)
        controls_layout.addLayout(self._build_range_bar())
        controls_layout.addLayout(self._build_send_bar())
        compose_layout.addWidget(controls_area)

        bottom_layout.addWidget(compose_box)

        bottom_layout.addWidget(self._build_usage_bar())

        root.addWidget(bottom_bar)

        self._chat.add_system_message("AI Assistant is ready.")
        self._replay_history()
        self.refresh_quick_actions()
        self._wire_service()
        self._refresh_usage()
        self._service.start_telemetry()

        # TaskTray 周期刷新（S7-4）：调度登记/异步发起均在 agent 回合内异步发生，
        # 用低频 QTimer 拉取注册表摘要驱动展示，避免侵入 service 增信号。
        self._task_tray_timer = QTimer(self)
        self._task_tray_timer.setInterval(1500)
        self._task_tray_timer.timeout.connect(self._refresh_task_tray)
        self._task_tray_timer.start()
        self._refresh_task_tray()

    @staticmethod
    def _build_panel_shadow() -> QGraphicsDropShadowEffect:
        shadow = QGraphicsDropShadowEffect()
        shadow.setBlurRadius(28)
        shadow.setOffset(-10, 0)
        shadow.setColor(QColor(2, 6, 23, 190))
        return shadow

    def _build_header(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("aiHeaderBar")
        bar.setFixedHeight(42)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(8, 0, 8, 0)
        layout.setSpacing(3)

        icon = QLabel()
        icon.setObjectName("aiPanelTitleIcon")
        icon.setFixedSize(18, 18)
        if os.path.isfile(_PANEL_ICON):
            icon.setPixmap(tinted_svg_pixmap(_PANEL_ICON, "#2dd4bf", 18))
        layout.addWidget(icon)

        title = QLabel("AI Assistant")
        title.setObjectName("aiPanelTitle")
        title.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        layout.addWidget(title)
        layout.addStretch(1)

        self._clear_btn = QPushButton()
        self._clear_btn.setObjectName("aiIconBtn")
        self._clear_btn.setCursor(QCursor(Qt.PointingHandCursor))
        self._clear_btn.setToolTip("Clear current conversation history")
        if os.path.isfile(_CLEAR_ICON):
            self._clear_btn.setIcon(tinted_svg_icon(_CLEAR_ICON, "#94a3b8", 16))
            self._clear_btn.setIconSize(QSize(16, 16))
        self._clear_btn.clicked.connect(self._on_clear_clicked)
        layout.addWidget(self._clear_btn)

        self._export_btn = QPushButton()
        self._export_btn.setObjectName("aiIconBtn")
        self._export_btn.setCursor(QCursor(Qt.PointingHandCursor))
        self._export_btn.setToolTip(
            "Export this session's debug info: questions / system prompts / AI replies / executed actions / audit / usage (Markdown)"
        )
        if os.path.isfile(_EXPORT_ICON):
            self._export_btn.setIcon(tinted_svg_icon(_EXPORT_ICON, "#94a3b8", 16))
            self._export_btn.setIconSize(QSize(16, 16))
        self._export_btn.clicked.connect(self._on_export_clicked)
        layout.addWidget(self._export_btn)

        self._settings_btn = QPushButton()
        self._settings_btn.setObjectName("aiIconBtn")
        self._settings_btn.setCursor(QCursor(Qt.PointingHandCursor))
        self._settings_btn.setToolTip("Settings")
        if os.path.isfile(_SETTINGS_ICON):
            self._settings_btn.setIcon(tinted_svg_icon(_SETTINGS_ICON, "#94a3b8", 16))
            self._settings_btn.setIconSize(QSize(16, 16))
        self._settings_btn.clicked.connect(self._open_settings)
        layout.addWidget(self._settings_btn)

        sep = QLabel("｜")
        sep.setObjectName("aiHeaderSep")
        layout.addWidget(sep)

        close_btn = QPushButton()
        close_btn.setObjectName("aiCloseBtn")
        close_btn.setFixedWidth(28)
        close_btn.setCursor(QCursor(Qt.PointingHandCursor))
        close_btn.setToolTip("Close panel")
        if os.path.isfile(_CLOSE_ICON):
            close_btn.setIcon(tinted_svg_icon(_CLOSE_ICON, "#64748b", 16))
            close_btn.setIconSize(QSize(16, 16))
        close_btn.clicked.connect(self.request_close.emit)
        layout.addWidget(close_btn)
        return bar


    def _resize_model_popup(self) -> None:
        view = self._model_combo.view()
        font_metrics = QFontMetrics(view.font())
        max_text_width = 0
        for index in range(self._model_combo.count()):
            max_text_width = max(max_text_width, font_metrics.horizontalAdvance(self._model_combo.itemText(index)))
        popup_width = max(self._model_combo.width(), min(max_text_width + 44, 420))
        view.setMinimumWidth(popup_width)

    def _populate_models(self) -> None:
        settings = self._service.settings
        fixed = settings.model_mode == "fixed"
        target = settings.effective_model if fixed else ""
        self._model_combo.blockSignals(True)
        self._model_combo.clear()
        self._model_combo.addItem("Auto (Page)", "")
        for model in self._service.available_models():
            self._model_combo.addItem(model, model)
        if fixed and target:
            idx = self._model_combo.findData(target)
            if idx < 0:
                self._model_combo.addItem(target, target)
                idx = self._model_combo.count() - 1
            self._model_combo.setCurrentIndex(idx)
        else:
            self._model_combo.setCurrentIndex(0)
        self._resize_model_popup()
        self._model_combo.blockSignals(False)
        self._service.set_model_override(target or None)

    def _on_model_changed(self, _text: str) -> None:
        model = self._model_combo.currentData() or ""
        self._service.set_model_override(model or None)
        if model:
            self._chat.add_system_message(f"Model switched: {model}")
        else:
            self._chat.add_system_message("Model reset to: Auto (Page)")

    def _build_quick_row(self) -> QWidget:
        row = QWidget()
        row.setStyleSheet("background: transparent;")
        row.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        layout = _FlowLayout(row, margin=0, spacing=6)
        self._quick_layout = layout
        return row

    def refresh_quick_actions(self) -> None:
        """按当前页面 Profile 重建快捷指令按钮（5.4）。"""
        layout = getattr(self, "_quick_layout", None)
        if layout is None:
            return
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        actions = get_quick_actions(self._service.current_page_key())
        for text in actions:
            btn = QPushButton(text)
            btn.setObjectName("aiQuickBtn")
            btn.setCursor(QCursor(Qt.PointingHandCursor))
            btn.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
            btn.clicked.connect(lambda _checked=False, t=text: self._on_quick_clicked(t))
            btn.setContextMenuPolicy(Qt.CustomContextMenu)
            btn.customContextMenuRequested.connect(
                lambda pos, b=btn, t=text: self._on_quick_context_menu(b, pos, t)
            )
            layout.addWidget(btn)
        self._quick_row.setVisible(bool(actions))

    def _on_quick_context_menu(self, button: QPushButton, pos: QPoint, text: str) -> None:
        """快捷指令右键菜单：编辑后发送 / 添加到发送区（手动微调）。"""
        from PySide6.QtWidgets import QMenu

        menu = QMenu(self)
        edit_action = menu.addAction("Edit Parameters and Send")
        compose_action = menu.addAction("Add to Composer")
        chosen = menu.exec(button.mapToGlobal(pos))
        if chosen is None:
            return
        if chosen is edit_action:
            self._on_quick_clicked(text)
        elif chosen is compose_action:
            self._add_quick_to_compose(text)

    def _add_quick_to_compose(self, text: str) -> None:
        """把快捷指令文案填入发送区供用户手动微调，不直接发送。

        带占位符时先弹参数填充框（取消则填入原模板由用户手改）。
        """
        placeholders = quick_action_placeholders(text)
        if placeholders:
            values = self._prompt_quick_action_values(text, placeholders)
            if values is not None:
                text = fill_quick_action(text, values)
        existing = self._input.toPlainText()
        if existing.strip():
            text = existing.rstrip() + "\n" + text
        self._input.setPlainText(text)
        self._input.setFocus()
        cursor = self._input.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        self._input.setTextCursor(cursor)
        self.request_open.emit()

    def _on_quick_clicked(self, text: str) -> None:
        placeholders = quick_action_placeholders(text)
        if placeholders:
            values = self._prompt_quick_action_values(text, placeholders)
            if values is None:
                return
            text = fill_quick_action(text, values)
        self._input.setPlainText(text)
        self._on_send_clicked()

    def _prompt_quick_action_values(
        self, template: str, placeholders: list[str]
    ) -> dict[str, str] | None:
        """对带占位符的快捷指令弹轻量输入框；取消返回 None。"""
        from PySide6.QtWidgets import QDialogButtonBox, QFormLayout, QLineEdit

        dialog = QDialog(parent=self)
        dialog.setWindowTitle("Fill Quick Action Parameters")
        # 统一深色样式 + 防首帧闪白。
        apply_ai_dialog_theme(dialog, _QUICK_PARAM_DIALOG_STYLE)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        tip = QLabel(template)
        tip.setObjectName("aiQuickParamTip")
        tip.setWordWrap(True)
        layout.addWidget(tip)

        form = QFormLayout()
        form.setSpacing(8)
        edits: dict[str, QLineEdit] = {}
        for name in placeholders:
            edit = QLineEdit()
            edit.setPlaceholderText(f"Enter {name}")
            form.addRow(name, edit)
            edits[name] = edit
        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel, parent=dialog
        )
        ok_btn = buttons.button(QDialogButtonBox.Ok)
        ok_btn.setAutoDefault(True)
        ok_btn.setDefault(True)
        cancel_btn = buttons.button(QDialogButtonBox.Cancel)
        cancel_btn.setAutoDefault(False)
        cancel_btn.setDefault(False)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)

        if placeholders:
            edits[placeholders[0]].setFocus()

        if dialog.exec() != QDialog.Accepted:
            return None
        return {name: edit.text().strip() for name, edit in edits.items()}

    def _build_range_bar(self) -> QLayout:
        layout = _FlowLayout(spacing=6)
        layout.setContentsMargins(0, 0, 0, 0)

        level_label = QLabel("Log Level")
        level_label.setObjectName("aiRangeLabel")
        layout.addWidget(level_label)

        self._level_combo = AIComboBox()
        self._level_combo.setObjectName("aiLevelCombo")
        self._level_combo.addItems(_LOG_LEVELS)
        self._level_combo.setCurrentText("INFO")
        self._level_combo.setToolTip("Only keep logs at or above this level during analysis")
        layout.addWidget(self._level_combo)

        lines_label = QLabel("Max Lines")
        lines_label.setObjectName("aiRangeLabel")
        layout.addWidget(lines_label)

        self._lines_spin = QSpinBox()
        self._lines_spin.setObjectName("aiLinesSpin")
        self._lines_spin.setRange(20, _MAX_LINES_CAP)
        self._lines_spin.setSingleStep(50)
        self._lines_spin.setValue(300)
        self._lines_spin.setToolTip(f"Max lines taken per log type (cap {_MAX_LINES_CAP})")
        layout.addWidget(self._lines_spin)

        return layout

    def _build_action_buttons(
        self,
    ) -> tuple[QPushButton, QPushButton, QPushButton, QPushButton]:
        self._attach_btn = QPushButton()
        self._attach_btn.setObjectName("aiToolIconBtn")
        self._attach_btn.setCursor(QCursor(Qt.PointingHandCursor))
        self._attach_btn.setToolTip(
            "Add TXT, Markdown, or text-based PDF attachments to the next message"
        )
        if os.path.isfile(_ATTACH_ICON):
            self._attach_btn.setIcon(tinted_svg_icon(_ATTACH_ICON, "#94a3b8", 14))
            self._attach_btn.setIconSize(QSize(14, 14))
        self._attach_btn.clicked.connect(
            lambda _=False: QTimer.singleShot(0, self, self._on_attach_clicked)
        )

        self._select_btn = QPushButton()
        self._select_btn.setObjectName("aiToolIconBtn")
        self._select_btn.setCursor(QCursor(Qt.PointingHandCursor))
        self._select_btn.setToolTip(
            "Pick any element/data on the page (Ctrl+Shift+C) and attach it to the next message"
        )
        if os.path.isfile(_INSPECT_ICON):
            self._select_btn.setIcon(tinted_svg_icon(_INSPECT_ICON, "#2dd4bf", 14))
            self._select_btn.setIconSize(QSize(14, 14))
        self._select_btn.clicked.connect(self.pick_requested.emit)

        self._analyze_btn = QPushButton()
        self._analyze_btn.setObjectName("aiToolIconBtn")
        self._analyze_btn.setCursor(QCursor(Qt.PointingHandCursor))
        self._analyze_btn.setToolTip("Analyze based on recent run logs")
        if os.path.isfile(_ACTIVITY_ICON):
            self._analyze_btn.setIcon(tinted_svg_icon(_ACTIVITY_ICON, "#2dd4bf", 14))
            self._analyze_btn.setIconSize(QSize(14, 14))
        self._analyze_btn.clicked.connect(self._on_analyze_clicked)

        self._draft_btn = QPushButton()
        self._draft_btn.setObjectName("aiToolIconBtn")
        self._draft_btn.setCursor(QCursor(Qt.PointingHandCursor))
        self._draft_btn.setToolTip("Generate a test config/script draft from the input (applied only after preview validation)")
        if os.path.isfile(_CODE_ICON):
            self._draft_btn.setIcon(tinted_svg_icon(_CODE_ICON, "#2dd4bf", 14))
            self._draft_btn.setIconSize(QSize(14, 14))
        self._draft_btn.clicked.connect(self._on_draft_clicked)
        return self._attach_btn, self._select_btn, self._analyze_btn, self._draft_btn

    def _build_send_bar(self) -> QHBoxLayout:
        layout = QHBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        for button in self._build_action_buttons():
            layout.addWidget(button)

        self._model_combo = AIComboBox()
        self._model_combo.setObjectName("aiModelCombo")
        self._model_combo.setFixedWidth(66)
        self._model_combo.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self._model_combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self._model_combo.setMinimumContentsLength(4)
        self._model_combo.setToolTip("Manually switch model (auto by Profile / specify a model)")
        self._populate_models()
        self._model_combo.currentTextChanged.connect(self._on_model_changed)
        layout.addWidget(self._model_combo)

        self._waveform_btn = QPushButton("Send Wave")
        self._waveform_btn.setObjectName("aiAnalyzeBtn")
        self._waveform_btn.setCursor(QCursor(Qt.PointingHandCursor))
        self._waveform_btn.setToolTip("Send the current page's waveform (summary + downsampled) to AI for analysis")
        self._waveform_btn.clicked.connect(self._on_waveform_clicked)
        self._waveform_btn.setVisible(False)
        layout.addWidget(self._waveform_btn)

        layout.addStretch(1)

        self._send_btn = _PressScaleButton()
        self._send_btn.setObjectName("aiSendBtn")
        self._send_btn.setCursor(QCursor(Qt.PointingHandCursor))
        self._send_btn.setToolTip("Send")
        send_icon = _SEND_UP_ICON if os.path.isfile(_SEND_UP_ICON) else _SEND_ICON
        self._send_icon = tinted_svg_icon(send_icon, "#031e1b", 14) if os.path.isfile(send_icon) else None
        self._stop_icon = tinted_svg_icon(_STOP_ICON, "#031e1b", 14) if os.path.isfile(_STOP_ICON) else None
        if self._send_icon is not None:
            self._send_btn.setIcon(self._send_icon)
            self._send_btn.setIconSize(QSize(14, 14))
        self._send_btn.clicked.connect(self._on_send_clicked)
        layout.addWidget(self._send_btn)
        return layout

    def _build_usage_bar(self) -> QWidget:
        row = QWidget()
        row.setStyleSheet("background: transparent;")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self._usage_label = QLabel("Usage (tokens): None")
        self._usage_label.setObjectName("aiUsageLabel")
        self._usage_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self._usage_label)
        layout.addStretch(1)
        return row

    def set_waveform_provider_callback(self, callback) -> None:
        """注入波形提供回调：callback(x_range, marker) -> WaveformDigest | None。

        x_range/marker 由 UI 线程的 getter 在进后台线程前取好快照传入；
        传入 None 表示当前页面无波形源，隐藏"发送波形给 AI"按钮。
        """
        self._waveform_provider_cb = callback
        if hasattr(self, "_waveform_btn"):
            self._waveform_btn.setVisible(callback is not None)

    def set_waveform_range_getter(self, getter) -> None:
        """注入可见 X 范围 getter：getter() -> (x0, x1) | None（UI 线程同步调用）。"""
        self._waveform_range_getter = getter

    def set_waveform_marker_getter(self, getter) -> None:
        """注入 Marker getter：getter() -> {"a","b"} | None（UI 线程同步调用）。"""
        self._waveform_marker_getter = getter

    def _on_waveform_clicked(self) -> None:
        if self._waveform_provider_cb is None:
            self._chat.add_system_message("No waveform data available to send on the current page.")
            return
        text = self._input.toPlainText().strip() or "Please analyze the characteristics, anomalies and possible causes of the following waveform data."
        self._input.clear()
        self._start_digest_send(text, via_button=True)

    def _start_digest_send(self, text: str, *, via_button: bool) -> None:
        """统一的波形分析发送入口：后台构建摘要后注入上下文再发送。

        via_button=True 走"发送波形"按钮（用户气泡加 [发送波形] 前缀）；
        via_button=False 走普通文字提问（datalog 页自动带摘要，用户气泡显示原文）。
        """
        if self._digest_thread is not None:
            self._chat.add_system_message("Building waveform summary, please wait.")
            return
        self._pending_waveform_text = text
        self._pending_waveform_via_button = via_button
        self._waveform_btn.setEnabled(False)
        self._chat.add_system_message("Building waveform summary in the background…")

        x_range = None
        marker = None
        if self._waveform_range_getter is not None:
            try:
                x_range = self._waveform_range_getter()
            except Exception:
                logger.error("读取可见 X 范围失败", exc_info=True)
        if self._waveform_marker_getter is not None:
            try:
                marker = self._waveform_marker_getter()
            except Exception:
                logger.error("读取 Marker 范围失败", exc_info=True)

        self._digest_thread = QThread()
        self._digest_worker = _DigestWorker(
            self._waveform_provider_cb, x_range=x_range, marker=marker
        )
        self._digest_worker.moveToThread(self._digest_thread)
        self._digest_thread.started.connect(self._digest_worker.run)
        self._digest_worker.finished.connect(self._on_digest_ready)
        self._digest_worker.failed.connect(self._on_digest_failed)
        self._digest_worker.finished.connect(self._digest_thread.quit)
        self._digest_worker.failed.connect(self._digest_thread.quit)
        self._digest_thread.finished.connect(self._cleanup_digest_thread)
        self._digest_thread.start()

    def _on_digest_ready(self, digest) -> None:
        text = self._pending_waveform_text or "Please analyze the characteristics, anomalies and possible causes of the following waveform data."
        via_button = self._pending_waveform_via_button
        if digest is None or not getattr(digest, "stats", None):
            if via_button:
                self._chat.add_system_message("No waveform data available to analyze.")
                return
            self._chat.add_system_message(
                "No waveform data available to analyze; the assistant will be told not "
                "to fabricate any waveform readings."
            )
            picked, attachments, extra_context, names = self._take_pending_context()
            self._record("user", text=text, attachments=names)
            self._last_user_text = text
            self._chat.add_user_message(text, attachment_names=names)
            self._record_injected_context(
                picked=picked,
                attachments=attachments,
                waveform_guard=_NO_WAVEFORM_GUARD,
            )
            self._service.send(
                text,
                extra_context=extra_context,
                waveform_context=_NO_WAVEFORM_GUARD,
            )
            return
        scope = self._format_waveform_scope(digest)
        if scope:
            self._chat.add_system_message(scope)
        picked, attachments, extra_context, names = self._take_pending_context()
        message_text = f"[Send Waveform] {text}" if via_button else text
        self._record("user", text=message_text, attachments=names)
        self._chat.add_user_message(message_text, attachment_names=names)
        self._record_injected_context(
            digest=digest, picked=picked, attachments=attachments, scope=scope
        )
        self._last_user_text = text
        self._service.send_with_waveform(text, digest, extra_context=extra_context)

    @staticmethod
    def _format_waveform_scope(digest) -> str:
        """生成本轮波形分析范围的提示文本，让用户确认 AI 用的是最新 Marker/可见范围。"""
        def _fmt(value) -> str:
            try:
                return f"{float(value):.6g}"
            except (TypeError, ValueError):
                return str(value)

        parts: list[str] = []
        window = getattr(digest, "window", None)
        if window:
            if window.get("full"):
                parts.append("Visible range: full waveform")
            else:
                parts.append(
                    f"Visible range: {_fmt(window.get('x0'))}~{_fmt(window.get('x1'))} s"
                )
        marker = getattr(digest, "marker_segment", None)
        if marker and marker.get("per_channel"):
            parts.append(
                f"Marker A={_fmt(marker.get('a'))} s, "
                f"B={_fmt(marker.get('b'))} s, "
                f"Duration={_fmt(marker.get('duration_s'))} s"
            )
        stats = getattr(digest, "stats", None) or []
        raw_points = sum(int(getattr(s, "point_count", 0) or 0) for s in stats)
        downsampled = getattr(digest, "downsampled", None) or {}
        ds_points = sum(
            len((v or {}).get("values", []) or []) for v in downsampled.values()
        )
        if raw_points or ds_points:
            parts.append(
                f"Points: {raw_points} raw -> {ds_points} downsampled "
                f"across {len(stats)} channel(s)"
            )
        if not parts:
            return ""
        return "Analysis scope — " + "; ".join(parts)

    def _on_digest_failed(self) -> None:
        text = self._pending_waveform_text
        via_button = self._pending_waveform_via_button
        if via_button or not text:
            self._chat.add_system_message("Failed to fetch waveform data, please check the logs.")
            return
        self._chat.add_system_message(
            "Failed to fetch waveform data; the assistant will be told not to "
            "fabricate any waveform readings."
        )
        self._record("user", text=text)
        self._last_user_text = text
        self._chat.add_user_message(text)
        self._record_injected_context(waveform_guard=_NO_WAVEFORM_GUARD)
        self._service.send(text, waveform_context=_NO_WAVEFORM_GUARD)

    def _cleanup_digest_thread(self) -> None:
        if self._digest_worker is not None:
            self._digest_worker.deleteLater()
            self._digest_worker = None
        if self._digest_thread is not None:
            self._digest_thread.deleteLater()
            self._digest_thread = None
        self._pending_waveform_text = ""
        self._pending_waveform_via_button = False
        self._waveform_btn.setEnabled(not getattr(self, "_busy", False))

    def _render_usage(self, turn, session) -> None:
        if turn is None:
            self._usage_label.setText("Usage (tokens): None")
            return
        tps = turn.output_tps
        sess_prompt = getattr(session, "prompt_tokens_total", 0)
        sess_completion = getattr(session, "completion_tokens_total", 0)
        requests = getattr(session, "requests", 0)
        self._usage_label.setText(
            f"This turn ↑{_format_token_count(turn.prompt_tokens)} "
            f"↓{_format_token_count(turn.completion_tokens)} tokens @ "
            f"{tps:.1f} token/s | Session ↑{_format_token_count(sess_prompt)} "
            f"↓{_format_token_count(sess_completion)} tokens ({requests} requests)"
        )

    def _refresh_usage(self) -> None:
        turn, session = self._service.usage_snapshot()
        self._render_usage(turn, session)

    def _on_usage_updated(self, turn, session) -> None:
        try:
            if turn is not None:
                self._record(
                    "usage",
                    turn_prompt=getattr(turn, "prompt_tokens", 0),
                    turn_completion=getattr(turn, "completion_tokens", 0),
                    output_tps=round(float(turn.output_tps), 2),
                    session_prompt=getattr(session, "prompt_tokens_total", 0),
                    session_completion=getattr(session, "completion_tokens_total", 0),
                    requests=getattr(session, "requests", 0),
                )
            self._render_usage(turn, session)
        except Exception:
            logger.error("刷新用量状态栏失败", exc_info=True)

    def _wire_service(self) -> None:
        self._service.response_ready.connect(self._on_response)
        self._service.response_started.connect(self._on_stream_started)
        self._service.response_delta.connect(self._on_stream_delta)
        self._service.response_finished.connect(self._on_stream_finished)
        self._service.analysis_ready.connect(self._on_analysis)
        self._service.draft_ready.connect(self._on_draft_ready)
        self._service.error_occurred.connect(self._on_error)
        self._service.busy_changed.connect(self._on_busy_changed)
        self._service.generation_cancelled.connect(self._on_generation_cancelled)
        self._service.connection_tested.connect(self._on_connection_tested)
        self._service.action_requested.connect(self._on_action_requested)
        self._service.action_result.connect(self._on_action_result)
        self._service.usage_updated.connect(self._on_usage_updated)
        # S8：续跑可视化与降级提示
        self._service.task_resumed.connect(self._on_task_resumed)
        self._service.task_resume_skipped.connect(self._on_task_resume_skipped)

    def _replay_history(self) -> None:
        """启动时回放持久化的会话历史（5.2）。"""
        self._replayed_session_key = self._service.current_session_key()
        history = self._service.persisted_history()
        if not history:
            return
        for item in history:
            role = item.get("role")
            content = item.get("content") or ""
            if role == "user":
                self._chat.add_user_message(content)
            elif role == "assistant":
                self._chat.add_ai_message(content)
        self._chat.add_system_message("(Restored previous conversation history)")

    def _on_clear_clicked(self) -> None:
        self._service.clear_history()
        self._transcript.clear()
        self._pending_picked_context = ""
        self._clear_attachments()
        self._pending_waveform_text = ""
        self._pending_waveform_via_button = False
        self._session_started_at = datetime.now()
        self._chat.clear()
        self._chat.add_system_message("Conversation history cleared.")
        self._refresh_task_tray()

    # ------------------------------------------------------------------ #
    # TaskTray / 续跑可视化（S7 / S8）
    # ------------------------------------------------------------------ #
    def _reap_finished_test_tasks(self, pending: list, session_key: str) -> None:
        """测试序列结束（running=False）后，把对应 pending 任务收尾以清空托盘。"""
        if not any(t.get("kind") == "test_sequence" and t.get("status") == "pending" for t in pending):
            return
        dispatcher = self._service.dispatcher
        if dispatcher is None:
            return
        try:
            outcome = dispatcher.dispatch("get_test_sequence_status", {})
            data = getattr(outcome, "data", None) or {}
        except Exception:
            logger.error("查询测试序列状态失败", exc_info=True)
            return
        if not data.get("available", False) or data.get("running", False):
            return
        registry = self._service.pending_task_registry
        for t in pending:
            if t.get("kind") == "test_sequence" and t.get("status") == "pending":
                registry.mark_done(t.get("task_id"), {"finished": True})
                registry.mark_consumed(t.get("task_id"))

    def _refresh_task_tray(self) -> None:
        """按当前会话刷新 TaskTray 摘要（S7-4 / S8-5 会话隔离）。"""
        try:
            sk = self._service.current_session_key()
            scheduled = self._service.scheduled_task_registry.list(session_key=sk)
            pending = self._service.pending_task_registry.list(session_key=sk)
            # 测试序列已不在运行则自动收尾，避免「进行中」长挂（问题2）。
            self._reap_finished_test_tasks(pending, sk)
            pending = self._service.pending_task_registry.list(session_key=sk)
            self._task_tray.set_tasks(scheduled, pending)
            # S8-4 降级：有已完成但未回灌的任务时提示
            unconsumed = self._service.pending_task_registry.list_unconsumed_done(sk)
            if unconsumed and not getattr(self, "_unconsumed_hint_shown", False):
                self._chat.add_system_message(
                    f"{len(unconsumed)} completed task(s) are ready in the task tray."
                )
                self._unconsumed_hint_shown = True
            elif not unconsumed:
                self._unconsumed_hint_shown = False
        except Exception:
            logger.error("刷新任务托盘失败", exc_info=True)

    def on_page_changed(self) -> None:
        """切页后刷新任务托盘（S8-5：仅展示当前 session 的任务）。

        会话（session_key）随页面切换而变（见 AIService.set_page_context），
        service 侧已重载该页历史，但聊天视图仍停留在上一页的气泡，需在此重渲染
        当前页历史，否则「切到本页后历史没被恢复」。流式生成中不打断，避免清掉
        正在输出的气泡。
        """
        self._unconsumed_hint_shown = False
        self._refresh_task_tray()
        self._refresh_usage()
        current_key = self._service.current_session_key()
        if current_key != self._replayed_session_key and not getattr(self, "_busy", False):
            self._chat.clear()
            self._replay_history()

    def _on_task_cancel_requested(self, task_id: str) -> None:
        """行内取消调度任务（S7-5 → cancel_scheduled_task）。"""
        if not task_id:
            return
        dispatcher = self._service.dispatcher
        if dispatcher is None:
            self._chat.add_system_message("The action system is unavailable; the task cannot be cancelled.")
            return
        try:
            dispatcher.dispatch("cancel_scheduled_task", {"task_id": task_id})
        except Exception:
            logger.error("取消调度任务失败：%s", task_id, exc_info=True)
            self._chat.add_system_message("Failed to cancel the task. Check the logs for details.")
        finally:
            self._refresh_task_tray()

    def _on_task_view_requested(self, task_id: str) -> None:
        """行内查看异步任务结果（S7-5 → get_task_result）。"""
        if not task_id:
            return
        dispatcher = self._service.dispatcher
        if dispatcher is None:
            self._chat.add_system_message("The action system is unavailable; the result cannot be loaded.")
            return
        try:
            outcome = dispatcher.dispatch("get_task_result", {"task_id": task_id})
            data = getattr(outcome, "data", None) or {}
            status = data.get("status", "")
            self._chat.add_task_card(
                task_id, status, f"Task {task_id}: {status or 'Result'}"
            )
        except Exception:
            logger.error("查看任务结果失败：%s", task_id, exc_info=True)
            self._chat.add_system_message("Failed to load the task result. Check the logs for details.")
        finally:
            self._refresh_task_tray()

    def _on_task_stop_requested(self, task_id: str) -> None:
        """行内停止进行中的后台测试任务（问题2 → stop_test_sequence）。"""
        if not task_id:
            return
        dispatcher = self._service.dispatcher
        if dispatcher is None:
            self._chat.add_system_message("The action system is unavailable; the task cannot be stopped.")
            return
        try:
            outcome = dispatcher.dispatch("stop_test_sequence", {})
            data = getattr(outcome, "data", None) or {}
            self._chat.add_system_message(data.get("_message") or "Stop request sent.")
        except Exception:
            logger.error("停止后台测试任务失败：%s", task_id, exc_info=True)
            self._chat.add_system_message("Failed to stop the task. Check the logs for details.")
        finally:
            self._refresh_task_tray()

    def _on_task_resumed(self, info: dict) -> None:
        """任务完成并已发起自动续跑（S8-1 / S8-3）。"""
        task_id = (info or {}).get("task_id", "")
        kind = (info or {}).get("kind", "") or "task"
        title = (info or {}).get("title", "")
        text = f"Background {kind} completed: {title}".strip().rstrip(":")
        self._chat.add_task_card(task_id, "done", text, auto_resume=True)
        self._refresh_task_tray()

    def _on_task_resume_skipped(self, info: dict) -> None:
        """任务完成但未自动续跑（S8-4 降级提示）。"""
        info = info or {}
        task_id = info.get("task_id", "")
        kind = info.get("kind", "") or "task"
        reason = info.get("reason", "")
        reason_text = {
            "already_resumed": "already resumed",
            "session_mismatch": "belongs to another session",
            "unavailable": "action system unavailable",
            "busy": "busy; open the task tray to view it",
        }.get(reason, reason or "not resumed")
        text = f"Background {kind} completed ({reason_text}). Open the task tray to view the result."
        self._chat.add_task_card(task_id, "done", text)
        self._refresh_task_tray()

    def _on_stream_started(self) -> None:
        self._chat.begin_stream_message()

    def _on_stream_delta(self, chunk: str) -> None:
        self._chat.append_stream_delta(chunk)

    def _on_stream_finished(self, content: str) -> None:
        self._record("assistant", text=content or "")
        self._last_assistant_text = content or ""
        self._chat.end_stream_message(content)

    def _on_generation_cancelled(self) -> None:
        """用户停止生成：收尾未完成的流式气泡并提示已停止（问题3）。"""
        self._chat.discard_stream_message()
        self._chat.add_system_message("Generation stopped.")

    def confirm_action(self, spec, arguments: dict, reason: str = "") -> "ConfirmResult":
        """供 ActionDispatcher 注入的确认回调：在聊天内嵌入确认卡片。

        指令 / shell 类需确认动作（high/critical）走此回调，故卡片仅在
        真正需要确认时出现；其余动作不会插入卡片。回调对 dispatcher 保持
        同步语义：用局部 QEventLoop 阻塞直到用户在卡片上做出选择。

        返回 ConfirmResult：
          - 运行        -> confirmed=True；
          - 添加到白名单 -> confirmed=True + remember_resident=True（仅 high）；
          - 拒绝        -> confirmed=False。
        """
        from core.ai.actions.dispatcher import ConfirmResult

        description = spec.description or ""
        if reason:
            description = f"{description}\n{reason}".strip()

        self._record(
            "confirm_prompt",
            name=spec.name,
            risk_level=spec.risk_level,
            arguments=arguments,
            reason=reason,
        )

        # apply_test_config_draft：draft_id 句柄本身不可读，确认前把草案内容摘要
        # 并入卡片参数区，用户点击「运行」前能看到将落地什么。
        card_args = arguments
        if spec.name == "apply_test_config_draft":
            preview = self._draft_preview_text(str(arguments.get("draft_id", "")))
            if preview:
                card_args = dict(arguments)
                card_args["draft_preview"] = preview

        card = self._chat.add_action_confirm(
            action_name=spec.name,
            description=description,
            risk_level=spec.risk_level,
            arguments=card_args,
        )

        loop = QEventLoop(self)
        result = ConfirmResult(confirmed=False)

        def _finish(outcome: ConfirmResult, status_text: str) -> None:
            self._record(
                "confirm_decision",
                name=spec.name,
                confirmed=outcome.confirmed,
                remember_session=outcome.remember_session,
                remember_resident=outcome.remember_resident,
                status_text=status_text,
            )
            result.confirmed = outcome.confirmed
            result.remember_session = outcome.remember_session
            result.remember_resident = outcome.remember_resident
            card.finalize(status_text)
            if loop.isRunning():
                loop.quit()

        card.run_clicked.connect(
            lambda: _finish(ConfirmResult(confirmed=True), "Run selected")
        )
        card.reject_clicked.connect(
            lambda: _finish(ConfirmResult(confirmed=False), "Execution rejected")
        )
        card.allow_session_clicked.connect(
            lambda: _finish(
                ConfirmResult(confirmed=True, remember_session=True),
                "Auto-approved for this session and run",
            )
        )
        card.allow_clicked.connect(
            lambda: _finish(
                ConfirmResult(confirmed=True, remember_resident=True),
                "Added to the allowlist and run",
            )
        )

        loop.exec()
        return result

    def _draft_preview_text(self, draft_id: str) -> str:
        """把 apply_test_config_draft 目标草案摘要为确认卡片可读文本（找不到返回空）。"""
        if not draft_id:
            return ""
        try:
            entry = self._service.draft_registry.get(draft_id)
        except Exception:  # noqa: BLE001 - 预览失败不阻断确认流程
            logger.error("读取草案预览失败", exc_info=True)
            return ""
        if entry is None:
            return ""
        payload = entry.get("payload")
        kind = entry.get("kind", "")
        title = entry.get("title", "") or ""
        lines: list[str] = []
        if title:
            lines.append(f"Draft: {title}")
        if kind == "script_draft":
            sequence = getattr(payload, "sequence", None)
            if not isinstance(sequence, list):
                sequence = []
            lines.append(
                f"Sequence draft: {len(sequence)} top-level nodes; "
                "applying replaces the current canvas."
            )
            current_nodes = self._current_sequence_for_preview()
            if current_nodes:
                diff = diff_sequences(current_nodes, sequence)
                lines.append(format_sequence_diff(diff, max_lines=40))
            else:
                if current_nodes is not None:
                    lines.append("New sequence: current canvas is empty.")
                self._summarize_draft_nodes(sequence, lines, depth=1, budget=[40])
        elif kind == "config_draft":
            items = getattr(payload, "payload", None)
            if isinstance(items, dict) and items:
                lines.extend(self._config_preview_lines(items))
        else:
            lines.append(f"Draft type: {kind or 'Unknown'}")
        return "\n".join(lines)

    def _current_sequence_for_preview(self) -> list[dict] | None:
        getter = self._sequence_data_getter
        if not callable(getter):
            return None
        try:
            data = getter()
        except Exception:  # noqa: BLE001 - 快照失败时回退节点树预览
            logger.error("读取画布序列差异预览失败", exc_info=True)
            return None
        if isinstance(data, dict):
            sequence = data.get("sequence")
            return sequence if isinstance(sequence, list) else None
        return data if isinstance(data, list) else None

    def _current_config_for_preview(self) -> dict | None:
        getter = self._test_config_getter
        if not callable(getter):
            return None
        try:
            data = getter()
        except Exception:  # noqa: BLE001 - 快照失败时回退目标值预览
            logger.error("读取配置差异预览失败", exc_info=True)
            return None
        return data if isinstance(data, dict) else None

    def _config_preview_lines(self, items: dict) -> list[str]:
        current = self._current_config_for_preview()
        if current is None:
            lines = ["Configuration draft: current snapshot unavailable; target values shown."]
            lines.extend(f"  {key} = {value}" for key, value in list(items.items())[:30])
            return lines

        missing = object()
        changes = [
            (key, current.get(key, missing), value)
            for key, value in items.items()
            if key not in current or current[key] != value
        ]
        lines = ["Configuration draft: changed fields only."]
        if not changes:
            lines.append("  No configuration changes.")
            return lines
        for key, old_value, new_value in changes[:30]:
            old_text = "(missing)" if old_value is missing else repr(old_value)
            lines.append(f"  {key}: {old_text} -> {new_value!r}")
        if len(changes) > 30:
            lines.append(f"  ... {len(changes) - 30} more changed fields")
        return lines

    @staticmethod
    def _summarize_draft_nodes(nodes: list, lines: list, depth: int, budget: list) -> None:
        """草案节点树摘要（缩进列表，超出预算截断）。"""
        for item in nodes:
            if budget[0] <= 0:
                lines.append("  ... (truncated)")
                return
            if not isinstance(item, dict):
                continue
            budget[0] -= 1
            node_type = str(item.get("node_type", "?"))
            params = item.get("params")
            param_text = ""
            if isinstance(params, dict) and params:
                pairs = ", ".join(f"{k}={v}" for k, v in list(params.items())[:6])
                param_text = f" ({pairs})"
            lines.append(f"{'  ' * depth}- {node_type}{param_text}")
            children = item.get("children")
            if isinstance(children, list) and children:
                AIAssistPanel._summarize_draft_nodes(children, lines, depth + 1, budget)

    def _on_action_result(self, outcome) -> None:
        if outcome is None:
            return
        status = getattr(outcome, "status", "")
        name = getattr(outcome, "name", "")
        message = getattr(outcome, "message", "")
        auto_approved = getattr(outcome, "auto_approved", False)
        self._record(
            "action_result",
            name=name,
            status=status,
            auto_approved=bool(auto_approved),
            risk_level=getattr(outcome, "risk_level", ""),
            message=message,
            result=getattr(outcome, "result", {}),
        )
        if status == "executed" and auto_approved:
            prefix = "Auto-executed via allowlist"
        else:
            prefix = {
                "executed": "Executed",
                "denied": "Denied",
                "cancelled": "Cancelled",
                "failed": "Execution failed",
            }.get(status, status)
        text = f"{prefix} action [{name}]"
        if message:
            text += f": {message}"
        self._chat.add_system_message(text)

    @staticmethod
    def _extract_pdf_text(path: str) -> str:
        from pypdf import PdfReader

        pages = []
        for page_number, page in enumerate(PdfReader(path).pages, start=1):
            text = (page.extract_text() or "").strip()
            if text:
                pages.append(f"[Page {page_number}]\n{text}")
        return "\n\n".join(pages)

    @staticmethod
    def _read_attachment(path: str) -> dict:
        suffix = os.path.splitext(path)[1].lower()
        name = os.path.basename(path)
        if suffix not in _ATTACHMENT_SUFFIXES:
            raise _AttachmentError(
                f"Unsupported attachment type: {name}. "
                "Only TXT, MD, and text-based PDF files are supported."
            )
        size = os.path.getsize(path)
        if size > _MAX_ATTACHMENT_BYTES:
            raise _AttachmentError(
                f"Attachment skipped: {name} exceeds the 10 MiB limit."
            )
        if suffix == ".pdf":
            content = AIAssistPanel._extract_pdf_text(path)
            if not content:
                raise _AttachmentError(
                    f"No extractable text found in PDF: {name}. "
                    "Scanned PDFs are not supported."
                )
        else:
            with open(path, "rb") as file:
                raw = file.read(_MAX_ATTACHMENT_BYTES + 1)
            if len(raw) > _MAX_ATTACHMENT_BYTES:
                raise _AttachmentError(
                    f"Attachment skipped: {name} exceeds the 10 MiB limit."
                )
            try:
                content = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                content = raw.decode("gb18030")
        content = content.replace("\r\n", "\n").replace("\r", "\n")
        if suffix == ".pdf" and len(content.encode("utf-8")) > _MAX_PDF_TEXT_BYTES:
            raise _AttachmentError(
                f"Attachment skipped: {name}; "
                "extracted text exceeds the 500 KiB limit."
            )
        return {
            "path": path,
            "name": name,
            "suffix": suffix,
            "size": size,
            "content": content,
        }

    def _on_attach_clicked(self) -> None:
        if self._attachment_thread is not None:
            self._chat.add_system_message("Attachments are still being read, please wait.")
            return
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Add Attachments",
            "",
            "Text and Documents (*.txt *.md *.pdf);;Text (*.txt);;"
            "Markdown (*.md);;PDF (*.pdf)",
        )
        if not paths:
            return
        self._attach_btn.setEnabled(False)
        self._send_btn.setEnabled(False)
        self._chat.add_system_message(
            f"Reading {len(paths)} attachment(s) in the background…"
        )
        self._attachment_thread = QThread()
        self._attachment_worker = _AttachmentWorker(paths)
        self._attachment_worker.moveToThread(self._attachment_thread)
        self._attachment_thread.started.connect(self._attachment_worker.run)
        self._attachment_worker.finished.connect(self._on_attachments_loaded)
        self._attachment_worker.finished.connect(
            self._attachment_thread.quit, Qt.DirectConnection
        )
        self._attachment_thread.finished.connect(self._cleanup_attachment_thread)
        self._attachment_thread.start()

    def _on_attachments_loaded(self, results: list[dict]) -> None:
        added = 0
        for result in results:
            if result.get("error"):
                self._chat.add_system_message(result["error"])
                continue
            path = result["path"]
            key = os.path.normcase(os.path.abspath(path))
            if any(item["key"] == key for item in self._attachments):
                continue
            chip = self._make_attachment_chip(
                key,
                result["name"],
                path,
                result["suffix"],
                result["size"],
            )
            self._attachments.append(
                {
                    "key": key,
                    "name": result["name"],
                    "content": result["content"],
                    "chip": chip,
                }
            )
            self._attachments_layout.addWidget(chip)
            added += 1
        if added:
            self._attachments_area.setVisible(True)
            self._chat.add_system_message(
                f"Attached {added} file(s); they will be sent with the next message."
            )
            self._input.setFocus()

    def _cleanup_attachment_thread(self) -> None:
        thread = self._attachment_thread
        worker = self._attachment_worker
        self._attachment_thread = None
        self._attachment_worker = None
        if thread is not None:
            # 保留 worker 引用并延后回收，避免双向线程析构互等 GIL。
            QTimer.singleShot(
                50, self, lambda t=thread, w=worker: t.deleteLater()
            )
        self._attach_btn.setEnabled(not self._busy)
        self._send_btn.setEnabled(True)

    def _make_attachment_chip(
        self, key: str, name: str, path: str, suffix: str, size: int
    ) -> QFrame:
        kind = suffix.removeprefix(".").lower()
        chip = QFrame()
        chip.setObjectName("aiAttachmentChip")
        chip.setToolTip(path)
        layout = QHBoxLayout(chip)
        layout.setContentsMargins(8, 6, 6, 6)
        layout.setSpacing(8)

        icon_wrap = QLabel()
        icon_wrap.setObjectName("aiAttachmentIconWrap")
        icon_wrap.setProperty("kind", kind)
        icon_wrap.setFixedSize(30, 30)
        icon_wrap.setAlignment(Qt.AlignCenter)
        icon_color = {"pdf": "#f87171", "md": "#2dd4bf"}.get(kind, "#2dd4bf")
        if os.path.isfile(_ATTACHMENT_FILE_ICON):
            icon_wrap.setPixmap(
                tinted_svg_pixmap(_ATTACHMENT_FILE_ICON, icon_color, 16)
            )
        layout.addWidget(icon_wrap, 0, Qt.AlignVCenter)

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(1)
        label = _AttachmentNameLabel(name)
        label.setObjectName("aiAttachmentName")
        label.setToolTip(path)
        text_layout.addWidget(label)
        meta = QLabel(f"{kind.upper()} · {self._format_attachment_size(size)}")
        meta.setObjectName("aiAttachmentMeta")
        text_layout.addWidget(meta)
        layout.addLayout(text_layout, 1)

        remove_btn = QPushButton()
        remove_btn.setObjectName("aiAttachmentRemove")
        remove_btn.setCursor(QCursor(Qt.PointingHandCursor))
        remove_btn.setToolTip("Remove attachment")
        if os.path.isfile(_CLOSE_ICON):
            remove_btn.setIcon(tinted_svg_icon(_CLOSE_ICON, "#64748b", 10))
            remove_btn.setIconSize(QSize(10, 10))
        remove_btn.clicked.connect(
            lambda _=False, attachment_key=key: self._remove_attachment(attachment_key)
        )
        layout.addWidget(remove_btn, 0, Qt.AlignTop)
        return chip

    @staticmethod
    def _format_attachment_size(size: int) -> str:
        if size >= 1024 * 1024:
            return f"{size / (1024 * 1024):.1f} MB"
        if size >= 1024:
            return f"{size / 1024:.1f} KB"
        return f"{size} B"

    def _remove_attachment(self, key: str) -> None:
        for index, item in enumerate(self._attachments):
            if item["key"] != key:
                continue
            chip = item["chip"]
            self._attachments_layout.removeWidget(chip)
            chip.deleteLater()
            del self._attachments[index]
            break
        self._attachments_area.setVisible(bool(self._attachments))
        self._input.setFocus()

    def _clear_attachments(self) -> None:
        self._attachments.clear()
        while self._attachments_layout.count():
            item = self._attachments_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._attachments_area.setVisible(False)

    def _take_pending_context(self) -> tuple[str, str, str, list[str]]:
        picked = self._take_picked_context()
        attachment_context = "\n\n".join(
            f"[Attachment: {item['name']}]\n{item['content']}"
            for item in self._attachments
        )
        names = [item["name"] for item in self._attachments]
        self._clear_attachments()
        combined = "\n\n".join(
            part for part in (picked, attachment_context) if part
        )
        return picked, attachment_context, combined, names

    def attach_picked_context(self, label: str, content: str) -> None:
        """元素拾取器注入：把页面拾取到的内容挂为下一次发送的附带上下文。

        多次拾取累加；面板自动展开并提示用户已附加。下一次 send 时随
        extra_context 一并发出并清空。
        """
        content = (content or "").strip()
        if not content:
            return
        block = f"[Picked page content: {label}]\n{content}"
        if self._pending_picked_context:
            self._pending_picked_context += "\n\n" + block
        else:
            self._pending_picked_context = block
        self.request_open.emit()
        self._input.setFocus()
        self._chat.add_system_message(
            f"Attached page content '{label}' to the next AI message."
        )

    def _take_picked_context(self) -> str:
        ctx = self._pending_picked_context
        self._pending_picked_context = ""
        return ctx

    def set_config_apply_callback(self, callback) -> None:
        """注入测试配置草案 apply 回调：callback(ConfigDraft) -> (ok, message)。"""
        self._config_apply_cb = callback

    def set_script_apply_callback(self, callback) -> None:
        """注入测试脚本草案 apply 回调：callback(nodes) -> (ok, message)。"""
        self._script_apply_cb = callback

    def set_draft_preview_getters(self, sequence_data_getter=None, test_config_getter=None) -> None:
        """注入确认预览所需的实时画布序列与配置快照回调。"""
        self._sequence_data_getter = sequence_data_getter
        self._test_config_getter = test_config_getter

    def _record(self, kind: str, **fields) -> None:
        """记录一条会话流水，用于导出调试信息。"""
        entry = {"ts": datetime.now().isoformat(timespec="seconds"), "kind": kind}
        entry.update(fields)
        self._transcript.append(entry)

    def _record_injected_context(
        self,
        *,
        digest=None,
        picked: str = "",
        attachments: str = "",
        scope: str = "",
        waveform_guard: str = "",
    ) -> None:
        """记录本轮随用户提问一起喂给模型的注入上下文（数据是如何传递的）。

        让导出流水能看清「解读 Datalog」这类问题里，波形摘要 / 拾取内容 /
        无波形守卫等数据块是如何随消息传给 AI 的，而不只是看到用户的一句话。
        """
        blocks: list[dict] = []
        if digest is not None:
            try:
                from core.ai.prompt_manager import format_waveform_digest

                waveform_text = format_waveform_digest(digest)
            except Exception:
                logger.error("格式化波形摘要用于流水记录失败", exc_info=True)
                waveform_text = ""
            if waveform_text:
                blocks.append({"source": "波形数据摘要", "text": waveform_text})
        if waveform_guard:
            blocks.append({"source": "无波形守卫", "text": waveform_guard})
        if picked:
            blocks.append({"source": "页面拾取内容", "text": picked})
        if attachments:
            blocks.append({"source": "附件内容", "text": attachments})
        if not blocks:
            return
        self._record("context", scope=scope or "", blocks=blocks)

    def _on_action_requested(self, payload) -> None:
        if not isinstance(payload, dict):
            return
        self._record(
            "action_requested",
            name=payload.get("name", ""),
            arguments=payload.get("arguments", {}),
        )

    def _on_export_clicked(self) -> None:
        default_name = (
            "ai_session_"
            + datetime.now().strftime("%Y%m%d_%H%M%S")
            + ".md"
        )
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Session (Debug Info)",
            default_name,
            "Markdown (*.md)",
        )
        if not path:
            return
        try:
            content = self._build_export_markdown()
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
        except Exception:
            logger.error("导出会话失败: %s", path, exc_info=True)
            self._chat.add_system_message("Failed to export session, please check the logs.")
            return
        self._chat.add_system_message(f"Session debug info exported: {path}")

    def _build_export_markdown(self) -> str:
        return build_export_markdown(
            self._service,
            self._transcript,
            self._session_started_at,
            self._model_combo.currentData(),
        )

    def _on_send_clicked(self) -> None:
        # 生成中：发送键即“停止”，中断本次 AI 生成（问题3）。
        if getattr(self, "_busy", False):
            self._service.cancel()
            return
        if self._attachment_thread is not None:
            self._chat.add_system_message("Attachments are still being read, please wait.")
            return
        text = self._input.toPlainText().strip()
        if not text and not self._attachments:
            return
        if not text:
            text = "Please analyze the attached file(s)."
        self._input.clear()
        if self._waveform_provider_cb is not None and _should_auto_attach_waveform(text):
            self._start_digest_send(text, via_button=False)
            return
        picked, attachments, extra_context, names = self._take_pending_context()
        self._record("user", text=text, attachments=names)
        self._last_user_text = text
        self._chat.add_user_message(text, attachment_names=names)
        self._record_injected_context(picked=picked, attachments=attachments)
        self._service.send(text, extra_context=extra_context)

    def _on_analyze_clicked(self) -> None:
        level = self._level_combo.currentText()
        max_lines = min(self._lines_spin.value(), _MAX_LINES_CAP)
        self._record(
            "user", text=f"[Analyze Logs] level≥{level}, ≤{max_lines} lines per type"
        )
        self._chat.add_user_message(
            f"Analyze recent logs (level≥{level}, ≤{max_lines} lines per type)"
        )
        options = ContextOptions(
            max_app_lines=max_lines,
            max_exec_lines=max_lines,
            max_rx_lines=max_lines,
            min_level=level,
            enable_masking=self._service.settings.enable_log_masking,
        )
        self._service.analyze_logs(options)

    def _on_draft_clicked(self) -> None:
        text = self._input.toPlainText().strip()
        if not text:
            self._chat.add_system_message("Please describe the test config or script to generate in the input box first.")
            return
        kind = SCRIPT_DRAFT if self._script_apply_cb is not None else CONFIG_DRAFT
        label = "Test Script" if kind == SCRIPT_DRAFT else "Test Config"
        self._record("user", text=f"[Generate {label} Draft] {text}")
        self._chat.add_user_message(f"Generate {label} draft: {text}")
        self._input.clear()
        self._service.generate_draft(kind, text)

    def _on_draft_ready(self, parsed: ParsedResponse) -> None:
        if parsed is None:
            return
        if not parsed.ok or parsed.payload is None:
            errors = "; ".join(parsed.errors) if parsed.errors else "Draft parsing failed"
            self._chat.add_system_message(f"Draft cannot be parsed: {errors}")
            if parsed.message:
                self._chat.add_ai_message(parsed.message)
            return
        if parsed.kind == SCRIPT_DRAFT:
            self._show_script_preview(parsed.payload)
        elif parsed.kind == CONFIG_DRAFT:
            self._show_config_preview(parsed.payload)
        else:
            self._chat.add_ai_message(parsed.message or parsed.raw)

    def _show_config_preview(self, draft) -> None:
        if self._config_apply_cb is None:
            self._chat.add_system_message("The current page does not support applying config drafts.")
            return
        from ui.ai.config_preview import ConfigPreviewDialog

        dialog = ConfigPreviewDialog(draft, self._config_apply_cb, parent=self)
        if dialog.exec():
            self._chat.add_system_message("Test config draft applied.")

    def _show_script_preview(self, draft) -> None:
        if self._script_apply_cb is None:
            self._chat.add_system_message("The current page does not support applying script drafts (switch to the Orchestrator page).")
            return
        from ui.ai.script_preview import ScriptPreviewDialog

        dialog = ScriptPreviewDialog(draft, self._script_apply_cb, parent=self)
        if dialog.exec():
            self._chat.add_system_message("Test script draft applied to the canvas.")

    def _on_response(self, content: str) -> None:
        self._record("assistant", text=content or "")
        self._last_assistant_text = content or ""
        self._chat.add_ai_message(content)

    def _on_feedback(self, msg_id: str, rating: str) -> None:
        """👍/👎 反馈：转发给 service 采集（隐私开关关闭时静默）。"""
        try:
            self._service.record_feedback(msg_id, rating)
        except Exception:
            logger.error("提交反馈失败", exc_info=True)
        self._chat.add_system_message(
            "Thanks for the feedback." if rating == "up" else "Recorded, thanks for the feedback."
        )

    def _on_curate_requested(self, kind: str, _payload: str) -> None:
        """对话气泡⋯菜单：把当前这轮沉淀为对应资产（草稿生成走后台线程）。"""
        if not (self._last_user_text or self._last_assistant_text):
            self._chat.add_system_message("No conversation content available to curate.")
            return
        turn = {
            "user": self._last_user_text,
            "assistant": self._last_assistant_text,
            "page_key": self._service.current_page_key() or "",
        }
        if kind.startswith("kk_"):
            self._chat.add_system_message("Generating KK Lab memory draft…")
            self._start_kk_lab_curate(kind, turn)
            return
        self._chat.add_system_message("Generating curation draft…")
        self._start_curate(kind, turn)

    def _on_manage_memory_requested(self) -> None:
        """Phase 3：打开 KK Lab AI 记忆管理对话框。"""
        from ui.ai.kk_lab_memory_dialog import KKLabMemoryManagerDialog
        from core.ai import kk_lab_memory

        page_key = self._service.current_page_key() or ""
        if not kk_lab_memory.is_valid_page_key(page_key):
            self._chat.add_system_message(
                f"Page key '{page_key}' is not allowed; page memory cannot be opened."
            )
            return
        dialog = KKLabMemoryManagerDialog(page_key, parent=self)
        dialog.exec()
        self.refresh_quick_actions()

    def _start_curate(self, kind: str, turn: dict) -> None:
        from PySide6.QtCore import QObject, QThread, Signal

        from core.ai.curator import Curator

        settings = self._service.settings

        class _DraftWorker(QObject):
            done = Signal(dict)
            failed = Signal(str)

            def run(self) -> None:
                try:
                    draft = Curator(settings).make_draft(turn, kind)
                    self.done.emit(draft or {})
                except Exception as exc:  # noqa: BLE001
                    self.failed.emit(str(exc))

        thread = QThread(self)
        worker = _DraftWorker()
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.done.connect(lambda d: self._on_draft_made(kind, turn, d))
        worker.failed.connect(
            lambda m: self._chat.add_system_message(f"Draft generation failed: {m}")
        )
        worker.done.connect(thread.quit)
        worker.failed.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        self._curate_thread = thread
        self._curate_worker = worker
        thread.start()

    def _on_draft_made(self, kind: str, turn: dict, draft: dict) -> None:
        from ui.ai.curate_dialog import CurateDialog
        from core.ai.curator import Curator

        if not draft:
            self._chat.add_system_message("Draft is empty, curation cancelled.")
            return
        dialog = CurateDialog(kind, draft, parent=self)
        if not dialog.exec():
            self._chat.add_system_message("Curation cancelled.")
            return
        final_draft = dialog.result_draft()
        curator = Curator(self._service.settings)
        ok = {
            "nudge": curator.as_nudge,
            "quick_action": curator.as_quick_action,
            "project_rule": curator.as_project_rule,
            "eval_case": curator.as_eval_case,
        }.get(kind, lambda _d: False)(final_draft)
        if ok:
            self._chat.add_system_message("Curated and applied immediately.")
            self.refresh_quick_actions()
            if self._service.settings.telemetry_enabled:
                self._service._record_telemetry(
                    "curated", {"kind": kind, "src": final_draft.get("_src", "")}
                )
        else:
            self._chat.add_system_message("Failed to write curation, please check the logs.")

    def _start_kk_lab_curate(self, kind: str, turn: dict) -> None:
        """KK Lab AI 记忆草稿生成（后台线程，AI 优先/规则兜底）。"""
        from PySide6.QtCore import QObject, QThread, Signal

        from core.ai.kk_lab_memory import KKLabMemoryCurator

        settings = self._service.settings

        class _KKDraftWorker(QObject):
            done = Signal(dict)
            failed = Signal(str)

            def run(self) -> None:
                try:
                    draft = KKLabMemoryCurator(settings).make_draft(turn, kind)
                    self.done.emit(draft or {})
                except Exception as exc:  # noqa: BLE001
                    self.failed.emit(str(exc))

        thread = QThread(self)
        worker = _KKDraftWorker()
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.done.connect(lambda d: self._on_kk_lab_draft_made(kind, turn, d))
        worker.failed.connect(
            lambda m: self._chat.add_system_message(f"Draft generation failed: {m}")
        )
        worker.done.connect(thread.quit)
        worker.failed.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        self._curate_thread = thread
        self._curate_worker = worker
        thread.start()

    def _on_kk_lab_draft_made(self, kind: str, turn: dict, draft: dict) -> None:
        from ui.ai.kk_lab_memory_dialog import KKLabMemoryDialog
        from core.ai import kk_lab_memory

        if not draft:
            self._chat.add_system_message("Draft is empty, curation cancelled.")
            return
        page_key = draft.get("page_key") or ""
        if not kk_lab_memory.is_valid_page_key(page_key):
            self._chat.add_system_message(
                f"Page '{page_key}' is not allowed; this draft cannot be archived to page memory."
            )
            return
        dialog = KKLabMemoryDialog(draft, parent=self)
        if not dialog.exec():
            self._chat.add_system_message("Curation cancelled.")
            return
        final_draft = dialog.result_draft()
        entry_text = kk_lab_memory.render_draft_entry(final_draft)
        target = final_draft.get("target", kk_lab_memory.TARGET_LOCAL)
        file_kind = final_draft.get("file_kind", kk_lab_memory.KIND_LESSONS)
        title = final_draft.get("title", "")
        existing = kk_lab_memory.read_entries(page_key, file_kind)
        dup = kk_lab_memory.find_duplicate(existing, title)
        if dup is not None:
            entry_text = kk_lab_memory.render_entry(
                file_kind, dup.entry_id, title, final_draft.get("fields", [])
            )
        ok, message = kk_lab_memory.append_entry(
            page_key, file_kind, entry_text, target=target
        )
        if ok:
            target_label = "project docs" if target == kk_lab_memory.TARGET_PROJECT else "local private memory"
            self._chat.add_system_message(
                f"Archived to {target_label}: {page_key}/{kk_lab_memory._FILE_NAME[file_kind]} ({title})"
            )
            self.refresh_quick_actions()
            if self._service.settings.telemetry_enabled:
                self._service._record_telemetry(
                    "kk_lab_memory_curated",
                    {"kind": kind, "target": target, "src": final_draft.get("_src", "")},
                )
        else:
            self._chat.add_system_message(f"Failed to write: {message}")

    def _on_analysis(self, result) -> None:
        self._record("analysis", text=str(getattr(result, "summary", "") or result))
        self._chat.add_analysis_message(result)

    def _on_error(self, message: str) -> None:
        self._chat.discard_stream_message()
        self._record("error", text=message)
        self._chat.add_system_message(f"Error: {message}")

    def _on_busy_changed(self, busy: bool) -> None:
        self._busy = busy
        # 生成中发送键变“停止”（保持可点用于中断），其余动作键禁用（问题3）。
        self._send_btn.setEnabled(busy or self._attachment_thread is None)
        self._analyze_btn.setEnabled(not busy)
        self._draft_btn.setEnabled(not busy)
        self._select_btn.setEnabled(not busy)
        self._attach_btn.setEnabled(not busy and self._attachment_thread is None)
        if busy:
            self._waveform_btn.setEnabled(False)
            if getattr(self, "_stop_icon", None) is not None:
                self._send_btn.setIcon(self._stop_icon)
            self._send_btn.setToolTip("Stop generating")
        else:
            if getattr(self, "_send_icon", None) is not None:
                self._send_btn.setIcon(self._send_icon)
            self._send_btn.setToolTip("Send")
            if self._digest_thread is None:
                self._waveform_btn.setEnabled(True)

    def _on_connection_tested(self, ok: bool, message: str) -> None:
        if ok:
            self._chat.add_system_message(f"Connection test: {message}")
        else:
            self._chat.add_system_message(f"Connection test failed: {message}")

    def _open_settings(self) -> None:
        from ui.ai.ai_settings_dialog import AISettingsDialog

        dialog = AISettingsDialog(self._service, parent=self)
        if dialog.exec() == QDialog.Accepted:
            self._populate_models()
