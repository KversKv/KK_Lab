"""ChatView：聊天消息列表展示（只读滚动区）。

助手消息走 Markdown 渲染（QTextBrowser.setMarkdown，F6）；代码块单独抽出为
带"复制"按钮的代码块控件；用户/系统消息保持纯文本气泡；结构化日志分析仍走固定
HTML 组件（F6.4，不混入自由 Markdown）。
"""
from __future__ import annotations

import html as _html_mod
import os
import re

from PySide6.QtCore import QEvent, QObject, QSize, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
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
from ui.utils.icon_utils import tinted_svg_icon, tinted_svg_pixmap

logger = get_logger(__name__)

_ICONS_DIR = os.path.join(get_resource_base(), "resources", "icons")
_THUMBS_UP_ICON = os.path.join(_ICONS_DIR, "thumbs-up.svg")
_THUMBS_DOWN_ICON = os.path.join(_ICONS_DIR, "thumbs-down.svg")
_MORE_ICON = os.path.join(_ICONS_DIR, "more-horizontal.svg")
_BOT_ICON = os.path.join(
    get_resource_base(), "resources", "icons_svg", "ai", "ai_panel.svg"
)
_CHECK_ICON = os.path.join(_ICONS_DIR, "check.svg")
_ATTACHMENT_FILE_ICON = os.path.join(_ICONS_DIR, "file-text.svg")

_BUBBLE_STYLE_USER = """
QLabel#aiBubbleUser {
    background-color: #18397a;
    color: #eff6ff;
    border: none;
    border-radius: 16px;
    border-top-right-radius: 4px;
    padding: 12px 16px;
    font-size: 13px;
    font-weight: 400;
}
"""

_USER_ATTACHMENT_STYLE = """
QFrame#aiUserAttachment {
    background-color: #202124;
    border: 1px solid #3a3b3e;
    border-radius: 12px;
}
QLabel#aiUserAttachmentIcon {
    background: transparent;
    border: none;
}
QLabel#aiUserAttachmentName {
    background: transparent;
    border: none;
    color: #e2e8f0;
    font-size: 12px;
    font-weight: 500;
}
QLabel#aiUserAttachmentMeta {
    background: transparent;
    border: none;
    color: #94a3b8;
    font-size: 10px;
}
"""

# AI 正文（全新无气泡设计）：透明底、无边框、无圆角，左侧对齐自由展开。
_BUBBLE_STYLE_AI = """
QTextBrowser#aiBubbleAI {
    background-color: transparent;
    color: #cbd5e1;
    border: none;
    border-radius: 0px;
    padding: 0px;
    font-size: 13px;
    font-weight: 400;
}
"""

# AI 头像（28x28，圆角 8）+ 身份名。
_AI_HEADER_STYLE = """
QLabel#aiAvatar {
    background-color: #121629;
    border: 1px solid #1e293b;
    border-radius: 8px;
}
QLabel#aiName {
    background: transparent;
    color: #e2e8f0;
    font-size: 13px;
    font-weight: 500;
}
"""

# AI 正文无横向内边距；保留少量竖向安全余量吸收 CJK 行高浮点误差。
_BUBBLE_PAD_V = 4
_BUBBLE_PAD_H = 0
_BUBBLE_MIN_H = 20

# AI 内容左缩进 40px（28 头像 + 12 间距），系统日志与此对齐成一条参考线。
_AI_CONTENT_INDENT = 40

_AI_FOOTER_BTN_STYLE = """
QPushButton#aiFooterBtn {
    border: none;
    border-radius: 6px;
    background-color: transparent;
    padding: 2px 6px;
}
QPushButton#aiFooterBtn:hover {
    background-color: #1e293b;
}
"""

_BUBBLE_STYLE_SYS = """
QLabel#aiBubbleSys {
    background-color: transparent;
    color: #94a3b8;
    font-size: 12px;
    padding: 1px 0px;
}
"""

# 任务卡片（S7-3 / S8）：定时/异步任务状态展示，居中、可原地更新。
_TASK_CARD_STYLE = """
QFrame#aiTaskCard {
    background-color: #121629;
    border: 1px solid #1e293b;
    border-radius: 12px;
}
QLabel#aiTaskCardText {
    background: transparent;
    color: #cbd5e1;
    font-size: 11px;
}
QLabel#aiTaskCardBadge {
    background-color: #122a1c;
    color: #4ade80;
    border: 1px solid #14532d;
    border-radius: 8px;
    padding: 1px 8px;
    font-size: 10px;
}
"""

_CODE_FRAME_STYLE = """
QFrame#aiCodeFrame {
    background-color: #070709;
    border: 1px solid #1e293b;
    border-radius: 12px;
}
QPlainTextEdit#aiCodeText {
    background-color: transparent;
    color: #cbd5e1;
    border: none;
    font-family: Consolas, "Courier New", monospace;
    font-size: 11px;
}
QLabel#aiCodeLang {
    color: #64748b;
    font-size: 10px;
    font-weight: 700;
    background: transparent;
    padding: 2px 6px;
}
QPushButton#aiCopyBtn {
    min-height: 22px;
    padding: 1px 10px;
    border: none;
    border-radius: 6px;
    background-color: rgba(15, 23, 42, 128);
    color: #cbd5e1;
    font-size: 10px;
    font-weight: 600;
}
QPushButton#aiCopyBtn:hover {
    background-color: #1e293b;
}
"""

_SEVERITY_COLORS = {
    "info": "#7aa2ff",
    "low": "#5fcf80",
    "medium": "#e6c23c",
    "high": "#ef8f4b",
    "critical": "#ef5a5a",
}

_CONFIRM_FRAME_STYLE = """
QFrame#aiConfirmFrame {
    background-color: #121629;
    border: 1px solid #1e293b;
    border-radius: 12px;
}
QLabel#aiConfirmTitle {
    color: #fbbf77;
    font-size: 12px;
    font-weight: 700;
    background: transparent;
}
QLabel#aiConfirmDesc {
    color: #cbd5e1;
    font-size: 11px;
    background: transparent;
}
QPlainTextEdit#aiConfirmArgs {
    background-color: #070709;
    color: #cbd5e1;
    border: 1px solid #1e293b;
    border-radius: 12px;
    font-family: Consolas, "Courier New", monospace;
    font-size: 11px;
}
QPushButton#aiConfirmRun {
    min-height: 28px; padding: 4px 14px;
    border: none; border-radius: 6px;
    background-color: #16a34a; color: #ffffff; font-weight: 500; font-size: 12px;
}
QPushButton#aiConfirmRun:hover { background-color: #15803d; }
QPushButton#aiConfirmRun:disabled { background-color: #0f172a; color: #475569; }
QPushButton#aiConfirmReject {
    min-height: 28px; padding: 4px 14px;
    border: none; border-radius: 6px;
    background-color: #2a1414; color: #fca5a5; font-weight: 500; font-size: 12px;
}
QPushButton#aiConfirmReject:hover { background-color: #3f1d1d; }
QPushButton#aiConfirmReject:disabled { background-color: #0f172a; color: #475569; border: 1px solid #1e293b; }
QPushButton#aiConfirmSession {
    min-height: 28px; padding: 4px 14px;
    border: 1px solid #1e3a2e; border-radius: 6px;
    background-color: #0d1f17; color: #4ade80; font-weight: 500; font-size: 12px;
}
QPushButton#aiConfirmSession:hover { background-color: #142b20; }
QPushButton#aiConfirmSession:disabled { background-color: #0f172a; color: #475569; border: 1px solid #1e293b; }
QPushButton#aiConfirmAllow {
    min-height: 28px; padding: 4px 14px;
    border: none; border-radius: 6px;
    background-color: #0e1b33; color: #3b82f6; font-weight: 500; font-size: 12px;
}
QPushButton#aiConfirmAllow:hover { background-color: #172a4f; }
QPushButton#aiConfirmAllow:disabled { background-color: #0f172a; color: #475569; border: 1px solid #1e293b; }
"""

_RISK_LABEL_CN = {
    "low": "低风险",
    "medium": "中风险",
    "high": "高风险",
    "critical": "危险",
}


class ActionConfirmCard(QFrame):
    """聊天内联动作确认卡片：运行 / 拒绝 / 本次会话免确认 / 添加到白名单。

    仅用于需要确认的动作（high/critical）。按钮通过信号回报用户选择：
      - run_clicked          : 直接运行（不写白名单）；
      - reject_clicked       : 拒绝执行；
      - allow_session_clicked: 运行并在本次会话内自动批准该动作（仅内存，仅 high）；
      - allow_clicked        : 运行并写入常驻白名单（落盘，仅 high）。
    回报后卡片自动禁用所有按钮并显示最终状态文案，避免重复点击。
    """

    run_clicked = Signal()
    reject_clicked = Signal()
    allow_session_clicked = Signal()
    allow_clicked = Signal()

    def __init__(self, action_name: str, description: str, risk_level: str,
                 arguments: dict, parent=None):
        super().__init__(parent)
        self.setObjectName("aiConfirmFrame")
        self.setStyleSheet(_CONFIRM_FRAME_STYLE)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        risk_cn = _RISK_LABEL_CN.get(risk_level, risk_level)
        title = QLabel(f"待确认动作 · {risk_cn} · {action_name}")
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
                import json as _json

                args_text = _json.dumps(arguments, ensure_ascii=False, indent=2)
            except (TypeError, ValueError):
                args_text = str(arguments)
            args_view.setPlainText(args_text)
            lines = args_text.count("\n") + 1
            args_view.setFixedHeight(min(140, 18 * lines + 14))
            layout.addWidget(args_view)

        self._status = QLabel("")
        self._status.setObjectName("aiConfirmDesc")
        self._status.setWordWrap(True)
        self._status.setVisible(False)
        layout.addWidget(self._status)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self._run_btn = QPushButton("运行")
        self._run_btn.setObjectName("aiConfirmRun")
        self._run_btn.setCursor(Qt.PointingHandCursor)
        self._run_btn.clicked.connect(self._on_run)
        bar.addWidget(self._run_btn)

        self._reject_btn = QPushButton("拒绝")
        self._reject_btn.setObjectName("aiConfirmReject")
        self._reject_btn.setCursor(Qt.PointingHandCursor)
        self._reject_btn.clicked.connect(self._on_reject)
        bar.addWidget(self._reject_btn)

        # 仅 high 风险动作可免确认/写白名单；critical 不可，故隐藏这两个按钮。
        is_high = risk_level == "high"

        self._session_btn = QPushButton("本次会话免确认")
        self._session_btn.setObjectName("aiConfirmSession")
        self._session_btn.setCursor(Qt.PointingHandCursor)
        self._session_btn.setToolTip(
            "运行本次，并在本次会话内自动批准该动作（带当前参数护栏，不落盘）。"
        )
        self._session_btn.clicked.connect(self.allow_session_clicked.emit)
        self._session_btn.setVisible(is_high)
        bar.addWidget(self._session_btn)

        self._allow_btn = QPushButton("加入白名单")
        self._allow_btn.setObjectName("aiConfirmAllow")
        self._allow_btn.setCursor(Qt.PointingHandCursor)
        self._allow_btn.setToolTip("运行本次，并写入常驻白名单（落盘，以后始终自动批准）。")
        self._allow_btn.clicked.connect(self.allow_clicked.emit)
        self._allow_btn.setVisible(is_high)
        bar.addWidget(self._allow_btn)

        bar.addStretch(1)
        layout.addLayout(bar)

    def _on_run(self) -> None:
        self.run_clicked.emit()

    def _on_reject(self) -> None:
        self.reject_clicked.emit()

    def set_buttons_enabled(self, enabled: bool) -> None:
        self._run_btn.setEnabled(enabled)
        self._reject_btn.setEnabled(enabled)
        self._session_btn.setEnabled(enabled)
        self._allow_btn.setEnabled(enabled)

    def finalize(self, status_text: str) -> None:
        """收尾：禁用按钮并显示最终状态文案。"""
        self.set_buttons_enabled(False)
        self._status.setText(status_text)
        self._status.setVisible(True)

_FENCE_RE = re.compile(r"```([^\n`]*)\n(.*?)```", re.DOTALL)

# GFM 表格：表头行 + 分隔行（含 - 与可选 :）+ 至少一行表体。整段单独抽出走原生
# QWidget 表格渲染（QTextBrowser 富文本子集无法做斑马纹与逐值语义着色）。
_TABLE_RE = re.compile(
    r"(?:^|\n)([ \t]*\|.+\|[ \t]*\n[ \t]*\|[ \t]*:?-{1,}.*\|[ \t]*\n"
    r"(?:[ \t]*\|.*\|[ \t]*\n?)+)",
    re.MULTILINE,
)


def _parse_md_table(block: str) -> tuple[list[str], list[list[str]]]:
    """把一段 GFM 表格文本解析为 (表头列, 表体行)。"""
    lines = [ln.strip() for ln in block.strip().splitlines() if ln.strip()]

    def _cells(line: str) -> list[str]:
        line = line.strip()
        if line.startswith("|"):
            line = line[1:]
        if line.endswith("|"):
            line = line[:-1]
        return [_strip_inline_md(c.strip()) for c in line.split("|")]

    header = _cells(lines[0]) if lines else []
    rows = [_cells(ln) for ln in lines[2:]]
    return header, rows


def _strip_inline_md(text: str) -> str:
    """去除单元格内联 Markdown 标记（**粗体** / *斜体* / `代码`），QLabel 显示纯文本。"""
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"\1", text)
    text = re.sub(r"`(.+?)`", r"\1", text)
    return text.strip()


def _esc(text) -> str:
    return _html_mod.escape(str(text))


def _html_list(title: str, items) -> str:
    items = [i for i in (items or []) if str(i).strip()]
    if not items:
        return ""
    lis = "".join(f"<li>{_esc(i)}</li>" for i in items)
    return (
        f'<div style="margin-top:6px;font-weight:600;">{title}</div>'
        f'<ul style="margin:2px 0 0 16px;padding:0;">{lis}</ul>'
    )


def _split_markdown_blocks(text: str) -> list[tuple[str, str, str]]:
    """把 Markdown 拆为 (kind, lang, content) 序列。

    kind ∈ {"md", "code", "table"}；code 块附带语言名（可能为空）；table 块
    content 为原始 GFM 表格文本，交由原生表格控件渲染。
    """
    blocks: list[tuple[str, str, str]] = []
    last = 0
    for match in _FENCE_RE.finditer(text):
        if match.start() > last:
            md = text[last:match.start()].strip("\n")
            if md.strip():
                blocks.extend(_split_md_tables(md))
        lang = (match.group(1) or "").strip()
        code = match.group(2)
        blocks.append(("code", lang, code))
        last = match.end()
    tail = text[last:].strip("\n")
    if tail.strip():
        blocks.extend(_split_md_tables(tail))
    if not blocks:
        blocks.append(("md", "", text))
    return blocks


def _split_md_tables(md_text: str) -> list[tuple[str, str, str]]:
    """把一段非代码的 Markdown 进一步拆为 md / table 段。"""
    segments: list[tuple[str, str, str]] = []
    last = 0
    for match in _TABLE_RE.finditer(md_text):
        before = md_text[last:match.start()].strip("\n")
        if before.strip():
            segments.append(("md", "", before))
        segments.append(("table", "", match.group(1).strip("\n")))
        last = match.end()
    tail = md_text[last:].strip("\n")
    if tail.strip():
        segments.append(("md", "", tail))
    if not segments:
        segments.append(("md", "", md_text))
    return segments


_MD_DOC_STYLE = (
    "code { font-family: Consolas, 'Courier New', monospace; color: #cbd5e1; }"
    "a { color: #3b82f6; }"
)

# 数值语义化着色（结构化表格读数）：正常绿 / 活动·警告橙 / 零值灰。
_TABLE_VAL_OK = "#34d399"
_TABLE_VAL_WARN = "#fbbf77"
_TABLE_VAL_ZERO = "#cbd5e1"
_NUM_RE = re.compile(r"[-+]?\d*\.?\d+")


def _value_color(text: str) -> str:
    """按读数语义返回着色：零值灰，否则正常绿（含负值/电流等活动读数判橙）。"""
    raw = (text or "").strip()
    m = _NUM_RE.search(raw)
    if m is None:
        return _TABLE_VAL_ZERO
    try:
        value = float(m.group(0))
    except ValueError:
        return _TABLE_VAL_ZERO
    if value == 0:
        return _TABLE_VAL_ZERO
    # 负号读数或带告警语义（≈/约/warn）的活动值用橙色区分。
    lowered = raw.lower()
    if value < 0 or "≈" in raw or "~" in raw or "warn" in lowered:
        return _TABLE_VAL_WARN
    return _TABLE_VAL_OK


_TABLE_CONTAINER_STYLE = """
QFrame#aiTableFrame {
    background-color: #070709;
    border: 1px solid #1e293b;
    border-radius: 8px;
}
"""


class _TableCellLabel(QLabel):
    def minimumSizeHint(self) -> QSize:
        # 不把最长单词的宽度提升为整列最小宽度，窄面板下由 QLabel 自动换行。
        return QSize(0, super().minimumSizeHint().height())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        required_height = self.heightForWidth(event.size().width())
        if required_height > 0:
            self.setMinimumHeight(required_height)


class _DataTable(QFrame):
    """结构化数据表（图二风格）：圆角细边框容器、表头底色、斑马纹行、逐值语义着色。

    QTextBrowser 富文本子集无法实现斑马纹与逐单元格着色，故用原生 QGridLayout 渲染。
    """

    _HEADER_BG = "#121629"
    _ROW_ODD = "#070709"
    _ROW_EVEN = "#0b1428"
    _BORDER = "#1e293b"

    def __init__(self, header: list[str], rows: list[list[str]], parent=None):
        super().__init__(parent)
        self.setObjectName("aiTableFrame")
        self.setStyleSheet(_TABLE_CONTAINER_STYLE)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)

        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(0)
        grid.setVerticalSpacing(0)

        ncols = max([len(header)] + [len(r) for r in rows]) if rows else len(header)

        # 表头
        for col in range(ncols):
            text = header[col] if col < len(header) else ""
            cell = self._make_cell(text, self._HEADER_BG, is_header=True)
            grid.addWidget(cell, 0, col)

        # 表体（斑马纹）
        last_idx = len(rows) - 1
        for ridx, row in enumerate(rows):
            bg = self._ROW_EVEN if ridx % 2 == 1 else self._ROW_ODD
            for col in range(ncols):
                text = row[col] if col < len(row) else ""
                # 首列为表项主键：medium + 亮色；其余列为读数：等宽 + 语义着色。
                cell = self._make_cell(
                    text, bg, is_header=False, is_key=(col == 0),
                    bottom_border=(ridx != last_idx),
                )
                grid.addWidget(cell, ridx + 1, col)

        for col in range(ncols):
            grid.setColumnStretch(col, 1 if col == ncols - 1 else 0)

    def _make_cell(
        self, text: str, bg: str, *, is_header: bool, is_key: bool = False,
        bottom_border: bool = True,
    ) -> QLabel:
        label = _TableCellLabel(text)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        label.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        if is_header:
            color, weight, mono = "#94a3b8", 500, False
        elif is_key:
            color, weight, mono = "#e2e8f0", 500, False
        else:
            color, weight, mono = _value_color(text), 400, True
        family = (
            "font-family: Consolas, 'Courier New', monospace;" if mono else ""
        )
        border = (
            f"border-bottom: 1px solid {self._BORDER};" if bottom_border else ""
        )
        label.setStyleSheet(
            f"QLabel {{ background-color: {bg}; color: {color};"
            f" font-size: 12px; font-weight: {weight};"
            f" padding: 6px 12px; border: none; {border} {family} }}"
        )
        return label


class _MarkdownBubble(QWidget):
    """一条 AI 气泡：Markdown 段 + 代码块（带复制）混排。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background: transparent;")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(6)
        self._raw_text = ""
        self._md_views: list[QTextBrowser] = []
        self._stream_view: QTextBrowser | None = None

    def set_markdown(self, text: str) -> None:
        self._raw_text = text or ""
        self._stream_view = None
        self._md_views = []
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        for kind, lang, content in _split_markdown_blocks(self._raw_text):
            if kind == "code":
                self._layout.addWidget(self._make_code_block(lang, content))
            elif kind == "table":
                self._layout.addWidget(self._make_table_block(content))
            else:
                self._layout.addWidget(self._make_md_block(content))

    def set_stream_text(self, text: str) -> None:
        self._raw_text = text or ""
        if self._stream_view is None:
            if len(self._md_views) == 1 and self._layout.count() == 1:
                self._stream_view = self._md_views[0]
            else:
                self._md_views = []
                while self._layout.count():
                    item = self._layout.takeAt(0)
                    widget = item.widget()
                    if widget is not None:
                        widget.deleteLater()
                self._stream_view = self._make_md_block("")
        self._stream_view.setPlainText(self._raw_text)
        self._fit_height(self._stream_view)

    def resizeEvent(self, event) -> None:
        # 气泡宽度变化（面板缩放 / 插入后布局稳定）时，按新宽度重算每个 Markdown
        # 块高度，避免用旧宽度估算导致换行后正文被裁（显示不完全的根因）。
        super().resizeEvent(event)
        for view in self._md_views:
            if view is not None:
                self._fit_height(view)

    def _make_md_block(self, md_text: str) -> QTextBrowser:
        view = QTextBrowser()
        view.setObjectName("aiBubbleAI")
        view.setStyleSheet(_BUBBLE_STYLE_AI)
        view.setOpenLinks(False)
        view.setOpenExternalLinks(False)
        view.anchorClicked.connect(self._on_anchor_clicked)
        view.setFrameShape(QFrame.NoFrame)
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        view.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        view.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        view.document().setDocumentMargin(0)
        view.document().setDefaultStyleSheet(_MD_DOC_STYLE)
        view.setMarkdown(md_text)
        # 吞掉气泡内的滚轮事件并转交外层 ChatView 滚动：即便高度估算偶有 1px 偏差，
        # 用户滚轮也直接滚动整个会话区，而非在气泡内部滚动看内容（问题1的体验诉求）。
        view.viewport().installEventFilter(self)
        view.document().contentsChanged.connect(lambda v=view: self._fit_height(v))
        QTimer.singleShot(0, lambda v=view: self._fit_height(v))
        self._fit_height(view)
        self._md_views.append(view)
        return view

    @staticmethod
    def _make_table_block(raw_table: str) -> QWidget:
        """把 GFM 表格文本渲染为原生数据表（图二风格）。"""
        header, rows = _parse_md_table(raw_table)
        return _DataTable(header, rows)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Wheel:
            chat = self.parent()
            while chat is not None and not isinstance(chat, QScrollArea):
                chat = chat.parent()
            if chat is not None:
                bar = chat.verticalScrollBar()
                bar.setValue(bar.value() - event.angleDelta().y())
                return True
        return super().eventFilter(obj, event)

    @staticmethod
    def _fit_height(view: QTextBrowser) -> None:
        # 用真实可用文本宽度计算文档高度，并把整段高度钉死到 QTextBrowser 上，
        # 让气泡“铺开”而非内部滚动。viewport 宽度未就绪（<=0）时延后再算，避免
        # 用错误宽度低估高度而裁剪正文（用户得在气泡内滚滚轮才能看全的根因）。
        #
        # 流式渲染时 set_markdown 每个增量都重建 QTextBrowser，新建控件尚未完成
        # 布局，其 viewport 宽度可能为 0 或停留在默认窄值，导致 _fit_height 低估
        # 高度、首帧裁剪正文。这里在 viewport 宽度无效时，回退到外层 ChatView 的
        # 实际可用宽度，立即按最终宽度算高，杜绝流式裁剪。
        doc = view.document()
        width = view.viewport().width()
        if width <= 0:
            width = _MarkdownBubble._resolve_chat_width(view)
        if width <= 0:
            QTimer.singleShot(0, lambda v=view: _MarkdownBubble._fit_height(v))
            return
        # QSS 的 padding:12px 16px 会把文本实际可用宽度收窄左右各 16px（共 _BUBBLE_PAD_H）。
        # 若按 viewport 全宽喂给文档算高，文档会以为自己有更宽空间、少算换行，导致 CJK
        # 长段被低估高度而末行裁出滚动条（部分气泡显示不完全的根因）。这里按真实文本
        # 宽度（扣掉水平内边距）排版，才能算到与渲染一致的换行行数与高度。
        text_width = max(1, width - _BUBBLE_PAD_H)
        doc.setTextWidth(text_width)
        # 文档高度 + 上下 QSS 内边距 + 边框 + 安全余量(8)，吸收 CJK 行高浮点取整误差，
        # 杜绝末行被裁出现内部滚动条（部分气泡显示不完全的根因）。
        height = int(doc.size().height() + 0.5) + _BUBBLE_PAD_V + 8
        view.setFixedHeight(max(_BUBBLE_MIN_H, height))

    @staticmethod
    def _resolve_chat_width(view: QTextBrowser) -> int:
        """viewport 宽度未就绪时，回退取外层 ChatView 视口可用宽度。"""
        node = view.parent()
        while node is not None and not isinstance(node, QScrollArea):
            node = node.parent()
        if node is None:
            return 0
        # 减去 ChatView 容器左右内边距（16+16）、AI 正文左缩进与气泡水平内边距，估算文本可用宽。
        return max(0, node.viewport().width() - 32 - _AI_CONTENT_INDENT - _BUBBLE_PAD_H)

    def _make_code_block(self, lang: str, code: str) -> QFrame:
        frame = QFrame()
        frame.setObjectName("aiCodeFrame")
        frame.setStyleSheet(_CODE_FRAME_STYLE)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(8, 6, 8, 8)
        layout.setSpacing(4)

        header = QWidget()
        header.setStyleSheet("background: transparent;")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        lang_label = QLabel(lang or "code")
        lang_label.setObjectName("aiCodeLang")
        header_layout.addWidget(lang_label)
        header_layout.addStretch(1)
        copy_btn = QPushButton("复制")
        copy_btn.setObjectName("aiCopyBtn")
        copy_btn.setCursor(Qt.PointingHandCursor)
        code_text = code.rstrip("\n")
        copy_btn.clicked.connect(lambda _=False, t=code_text: self._copy_code(t))
        header_layout.addWidget(copy_btn)
        layout.addWidget(header)

        editor = QPlainTextEdit()
        editor.setObjectName("aiCodeText")
        editor.setReadOnly(True)
        editor.setPlainText(code_text)
        editor.setLineWrapMode(QPlainTextEdit.NoWrap)
        editor.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        editor.setStyleSheet(_CODE_FRAME_STYLE)
        line_count = code_text.count("\n") + 1
        editor.setFixedHeight(min(320, 18 * line_count + 12))
        layout.addWidget(editor)
        return frame

    @staticmethod
    def _copy_code(text: str) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text)

    @staticmethod
    def _on_anchor_clicked(url: QUrl) -> None:
        scheme = (url.scheme() or "").lower()
        if scheme in ("http", "https", "mailto"):
            QDesktopServices.openUrl(url)
        else:
            logger.debug("AI 消息内部/未知链接已忽略: %s", url.toString())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        for i in range(self._layout.count()):
            widget = self._layout.itemAt(i).widget()
            if isinstance(widget, QTextBrowser):
                self._fit_height(widget)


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
            self.setText(
                self.fontMetrics().elidedText(
                    self._full_text, Qt.ElideMiddle, self.width()
                )
            )


class _FooterIconFilter(QObject):
    """footer 按钮 hover 图标切换过滤器：进入高亮、离开还原。"""

    def __init__(self, btn, idle_icon, hover_icon):
        super().__init__(btn)
        self._btn = btn
        self._idle = idle_icon
        self._hover = hover_icon

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Enter:
            self._btn.setIcon(self._hover)
        elif event.type() == QEvent.Leave:
            self._btn.setIcon(self._idle)
        return False


_CHAT_VIEW_RESET_STYLE = """
QScrollArea#aiChatCenter { background-color: #1a1b1d; border: none; }
QFrame { border: none; background: transparent; }
QLabel { border: none; background: transparent; }
QTextBrowser { border: none; }
QPlainTextEdit { border: none; }
QPushButton { border: none; }
"""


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
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setStyleSheet(_CHAT_VIEW_RESET_STYLE)

        self._container = QWidget()
        self._container.setStyleSheet("background: transparent;")
        self._layout = QVBoxLayout(self._container)
        self._layout.setContentsMargins(16, 16, 16, 16)
        self._layout.setSpacing(20)
        self._layout.addStretch(1)
        self.setWidget(self._container)

        self._stream_bubble: _MarkdownBubble | None = None
        self._stream_text = ""
        self._stream_flush_timer = QTimer(self)
        self._stream_flush_timer.setSingleShot(True)
        self._stream_flush_timer.setInterval(80)
        self._stream_flush_timer.timeout.connect(self._flush_stream_text)
        self._user_bubbles: list[QLabel] = []
        self._user_attachment_cards: list[QFrame] = []
        self._msg_seq = 0
        # task_id -> (card_frame, text_label, badge_label) 供原地更新（S7-3）
        self._task_cards: dict[str, tuple] = {}

    def _next_msg_id(self) -> str:
        self._msg_seq += 1
        return f"msg_{self._msg_seq}"

    def clear(self) -> None:
        """清空所有已显示的消息气泡，恢复到空白会话状态。"""
        self._stream_flush_timer.stop()
        while self._layout.count() > 1:
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._stream_bubble = None
        self._stream_text = ""
        self._user_bubbles = []
        self._user_attachment_cards = []
        self._task_cards = {}

    def _make_ai_footer(self, msg_id: str) -> QWidget:
        """AI 正文下方动作条：👍/👎 反馈 + ⋯ 沉淀菜单（静默色，hover 高亮）。"""
        bar = QWidget()
        bar.setStyleSheet(_AI_FOOTER_BTN_STYLE + "QWidget{background: transparent;}")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        up = QPushButton()
        down = QPushButton()
        more = QPushButton()
        for btn, icon_path in (
            (up, _THUMBS_UP_ICON),
            (down, _THUMBS_DOWN_ICON),
            (more, _MORE_ICON),
        ):
            btn.setObjectName("aiFooterBtn")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(22)
            btn.setIconSize(QSize(13, 13))
            if os.path.isfile(icon_path):
                self._bind_footer_icon(btn, icon_path)
            layout.addWidget(btn)
        layout.addStretch(1)

        up.clicked.connect(lambda _=False: self.feedback_submitted.emit(msg_id, "up"))
        down.clicked.connect(lambda _=False: self.feedback_submitted.emit(msg_id, "down"))
        more.clicked.connect(lambda _=False, b=more: self._show_curate_menu(b))
        return bar

    @staticmethod
    def _bind_footer_icon(btn: QPushButton, icon_path: str) -> None:
        """绑定 footer 按钮静默/高亮双态图标：idle #64748b，hover #cbd5e1。"""
        idle = tinted_svg_icon(icon_path, "#64748b", 13)
        hover = tinted_svg_icon(icon_path, "#cbd5e1", 13)
        btn.setIcon(idle)
        filt = _FooterIconFilter(btn, idle, hover)
        btn._icon_filter = filt  # 持有引用，防止被 GC 回收
        btn.installEventFilter(filt)

    def _show_curate_menu(self, anchor: QPushButton) -> None:
        menu = QMenu(self)
        menu.addAction("沉淀为纠偏", lambda: self.curate_requested.emit("nudge", ""))
        menu.addAction(
            "沉淀为快捷指令", lambda: self.curate_requested.emit("quick_action", "")
        )
        menu.addAction(
            "沉淀为项目规则", lambda: self.curate_requested.emit("project_rule", "")
        )
        menu.addAction(
            "沉淀为 eval 用例", lambda: self.curate_requested.emit("eval_case", "")
        )
        menu.addSeparator()
        kk_menu = menu.addMenu("归档到本页记忆")
        kk_menu.addAction(
            "本页长期记忆", lambda: self.curate_requested.emit("kk_memory", "")
        )
        kk_menu.addAction(
            "本页经验/排障", lambda: self.curate_requested.emit("kk_lesson", "")
        )
        kk_menu.addAction(
            "本页测试项", lambda: self.curate_requested.emit("kk_test_item", "")
        )
        kk_menu.addAction(
            "本页测试用例", lambda: self.curate_requested.emit("kk_test_case", "")
        )
        kk_menu.addAction(
            "本页快捷指令", lambda: self.curate_requested.emit("kk_quick_action", "")
        )
        menu.addSeparator()
        menu.addAction("管理本页记忆…", self.manage_memory_requested.emit)
        menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def _available_width(self) -> int:
        return max(120, self.viewport().width() - 32)

    def _fit_user_bubble(self, label: QLabel) -> None:
        label.setMaximumWidth(int(self._available_width() * 0.88))

    def _fit_user_attachment_card(self, card: QFrame) -> None:
        card.setFixedWidth(min(220, int(self._available_width() * 0.88)))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        for label in self._user_bubbles:
            if label is not None:
                self._fit_user_bubble(label)
        for card in self._user_attachment_cards:
            if card is not None:
                self._fit_user_attachment_card(card)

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

    def _append_html_bubble(self, html: str) -> QTextBrowser:
        view = QTextBrowser()
        view.setObjectName("aiBubbleAI")
        view.setStyleSheet(_BUBBLE_STYLE_AI)
        view.setOpenExternalLinks(True)
        view.setFrameShape(QFrame.NoFrame)
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        view.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        view.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        view.setHtml(html)
        doc = view.document()
        doc.setTextWidth(view.viewport().width())
        view.setMinimumHeight(int(doc.size().height()) + 12)
        self._insert_row(view)
        return view

    def _append_markdown_bubble(self, text: str) -> _MarkdownBubble:
        bubble = _MarkdownBubble()
        bubble.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        bubble.set_markdown(text)

        # 全新无气泡 AI 消息：左侧固定头像 + "AI Assistant" 身份名，下方正文与
        # 底部动作栏统一左缩进 40px，与系统日志对齐成一条参考线。
        block = QWidget()
        block.setStyleSheet("background: transparent;")
        block_layout = QVBoxLayout(block)
        block_layout.setContentsMargins(0, 0, 0, 0)
        block_layout.setSpacing(4)

        header = QWidget()
        header.setStyleSheet(_AI_HEADER_STYLE)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(12)
        avatar = QLabel()
        avatar.setObjectName("aiAvatar")
        avatar.setFixedSize(28, 28)
        avatar.setAlignment(Qt.AlignCenter)
        if os.path.isfile(_BOT_ICON):
            avatar.setPixmap(tinted_svg_pixmap(_BOT_ICON, "#3b82f6", 16))
        header_layout.addWidget(avatar, 0, Qt.AlignTop)
        name = QLabel("AI Assistant")
        name.setObjectName("aiName")
        header_layout.addWidget(name, 0, Qt.AlignVCenter)
        header_layout.addStretch(1)
        block_layout.addWidget(header)

        content = QWidget()
        content.setStyleSheet("background: transparent;")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(_AI_CONTENT_INDENT, 0, 0, 0)
        content_layout.setSpacing(4)
        content_layout.addWidget(bubble)
        block_layout.addWidget(content)

        bubble._content_layout = content_layout
        bubble._row = self._insert_row(block)
        return bubble

    def _remove_bubble(self, bubble) -> None:
        """删除一条 Markdown 气泡所在的整行（用于丢弃无文本的空气泡）。"""
        row = getattr(bubble, "_row", None)
        if row is None:
            return
        self._layout.removeWidget(row)
        row.setParent(None)
        row.deleteLater()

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
        icon.setFixedSize(30, 30)
        icon.setAlignment(Qt.AlignCenter)
        icon_color = {"pdf": "#f87171", "md": "#c4b5fd"}.get(kind, "#cbd5e1")
        if os.path.isfile(_ATTACHMENT_FILE_ICON):
            icon.setPixmap(tinted_svg_pixmap(_ATTACHMENT_FILE_ICON, icon_color, 20))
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

    def add_user_message(
        self, text: str, *, attachment_names: list[str] | None = None
    ) -> None:
        label = QLabel(text)
        label.setObjectName("aiBubbleUser")
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        label.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Maximum)
        label.setStyleSheet(_BUBBLE_STYLE_USER)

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
                stack_layout.addWidget(
                    self._make_user_attachment_card(name), 0, Qt.AlignRight
                )
            stack_layout.addWidget(label, 0, Qt.AlignRight)
            row_layout.addWidget(message_stack, 0, Qt.AlignTop)
        else:
            row_layout.addWidget(label, 0, Qt.AlignTop)
        self._user_bubbles.append(label)
        self._fit_user_bubble(label)
        self._layout.insertWidget(self._layout.count() - 1, row)
        QTimer.singleShot(0, lambda lb=label: self._fit_user_bubble(lb))
        self._scroll_to_bottom()

    def add_ai_message(self, text: str) -> _MarkdownBubble | None:
        # 模型本轮只发起工具调用、无文本输出时，不渲染空气泡（避免中间一串空白气泡）。
        if not (text or "").strip():
            return None
        bubble = self._append_markdown_bubble(text)
        self._attach_ai_footer(bubble)
        return bubble

    def _attach_ai_footer(self, bubble: _MarkdownBubble) -> None:
        """把动作栏挂到 AI 正文底部（与正文同样左缩进），紧贴文本。"""
        layout = getattr(bubble, "_content_layout", None)
        if layout is None:
            return
        layout.addWidget(self._make_ai_footer(self._next_msg_id()))
        self._scroll_to_bottom()

    def begin_stream_message(self) -> _MarkdownBubble:
        """开始一条流式 AI 气泡，返回气泡供增量更新。"""
        self._stream_flush_timer.stop()
        self._stream_bubble = self._append_markdown_bubble("▍")
        self._stream_text = ""
        return self._stream_bubble

    def append_stream_delta(self, chunk: str) -> None:
        """累计流式增量，按固定间隔合并刷新，避免逐 token 重建富文本控件。"""
        bubble = getattr(self, "_stream_bubble", None)
        if bubble is None:
            return
        self._stream_text = getattr(self, "_stream_text", "") + (chunk or "")
        if not self._stream_flush_timer.isActive():
            self._stream_flush_timer.start()

    def _flush_stream_text(self) -> None:
        bubble = getattr(self, "_stream_bubble", None)
        if bubble is None:
            return
        bubble.set_stream_text(self._stream_text + " ▍")
        self._scroll_to_bottom()

    def discard_stream_message(self) -> None:
        """出错时清理未完成的流式气泡：保留已收到的文本，去掉光标，不再追加。"""
        self._stream_flush_timer.stop()
        bubble = getattr(self, "_stream_bubble", None)
        if bubble is None:
            return
        text = getattr(self, "_stream_text", "")
        bubble.set_markdown(text or "（已中断）")
        self._stream_bubble = None
        self._stream_text = ""

    def end_stream_message(self, final_text: str = "") -> None:
        """结束流式气泡：写入最终全文（去掉光标），清理状态。

        本轮模型若只发起工具调用、无任何文本输出，则丢弃该空气泡，
        避免在动作流水之间留下一串空白气泡。
        """
        self._stream_flush_timer.stop()
        bubble = getattr(self, "_stream_bubble", None)
        if bubble is None:
            return
        text = final_text if final_text else getattr(self, "_stream_text", "")
        self._stream_bubble = None
        self._stream_text = ""
        if not (text or "").strip():
            self._remove_bubble(bubble)
            return
        bubble.set_markdown(text)
        self._attach_ai_footer(bubble)
        self._scroll_to_bottom()

    def add_analysis_message(self, result) -> QTextBrowser:
        """渲染结构化日志分析结果（F6.4：固定 HTML 组件，不走自由 Markdown）。"""
        severity = (getattr(result, "severity", "info") or "info").lower()
        color = _SEVERITY_COLORS.get(severity, "#8fa3c2")
        parts = [
            f'<div style="color:{color};font-weight:700;">'
            f'日志分析 · 严重度 {severity.upper()}'
            f'（置信度 {getattr(result, "confidence", 0.0):.0%}）</div>'
        ]
        summary = getattr(result, "summary", "")
        if summary:
            parts.append(f'<div style="margin-top:4px;">{_esc(summary)}</div>')
        parts.append(_html_list("证据", getattr(result, "evidence", [])))
        parts.append(_html_list("可能原因", getattr(result, "possible_causes", [])))
        parts.append(_html_list("建议", getattr(result, "suggested_actions", [])))
        html = "".join(p for p in parts if p)
        return self._append_html_bubble(html)

    def add_system_message(self, text: str) -> None:
        # 系统/动作流消息：配合 AI 头像布局左缩进 40px，与 AI 正文对齐成一条参考线；
        # 执行成功状态行首带绿色勾号（#34d399）。
        row = QWidget()
        row.setStyleSheet("background: transparent;")
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(_AI_CONTENT_INDENT, 0, 0, 0)
        row_layout.setSpacing(6)

        if self._is_success_text(text) and os.path.isfile(_CHECK_ICON):
            check = QLabel()
            check.setFixedSize(14, 14)
            check.setAlignment(Qt.AlignCenter)
            check.setStyleSheet("background: transparent;")
            check.setPixmap(tinted_svg_pixmap(_CHECK_ICON, "#34d399", 14))
            row_layout.addWidget(check, 0, Qt.AlignTop)

        label = QLabel(text)
        label.setObjectName("aiBubbleSys")
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        label.setStyleSheet(_BUBBLE_STYLE_SYS)
        label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        row_layout.addWidget(label, 1)

        self._layout.insertWidget(self._layout.count() - 1, row)
        self._scroll_to_bottom()

    @staticmethod
    def _is_success_text(text: str) -> bool:
        """判断系统消息是否为执行成功态（用于行首绿色勾号）。"""
        lowered = (text or "").lower()
        cues = ("applied", "ready", "exported", "switched", "cleared", "immediately")
        cn_cues = ("已应用", "已停止", "已发送", "已", "成功", "完成")
        return any(c in lowered for c in cues) or any(c in text for c in cn_cues)

    def add_system_action(self, text: str, button_text: str, callback) -> QPushButton:
        """系统消息 + 内联动作按钮（F5.5：应用后提供"撤销"入口）。

        返回按钮供调用方在动作完成后禁用/改文案。
        """
        container = QWidget()
        container.setObjectName("aiBubbleSys")
        container.setStyleSheet(_BUBBLE_STYLE_SYS)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)

        label = QLabel(text)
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
        """插入内联动作确认卡片（运行/拒绝/添加到白名单），返回卡片供面板接线。"""
        card = ActionConfirmCard(action_name, description, risk_level, arguments)
        card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        self._insert_row(card)
        return card

    def add_task_card(
        self, task_id: str, status: str, text: str, *, auto_resume: bool = False
    ) -> None:
        """插入/更新一张任务状态卡片（S7-3 / S8）。

        同一 task_id 重复调用为原地更新（status/text 变化即刷新），不重复插入；
        auto_resume=True 时显示"自动续跑"角标（S8-3）。
        """
        existing = self._task_cards.get(task_id)
        if existing is not None:
            _card, text_label, badge_label = existing
            text_label.setText(text)
            if auto_resume:
                badge_label.setText("自动续跑")
                badge_label.setVisible(True)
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

        badge_label = QLabel("自动续跑")
        badge_label.setObjectName("aiTaskCardBadge")
        badge_label.setVisible(auto_resume)
        layout.addWidget(badge_label, 0, Qt.AlignTop)

        self._task_cards[task_id] = (card, text_label, badge_label)
        self._insert_row(card)

    def _scroll_to_bottom(self) -> None:
        bar = self.verticalScrollBar()
        bar.setValue(bar.maximum())
        QTimer.singleShot(0, self._scroll_to_bottom_deferred)
        QTimer.singleShot(30, self._scroll_to_bottom_deferred)

    def _scroll_to_bottom_deferred(self) -> None:
        self._container.updateGeometry()
        self._layout.activate()
        bar = self.verticalScrollBar()
        bar.setValue(bar.maximum())
