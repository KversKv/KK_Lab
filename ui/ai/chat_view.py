"""Chat message list with incrementally rendered Markdown responses."""
from __future__ import annotations

import html as _html_mod
import math
import os
import re
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QObject, QSize, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextDocument,
)
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from log_config import get_logger
from resource_path import get_resource_base
from ui.ai.markdown_renderer import (
    MarkdownBlock,
    code_block_content,
    parse_markdown_incremental,
    render_block,
    render_inline,
    split_markdown_blocks,
)
from ui.utils.icon_utils import tinted_svg_icon, tinted_svg_pixmap

logger = get_logger(__name__)

_ICONS_DIR = os.path.join(get_resource_base(), "resources", "icons")
_THUMBS_UP_ICON = os.path.join(_ICONS_DIR, "thumbs-up.svg")
_THUMBS_DOWN_ICON = os.path.join(_ICONS_DIR, "thumbs-down.svg")
_MORE_ICON = os.path.join(_ICONS_DIR, "more-horizontal.svg")
_BOT_ICON = os.path.join(get_resource_base(), "resources", "icons_svg", "ai", "ai_panel.svg")
_CHECK_ICON = os.path.join(_ICONS_DIR, "check.svg")
_COPY_ICON = os.path.join(_ICONS_DIR, "copy.svg")
_ATTACHMENT_FILE_ICON = os.path.join(_ICONS_DIR, "file-text.svg")

_BUBBLE_STYLE_USER = """
QLabel#aiBubbleUser {
    background-color: #1a3347;
    color: #f1f5f9;
    border: 1px solid #28526e;
    border-radius: 14px;
    border-top-right-radius: 4px;
    padding: 9px 13px;
    font-size: 13px;
    font-weight: 400;
}
"""

_USER_ATTACHMENT_STYLE = """
QFrame#aiUserAttachment {
    background-color: #161b24;
    border: 1px solid #273042;
    border-radius: 10px;
}
QLabel#aiUserAttachmentIcon { background: transparent; border: none; }
QLabel#aiUserAttachmentName {
    background: transparent;
    border: none;
    color: #e6edf7;
    font-size: 12px;
    font-weight: 500;
}
QLabel#aiUserAttachmentMeta {
    background: transparent;
    border: none;
    color: #8b9ab2;
    font-size: 10px;
}
"""

_BUBBLE_STYLE_AI = """
QTextBrowser#aiBubbleAI {
    background-color: transparent;
    color: #cbd5e1;
    border: none;
    padding: 0px;
    font-size: 13px;
    font-weight: 400;
}
"""

_AI_HEADER_STYLE = """
QLabel#aiAvatar {
    background-color: #16242a;
    border: 1px solid #22424a;
    border-radius: 6px;
}
QLabel#aiName {
    background: transparent;
    color: #94a3b8;
    font-size: 12px;
    font-weight: 600;
}
"""

_AI_FOOTER_BTN_STYLE = """
QPushButton#aiFooterBtn {
    min-height: 18px;
    max-height: 18px;
    border: none;
    border-radius: 5px;
    background-color: transparent;
    color: #64748b;
    padding: 2px 6px;
    font-size: 11px;
}
QPushButton#aiFooterBtn:hover {
    background-color: #1e2636;
    color: #e2e8f0;
}
"""

_BUBBLE_STYLE_SYS = """
QLabel#aiBubbleSys {
    background-color: transparent;
    color: #8b9ab2;
    font-size: 12px;
    padding: 0px;
}
QWidget#aiSystemAction {
    background-color: #161b24;
    border: 1px solid #273042;
    border-radius: 8px;
}
"""

_TASK_CARD_STYLE = """
QFrame#aiTaskCard {
    background-color: #161b24;
    border: 1px solid #273042;
    border-radius: 10px;
}
QLabel#aiTaskCardText {
    background: transparent;
    color: #cbd5e1;
    font-size: 11px;
}
QLabel#aiTaskCardBadge {
    background-color: rgba(20, 184, 166, 36);
    color: #2dd4bf;
    border: 1px solid rgba(45, 212, 191, 89);
    border-radius: 7px;
    padding: 1px 7px;
    font-size: 10px;
}
"""

_CODE_FRAME_STYLE = """
QFrame#aiCodeFrame {
    background-color: #0d1017;
    border: 1px solid #273042;
    border-radius: 8px;
}
QFrame#aiCodeHeader {
    background-color: #161b24;
    border: none;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
}
QFrame#aiCodeSeparator { background-color: #273042; border: none; }
QPlainTextEdit#aiCodeText {
    background-color: #0d1017;
    color: #cbd5e1;
    border: none;
    font-family: Consolas, "Courier New", monospace;
    font-size: 11px;
    padding: 0px;
    border-bottom-left-radius: 7px;
    border-bottom-right-radius: 7px;
}
QLabel#aiCodeLang {
    color: #8b9ab2;
    font-size: 10px;
    font-weight: 600;
    font-family: Consolas, "Courier New", monospace;
    background: transparent;
    padding: 0px;
}
QPushButton#aiCopyBtn {
    min-height: 20px;
    max-height: 20px;
    padding: 0px 7px;
    border: 1px solid #273042;
    border-radius: 5px;
    background-color: #161b24;
    color: #94a3b8;
    font-size: 10px;
    font-weight: 600;
}
QPushButton#aiCopyBtn:hover { background-color: #1e2636; color: #e2e8f0; }
QScrollBar:horizontal, QScrollBar:vertical {
    background: transparent;
    width: 6px;
    height: 6px;
    margin: 0px;
}
QScrollBar::handle:horizontal, QScrollBar::handle:vertical {
    background: #2a3345;
    border-radius: 3px;
    min-width: 18px;
    min-height: 18px;
}
QScrollBar::handle:horizontal:hover, QScrollBar::handle:vertical:hover { background: #3e4c66; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0px; height: 0px; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
"""

_SEVERITY_COLORS = {
    "info": "#2dd4bf",
    "low": "#34d399",
    "medium": "#f59e0b",
    "high": "#f87171",
    "critical": "#f87171",
}

_CONFIRM_FRAME_STYLE = """
QFrame#aiConfirmFrame {
    background-color: #161b24;
    border: 1px solid #273042;
    border-radius: 10px;
}
QLabel#aiConfirmTitle {
    color: #f59e0b;
    font-size: 12px;
    font-weight: 700;
    background: transparent;
}
QLabel#aiConfirmDesc { color: #cbd5e1; font-size: 11px; background: transparent; }
QPlainTextEdit#aiConfirmArgs {
    background-color: #0d1017;
    color: #cbd5e1;
    border: 1px solid #273042;
    border-radius: 7px;
    font-family: Consolas, "Courier New", monospace;
    font-size: 11px;
    padding: 0px;
}
QPushButton#aiConfirmRun {
    min-height: 24px; max-height: 24px; padding: 0px 10px;
    border: 1px solid #14b8a6; border-radius: 6px;
    background-color: #14b8a6; color: #062522; font-weight: 600; font-size: 11px;
}
QPushButton#aiConfirmRun:hover { background-color: #2dd4bf; border-color: #2dd4bf; }
QPushButton#aiConfirmRun:disabled { background-color: #1c222e; color: #64748b; border-color: #273042; }
QPushButton#aiConfirmReject {
    min-height: 24px; max-height: 24px; padding: 0px 10px;
    border: 1px solid #6b3540; border-radius: 6px;
    background-color: transparent; color: #f87171; font-weight: 500; font-size: 11px;
}
QPushButton#aiConfirmReject:hover { background-color: #2b1b22; }
QPushButton#aiConfirmReject:disabled { color: #64748b; border-color: #273042; }
QPushButton#aiConfirmSession, QPushButton#aiConfirmAllow {
    min-height: 24px; max-height: 24px; padding: 0px 8px;
    border: 1px solid #273042; border-radius: 6px;
    background-color: #1c222e; color: #aebbd0; font-weight: 500; font-size: 11px;
}
QPushButton#aiConfirmSession:hover, QPushButton#aiConfirmAllow:hover {
    background-color: #1e2636; border-color: #38445c; color: #e2e8f0;
}
QPushButton#aiConfirmSession:disabled, QPushButton#aiConfirmAllow:disabled {
    color: #64748b; border-color: #273042;
}
"""

_RISK_LABELS = {
    "low": "Low Risk",
    "medium": "Medium Risk",
    "high": "High Risk",
    "critical": "Critical Risk",
}

_CHAT_VIEW_RESET_STYLE = """
QScrollArea#aiChatCenter { background-color: #11141a; border: none; }
QScrollArea#aiChatCenter QWidget#qt_scrollarea_viewport,
QScrollArea#aiChatCenter QWidget#qt_scrollarea_hcontainer,
QScrollArea#aiChatCenter QWidget#qt_scrollarea_vcontainer { background: #11141a; }
QFrame { border: none; background: transparent; }
QLabel { border: none; background: transparent; }
QTextBrowser { border: none; }
QPushButton { border: none; }
QMenu { background-color: #161b24; color: #cbd5e1; border: 1px solid #273042; padding: 4px; }
QMenu::item { padding: 5px 12px; border-radius: 4px; }
QMenu::item:selected { background-color: #1e2636; color: #e6edf7; }
QScrollBar:vertical { background: transparent; width: 6px; margin: 0px; }
QScrollBar::handle:vertical { background: #2a3345; border-radius: 3px; min-height: 20px; }
QScrollBar::handle:vertical:hover { background: #3e4c66; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
"""

_MD_DOC_STYLE = "a { color: #2dd4bf; text-decoration: none; }"


def _esc(value) -> str:
    return _html_mod.escape(str(value))


def _html_list(title: str, items) -> str:
    entries = [item for item in (items or []) if str(item).strip()]
    if not entries:
        return ""
    lis = "".join(f"<li>{_esc(item)}</li>" for item in entries)
    return (
        f'<p style="margin:7px 0 2px 0;color:#e6edf7;font-weight:600;">{_esc(title)}</p>'
        f'<ul style="margin:0 0 0 17px;color:#cbd5e1;">{lis}</ul>'
    )


def _dispose_widget(widget: QWidget) -> None:
    widget.hide()
    widget.setParent(None)
    widget.deleteLater()


class _RichTextView(QTextBrowser):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("aiBubbleAI")
        self.setStyleSheet(_BUBBLE_STYLE_AI)
        self.setOpenLinks(False)
        self.setOpenExternalLinks(False)
        self.anchorClicked.connect(self._on_anchor_clicked)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.document().setDocumentMargin(0)
        self.document().setDefaultStyleSheet(_MD_DOC_STYLE)
        self.document().documentLayout().documentSizeChanged.connect(self._fit_height)
        self.viewport().installEventFilter(self)

    def minimumSizeHint(self) -> QSize:
        return QSize(0, self.sizeHint().height())

    def set_rich_html(self, rich_html: str) -> None:
        self.document().setDefaultFont(self.font())
        self.setHtml(rich_html)
        self._fit_height()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit_height()

    def _fit_height(self, *_args) -> None:
        doc = self.document()
        doc.setDefaultFont(self.font())
        width = self.viewport().width()
        if width <= 0:
            width = self._resolve_chat_width()
        if width <= 0:
            QTimer.singleShot(0, self, self._fit_height)
            return
        doc.setTextWidth(max(1, width))
        height = max(20, math.ceil(doc.size().height()) + 4)
        if self.height() != height:
            self.setFixedHeight(height)

    def _resolve_chat_width(self) -> int:
        node = self.parent()
        while node is not None and not isinstance(node, QScrollArea):
            node = node.parent()
        if node is None:
            return 0
        return max(0, node.viewport().width() - 28)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Wheel:
            node = self.parent()
            while node is not None and not isinstance(node, QScrollArea):
                node = node.parent()
            if node is not None:
                delta = event.angleDelta().y()
                if hasattr(node, "_scroll_by_wheel"):
                    node._scroll_by_wheel(delta)
                else:
                    bar = node.verticalScrollBar()
                    bar.setValue(bar.value() - delta)
                return True
        return super().eventFilter(obj, event)

    @staticmethod
    def _on_anchor_clicked(url: QUrl) -> None:
        scheme = (url.scheme() or "").lower()
        if scheme in ("http", "https", "mailto"):
            QDesktopServices.openUrl(url)
        else:
            logger.debug("Ignored unsupported AI message link: %s", url.toString())


class _CodeSyntaxHighlighter(QSyntaxHighlighter):
    _KEYWORDS = {
        "python": (
            "and as assert async await break class continue def del elif else except "
            "finally for from global if import in is lambda nonlocal not or pass raise "
            "return try while with yield True False None self"
        ).split(),
        "json": ["true", "false", "null"],
        "shell": (
            "if then else elif fi for while do done case esac function in select "
            "echo cd export local return set unset"
        ).split(),
        "scpi": [],
    }

    def __init__(self, document, language: str):
        super().__init__(document)
        aliases = {"py": "python", "sh": "shell", "bash": "shell", "zsh": "shell"}
        self._language = aliases.get(language.lower(), language.lower())
        self._keyword_format = self._format("#7dd3fc", bold=True)
        self._number_format = self._format("#c4b5fd")
        self._string_format = self._format("#a7d9b5")
        self._comment_format = self._format("#64748b", italic=True)
        self._scpi_format = self._format("#5eead4", bold=True)

    @staticmethod
    def _format(color: str, *, bold: bool = False, italic: bool = False) -> QTextCharFormat:
        result = QTextCharFormat()
        result.setForeground(QColor(color))
        if bold:
            result.setFontWeight(QFont.DemiBold)
        result.setFontItalic(italic)
        return result

    def highlightBlock(self, text: str) -> None:
        keywords = self._KEYWORDS.get(self._language, [])
        if keywords:
            pattern = r"\b(?:" + "|".join(re.escape(word) for word in keywords) + r")\b"
            for match in re.finditer(pattern, text):
                self.setFormat(match.start(), len(match.group()), self._keyword_format)
        for match in re.finditer(r"(?<![\w.])[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?", text):
            self.setFormat(match.start(), len(match.group()), self._number_format)
        if self._language == "scpi":
            for match in re.finditer(r":[A-Za-z]+|\*[A-Za-z]+", text):
                self.setFormat(match.start(), len(match.group()), self._scpi_format)
        for match in re.finditer(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', text):
            self.setFormat(match.start(), len(match.group()), self._string_format)
        comment_pattern = r"//.*$" if self._language == "json" else r"#.*$"
        match = re.search(comment_pattern, text)
        if match:
            self.setFormat(match.start(), len(match.group()), self._comment_format)


class _CodeBlockFrame(QFrame):
    def __init__(self, language: str, code: str, parent=None):
        super().__init__(parent)
        self.setObjectName("aiCodeFrame")
        self.setStyleSheet(_CODE_FRAME_STYLE)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Maximum)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("aiCodeHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(10, 5, 7, 5)
        header_layout.setSpacing(8)
        language_label = QLabel((language or "code").upper())
        language_label.setObjectName("aiCodeLang")
        header_layout.addWidget(language_label)
        header_layout.addStretch(1)
        self._copy_btn = QPushButton("Copy")
        self._copy_btn.setObjectName("aiCopyBtn")
        self._copy_btn.setCursor(Qt.PointingHandCursor)
        self._copy_btn.setToolTip("Copy code")
        self._copy_btn.setIconSize(QSize(12, 12))
        if os.path.isfile(_COPY_ICON):
            self._copy_btn.setIcon(tinted_svg_icon(_COPY_ICON, "#94a3b8", 12))
        self._copy_btn.clicked.connect(self._copy_code)
        header_layout.addWidget(self._copy_btn)
        layout.addWidget(header)

        separator = QFrame()
        separator.setObjectName("aiCodeSeparator")
        separator.setFixedHeight(1)
        layout.addWidget(separator)

        self._editor = QPlainTextEdit()
        self._editor.setObjectName("aiCodeText")
        self._editor.setReadOnly(True)
        self._editor.setLineWrapMode(QPlainTextEdit.NoWrap)
        self._editor.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._editor.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._editor.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self._editor.setFrameShape(QFrame.NoFrame)
        self._editor.document().setDocumentMargin(6)
        self._highlighter = _CodeSyntaxHighlighter(self._editor.document(), language or "text")
        layout.addWidget(self._editor)
        self.set_code(code)

    def set_code(self, code: str) -> None:
        self._editor.setPlainText(code.rstrip("\n"))
        self._fit_editor_height()

    def _fit_editor_height(self) -> None:
        metrics = QFontMetrics(self._editor.font())
        line_count = max(1, self._editor.document().lineCount())
        margin = self._editor.document().documentMargin()
        height = math.ceil(line_count * metrics.lineSpacing() + 2 * margin + 2)
        self._editor.setFixedHeight(min(320, max(28, height)))

    def _copy_code(self) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self._editor.toPlainText())
        self._copy_btn.setText("Copied")
        if os.path.isfile(_CHECK_ICON):
            self._copy_btn.setIcon(tinted_svg_icon(_CHECK_ICON, "#34d399", 12))
        QTimer.singleShot(1500, self, self._reset_copy)

    def _reset_copy(self) -> None:
        self._copy_btn.setText("Copy")
        if os.path.isfile(_COPY_ICON):
            self._copy_btn.setIcon(tinted_svg_icon(_COPY_ICON, "#94a3b8", 12))


@dataclass(slots=True)
class _BlockEntry:
    kind: str
    raw_text: str
    widget: QWidget


class _MarkdownBubble(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background: transparent;")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(8)
        self._raw_text = ""
        self._md_views: list[_RichTextView] = []
        self._committed_blocks: list[_BlockEntry] = []
        self._tail_entry: _BlockEntry | None = None
        self._committed_offset = 0

    @property
    def _stream_view(self) -> _RichTextView | None:
        if self._tail_entry is not None and isinstance(self._tail_entry.widget, _RichTextView):
            return self._tail_entry.widget
        return None

    def start_stream(self) -> None:
        self._clear_blocks()
        self._raw_text = ""
        self._tail_entry = self._create_entry(MarkdownBlock("md", ""), streaming=True)
        self._layout.addWidget(self._tail_entry.widget)

    def set_markdown(self, text: str) -> None:
        self._clear_blocks()
        self._raw_text = text or ""
        for block in split_markdown_blocks(self._raw_text):
            entry = self._create_entry(block)
            self._committed_blocks.append(entry)
            self._layout.addWidget(entry.widget)
        self._committed_offset = len(self._raw_text)

    def set_stream_text(self, text: str) -> None:
        self.update_stream(text)

    def update_stream(self, text: str) -> None:
        self._raw_text = text or ""
        parsed = parse_markdown_incremental(self._raw_text, self._committed_offset)
        self._apply_parsed(parsed, streaming=True)

    def finish_stream(self) -> None:
        parsed = parse_markdown_incremental(
            self._raw_text, self._committed_offset, final=True
        )
        self._apply_parsed(parsed, streaming=False)
        self._committed_offset = len(self._raw_text)

    def _apply_parsed(self, parsed, *, streaming: bool) -> None:
        active = self._tail_entry
        self._tail_entry = None
        for block in parsed.completed:
            if active is not None and active.kind == block.kind:
                self._update_entry(active, block, streaming=False)
                self._committed_blocks.append(active)
                active = None
            else:
                if active is not None:
                    self._remove_entry(active)
                    active = None
                entry = self._create_entry(block)
                self._committed_blocks.append(entry)
                self._layout.addWidget(entry.widget)
        if parsed.tail is not None:
            tail = parsed.tail
            if active is not None and active.kind == tail.kind:
                self._update_entry(active, tail, streaming=streaming)
                self._tail_entry = active
                active = None
            else:
                self._tail_entry = self._create_entry(tail, streaming=streaming)
                self._layout.addWidget(self._tail_entry.widget)
        if active is not None:
            self._remove_entry(active)
        self._committed_offset = parsed.offset

    def _create_entry(self, block: MarkdownBlock, *, streaming: bool = False) -> _BlockEntry:
        if block.kind == "code":
            language, code = code_block_content(block.raw)
            widget: QWidget = _CodeBlockFrame(language or block.language, code)
        else:
            view = _RichTextView()
            view.set_rich_html(render_block(block, streaming=streaming))
            self._md_views.append(view)
            widget = view
        return _BlockEntry(block.kind, block.raw, widget)

    def _update_entry(self, entry: _BlockEntry, block: MarkdownBlock, *, streaming: bool) -> None:
        entry.raw_text = block.raw
        if isinstance(entry.widget, _CodeBlockFrame):
            _language, code = code_block_content(block.raw)
            entry.widget.set_code(code)
        elif isinstance(entry.widget, _RichTextView):
            entry.widget.set_rich_html(render_block(block, streaming=streaming))

    def _remove_entry(self, entry: _BlockEntry) -> None:
        self._layout.removeWidget(entry.widget)
        if isinstance(entry.widget, _RichTextView) and entry.widget in self._md_views:
            self._md_views.remove(entry.widget)
        _dispose_widget(entry.widget)

    def _clear_blocks(self) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                _dispose_widget(widget)
        self._md_views = []
        self._committed_blocks = []
        self._tail_entry = None
        self._committed_offset = 0


class _UserBubbleLabel(QLabel):
    _HORIZONTAL_DECORATION = 28
    _MAX_WIDGET_DIM = 16777215

    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self._last_fit_key: tuple[int, str] | None = None
        self.setObjectName("aiBubbleUser")
        self.setWordWrap(True)
        self.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.setStyleSheet(_BUBBLE_STYLE_USER)

    def set_available_width(self, available_width: int) -> None:
        self.ensurePolished()
        fit_key = (available_width, self.font().key())
        if fit_key == self._last_fit_key:
            return
        self.setMinimumSize(0, 0)
        self.setMaximumSize(self._MAX_WIDGET_DIM, self._MAX_WIDGET_DIM)
        max_width = max(48, int(available_width * 0.86))
        metrics = self.fontMetrics()
        document = QTextDocument()
        document.setDefaultFont(self.font())
        natural_text_width = 0.0
        for line in self.text().split("\n"):
            document.setPlainText(line)
            document.setTextWidth(10000)
            natural_text_width = max(natural_text_width, document.idealWidth())
        natural_width = math.ceil(natural_text_width) + self._HORIZONTAL_DECORATION + 3
        width = min(max_width, max(self._HORIZONTAL_DECORATION + 8, natural_width))
        required = super().heightForWidth(width)
        if "\n" not in self.text() and natural_width <= max_width:
            unwrapped_height = super().heightForWidth(max_width)
            while required > unwrapped_height and width < max_width:
                width += 1
                required = super().heightForWidth(width)
        if required <= 0:
            lines = max(1, self.text().count("\n") + 1)
            required = lines * metrics.lineSpacing() + 20
        self.setFixedSize(width, required + 2)
        self._last_fit_key = fit_key


class _UserAttachmentNameLabel(QLabel):
    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self._full_text = text
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def minimumSizeHint(self) -> QSize:
        return QSize(0, super().minimumSizeHint().height())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.width() > 0:
            self.setText(self.fontMetrics().elidedText(self._full_text, Qt.ElideMiddle, self.width()))


class _FooterIconFilter(QObject):
    def __init__(self, button, idle_icon, hover_icon):
        super().__init__(button)
        self._button = button
        self._idle = idle_icon
        self._hover = hover_icon
        self.locked = False

    def set_locked(self, locked: bool) -> None:
        self.locked = locked

    def restore_current_icon(self) -> None:
        self._button.setIcon(self._hover if self._button.underMouse() else self._idle)

    def eventFilter(self, obj, event):
        if self.locked:
            return False
        if event.type() == QEvent.Enter:
            self._button.setIcon(self._hover)
        elif event.type() == QEvent.Leave:
            self._button.setIcon(self._idle)
        return False


class ActionConfirmCard(QFrame):
    run_clicked = Signal()
    reject_clicked = Signal()
    allow_session_clicked = Signal()
    allow_clicked = Signal()

    def __init__(self, action_name: str, description: str, risk_level: str, arguments: dict, parent=None):
        super().__init__(parent)
        self.setObjectName("aiConfirmFrame")
        self.setStyleSheet(_CONFIRM_FRAME_STYLE)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        risk = _RISK_LABELS.get(risk_level, risk_level.replace("_", " ").title())
        title = QLabel(f"Action Confirmation · {risk} · {action_name}")
        title.setObjectName("aiConfirmTitle")
        title.setWordWrap(True)
        layout.addWidget(title)

        if description:
            desc = QLabel(description)
            desc.setObjectName("aiConfirmDesc")
            desc.setWordWrap(True)
            layout.addWidget(desc)

        if arguments:
            args_view = QPlainTextEdit()
            args_view.setObjectName("aiConfirmArgs")
            args_view.setReadOnly(True)
            try:
                import json

                args_text = json.dumps(arguments, ensure_ascii=False, indent=2)
            except (TypeError, ValueError):
                args_text = str(arguments)
            args_view.setPlainText(args_text)
            lines = args_text.count("\n") + 1
            args_view.setFixedHeight(min(140, QFontMetrics(args_view.font()).lineSpacing() * lines + 16))
            layout.addWidget(args_view)

        self._status = QLabel("")
        self._status.setObjectName("aiConfirmDesc")
        self._status.setWordWrap(True)
        self._status.setVisible(False)
        layout.addWidget(self._status)

        buttons = QGridLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setHorizontalSpacing(8)
        buttons.setVerticalSpacing(7)
        self._run_btn = self._make_button("Run", "aiConfirmRun", self.run_clicked.emit)
        self._reject_btn = self._make_button("Reject", "aiConfirmReject", self.reject_clicked.emit)
        buttons.addWidget(self._run_btn, 0, 0)
        buttons.addWidget(self._reject_btn, 0, 1)

        is_high = risk_level == "high"
        self._session_btn = self._make_button(
            "Allow This Session", "aiConfirmSession", self.allow_session_clicked.emit
        )
        self._session_btn.setToolTip("Run once and auto-approve this action with the current argument guard for this session")
        self._session_btn.setVisible(is_high)
        buttons.addWidget(self._session_btn, 1, 0)
        self._allow_btn = self._make_button("Always Allow", "aiConfirmAllow", self.allow_clicked.emit)
        self._allow_btn.setToolTip("Run once and add this action to the persistent allowlist")
        self._allow_btn.setVisible(is_high)
        buttons.addWidget(self._allow_btn, 1, 1)
        buttons.setColumnStretch(0, 1)
        buttons.setColumnStretch(1, 1)
        layout.addLayout(buttons)

    def _make_button(self, text: str, object_name: str, slot) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName(object_name)
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(slot)
        return button

    def set_buttons_enabled(self, enabled: bool) -> None:
        self._run_btn.setEnabled(enabled)
        self._reject_btn.setEnabled(enabled)
        self._session_btn.setEnabled(enabled)
        self._allow_btn.setEnabled(enabled)

    def finalize(self, status_text: str) -> None:
        self.set_buttons_enabled(False)
        self._status.setText(status_text)
        self._status.setVisible(True)


class ChatView(QScrollArea):
    feedback_submitted = Signal(str, str)
    curate_requested = Signal(str, str)
    manage_memory_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("aiChatCenter")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setStyleSheet(_CHAT_VIEW_RESET_STYLE)

        self._container = QWidget()
        self._container.setStyleSheet("background-color: #11141a;")
        self._layout = QVBoxLayout(self._container)
        self._layout.setContentsMargins(14, 14, 14, 14)
        self._layout.setSpacing(16)
        self._layout.addStretch(1)
        self.setWidget(self._container)

        self._stream_bubble: _MarkdownBubble | None = None
        self._stream_text = ""
        self._stream_flush_timer = QTimer(self)
        self._stream_flush_timer.setSingleShot(True)
        self._stream_flush_timer.setInterval(80)
        self._stream_flush_timer.timeout.connect(self._flush_stream_text)
        self._user_bubbles: list[_UserBubbleLabel] = []
        self._user_attachment_cards: list[QFrame] = []
        self._msg_seq = 0
        self._task_cards: dict[str, tuple] = {}
        self._auto_scroll_enabled = True
        self.viewport().installEventFilter(self)
        self.verticalScrollBar().sliderMoved.connect(self._on_slider_moved)

    def _next_msg_id(self) -> str:
        self._msg_seq += 1
        return f"msg_{self._msg_seq}"

    def clear(self) -> None:
        self._stream_flush_timer.stop()
        while self._layout.count() > 1:
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                _dispose_widget(widget)
        self._stream_bubble = None
        self._stream_text = ""
        self._user_bubbles = []
        self._user_attachment_cards = []
        self._task_cards = {}
        self._auto_scroll_enabled = True

    def _make_ai_footer(self, msg_id: str, bubble: _MarkdownBubble) -> QWidget:
        bar = QWidget()
        bar.setStyleSheet(_AI_FOOTER_BTN_STYLE + "QWidget{background: transparent;}")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)

        copy = QPushButton("Copy")
        up = QPushButton()
        down = QPushButton()
        more = QPushButton("...")
        for button in (copy, up, down, more):
            button.setObjectName("aiFooterBtn")
            button.setCursor(Qt.PointingHandCursor)
            button.setIconSize(QSize(13, 13))

        copy.setToolTip("Copy response Markdown")
        if os.path.isfile(_COPY_ICON):
            self._bind_footer_icon(copy, _COPY_ICON)
        copy.clicked.connect(lambda _=False, b=copy, source=bubble: self._copy_response(b, source))
        layout.addWidget(copy)

        up.setToolTip("Helpful response")
        down.setToolTip("Unhelpful response")
        more.setToolTip("More actions")
        for button, icon_path in ((up, _THUMBS_UP_ICON), (down, _THUMBS_DOWN_ICON)):
            if os.path.isfile(icon_path):
                self._bind_footer_icon(button, icon_path)
            layout.addWidget(button)
        if os.path.isfile(_MORE_ICON):
            self._bind_footer_icon(more, _MORE_ICON)
            more.setText("")
        layout.addWidget(more)
        layout.addStretch(1)

        up.clicked.connect(lambda _=False: self.feedback_submitted.emit(msg_id, "up"))
        down.clicked.connect(lambda _=False: self.feedback_submitted.emit(msg_id, "down"))
        more.clicked.connect(lambda _=False, button=more: self._show_curate_menu(button))
        return bar

    def _copy_response(self, button: QPushButton, bubble: _MarkdownBubble) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(bubble._raw_text)
        icon_filter = getattr(button, "_icon_filter", None)
        if icon_filter is not None:
            icon_filter.set_locked(True)
        button.setText("Copied")
        if os.path.isfile(_CHECK_ICON):
            button.setIcon(tinted_svg_icon(_CHECK_ICON, "#34d399", 13))
        QTimer.singleShot(1500, button, lambda b=button: self._reset_response_copy(b))

    def _reset_response_copy(self, button: QPushButton) -> None:
        button.setText("Copy")
        icon_filter = getattr(button, "_icon_filter", None)
        if icon_filter is not None:
            icon_filter.set_locked(False)
        if os.path.isfile(_COPY_ICON):
            if icon_filter is not None:
                icon_filter.restore_current_icon()
            else:
                button.setIcon(tinted_svg_icon(_COPY_ICON, "#64748b", 13))

    @staticmethod
    def _bind_footer_icon(button: QPushButton, icon_path: str) -> None:
        idle = tinted_svg_icon(icon_path, "#64748b", 13)
        hover = tinted_svg_icon(icon_path, "#e2e8f0", 13)
        button.setIcon(idle)
        icon_filter = _FooterIconFilter(button, idle, hover)
        button._icon_filter = icon_filter
        button.installEventFilter(icon_filter)

    def _show_curate_menu(self, anchor: QPushButton) -> None:
        menu = QMenu(self)
        menu.addAction("Save as Nudge", lambda: self.curate_requested.emit("nudge", ""))
        menu.addAction("Save as Quick Action", lambda: self.curate_requested.emit("quick_action", ""))
        menu.addAction("Save as Project Rule", lambda: self.curate_requested.emit("project_rule", ""))
        menu.addAction("Save as Eval Case", lambda: self.curate_requested.emit("eval_case", ""))
        menu.addSeparator()
        memory_menu = menu.addMenu("Archive to Page Memory")
        memory_menu.addAction("Long-term Page Memory", lambda: self.curate_requested.emit("kk_memory", ""))
        memory_menu.addAction("Lesson / Troubleshooting", lambda: self.curate_requested.emit("kk_lesson", ""))
        memory_menu.addAction("Test Item", lambda: self.curate_requested.emit("kk_test_item", ""))
        memory_menu.addAction("Test Case", lambda: self.curate_requested.emit("kk_test_case", ""))
        memory_menu.addAction("Quick Action", lambda: self.curate_requested.emit("kk_quick_action", ""))
        menu.addSeparator()
        menu.addAction("Manage Page Memory…", self.manage_memory_requested.emit)
        menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def _available_width(self) -> int:
        return max(120, self.viewport().width() - 28)

    def _fit_user_bubble(self, label: _UserBubbleLabel) -> None:
        label.set_available_width(self._available_width())

    def _fit_user_attachment_card(self, card: QFrame) -> None:
        width = min(240, max(120, int(self._available_width() * 0.86)))
        card.setFixedWidth(width)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        for label in self._user_bubbles:
            self._fit_user_bubble(label)
        for card in self._user_attachment_cards:
            self._fit_user_attachment_card(card)
        self._scroll_to_bottom()

    def eventFilter(self, obj, event):
        if obj is self.viewport() and event.type() == QEvent.Wheel:
            if event.angleDelta().y() > 0:
                self._auto_scroll_enabled = False
            QTimer.singleShot(0, self, self._sync_auto_scroll_after_user)
        return super().eventFilter(obj, event)

    def _scroll_by_wheel(self, delta: int) -> None:
        if delta > 0:
            self._auto_scroll_enabled = False
        bar = self.verticalScrollBar()
        bar.setValue(bar.value() - delta)
        QTimer.singleShot(0, self, self._sync_auto_scroll_after_user)

    def _on_slider_moved(self, _value: int) -> None:
        self._sync_auto_scroll_after_user()

    def _sync_auto_scroll_after_user(self) -> None:
        bar = self.verticalScrollBar()
        self._auto_scroll_enabled = bar.maximum() - bar.value() <= 48

    def _insert_row(self, widget: QWidget, align=None) -> QWidget:
        row = QWidget()
        row.setStyleSheet("background: transparent;")
        row_layout = QVBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        if align is None:
            row_layout.addWidget(widget)
        else:
            row_layout.addWidget(widget, 0, align)
        self._layout.insertWidget(self._layout.count() - 1, row)
        self._scroll_to_bottom()
        return row

    def _append_html_bubble(self, rich_html: str) -> _RichTextView:
        view = _RichTextView()
        view.set_rich_html(rich_html)
        self._insert_row(view)
        return view

    def _append_markdown_bubble(self, text: str, *, streaming: bool = False) -> _MarkdownBubble:
        bubble = _MarkdownBubble()
        bubble.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        if streaming:
            bubble.start_stream()
        else:
            bubble.set_markdown(text)

        block = QWidget()
        block.setStyleSheet("background: transparent;")
        block_layout = QVBoxLayout(block)
        block_layout.setContentsMargins(0, 0, 0, 0)
        block_layout.setSpacing(6)

        header = QWidget()
        header.setStyleSheet(_AI_HEADER_STYLE + "QWidget{background:transparent;}")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(8)
        avatar = QLabel()
        avatar.setObjectName("aiAvatar")
        avatar.setFixedSize(22, 22)
        avatar.setAlignment(Qt.AlignCenter)
        if os.path.isfile(_BOT_ICON):
            avatar.setPixmap(tinted_svg_pixmap(_BOT_ICON, "#2dd4bf", 14))
        header_layout.addWidget(avatar)
        name = QLabel("AI Assistant")
        name.setObjectName("aiName")
        header_layout.addWidget(name, 0, Qt.AlignVCenter)
        header_layout.addStretch(1)
        block_layout.addWidget(header, 0, Qt.AlignLeft)

        content = QWidget()
        content.setStyleSheet("background: transparent;")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(4)
        content_layout.addWidget(bubble)
        block_layout.addWidget(content)

        bubble._content_layout = content_layout
        bubble._row = self._insert_row(block)
        return bubble

    def _remove_bubble(self, bubble: _MarkdownBubble) -> None:
        row = getattr(bubble, "_row", None)
        if row is not None:
            self._layout.removeWidget(row)
            _dispose_widget(row)

    def _make_user_attachment_card(self, name: str) -> QFrame:
        kind = os.path.splitext(name)[1].removeprefix(".").lower()
        card = QFrame()
        card.setObjectName("aiUserAttachment")
        card.setToolTip(name)
        card.setStyleSheet(_USER_ATTACHMENT_STYLE)
        layout = QHBoxLayout(card)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(8)

        icon = QLabel()
        icon.setObjectName("aiUserAttachmentIcon")
        icon.setFixedSize(28, 28)
        icon.setAlignment(Qt.AlignCenter)
        icon_color = {"pdf": "#f87171", "md": "#2dd4bf", "txt": "#94a3b8"}.get(kind, "#94a3b8")
        if os.path.isfile(_ATTACHMENT_FILE_ICON):
            icon.setPixmap(tinted_svg_pixmap(_ATTACHMENT_FILE_ICON, icon_color, 18))
        layout.addWidget(icon, 0, Qt.AlignVCenter)

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(2)
        name_label = _UserAttachmentNameLabel(name)
        name_label.setObjectName("aiUserAttachmentName")
        name_label.setToolTip(name)
        text_layout.addWidget(name_label)
        meta = QLabel(kind.upper() or "FILE")
        meta.setObjectName("aiUserAttachmentMeta")
        text_layout.addWidget(meta)
        layout.addLayout(text_layout, 1)

        self._fit_user_attachment_card(card)
        self._user_attachment_cards.append(card)
        return card

    def add_user_message(self, text: str, *, attachment_names: list[str] | None = None) -> None:
        self._auto_scroll_enabled = True
        label = _UserBubbleLabel(text)
        row = QWidget()
        row.setStyleSheet("background: transparent;")
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.addStretch(1)
        if attachment_names:
            message_stack = QWidget()
            message_stack.setStyleSheet("background: transparent;")
            message_stack.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Maximum)
            stack_layout = QVBoxLayout(message_stack)
            stack_layout.setContentsMargins(0, 0, 0, 0)
            stack_layout.setSpacing(8)
            for name in attachment_names:
                stack_layout.addWidget(self._make_user_attachment_card(name), 0, Qt.AlignRight)
            stack_layout.addWidget(label, 0, Qt.AlignRight)
            row_layout.addWidget(message_stack, 0, Qt.AlignTop)
        else:
            row_layout.addWidget(label, 0, Qt.AlignTop)
        self._user_bubbles.append(label)
        self._fit_user_bubble(label)
        self._layout.insertWidget(self._layout.count() - 1, row)
        QTimer.singleShot(0, label, lambda current=label: self._fit_user_bubble(current))
        self._scroll_to_bottom()

    def add_ai_message(self, text: str) -> _MarkdownBubble | None:
        if not (text or "").strip():
            return None
        bubble = self._append_markdown_bubble(text)
        self._attach_ai_footer(bubble)
        return bubble

    def _attach_ai_footer(self, bubble: _MarkdownBubble) -> None:
        layout = getattr(bubble, "_content_layout", None)
        if layout is not None:
            layout.addWidget(self._make_ai_footer(self._next_msg_id(), bubble))
        self._scroll_to_bottom()

    def begin_stream_message(self) -> _MarkdownBubble:
        self._stream_flush_timer.stop()
        self._auto_scroll_enabled = True
        self._stream_bubble = self._append_markdown_bubble("", streaming=True)
        self._stream_text = ""
        return self._stream_bubble

    def append_stream_delta(self, chunk: str) -> None:
        if self._stream_bubble is None:
            return
        self._stream_text += chunk or ""
        if not self._stream_flush_timer.isActive():
            self._stream_flush_timer.start()

    def _flush_stream_text(self) -> None:
        if self._stream_bubble is None:
            return
        self._stream_bubble.update_stream(self._stream_text)
        self._scroll_to_bottom()

    def discard_stream_message(self) -> None:
        self._stream_flush_timer.stop()
        bubble = self._stream_bubble
        if bubble is None:
            return
        text = self._stream_text
        self._stream_bubble = None
        self._stream_text = ""
        if text.strip():
            if bubble._raw_text != text:
                bubble.update_stream(text)
            bubble.finish_stream()
        else:
            bubble.set_markdown("Generation stopped.")
        self._attach_ai_footer(bubble)
        self._scroll_to_bottom()

    def end_stream_message(self, final_text: str = "") -> None:
        self._stream_flush_timer.stop()
        bubble = self._stream_bubble
        if bubble is None:
            return
        streamed_text = self._stream_text
        text = final_text if final_text else streamed_text
        self._stream_bubble = None
        self._stream_text = ""
        if not text.strip():
            self._remove_bubble(bubble)
            return
        if text == streamed_text:
            if bubble._raw_text != text:
                bubble.update_stream(text)
            bubble.finish_stream()
        else:
            bubble.set_markdown(text)
        self._attach_ai_footer(bubble)
        self._scroll_to_bottom()

    def add_analysis_message(self, result) -> _RichTextView:
        severity = (getattr(result, "severity", "info") or "info").lower()
        color = _SEVERITY_COLORS.get(severity, "#2dd4bf")
        confidence = getattr(result, "confidence", 0.0)
        parts = [
            '<table width="100%" cellspacing="0" cellpadding="11" border="0" '
            'style="background-color:#161b24;border:1px solid #273042;"><tr><td>',
            f'<p style="margin:0;color:{color};font-size:13px;font-weight:700;">'
            f"Log Analysis · Severity {_esc(severity.upper())} · Confidence {confidence:.0%}</p>",
        ]
        summary = getattr(result, "summary", "")
        if summary:
            parts.append(f'<p style="margin:6px 0 0 0;color:#cbd5e1;">{_esc(summary)}</p>')
        parts.append(_html_list("Evidence", getattr(result, "evidence", [])))
        parts.append(_html_list("Possible Causes", getattr(result, "possible_causes", [])))
        parts.append(_html_list("Suggested Actions", getattr(result, "suggested_actions", [])))
        parts.append("</td></tr></table>")
        return self._append_html_bubble("".join(parts))

    def add_system_message(self, text: str) -> None:
        row = QWidget()
        row.setStyleSheet("background: transparent;")
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(6)

        if self._is_success_text(text) and os.path.isfile(_CHECK_ICON):
            icon = QLabel()
            icon.setFixedSize(13, 13)
            icon.setAlignment(Qt.AlignCenter)
            icon.setPixmap(tinted_svg_pixmap(_CHECK_ICON, "#34d399", 13))
            row_layout.addWidget(icon, 0, Qt.AlignTop)
        else:
            dot = QLabel("•")
            dot.setFixedWidth(13)
            dot.setAlignment(Qt.AlignCenter)
            dot.setStyleSheet("color:#64748b;font-size:13px;background:transparent;")
            row_layout.addWidget(dot, 0, Qt.AlignTop)

        label = QLabel(text)
        label.setObjectName("aiBubbleSys")
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        label.setStyleSheet(_BUBBLE_STYLE_SYS)
        policy = QSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        policy.setHeightForWidth(True)
        label.setSizePolicy(policy)
        row_layout.addWidget(label, 1)
        self._layout.insertWidget(self._layout.count() - 1, row)
        self._scroll_to_bottom()

    @staticmethod
    def _is_success_text(text: str) -> bool:
        lowered = (text or "").lower()
        cues = ("applied", "ready", "exported", "switched", "cleared", "executed", "completed")
        return any(cue in lowered for cue in cues)

    def add_system_action(self, text: str, button_text: str, callback) -> QPushButton:
        container = QWidget()
        container.setObjectName("aiSystemAction")
        container.setStyleSheet(_BUBBLE_STYLE_SYS + _CODE_FRAME_STYLE)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)
        label = QLabel(text)
        label.setObjectName("aiBubbleSys")
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(label)
        button = QPushButton(button_text)
        button.setObjectName("aiCopyBtn")
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(callback)
        layout.addWidget(button, 0, Qt.AlignLeft)
        container.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        self._insert_row(container)
        return button

    def add_action_confirm(
        self, action_name: str, description: str, risk_level: str, arguments: dict
    ) -> ActionConfirmCard:
        card = ActionConfirmCard(action_name, description, risk_level, arguments)
        card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        self._insert_row(card)
        return card

    def add_task_card(self, task_id: str, status: str, text: str, *, auto_resume: bool = False) -> None:
        existing = self._task_cards.get(task_id)
        if existing is not None:
            _card, text_label, badge_label = existing
            text_label.setText(text)
            badge_label.setVisible(auto_resume)
            return

        card = QFrame()
        card.setObjectName("aiTaskCard")
        card.setStyleSheet(_TASK_CARD_STYLE)
        card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        layout = QHBoxLayout(card)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(8)
        text_label = QLabel(text)
        text_label.setObjectName("aiTaskCardText")
        text_label.setWordWrap(True)
        text_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(text_label, 1)
        badge_label = QLabel("Auto-resume")
        badge_label.setObjectName("aiTaskCardBadge")
        badge_label.setVisible(auto_resume)
        layout.addWidget(badge_label, 0, Qt.AlignTop)
        self._task_cards[task_id] = (card, text_label, badge_label)
        self._insert_row(card)

    def _scroll_to_bottom(self) -> None:
        if not self._auto_scroll_enabled:
            return
        bar = self.verticalScrollBar()
        bar.setValue(bar.maximum())
        QTimer.singleShot(0, self, self._scroll_to_bottom_deferred)
        QTimer.singleShot(30, self, self._scroll_to_bottom_deferred)

    def _scroll_to_bottom_deferred(self) -> None:
        if not self._auto_scroll_enabled:
            return
        self._container.updateGeometry()
        self._layout.activate()
        bar = self.verticalScrollBar()
        bar.setValue(bar.maximum())
