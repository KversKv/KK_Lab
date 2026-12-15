# -*- coding: utf-8 -*-
"""SerialLogPanel — 统一串口日志面板组件。

主面板 / 额外内嵌面板 / 独立浮窗三处共用同一实现：
- 工具栏（Filter/Copy/Export/Save?/Clear/Auto-scroll，可注入前导控件）
- 过滤行（full=Regex/Case/Invert/Highlight/前后文；simple=仅关键字，引擎一致）
- QTextEdit 日志区（append/着色/最大行数/100ms 批量刷新）
- auto-scroll（离底 5px 检测 + appending 守卫 + 冻结恢复）
- Copy/Export/Clear + RX/TX 字节计数状态栏

差异通过构造参数与钩子注入：
- entry_renderer(base_html, line_no, apply_filter_highlight)：主面板加行号/右键高亮
- ntp_timestamp_provider()：主面板 NTP 时间戳
- raw_appended 信号：主面板写日志文件
- export_fast_path()：主面板导出时优先复制临时日志
- save_toggled 信号：主面板手动保存开关
- clicked 信号：焦点切换（主面板/额外面板）
"""

import os
import re
import time
from datetime import datetime

from PySide6.QtWidgets import (
    QApplication, QCheckBox, QFileDialog, QFrame, QGraphicsDropShadowEffect,
    QHBoxLayout, QLabel, QMenu, QPushButton, QSpinBox, QTextEdit,
    QVBoxLayout, QWidget,
)
from PySide6.QtCore import QEvent, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAction, QColor, QKeySequence, QShortcut, QTextCharFormat, QTextCursor,
    QTextDocument,
)

from log_config import get_logger
from ui.utils.icon_utils import tinted_svg_icon as _tinted_svg_icon
from ui.modules.serialCom_module.file_dialog_memory import (
    initial_save_path, last_value, remember_path, remember_value,
)
from ui.modules.serialCom_module.serial_style import (
    _SC_HIGHLIGHT_PALETTE,
    _SVG_LOGS_DIR,
    _SVG_SERIAL_DIR,
    _CLR_BG_CARD,
    _CLR_BORDER,
    _CLR_BORDER_HOVER,
    _CLR_ERROR,
    _CLR_FILTER_BG,
    _CLR_FILTER_BORDER,
    _CLR_FILTER_TEXT,
    _CLR_INPUT_TEXT,
    _CLR_RX,
    _CLR_TEXT_ACCENT,
    _CLR_TEXT_BODY,
    _CLR_TEXT_BTN_LOG,
    _CLR_TEXT_INFO,
    _CLR_TEXT_LINENO,
    _CLR_TEXT_MUTED,
    _CLR_TEXT_TIME,
    _CLR_TX,
    _CLR_WARNING,
    _UI_FONT,
    SERIAL_SCROLLBAR_STYLE,
    auto_scroll_icon_colors,
    checkbox_style,
    compact_spinbox_style,
    filter_match_label_style,
    log_document_style,
    log_edit_style,
    log_frame_style,
    log_icon_button_style,
    log_title_icon_color,
    log_title_style,
    section_card_shadow,
    separator_style,
    small_label_style,
    status_bar_style,
    status_label_style,
    transparent_background_style,
    SerialHistoryComboBox,
)

logger = get_logger(__name__)


def sc_format_bytes(prefix, n):
    if n < 1024:
        return f"{prefix}: {n} B"
    elif n < 1024 * 1024:
        return f"{prefix}: {n / 1024:.1f} KB"
    else:
        return f"{prefix}: {n / (1024 * 1024):.2f} MB"


_RX_CTRL_ESCAPE_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_RX_HEX_ESCAPE_RE = re.compile(r"\\x([0-9a-fA-F]{2})")


def ascii_display_text(data: bytes) -> str:
    """ASCII 显示：可打印文本保留，非法 UTF-8 字节与控制字符转 \\xHH HEX 转义（如芯片握手帧）。"""
    text = data.decode("utf-8", errors="backslashreplace")
    text = _RX_CTRL_ESCAPE_RE.sub(lambda m: f"\\x{ord(m.group(0)):02X}", text)
    return _RX_HEX_ESCAPE_RE.sub(lambda m: f"\\x{m.group(1).upper()}", text)


_RX_HEX_RUN_RE = re.compile(r"(?:\\x[0-9A-F]{2})+")

_HTML_TAG_SPLIT_RE = re.compile(r"(<[^>]*>)")


def preserve_html_spaces(html: str) -> str:
    """QTextEdit.append 富文本解析会折叠连续空格并丢弃行首空格，
    将标签外的空格转为 &nbsp; 以保留固件 %4u/%9u 等格式化对齐。"""
    parts = _HTML_TAG_SPLIT_RE.split(html)
    for idx, seg in enumerate(parts):
        if seg and not seg.startswith("<") and " " in seg:
            parts[idx] = seg.replace(" ", "&nbsp;")
    return "".join(parts)


def split_ascii_hex_segments(display: str):
    """切分 ascii_display_text() 结果为 [(is_hex, 文本), ...]；HEX 段格式如 'BE 19 03'。

    夹在二进制段之间且不含换行的可打印空洞（如握手帧内 0x50='P'）
    整体并入 HEX 段，避免一帧被劈成多段。
    """
    parts = []
    pos = 0
    for m in _RX_HEX_RUN_RE.finditer(display):
        if m.start() > pos:
            parts.append((False, display[pos:m.start()]))
        parts.append((True, bytes.fromhex(m.group(0).replace("\\x", ""))))
        pos = m.end()
    if pos < len(display):
        parts.append((False, display[pos:]))

    n = len(parts)
    result = []
    buf = bytearray()
    for i, (is_hex, seg) in enumerate(parts):
        hole = (not is_hex) and 0 < i < n - 1 and "\n" not in seg
        if is_hex or hole:
            buf += seg if is_hex else seg.encode("utf-8")
            continue
        if buf:
            result.append((True, bytes(buf).hex(" ").upper()))
            buf = bytearray()
        result.append((False, seg))
    if buf:
        result.append((True, bytes(buf).hex(" ").upper()))
    return result


class _FilterHistoryComboBox(SerialHistoryComboBox):
    """搜索历史下拉：弹层打开前同步共享历史项（三处容器共享同一份历史）。"""

    def showPopup(self):
        edit_text = self.currentText()
        self.blockSignals(True)
        self.clear()
        self.addItems(SerialLogPanel.filter_history)
        self.setCurrentIndex(-1)
        self.setEditText(edit_text)
        self.blockSignals(False)
        super().showPopup()


class SerialLogPanel(QFrame):
    """统一串口日志面板（QFrame#scLogFrame，三处容器共用）。"""

    clicked = Signal()
    raw_appended = Signal(str)
    save_toggled = Signal(bool)
    cleared = Signal()
    display_font_zoomed = Signal(int)

    # 搜索历史（类级共享：主面板/额外面板/独立浮窗共用；宿主经 filter_history 键持久化）
    filter_history = []

    _AUTO_COLORS = (
        ("[ERROR]", _CLR_ERROR),
        ("[WARN]", _CLR_WARNING),
        ("[INFO]", _CLR_TEXT_INFO),
        ("[TX]", _CLR_TX),
        ("[RX]", _CLR_RX),
    )

    def __init__(self, title="Serial Log", parent=None, *,
                 filter_mode="full",
                 show_save_button=False,
                 show_title=True,
                 status_bar="primary",
                 compact_toolbar=False,
                 with_border=False,
                 with_shadow=False,
                 max_lines=10000,
                 show_timestamp=True,
                 notify_on_copy_export=False,
                 edit_padding=None,
                 port_text=None,
                 baud_text=None):
        super().__init__(parent)
        self.setObjectName("scLogFrame")
        self.setStyleSheet(log_frame_style(with_border=with_border))

        if with_shadow:
            shadow_cfg = section_card_shadow()
            if shadow_cfg:
                shadow = QGraphicsDropShadowEffect(self)
                shadow.setBlurRadius(shadow_cfg["blur_radius"])
                shadow.setOffset(shadow_cfg["offset_x"], shadow_cfg["offset_y"])
                shadow.setColor(QColor(*shadow_cfg["color"]))
                self.setGraphicsEffect(shadow)

        # --- 日志存储 / 状态 ---
        self.filter_mode = filter_mode
        self.max_lines = max(1, int(max_lines))
        self.show_timestamp = bool(show_timestamp)
        # ASCII 模式下二进制段是否以 [RX(HEX)] 行显示（宿主 Show Raw HEX 开关驱动）
        self.show_raw_hex = True
        self.notify_on_copy_export = bool(notify_on_copy_export)
        self.all_logs = []          # [(raw, html, line_no)]
        self.pending_html = []
        self._unfiltered_document = None
        self._unfiltered_view_state = None
        self._display_font_family = None
        self._display_font_size = 14
        self.log_line_counter = 0
        self.auto_scroll = True
        self.appending = False
        self._user_scroll_input_ts = 0.0
        self.rx_bytes = 0
        self.tx_bytes = 0
        # 过滤状态
        self.filter_applied_pattern = ""
        self.filter_applied_use_regex = False
        self.filter_applied_case = False
        self.filter_applied_invert = False
        self.filter_applied_highlight_only = False
        self.filter_applied_before = 0
        self.filter_applied_after = 0
        self.filter_dirty = False
        self.filter_last_count = 0
        # ↑/↓ 终端式历史导航状态（idx=-1 表示未在浏览，stash 保存浏览前的输入）
        self._filter_hist_nav_idx = -1
        self._filter_hist_nav_stash = ""
        # 右键关键词高亮（组件级，三处容器各自独立）：[{"keyword","bg","fg"}]
        self.highlight_keywords = []
        # 显示暂停（Pause 新语义）：True 时数据照常入 all_logs/写文件，但不渲染；
        # 恢复时全量重建视图，日志不丢失
        self.display_paused = False
        # 宿主钩子
        self.ntp_timestamp_provider = None   # callable() -> str
        self.entry_renderer = None           # callable(base_html, line_no, apply_filter_highlight) -> html
        self.export_fast_path = None         # callable() -> str | None
        self.context_menu_extra = None       # callable(QMenu)：宿主向日志右键菜单追加自定义项

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._build_toolbar(layout, title, show_title, show_save_button, compact_toolbar)
        self._build_filter_row(layout)
        self._build_log_edit(layout, edit_padding, compact_toolbar)
        if self.filter_mode == "full":
            for spin in (self.filter_before_spin, self.filter_after_spin):
                spin.installEventFilter(self)
                spin.lineEdit().installEventFilter(self)
        self._build_status_bar(layout, status_bar, port_text, baud_text)

        self._flush_timer = QTimer(self)
        self._flush_timer.setInterval(100)
        self._flush_timer.timeout.connect(self.flush_pending)
        self._flush_timer.start()

    # ------------------------------------------------------------------ UI 构建

    def _build_toolbar(self, layout, title, show_title, show_save_button, compact):
        toolbar = QHBoxLayout()
        if compact:
            toolbar.setContentsMargins(6, 4, 6, 2)
            toolbar.setSpacing(4)
        else:
            toolbar.setContentsMargins(12, 10, 12, 8)
            toolbar.setSpacing(8)
        self._toolbar = toolbar

        if show_title:
            icon_label = QLabel()
            icon = _tinted_svg_icon(os.path.join(_SVG_LOGS_DIR, "logs.svg"), log_title_icon_color(), 14)
            if not icon.isNull():
                icon_label.setPixmap(icon.pixmap(14, 14))
            icon_label.setFixedSize(16, 16)
            icon_label.setStyleSheet(transparent_background_style())
            toolbar.addWidget(icon_label)

            self.title_label = QLabel(title)
            self.title_label.setStyleSheet(log_title_style())
            toolbar.addWidget(self.title_label)
        else:
            self.title_label = None

        toolbar.addStretch()
        self._buttons_anchor = toolbar.count()  # 标准按钮插入起点（前导控件插在它前面）

        self.filter_btn = self._make_log_btn(
            "filter.svg", "Filter\nShow only log lines matching a keyword or regex",
            checkable=True, checked_variant="blue",
        )
        self.filter_btn.clicked.connect(self.set_filter_visible)
        self._add_toolbar_btn(self.filter_btn)

        self.copy_btn = self._make_log_btn("copy.svg", "Copy\nCopy all current log content to the clipboard")
        self.copy_btn.clicked.connect(self.copy_logs)
        self._add_toolbar_btn(self.copy_btn)

        self.export_btn = self._make_log_btn("export.svg", "Export\nSave the current log content as a file")
        self.export_btn.clicked.connect(self.export_logs)
        self._add_toolbar_btn(self.export_btn)

        self.save_btn = None
        if show_save_button:
            self.save_btn = self._make_log_btn(
                "save.svg", "Save\nSave logs to a file and keep appending new logs",
                checkable=True, checked_variant="blue",
            )
            # clicked 可能以 0 参发射（默认参数机制），直连 emit 会缺参报 TypeError；
            # 统一以按钮当前勾选态发射 save_toggled(bool)
            self.save_btn.clicked.connect(
                lambda checked=False: self.save_toggled.emit(self.save_btn.isChecked())
            )
            self._add_toolbar_btn(self.save_btn)

        self.clear_btn = self._make_log_btn("trash.svg", "Clear\nClear all log content in the console")
        self.clear_btn.clicked.connect(self.clear_logs)
        self._add_toolbar_btn(self.clear_btn)

        self.scroll_lock_btn = self._make_log_btn(
            "auto-scroll.svg", "Auto-scroll\nAutomatically scroll to the latest log line",
            checkable=True, checked_variant="green",
        )
        self.scroll_lock_btn.setChecked(True)
        self._bind_toggle_icon(
            self.scroll_lock_btn,
            os.path.join(_SVG_LOGS_DIR, "auto-scroll.svg"),
            auto_scroll_icon_colors(), 14,
        )
        self.scroll_lock_btn.clicked.connect(self._on_scroll_btn_clicked)
        self._add_toolbar_btn(self.scroll_lock_btn)

        layout.addLayout(toolbar)

    @staticmethod
    def _make_log_btn(svg_name, tooltip, checkable=False, checked_variant=None):
        btn = QPushButton("")
        btn.setCursor(Qt.PointingHandCursor)
        btn.setStyleSheet(log_icon_button_style(checked_variant=checked_variant, padding="6px"))
        icon = _tinted_svg_icon(os.path.join(_SVG_LOGS_DIR, svg_name), _CLR_TEXT_BTN_LOG, 14)
        if not icon.isNull():
            btn.setIcon(icon)
        btn.setIconSize(QSize(14, 14))
        btn.setToolTip(tooltip)
        if checkable:
            btn.setCheckable(True)
        return btn

    @staticmethod
    def _bind_toggle_icon(btn, svg_path, colors, size):
        normal_color = colors.get("normal")
        checked_color = colors.get("checked")

        def _apply(checked):
            icon = _tinted_svg_icon(svg_path, checked_color if checked else normal_color, size)
            if not icon.isNull():
                btn.setIcon(icon)

        btn.toggled.connect(_apply)
        _apply(btn.isChecked())

    def _add_toolbar_btn(self, btn):
        self._toolbar.addWidget(btn)

    def add_toolbar_leading(self, widget):
        """在标准按钮组之前插入自定义控件（如独立浮窗的状态标签/Connect 按钮）。"""
        self._toolbar.insertWidget(self._buttons_anchor, widget)
        self._buttons_anchor += 1

    def _build_filter_row(self, layout):
        row = QWidget()
        row.setVisible(False)
        row.setStyleSheet(transparent_background_style())
        self.filter_row = row

        self.filter_history_combo = _FilterHistoryComboBox()
        self.filter_history_combo.setEditable(True)
        self.filter_history_combo.setInsertPolicy(SerialHistoryComboBox.NoInsert)
        self.filter_history_combo.setFixedHeight(34)
        self.filter_input = self.filter_history_combo.lineEdit()
        self.filter_input.setClearButtonEnabled(False)
        self.filter_input.textEdited.connect(lambda *_: self._filter_hist_nav_reset())
        self.filter_input.installEventFilter(self)
        self.filter_history_combo.installEventFilter(self)
        self.filter_match_label = QLabel("")
        self.filter_match_label.setStyleSheet(filter_match_label_style())

        if self.filter_mode == "full":
            self.filter_input.setPlaceholderText(
                "Enter keyword or regex, press Enter to filter (\u2191/\u2193 for history)..."
            )
            root = QVBoxLayout(row)
            root.setContentsMargins(12, 0, 12, 8)
            root.setSpacing(6)

            fl = QHBoxLayout()
            fl.setContentsMargins(0, 0, 0, 0)
            fl.setSpacing(8)
            fl.addWidget(self.filter_history_combo, 1)
            fl.addWidget(self.filter_match_label)
            root.addLayout(fl)

            opts = QHBoxLayout()
            opts.setContentsMargins(0, 0, 0, 0)
            opts.setSpacing(10)

            chk_style = checkbox_style(os.path.join(_SVG_SERIAL_DIR, "checkmark.svg").replace("\\", "/"))
            self.filter_regex_cb = QCheckBox("Regex")
            self.filter_regex_cb.setStyleSheet(chk_style)
            self.filter_regex_cb.setToolTip("Enable regex matching")
            opts.addWidget(self.filter_regex_cb)

            self.filter_case_cb = QCheckBox("Match Case")
            self.filter_case_cb.setStyleSheet(chk_style)
            opts.addWidget(self.filter_case_cb)

            self.filter_invert_cb = QCheckBox("Invert")
            self.filter_invert_cb.setStyleSheet(chk_style)
            self.filter_invert_cb.setToolTip("Show non-matching lines")
            opts.addWidget(self.filter_invert_cb)

            self.filter_highlight_only_cb = QCheckBox("Highlight Only")
            self.filter_highlight_only_cb.setStyleSheet(chk_style)
            self.filter_highlight_only_cb.setToolTip(
                "Keep all logs visible, highlight matching text instead of filtering lines"
            )
            opts.addWidget(self.filter_highlight_only_cb)

            opts.addSpacing(8)
            sep = QFrame()
            sep.setFrameShape(QFrame.VLine)
            sep.setFixedHeight(14)
            sep.setStyleSheet(separator_style(transparent=True))
            opts.addWidget(sep)
            opts.addSpacing(4)

            before_lbl = QLabel("Before")
            before_lbl.setStyleSheet(small_label_style())
            opts.addWidget(before_lbl)
            self.filter_before_spin = QSpinBox()
            self.filter_before_spin.setRange(0, 999)
            self.filter_before_spin.setValue(0)
            self.filter_before_spin.setFixedHeight(24)
            self.filter_before_spin.setToolTip("Show N lines before matched lines")
            self.filter_before_spin.setStyleSheet(compact_spinbox_style(padding="0px 2px"))
            self.filter_before_spin.ensurePolished()
            self.filter_before_spin.setMinimumWidth(self.filter_before_spin.sizeHint().width())
            opts.addWidget(self.filter_before_spin)
            before_unit = QLabel("lines")
            before_unit.setStyleSheet(small_label_style(size=11))
            opts.addWidget(before_unit)

            opts.addSpacing(4)

            after_lbl = QLabel("After")
            after_lbl.setStyleSheet(small_label_style())
            opts.addWidget(after_lbl)
            self.filter_after_spin = QSpinBox()
            self.filter_after_spin.setRange(0, 999)
            self.filter_after_spin.setValue(0)
            self.filter_after_spin.setFixedHeight(24)
            self.filter_after_spin.setToolTip("Show N lines after matched lines")
            self.filter_after_spin.setStyleSheet(compact_spinbox_style(padding="0px 2px"))
            self.filter_after_spin.ensurePolished()
            self.filter_after_spin.setMinimumWidth(self.filter_after_spin.sizeHint().width())
            opts.addWidget(self.filter_after_spin)
            after_unit = QLabel("lines")
            after_unit.setStyleSheet(small_label_style(size=11))
            opts.addWidget(after_unit)

            opts.addStretch()
            root.addLayout(opts)

            self.filter_input.textChanged.connect(self._update_pending_hint)
            self.filter_regex_cb.toggled.connect(self._update_pending_hint)
            self.filter_case_cb.toggled.connect(self._update_pending_hint)
            self.filter_invert_cb.toggled.connect(self._update_pending_hint)
            self.filter_highlight_only_cb.toggled.connect(self._update_pending_hint)
            self.filter_before_spin.valueChanged.connect(self._update_pending_hint)
            self.filter_after_spin.valueChanged.connect(self._update_pending_hint)
        else:
            self.filter_input.setPlaceholderText("Enter keyword or regex (\u2191/\u2193 for history)...")
            fl = QHBoxLayout(row)
            fl.setContentsMargins(6, 0, 6, 4)
            fl.setSpacing(6)
            fl.addWidget(self.filter_history_combo, 1)
            fl.addWidget(self.filter_match_label)
            self.filter_regex_cb = None
            self.filter_case_cb = None
            self.filter_invert_cb = None
            self.filter_highlight_only_cb = None
            self.filter_before_spin = None
            self.filter_after_spin = None

        self.filter_input.returnPressed.connect(self.apply_filter)
        layout.addWidget(row)

    def _build_log_edit(self, layout, edit_padding, compact):
        padding = edit_padding if edit_padding is not None else ("6px 8px" if compact else "8px 10px")
        self._log_edit_padding = padding
        self.log_edit = QTextEdit()
        self.log_edit.setReadOnly(True)
        self.log_edit.setContextMenuPolicy(Qt.CustomContextMenu)
        self.log_edit.setStyleSheet(log_edit_style(padding=padding) + SERIAL_SCROLLBAR_STYLE)
        self.log_edit.document().setDefaultStyleSheet(log_document_style())
        self.log_edit.document().setMaximumBlockCount(self.max_lines)
        layout.addWidget(self.log_edit, 1)

        if self.log_edit.verticalScrollBar():
            self.log_edit.verticalScrollBar().valueChanged.connect(self._on_user_scroll)
            self.log_edit.verticalScrollBar().installEventFilter(self)
        self.log_edit.viewport().installEventFilter(self)

        # 右键菜单（Highlight 关键词 + 宿主追加项）
        self.log_edit.customContextMenuRequested.connect(self._on_log_context_menu)

        self._filter_shortcut = QShortcut(QKeySequence("Ctrl+F"), self)
        self._filter_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self._filter_shortcut.activated.connect(self._on_filter_shortcut)
        self._font_zoom_shortcuts = []
        for sequence, delta in (("Ctrl++", 1), ("Ctrl+=", 1), ("Ctrl+-", -1)):
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(Qt.WidgetWithChildrenShortcut)
            shortcut.activated.connect(lambda delta=delta: self.zoom_display_font(delta))
            self._font_zoom_shortcuts.append(shortcut)

        # 点击上报（焦点切换用），保留原 selection 行为
        _orig_press = self.log_edit.mousePressEvent

        def _press(event, orig=_orig_press):
            self.clicked.emit()
            orig(event)

        self.log_edit.mousePressEvent = _press

    def _build_status_bar(self, layout, kind, port_text, baud_text):
        self.status_bar = None
        self.status_port_label = None
        self.status_baud_label = None
        self.status_rx_label = None
        self.status_tx_label = None
        self.status_autobaud_label = None

        if kind in ("primary", "basic"):
            frame = QFrame()
            frame.setObjectName("scStatusBar")
            frame.setStyleSheet(status_bar_style())
            sb = QHBoxLayout(frame)
            if kind == "primary":
                frame.setFixedHeight(32)
                sb.setContentsMargins(12, 3, 12, 3)
                sb.setSpacing(18)
            else:
                frame.setFixedHeight(30)
                sb.setContentsMargins(12, 2, 12, 2)
                sb.setSpacing(16)

            self.status_port_label = QLabel(port_text or ("\u2022 Port: Unconnected" if kind == "primary" else "Port: Unconnected"))
            self.status_port_label.setStyleSheet(status_label_style("error", compact=True))
            sb.addWidget(self.status_port_label)

            self.status_baud_label = QLabel(baud_text or ("Baud rate (bps): -" if kind == "primary" else "Baud rate: -"))
            self.status_baud_label.setStyleSheet(status_label_style("muted", compact=(kind == "primary")))
            sb.addWidget(self.status_baud_label)

            self.status_rx_label = QLabel("RX: 0 B")
            self.status_rx_label.setStyleSheet(status_label_style("rx", compact=True))
            sb.addWidget(self.status_rx_label)

            self.status_tx_label = QLabel("TX: 0 B")
            self.status_tx_label.setStyleSheet(status_label_style("tx", compact=True))
            sb.addWidget(self.status_tx_label)

            if kind == "primary":
                self.status_autobaud_label = QLabel("")
                self.status_autobaud_label.setStyleSheet(status_label_style("accent", compact=True))
                self.status_autobaud_label.setVisible(False)
                sb.addWidget(self.status_autobaud_label)

            sb.addStretch()
            self.status_bar = frame
            layout.addWidget(frame)
        elif kind == "rxtx":
            row_widget = QWidget()
            row = QHBoxLayout(row_widget)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(8)
            _style = f"color: {_CLR_TEXT_MUTED}; font-size: 11px;"
            self.status_rx_label = QLabel("RX: 0 B")
            self.status_rx_label.setStyleSheet(_style)
            self.status_tx_label = QLabel("TX: 0 B")
            self.status_tx_label.setStyleSheet(_style)
            row.addWidget(self.status_rx_label)
            row.addWidget(self.status_tx_label)
            row.addStretch()
            self.status_bar = row_widget
            layout.addWidget(row_widget)

    # ------------------------------------------------------------------ 点击上报

    def mousePressEvent(self, event):
        self.clicked.emit()
        super().mousePressEvent(event)

    # ------------------------------------------------------------------ 追加 / 渲染

    def _auto_color(self, message):
        for tag, color in self._AUTO_COLORS:
            if tag in message:
                return color
        return _CLR_TEXT_BODY

    def append_log(self, message, color=None):
        """追加一条日志（color=None 时按 [TAG] 自动着色）。"""
        if color is None:
            color = self._auto_color(message)
        self.log_line_counter += 1
        line_no = self.log_line_counter
        ts = datetime.now().strftime("%H:%M:%S.%f")[:-3] if self.show_timestamp else ""
        ntp_ts = self.ntp_timestamp_provider() if self.ntp_timestamp_provider else ""
        escaped = message.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        ts_html = f'<span style="color:{_CLR_TEXT_TIME};">{ts}</span> ' if ts else ""
        ntp_html = (
            f'<span style="color:{_CLR_TEXT_ACCENT};">[NTP]</span> '
            f'<span style="color:{_CLR_TEXT_TIME};">{ntp_ts}</span> '
            if ntp_ts else ""
        )
        html = f'{ts_html}{ntp_html}<span style="color:{color};">{escaped}</span>'
        prefix = ts
        if ntp_ts:
            prefix = f"{prefix} [NTP] {ntp_ts}" if prefix else f"[NTP] {ntp_ts}"
        raw = f"{prefix} {message}" if prefix else message

        self.all_logs.append((raw, html, line_no))
        if len(self.all_logs) > self.max_lines:
            del self.all_logs[:-self.max_lines]
        self.raw_appended.emit(raw)

        if self.display_paused:
            if self._unfiltered_document is not None:
                self.pending_html.append(self.render_entry(html, line_no))
            return
        if self._unfiltered_document is not None:
            self.pending_html.append(self.render_entry(html, line_no))
        if self.is_filter_active():
            self.filter_dirty = True
        elif self._unfiltered_document is None:
            self.pending_html.append(
                self.render_entry(html, line_no, apply_filter_highlight=self.is_highlight_only_active())
            )

    def append_rx_data(self, data: bytes):
        """接收字节流：计数 + 文本按行追加 [RX]，二进制段以 [RX(HEX)] 显示（额外面板/独立浮窗路径）。"""
        self.add_rx_bytes(len(data))
        display = ascii_display_text(data)
        for is_hex, seg in split_ascii_hex_segments(display):
            if is_hex:
                if self.show_raw_hex:
                    self.append_log(f"[RX(HEX)] {seg}", _CLR_RX)
                continue
            for line in seg.splitlines():
                if line.strip():
                    self.append_log(f"[RX] {line}", _CLR_RX)

    def render_entry(self, base_html, line_no, apply_filter_highlight=False):
        if self.entry_renderer is not None:
            html = self.entry_renderer(base_html, line_no, apply_filter_highlight)
        else:
            html = self.default_render_entry(base_html, line_no, apply_filter_highlight)
        return preserve_html_spaces(html)

    def default_render_entry(self, base_html, line_no, apply_filter_highlight=False):
        return self.apply_highlights(base_html, apply_filter_highlight)

    def apply_highlights(self, html, apply_filter_highlight=False):
        """统一应用过滤高亮 + 右键关键词高亮（主面板 entry_renderer 亦复用）。"""
        if apply_filter_highlight and self.filter_applied_pattern:
            html = self.html_with_filter_highlight(
                html, self.filter_applied_pattern,
                self.filter_applied_use_regex, self.filter_applied_case,
            )
        return self.apply_keyword_highlights(html)

    def apply_keyword_highlights(self, html):
        """对所有右键高亮关键词着色，多关键词使用不同颜色。"""
        if not self.highlight_keywords:
            return html
        keywords = [kw["keyword"] for kw in self.highlight_keywords]
        try:
            combined = re.compile(
                '|'.join(re.escape(k) for k in keywords), re.IGNORECASE
            )
        except re.error:
            return html
        kw_lower_map = {}
        for kw_info in self.highlight_keywords:
            kw_lower_map[kw_info["keyword"].lower()] = kw_info

        parts = re.split(r'(<[^>]*>)', html)
        for idx, seg in enumerate(parts):
            if not seg or seg.startswith('<'):
                continue
            def _replace(m):
                matched = m.group(0)
                info = kw_lower_map.get(matched.lower())
                if info is None:
                    return matched
                return (
                    f'<span style="background-color:{info["bg"]};'
                    f'color:{info["fg"]};'
                    f'border-radius:2px;padding:0 1px;">{matched}</span>'
                )
            try:
                parts[idx] = combined.sub(_replace, seg)
            except re.error:
                continue
        return ''.join(parts)

    @staticmethod
    def html_with_filter_highlight(html, pattern, use_regex, case_sensitive):
        if not pattern:
            return html
        try:
            flags = 0 if case_sensitive else re.IGNORECASE
            source = pattern if use_regex else re.escape(pattern)
            compiled = re.compile(source, flags)
        except re.error:
            return html

        wrap_open = (
            f'<span style="background-color:{_CLR_FILTER_BG};'
            f'color:{_CLR_FILTER_TEXT};'
            f'border:1px solid {_CLR_FILTER_BORDER};'
            f'border-radius:2px;padding:0 1px;">'
        )
        wrap_close = '</span>'

        parts = re.split(r'(<[^>]*>)', html)
        for idx, seg in enumerate(parts):
            if not seg or seg.startswith('<'):
                continue
            try:
                parts[idx] = compiled.sub(
                    lambda m: f'{wrap_open}{m.group(0)}{wrap_close}', seg
                )
            except re.error:
                continue
        return ''.join(parts)

    # ------------------------------------------------------------------ 批量刷新

    def flush_pending(self):
        if self._unfiltered_document is not None:
            self._flush_unfiltered_pending()
        if self.is_filter_active():
            if self.filter_dirty:
                self.filter_dirty = False
                if self.filter_applied_before == 0 and self.filter_applied_after == 0:
                    self._flush_filter_incremental()
                else:
                    self.apply_filter()
        elif self._unfiltered_document is None and self.pending_html:
            batch = self.pending_html[:200]
            del self.pending_html[:200]
            self._append_html_batch(batch)

    def _flush_unfiltered_pending(self, batch_size=200):
        if self._unfiltered_document is None or not self.pending_html:
            return
        batch = self.pending_html[:] if batch_size is None else self.pending_html[:batch_size]
        del self.pending_html[:len(batch)]
        self._append_document_html(self._unfiltered_document, batch)

    def _sync_document_block_cap(self, doc):
        # Auto-scroll 关闭(用户向上翻阅)期间暂停顶部裁行: 否则 maximumBlockCount 会把用户
        # 正在阅读的内容逐批挤出缓冲区, 滚动条到顶后视图被迫前移, 看起来仍在"自动滚动"。
        # 用 4x 硬上限兜底防内存无限增长; 恢复 Auto-scroll 时回到 max_lines 并裁掉多余行。
        cap = self.max_lines if self.auto_scroll else self.max_lines * 4
        if doc.maximumBlockCount() != cap:
            doc.setMaximumBlockCount(cap)

    def _sync_doc_block_cap(self):
        self._sync_document_block_cap(self.log_edit.document())
        if self._unfiltered_document is not None:
            self._sync_document_block_cap(self._unfiltered_document)

    @staticmethod
    def _append_document_html(doc, html_list):
        if not html_list:
            return
        cursor = QTextCursor(doc)
        cursor.movePosition(QTextCursor.End)
        cursor.beginEditBlock()
        if not doc.isEmpty():
            cursor.insertBlock()
        cursor.insertHtml(
            "".join(f'<div style="line-height: normal;">{html}</div>' for html in html_list)
        )
        cursor.endEditBlock()

    def _append_html_batch(self, html_list):
        if not html_list:
            return
        self._sync_doc_block_cap()
        sb = self.log_edit.verticalScrollBar()
        prev_value = sb.value() if sb else 0
        anchor_cursor = None
        anchor_y = 0
        if sb and not self.auto_scroll:
            anchor_cursor = self.log_edit.cursorForPosition(QPoint(0, 0))
            anchor_y = self.log_edit.cursorRect(anchor_cursor).y()
        self.appending = True
        self.log_edit.setUpdatesEnabled(False)
        try:
            self._append_document_html(self.log_edit.document(), html_list)
            if self.auto_scroll:
                self.scroll_to_bottom()
            elif sb:
                sb.setValue(prev_value)
                if anchor_cursor is not None:
                    anchor_delta = self.log_edit.cursorRect(anchor_cursor).y() - anchor_y
                    if anchor_delta:
                        sb.setValue(sb.value() + anchor_delta)
        finally:
            self.log_edit.setUpdatesEnabled(True)
            self.appending = False

    def _flush_filter_incremental(self):
        pattern = self.filter_applied_pattern
        if not pattern:
            return
        compiled = self._compile_matcher(
            pattern, self.filter_applied_use_regex, self.filter_applied_case
        )

        start_idx = self.filter_last_count
        new_html = []
        new_match_count = 0
        for i in range(start_idx, len(self.all_logs)):
            raw = self.all_logs[i][0]
            if self._entry_matches(compiled, raw, pattern,
                                   self.filter_applied_use_regex,
                                   self.filter_applied_case,
                                   self.filter_applied_invert):
                new_match_count += 1
                new_html.append(self.render_entry(
                    self.all_logs[i][1], self.all_logs[i][2],
                    apply_filter_highlight=not self.filter_applied_invert,
                ))

        self.filter_last_count = len(self.all_logs)
        prev_text = self.filter_match_label.text()
        prev_count = 0
        if prev_text.startswith("Matched: "):
            try:
                prev_count = int(prev_text.split(":")[1].strip().split()[0])
            except (ValueError, IndexError):
                pass
        self.filter_match_label.setText(f"Matched: {prev_count + new_match_count} lines")

        if new_html:
            self._append_html_batch(new_html)

    # ------------------------------------------------------------------ 过滤

    @staticmethod
    def _compile_matcher(pattern, use_regex, case_sensitive):
        if not use_regex:
            return None
        try:
            flags = 0 if case_sensitive else re.IGNORECASE
            return re.compile(pattern, flags)
        except re.error:
            return None

    @staticmethod
    def _entry_matches(compiled, raw, pattern, use_regex, case_sensitive, invert):
        if compiled is not None:
            hit = bool(compiled.search(raw))
        elif case_sensitive:
            hit = pattern in raw
        else:
            hit = pattern.lower() in raw.lower()
        return (not hit) if invert else hit

    def matched_indices(self, pattern, use_regex, case_sensitive, invert):
        compiled = self._compile_matcher(pattern, use_regex, case_sensitive)
        if use_regex and compiled is None:
            return []
        return [
            i for i, (raw, _html, _no) in enumerate(self.all_logs)
            if self._entry_matches(compiled, raw, pattern, use_regex, case_sensitive, invert)
        ]

    def _filter_hist_nav_reset(self):
        self._filter_hist_nav_idx = -1
        self._filter_hist_nav_stash = ""

    def _filter_hist_nav_move(self, older: bool):
        """终端式历史浏览：↑ 逐条走向更早的搜索词，↓ 回到更新直至恢复浏览前输入。"""
        history = SerialLogPanel.filter_history
        if not history:
            return
        if older:
            if self._filter_hist_nav_idx < 0:
                self._filter_hist_nav_stash = self.filter_input.text()
                new_idx = 0
            else:
                new_idx = min(self._filter_hist_nav_idx + 1, len(history) - 1)
            self._filter_hist_nav_idx = new_idx
            self.filter_input.setText(history[new_idx])
        else:
            if self._filter_hist_nav_idx < 0:
                return
            new_idx = self._filter_hist_nav_idx - 1
            if new_idx < 0:
                text = self._filter_hist_nav_stash
                self._filter_hist_nav_reset()
                self.filter_input.setText(text)
            else:
                self._filter_hist_nav_idx = new_idx
                self.filter_input.setText(history[new_idx])
        self.filter_input.end(False)

    def _record_filter_history(self, pattern):
        history = SerialLogPanel.filter_history
        if pattern in history:
            history.remove(pattern)
        history.insert(0, pattern)
        del history[50:]

    def set_filter_visible(self, checked):
        should_restore = (
            self._unfiltered_document is not None
            or self.is_filter_active()
            or self.is_highlight_only_active()
        )
        self.filter_row.setVisible(checked)
        if not checked:
            self.filter_input.clear()
            self._filter_hist_nav_reset()
            self.filter_match_label.setText("")
            self.filter_dirty = False
            self.filter_last_count = len(self.all_logs)
            self._reset_applied_filter()
            if should_restore:
                self._restore_unfiltered_view()
            self._unfiltered_view_state = None
        else:
            self.filter_input.setFocus()

    def _reset_applied_filter(self):
        self.filter_applied_pattern = ""
        self.filter_applied_use_regex = False
        self.filter_applied_case = False
        self.filter_applied_invert = False
        self.filter_applied_before = 0
        self.filter_applied_after = 0
        self.filter_applied_highlight_only = False

    def _filter_inputs_match_applied(self):
        if self.filter_mode != "full":
            return True
        return (
            self.filter_input.text().strip() == self.filter_applied_pattern
            and self.filter_regex_cb.isChecked() == self.filter_applied_use_regex
            and self.filter_case_cb.isChecked() == self.filter_applied_case
            and self.filter_invert_cb.isChecked() == self.filter_applied_invert
            and self.filter_highlight_only_cb.isChecked() == self.filter_applied_highlight_only
            and self.filter_before_spin.value() == self.filter_applied_before
            and self.filter_after_spin.value() == self.filter_applied_after
        )

    def _update_pending_hint(self, *_args):
        if not self.filter_row.isVisible():
            return
        if self._filter_inputs_match_applied():
            return
        self.filter_match_label.setText("Press Enter to apply")

    def _on_filter_shortcut(self):
        selected = self.log_edit.textCursor().selectedText().replace("\u00a0", " ").strip()
        if selected:
            self.apply_filter_keyword(selected)
            self.filter_input.selectAll()
            return
        self.filter_btn.click()
        if self.filter_btn.isChecked():
            self.filter_input.setFocus(Qt.ShortcutFocusReason)
            self.filter_input.selectAll()

    def apply_filter_keyword(self, keyword):
        """启用过滤栏，以指定关键词立即过滤日志。"""
        keyword = keyword.strip()
        if not keyword:
            return
        self.filter_btn.setChecked(True)
        self.set_filter_visible(True)
        self.filter_input.setText(keyword)
        self.apply_filter()

    def apply_filter(self, _text=None):
        was_filter_active = self.is_filter_active()
        was_highlight_only = self.is_highlight_only_active()
        if self._unfiltered_document is not None:
            self._flush_unfiltered_pending(batch_size=None)
        self.filter_dirty = False
        pattern = self.filter_input.text().strip()
        self.filter_applied_pattern = pattern
        if pattern:
            self._record_filter_history(pattern)
        self._filter_hist_nav_reset()
        if self.filter_mode == "full":
            self.filter_applied_use_regex = self.filter_regex_cb.isChecked()
            self.filter_applied_case = self.filter_case_cb.isChecked()
            self.filter_applied_invert = self.filter_invert_cb.isChecked()
            self.filter_applied_highlight_only = self.filter_highlight_only_cb.isChecked()
            self.filter_applied_before = self.filter_before_spin.value()
            self.filter_applied_after = self.filter_after_spin.value()
        else:
            self.filter_applied_use_regex = False
            self.filter_applied_case = False
            self.filter_applied_invert = False
            self.filter_applied_highlight_only = False
            self.filter_applied_before = 0
            self.filter_applied_after = 0

        if not pattern:
            self.filter_last_count = len(self.all_logs)
            if was_filter_active or was_highlight_only or self._unfiltered_document is not None:
                self._restore_unfiltered_view()
                self._unfiltered_view_state = None
            self.filter_match_label.setText("")
            return

        use_regex = self.filter_applied_use_regex
        case_sensitive = self.filter_applied_case
        invert = self.filter_applied_invert
        before = self.filter_applied_before
        after = self.filter_applied_after

        if self._unfiltered_view_state is None:
            self._unfiltered_view_state = self._capture_view_state()

        matched = self.matched_indices(pattern, use_regex, case_sensitive, invert)
        self.filter_match_label.setText(f"Matched: {len(matched)} lines")

        if self.filter_applied_highlight_only:
            self.filter_last_count = len(self.all_logs)
            if self._unfiltered_document is not None:
                self._restore_unfiltered_view()
            self.rebuild_view()
            return

        matched_set = set(matched)
        if (
            self._unfiltered_document is None
            and not was_filter_active
            and not was_highlight_only
        ):
            self._unfiltered_document = self.log_edit.document()
            self._unfiltered_document.setParent(self)
            self._sync_document_block_cap(self._unfiltered_document)
            if before == 0 and after == 0 and self.pending_html:
                placeholder = self._new_log_document(
                    self._unfiltered_document.maximumBlockCount()
                )
                self.log_edit.setDocument(placeholder)
                self._flush_unfiltered_pending(batch_size=None)

        use_block_view = (
            before == 0 and after == 0
            and self._unfiltered_document is not None
            and not self.pending_html
        )
        if not use_block_view or not self._show_filtered_blocks(matched_set):
            self._show_filtered_html(
                self._filtered_html_list(matched, matched_set, before, after)
            )
        if self._unfiltered_document is not None:
            self._flush_unfiltered_pending(batch_size=None)
        self.filter_last_count = len(self.all_logs)
        if self.auto_scroll:
            self.scroll_to_bottom()

    def _filtered_html_list(self, matched, matched_set, before, after):
        visible = set()
        for idx in matched:
            start = max(0, idx - before)
            end = min(len(self.all_logs) - 1, idx + after)
            for i in range(start, end + 1):
                visible.add(i)

        html_list = []
        prev_shown = -2
        for i in sorted(visible):
            if (before > 0 or after > 0) and prev_shown >= 0 and i - prev_shown > 1:
                html_list.append(f'<span style="color:{_CLR_TEXT_LINENO};">  ───</span>')
            html_list.append(self.render_entry(
                self.all_logs[i][1], self.all_logs[i][2],
                apply_filter_highlight=(i in matched_set and not self.filter_applied_invert),
            ))
            prev_shown = i
        return html_list

    def _new_log_document(self, maximum_block_count):
        source = self._unfiltered_document or self.log_edit.document()
        document = QTextDocument(self)
        document.setDefaultFont(source.defaultFont())
        document.setDefaultStyleSheet(log_document_style())
        document.setMaximumBlockCount(maximum_block_count)
        return document

    def _capture_view_state(self):
        scrollbar = self.log_edit.verticalScrollBar()
        cursor = self.log_edit.cursorForPosition(QPoint(0, 0))
        return (
            scrollbar.value() if scrollbar else 0,
            cursor.block().blockNumber(),
            self.log_edit.cursorRect(cursor).y(),
        )

    def _restore_view_state(self, state):
        if self.auto_scroll:
            self.scroll_to_bottom()
            return
        if state is None:
            return
        value, block_number, block_y = state
        scrollbar = self.log_edit.verticalScrollBar()
        if scrollbar:
            scrollbar.setValue(min(value, scrollbar.maximum()))
        block = self.log_edit.document().findBlockByNumber(block_number)
        if block.isValid():
            cursor = QTextCursor(block)
            delta = self.log_edit.cursorRect(cursor).y() - block_y
            if scrollbar and delta:
                scrollbar.setValue(scrollbar.value() + delta)

    def _show_filtered_blocks(self, matched_set):
        current = self.log_edit.document()
        document = self._unfiltered_document.clone(self)
        document.setDefaultFont(self._unfiltered_document.defaultFont())
        if len(self.all_logs) not in (0, document.blockCount()):
            document.deleteLater()
            return False

        block = document.firstBlock()
        index = 0
        while block.isValid():
            block.setVisible(index in matched_set)
            block = block.next()
            index += 1

        if not self.filter_applied_invert:
            try:
                flags = 0 if self.filter_applied_case else re.IGNORECASE
                source = (
                    self.filter_applied_pattern if self.filter_applied_use_regex
                    else re.escape(self.filter_applied_pattern)
                )
                compiled = re.compile(source, flags)
            except re.error:
                compiled = None
            if compiled is not None:
                highlight_format = QTextCharFormat()
                highlight_format.setBackground(QColor(_CLR_FILTER_BG))
                highlight_format.setForeground(QColor(_CLR_FILTER_TEXT))
                for index in matched_set:
                    block = document.findBlockByNumber(index)
                    text = block.text()
                    for match in compiled.finditer(text):
                        if match.start() == match.end():
                            continue
                        cursor = QTextCursor(block)
                        cursor.setPosition(block.position() + match.start())
                        cursor.setPosition(
                            block.position() + match.end(), QTextCursor.KeepAnchor
                        )
                        cursor.mergeCharFormat(highlight_format)

        self.log_edit.setUpdatesEnabled(False)
        self.log_edit.setDocument(document)
        self.log_edit.setUpdatesEnabled(True)
        if current is not self._unfiltered_document:
            current.deleteLater()
        return True

    def _show_filtered_html(self, html_list):
        if self._unfiltered_document is not None:
            current = self.log_edit.document()
            document = self._new_log_document(current.maximumBlockCount())
            self._append_document_html(document, html_list)
            self.log_edit.setUpdatesEnabled(False)
            self.log_edit.setDocument(document)
            self.log_edit.setUpdatesEnabled(True)
            if current is not self._unfiltered_document:
                current.deleteLater()
        else:
            self.log_edit.clear()
            self._append_html_batch(html_list)

    def _restore_unfiltered_view(self):
        view_state = self._unfiltered_view_state
        if self._unfiltered_document is None:
            self.rebuild_view()
            self._restore_view_state(view_state)
            return
        self._flush_unfiltered_pending(batch_size=None)
        current = self.log_edit.document()
        document = self._unfiltered_document
        self._unfiltered_document = None
        if current is not document:
            self.log_edit.setUpdatesEnabled(False)
            self.log_edit.setDocument(document)
            self.log_edit.setUpdatesEnabled(True)
            current.deleteLater()
        self._restore_view_state(view_state)

    def is_filter_active(self):
        if not self.filter_row.isVisible():
            return False
        if not self.filter_applied_pattern:
            return False
        if self.filter_applied_highlight_only:
            return False
        return True

    def is_highlight_only_active(self):
        return (self.filter_row.isVisible()
                and bool(self.filter_applied_pattern)
                and self.filter_applied_highlight_only)

    def rebuild_view(self):
        view_state = self._capture_view_state()
        if self.is_filter_active():
            if self._unfiltered_document is not None:
                self.pending_html.clear()
                self._unfiltered_document.clear()
                self._append_document_html(
                    self._unfiltered_document,
                    [self.render_entry(html, line_no) for _raw, html, line_no in self.all_logs],
                )
            self.apply_filter()
            self._restore_view_state(view_state)
            return
        highlight_only = self.is_highlight_only_active()
        html_list = [
            self.render_entry(html, line_no, apply_filter_highlight=highlight_only)
            for _raw, html, line_no in self.all_logs
        ]
        self.log_edit.setUpdatesEnabled(False)
        self.log_edit.clear()
        self._append_document_html(self.log_edit.document(), html_list)
        self.log_edit.setUpdatesEnabled(True)
        self._restore_view_state(view_state)

    # ------------------------------------------------------------------ Copy / Export / Clear

    def copy_logs(self):
        cb = QApplication.clipboard()
        if not cb:
            return
        lines = []
        if self.is_filter_active():
            before = self.filter_applied_before
            after = self.filter_applied_after
            matched = self.matched_indices(
                self.filter_applied_pattern, self.filter_applied_use_regex,
                self.filter_applied_case, self.filter_applied_invert,
            )
            visible = set()
            for idx in matched:
                start = max(0, idx - before)
                end = min(len(self.all_logs) - 1, idx + after)
                for i in range(start, end + 1):
                    visible.add(i)
            prev_shown = -2
            for i in sorted(visible):
                if (before > 0 or after > 0) and prev_shown >= 0 and i - prev_shown > 1:
                    lines.append("  ───")
                lines.append(self.all_logs[i][0])
                prev_shown = i
        else:
            for raw, _html, _no in self.all_logs:
                lines.append(raw)
        if lines:
            cb.setText("\n".join(lines))
            if self.notify_on_copy_export:
                self.append_log("[INFO] Log copied to clipboard", _CLR_TEXT_INFO)

    def export_logs(self):
        # 格式默认 log，支持 txt，记忆用户上次选择（记忆格式排 filter 首位即默认选中）
        ext = last_value("export_log_format", "log")
        if ext not in ("log", "txt"):
            ext = "log"
        default_name = (
            f"{self._title_slug()}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.{ext}"
        )
        log_filter = "Log Files (*.log)"
        txt_filter = "Text Files (*.txt)"
        if ext == "txt":
            name_filter = f"{txt_filter};;{log_filter};;All Files (*)"
        else:
            name_filter = f"{log_filter};;{txt_filter};;All Files (*)"
        path, selected = QFileDialog.getSaveFileName(
            self, "Export Log", initial_save_path("export_log", default_name), name_filter
        )
        if not path:
            return
        remember_path("export_log", path)
        suffix = os.path.splitext(path)[1].lower().lstrip(".")
        if suffix not in ("log", "txt"):
            suffix = "txt" if "(*.txt)" in selected else "log"
        remember_value("export_log_format", suffix)
        try:
            fast = self.export_fast_path() if self.export_fast_path else None
            if fast and os.path.isfile(fast):
                import shutil
                shutil.copy2(fast, path)
            else:
                with open(path, "w", encoding="utf-8") as f:
                    for raw, _html, _no in self.all_logs:
                        f.write(raw + "\n")
            if self.notify_on_copy_export:
                self.append_log(f"[INFO] Log exported: {path}", _CLR_TEXT_INFO)
        except OSError as e:
            if self.notify_on_copy_export:
                self.append_log(f"[ERROR] Export failed: {e}", _CLR_ERROR)
            else:
                logger.error("Export log failed: %s", e, exc_info=True)

    def _title_slug(self):
        # 导出命名跟随面板名：空格与其它符号统一替换为 '_'（保留大小写与中英文字符）
        title = self.title_label.text() if self.title_label is not None else ""
        slug = re.sub(r"[^\w]+", "_", title).strip("_")
        return slug or "serial_log"

    def clear_logs(self):
        self.all_logs.clear()
        self.pending_html.clear()
        self._unfiltered_view_state = None
        self.log_edit.clear()
        if self._unfiltered_document is not None:
            self._unfiltered_document.clear()
        self.log_line_counter = 0
        self.reset_byte_counters()
        self.filter_last_count = 0
        self.filter_dirty = False
        # Clear 只清日志，保留已应用的 Filter（UI 仍启用时功能须继续生效）
        if self.filter_row.isVisible() and self.filter_applied_pattern:
            self.filter_match_label.setText("Matched: 0 lines")
        else:
            self.filter_match_label.setText("")
        self.auto_scroll = True
        self.scroll_lock_btn.setChecked(True)
        self.cleared.emit()

    # ------------------------------------------------------------------ 右键关键词高亮

    def add_highlight_keyword(self, keyword):
        """添加右键高亮关键词，自动分配调色板中的颜色。"""
        keyword = keyword.strip()
        if not keyword or len(keyword) > 200:
            return
        for kw_info in self.highlight_keywords:
            if kw_info["keyword"].lower() == keyword.lower():
                return
        idx = len(self.highlight_keywords) % len(_SC_HIGHLIGHT_PALETTE)
        bg, fg = _SC_HIGHLIGHT_PALETTE[idx]
        self.highlight_keywords.append({"keyword": keyword, "bg": bg, "fg": fg})
        self.rebuild_view()

    def remove_highlight_keyword(self, keyword):
        """移除指定右键高亮关键词（原地修改，保持与宿主的共享引用）。"""
        self.highlight_keywords[:] = [
            kw for kw in self.highlight_keywords
            if kw["keyword"].lower() != keyword.lower()
        ]
        self.rebuild_view()

    def clear_highlight_keywords(self):
        """清除所有右键高亮关键词。"""
        if not self.highlight_keywords:
            return
        self.highlight_keywords.clear()
        self.rebuild_view()

    def _on_log_context_menu(self, pos):
        """日志区右键菜单：高亮选中词 / 管理已有高亮 + 宿主追加项。"""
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
        cursor = self.log_edit.textCursor()
        word = ""
        if cursor.hasSelection():
            word = cursor.selectedText().strip()
        if not word:
            try:
                cursor = self.log_edit.cursorForPosition(pos)
                cursor.select(QTextCursor.WordUnderCursor)
                word = cursor.selectedText().strip()
            except Exception:
                word = ""
        if word:
            display = word if len(word) <= 40 else word[:37] + "..."
            filter_act = QAction(f'Filter "{display}"', self)
            filter_act.triggered.connect(
                lambda checked, w=word: self.apply_filter_keyword(w)
            )
            menu.addAction(filter_act)
            act = QAction(f'Highlight "{display}"', self)
            act.triggered.connect(lambda checked, w=word: self.add_highlight_keyword(w))
            menu.addAction(act)
        if self.highlight_keywords:
            if word:
                menu.addSeparator()
            for kw_info in self.highlight_keywords:
                kw = kw_info["keyword"]
                display = kw if len(kw) <= 40 else kw[:37] + "..."
                act = QAction(f'Remove "{display}"', self)
                act.triggered.connect(
                    lambda checked, k=kw: self.remove_highlight_keyword(k)
                )
                menu.addAction(act)
            menu.addSeparator()
            clear_act = QAction("Clear All Highlights", self)
            clear_act.triggered.connect(self.clear_highlight_keywords)
            menu.addAction(clear_act)

        has_highlight_items = bool(word) or bool(self.highlight_keywords)
        if self.context_menu_extra is not None:
            if has_highlight_items:
                menu.addSeparator()
            self.context_menu_extra(menu)

        if menu.isEmpty():
            return
        menu.exec(self.log_edit.mapToGlobal(pos))

    # ------------------------------------------------------------------ 显示暂停（Pause）

    def set_display_paused(self, paused):
        """Pause 新语义：暂停渲染但保留数据；恢复时全量重建视图，日志不丢失。"""
        paused = bool(paused)
        if paused == self.display_paused:
            return
        self.display_paused = paused
        if not paused:
            if self.is_filter_active():
                self.apply_filter()
            else:
                self.rebuild_view()

    # ------------------------------------------------------------------ 滚动

    def _on_scroll_btn_clicked(self, checked):
        self.auto_scroll = checked
        self._sync_doc_block_cap()
        if checked:
            self.scroll_to_bottom()

    def set_auto_scroll(self, checked):
        self.auto_scroll = bool(checked)
        self.scroll_lock_btn.setChecked(bool(checked))
        self._sync_doc_block_cap()
        if checked:
            self.scroll_to_bottom()

    def eventFilter(self, obj, event):
        if self.filter_mode == "full" and event.type() == QEvent.KeyPress:
            for spin in (self.filter_before_spin, self.filter_after_spin):
                if obj is spin or obj is spin.lineEdit():
                    if event.key() in (Qt.Key_Return, Qt.Key_Enter):
                        spin.interpretText()
                        self.apply_filter()
                        return True
        # 搜索输入框/历史组合框：↑ 上一条历史 / ↓ 更新一条（弹窗展开时保持默认导航）
        if obj is self.filter_input or obj is self.filter_history_combo:
            if event.type() == QEvent.KeyPress and event.key() in (Qt.Key_Up, Qt.Key_Down):
                if self.filter_history_combo.view().isVisible():
                    return False
                self._filter_hist_nav_move(older=(event.key() == Qt.Key_Up))
                return True
            return False
        if obj is self.log_edit.viewport() or obj is self.log_edit.verticalScrollBar():
            if event.type() in (QEvent.Wheel, QEvent.MouseButtonPress, QEvent.KeyPress):
                self._user_scroll_input_ts = time.monotonic()
        return super().eventFilter(obj, event)

    def _on_user_scroll(self, value):
        if self.appending:
            return
        sb = self.log_edit.verticalScrollBar()
        if not sb or sb.maximum() <= 0:
            return
        # 仅真实用户滚动（滚轮/按键/拖动或按住滚动条）才允许切换 auto-scroll；
        # 新日志 append/顶部裁行/延迟布局引起的滚动条变化不得误触发"回底自动恢复"
        user_driven = (
            sb.isSliderDown()
            or bool(QApplication.mouseButtons() & Qt.LeftButton)
            or (time.monotonic() - self._user_scroll_input_ts) < 0.2
        )
        if not user_driven:
            return
        at_bottom = value >= sb.maximum() - 5
        if not at_bottom and self.auto_scroll:
            self.auto_scroll = False
            self.scroll_lock_btn.setChecked(False)
            self._sync_doc_block_cap()
        elif at_bottom and not self.auto_scroll:
            self.auto_scroll = True
            self.scroll_lock_btn.setChecked(True)
            self._sync_doc_block_cap()

    def scroll_to_bottom(self):
        sb = self.log_edit.verticalScrollBar()
        if sb:
            sb.setValue(sb.maximum())

    # ------------------------------------------------------------------ 状态栏 / 配置

    def add_rx_bytes(self, n):
        self.rx_bytes += n
        if self.status_rx_label is not None:
            self.status_rx_label.setText(sc_format_bytes("RX", self.rx_bytes))

    def add_tx_bytes(self, n):
        self.tx_bytes += n
        if self.status_tx_label is not None:
            self.status_tx_label.setText(sc_format_bytes("TX", self.tx_bytes))

    def reset_byte_counters(self):
        self.rx_bytes = 0
        self.tx_bytes = 0
        if self.status_rx_label is not None:
            self.status_rx_label.setText("RX: 0 B")
        if self.status_tx_label is not None:
            self.status_tx_label.setText("TX: 0 B")

    def set_max_lines(self, value):
        value = max(1, int(value))
        self.max_lines = value
        self._sync_doc_block_cap()
        if len(self.all_logs) > value:
            del self.all_logs[:-value]
            if not self.is_filter_active():
                self.rebuild_view()

    def zoom_display_font(self, delta):
        new_size = max(6, min(48, self._display_font_size + int(delta)))
        if new_size != self._display_font_size:
            self.set_display_font(self._display_font_family, new_size)
            self.display_font_zoomed.emit(new_size)

    def set_display_font(self, font_family, font_size):
        self._display_font_family = font_family
        self._display_font_size = int(font_size)
        font = self.log_edit.font()
        if font_family:
            font.setFamily(font_family)
        font.setPixelSize(self._display_font_size)
        self.log_edit.document().setDefaultFont(font)
        if self._unfiltered_document is not None:
            self._unfiltered_document.setDefaultFont(font)
        self.log_edit.setStyleSheet(
            log_edit_style(
                font_family=font_family,
                font_size=self._display_font_size,
                padding=self._log_edit_padding,
                include_line_height=True,
            ) + SERIAL_SCROLLBAR_STYLE
        )
        self.log_edit.setFont(font)

    def set_word_wrap(self, enabled):
        self.log_edit.setLineWrapMode(
            QTextEdit.WidgetWidth if enabled else QTextEdit.NoWrap
        )
