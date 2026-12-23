"""Module Test 页面专属 Option A 暗色主题装配（纯视觉，零业务逻辑）。

集中承接「子页装配处对共享控件的视觉追加」，不改动主窗口、左侧边栏及其他页面：
- 合并注入 ``["controls", "table", "module_dark"]``，避免多次 ``apply_qss`` 覆盖；
- 使用 Option A 冷黑曜石 + Precision Teal（``module_dark_tokens()``）；
- 全部图标走 ``resources/icons/*.svg``（无 Emoji）。
"""
from __future__ import annotations

import os

from PySide6.QtCore import QEvent, QObject, QSize, Qt
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QStyle, QStyleOptionComboBox, QTableView,
)

from ui.theme import apply_qss, dp, refresh_style

# Module Dark（Option A 冷黑曜石 + Precision Teal）语义覆盖 token
_OVERRIDES = {
    "command_bar_bg": "#0f131a",
    "surface_hover": "rgba(255, 255, 255, 10)",
    "surface_selected": "rgba(21, 209, 163, 36)",
    "text_data": "#15d1a3",
    "focus_glow": "rgba(21, 209, 163, 45)",
    "progress_track": "#1b2230",
    "progress_h": f"{dp(4)}px",
    "progress_radius": f"{dp(2)}px",
    "badge_h": f"{dp(20)}px",
    "badge_radius": f"{dp(10)}px",
}


def _icons_dir() -> str:
    from resource_path import get_resource_base
    return os.path.join(get_resource_base(), "resources", "icons")


def _icon_overrides() -> dict[str, str]:
    icons = _icons_dir()
    mapping = {
        "combo_chevron_svg": "combo_chevron.svg",
        "branch_open_svg": "branch_open.svg",
        "branch_closed_svg": "branch_closed.svg",
        "clear_circle_svg": "clear_circle.svg",
        "switch_on_svg": "switch_on_teal.svg",
        "switch_off_svg": "switch_off.svg",
        "module_check_on_svg": "checked_18b67a.svg",
        "module_check_off_svg": "unchecked_18b67a.svg",
        "module_check_partial_svg": "module_check_partial_teal.svg",
    }
    return {k: os.path.join(icons, v).replace(os.sep, "/") for k, v in mapping.items()}


def apply_qss_theme(widget) -> None:
    """向子页根合并注入 controls + table + module_dark（单次注入不覆盖）。"""
    from ui.theme.tokens import module_dark_tokens
    apply_qss(widget, ["controls", "table", "module_dark"],
              theme=module_dark_tokens(), **_OVERRIDES, **_icon_overrides())


def apply_shell_theme(container) -> None:
    """向顶层容器（ModuleTestUI）合并注入 controls + module_dark。"""
    from ui.theme.tokens import module_dark_tokens
    apply_qss(container, ["controls", "module_dark"],
              theme=module_dark_tokens(), **_OVERRIDES, **_icon_overrides())


# ------------------------------------------------------------------ RunControlBar
class _ButtonIconStateWatcher(QObject):
    """随按钮 enabled 状态自动切换 SVG 图标颜色（避免禁用态图标刺眼）。"""

    def __init__(self, btn, icon_path: str, enabled_color: str,
                 disabled_color: str, size: int, parent=None):
        super().__init__(parent)
        self._btn = btn
        self._path = icon_path
        self._enabled_color = enabled_color
        self._disabled_color = disabled_color
        self._size = size
        self._sync()

    def _sync(self) -> None:
        from ui.utils.icon_utils import tinted_svg_icon
        color = self._enabled_color if self._btn.isEnabled() else self._disabled_color
        self._btn.setIcon(tinted_svg_icon(self._path, color, self._size))
        self._btn.setIconSize(QSize(self._size, self._size))

    def eventFilter(self, obj, event) -> bool:
        if obj is self._btn and event.type() == QEvent.Type.EnabledChange:
            self._sync()
        return False


class _ChipZeroWatcher(QObject):
    """监听 chip 数值变化，值 0 时在胶囊容器上打 zero 属性降弱色。"""

    def __init__(self, pill: QFrame, label: QLabel, parent=None):
        super().__init__(parent)
        self._pill = pill
        self._label = label

    def eventFilter(self, obj, event) -> bool:
        if obj is self._label and event.type() == QEvent.Type.Paint:
            zero = "true" if self._label.text() == "0" else "false"
            if self._pill.property("zero") != zero:
                self._pill.setProperty("zero", zero)
                refresh_style(self._pill)
                refresh_style(self._label)
        return False


def style_run_bar(run_bar) -> None:
    """RunControlBar 视觉优化：移除死暂停按钮、图标随禁用态变色、紧凑胶囊与计数。"""
    from ui.theme.tokens import module_dark_tokens
    from ui.utils.icon_utils import tinted_svg_icon

    theme = module_dark_tokens()
    icons = _icons_dir()

    run_bar.start_btn.setProperty("variant", "success")
    run_bar.pause_btn.hide()
    run_bar.progress.setTextVisible(False)

    start_w = _ButtonIconStateWatcher(
        run_bar.start_btn, os.path.join(icons, "play.svg"),
        theme.text_on_accent, theme.text_disabled, 14, parent=run_bar)
    run_bar.start_btn.installEventFilter(start_w)

    stop_w = _ButtonIconStateWatcher(
        run_bar.stop_btn, os.path.join(icons, "square.svg"),
        theme.state_error.fg, theme.text_disabled, 13, parent=run_bar)
    run_bar.stop_btn.installEventFilter(stop_w)

    run_bar._current_label.setObjectName("runStateLabel")
    pct = QLabel("0%")
    pct.setProperty("role", "mono")
    run_bar._percent_label = pct
    run_bar.progress.valueChanged.connect(lambda v: pct.setText(f"{v}%"))

    lay = run_bar.layout()
    lay.insertWidget(lay.indexOf(run_bar.progress) + 1, pct)
    # 进度条弹性拉伸，状态胶囊按文本自适应，避免拉成超宽空框
    prog_idx = lay.indexOf(run_bar.progress)
    if prog_idx >= 0:
        lay.setStretch(prog_idx, 1)
    cur_idx = lay.indexOf(run_bar._current_label)
    if cur_idx >= 0:
        lay.setStretch(cur_idx, 0)

    # 计数 chips：图标与数值放入同一个 QFrame 胶囊，统一描边与零值弱化
    chip_specs = (
        ("_pass_chip", "runChipPass", "check.svg", theme.state_success.fg),
        ("_fail_chip", "runChipFail", "x-close.svg", theme.state_error.fg),
        ("_skip_chip", "runChipSkip", "more-horizontal.svg", theme.state_skipped.fg),
    )
    for attr, obj_name, svg_name, fg in chip_specs:
        old_chip = getattr(run_bar, attr, None)
        if old_chip is None:
            continue
        idx = lay.indexOf(old_chip)
        val_text = old_chip._count_label.text()
        old_chip.hide()

        pill = QFrame(run_bar)
        pill.setObjectName(obj_name)
        pill.setProperty("zero", "true" if val_text == "0" else "false")
        p_lay = QHBoxLayout(pill)
        p_lay.setContentsMargins(7, 0, 7, 0)
        p_lay.setSpacing(4)
        ic = QLabel(pill)
        ic.setPixmap(tinted_svg_icon(os.path.join(icons, svg_name), fg, 12).pixmap(12, 12))
        num = QLabel(val_text, pill)
        p_lay.addWidget(ic)
        p_lay.addWidget(num)
        pill._count_label = num
        setattr(run_bar, attr, pill)
        if idx >= 0:
            lay.insertWidget(idx, pill)
        else:
            lay.addWidget(pill)
        refresh_style(pill)


def watch_chip_zero(run_bar) -> None:
    """为 Pass/Fail/Skip 胶囊挂零值弱色观察器。"""
    for chip in (run_bar._pass_chip, run_bar._fail_chip, run_bar._skip_chip):
        lbl = getattr(chip, "_count_label", None)
        if isinstance(chip, QFrame) and lbl is not None:
            w = _ChipZeroWatcher(chip, lbl, parent=run_bar)
            lbl.installEventFilter(w)


# ------------------------------------------------------------------ ResultTable
def style_result_table(result_table) -> None:
    """结果表行高 32px，与本页树表节奏协调。"""
    view = result_table.view
    if isinstance(view, QTableView):
        vh = view.verticalHeader()
        vh.setDefaultSectionSize(dp(32))
        vh.setMinimumSectionSize(dp(32))


# ------------------------------------------------------------------ 表单（必填红星）
def style_form_rows(form_grid) -> None:
    """对 FormGrid 既有行：标签右对齐 + 真正的必填红星。"""
    from ui.theme.tokens import module_dark_tokens
    err = module_dark_tokens().state_error.fg
    for row in form_grid.rows():
        lbl = getattr(row, "_label", None)
        if lbl is None:
            continue
        lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        if row.is_required() and "<span" not in lbl.text():
            base = lbl.text().rstrip("* ").strip()
            lbl.setText(f'{base} <span style="color:{err}; font-weight:700;">*</span>')


# ------------------------------------------------------------------ DarkComboBox 适配
def _apply_option_a_combobox(combo, theme) -> None:
    """统一本页 DarkComboBox 高度(32px)/字号(12px)/Option A 色值与 9px 左文字留白。"""
    oid = combo.objectName()
    combo._popup_bg = theme.surface_raised
    combo._popup_border = theme.border_default
    combo._arrow_color = theme.text_muted
    combo._hover_color = theme.border_strong
    combo.setStyleSheet(f"""
        QComboBox#{oid} {{
            background-color: {theme.surface_input};
            border: 1px solid {theme.border_default};
            border-radius: 6px;
            padding: 0px 24px 0px 8px;
            color: {theme.text_primary};
            font-size: 12px;
            min-height: 30px;
            max-height: 30px;
        }}
        QComboBox#{oid}:hover {{
            border-color: {theme.border_strong};
        }}
        QComboBox#{oid}:disabled {{
            background-color: {theme.surface_page};
            color: {theme.text_disabled};
            border-color: {theme.border_subtle};
        }}
        QComboBox#{oid}::drop-down {{
            border: none;
            width: 22px;
        }}
        QComboBox#{oid}::down-arrow {{
            image: none;
            width: 0px;
            height: 0px;
        }}
    """)

    def _paint(event, c=combo, t=theme):
        painter = QPainter(c)
        painter.setRenderHint(QPainter.Antialiasing)
        r = c.rect().adjusted(0.5, 0.5, -0.5, -0.5)
        bg = QColor(t.surface_input if c.isEnabled() else t.surface_page)
        bd = QColor(t.border_strong if c.underMouse() and c.isEnabled() else t.border_default)
        painter.setPen(QPen(bd, 1.0))
        painter.setBrush(bg)
        painter.drawRoundedRect(r, 6, 6)

        opt = QStyleOptionComboBox()
        c.initStyleOption(opt)
        if not c.isEditable():
            text_rect = c.rect().adjusted(9, 0, -24, 0)
            fm = QFontMetrics(c.font())
            elided = fm.elidedText(c.currentText(), Qt.ElideMiddle, text_rect.width())
            painter.setPen(QColor(t.text_primary) if c.isEnabled() else QColor(t.text_disabled))
            painter.drawText(text_rect, Qt.AlignVCenter | Qt.AlignLeft, elided)

        arrow_rect = c.style().subControlRect(
            QStyle.CC_ComboBox, opt, QStyle.SC_ComboBoxArrow, c)
        pen = QPen(QColor(t.text_muted if c.isEnabled() else t.text_disabled), 1.5)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        cx, cy = arrow_rect.center().x(), arrow_rect.center().y()
        painter.drawLine(cx - 4, cy - 2, cx, cy + 2)
        painter.drawLine(cx, cy + 2, cx + 4, cy - 2)
        painter.end()

    combo.paintEvent = _paint


def style_comboboxes(subpage) -> None:
    """仅适配本子页左栏内的 DarkComboBox，不改共享类定义。"""
    from ui.theme.tokens import module_dark_tokens
    from ui.widgets.dark_combobox import DarkComboBox
    theme = module_dark_tokens()
    for combo in subpage.left_rail.findChildren(DarkComboBox):
        _apply_option_a_combobox(combo, theme)


# ------------------------------------------------------------------ Compact LogPanel
def style_log_panel(log_panel) -> None:
    """DetailDock 内紧凑日志面板：去掉重复标题/进度条/折叠按钮，统一 Option A。"""
    from ui.theme.tokens import module_dark_tokens
    from ui.utils.icon_utils import tinted_svg_icon

    theme = module_dark_tokens()
    icons = _icons_dir()
    lf = log_panel.frame
    lf.log_title.hide()
    if hasattr(lf, "progress_bar"):
        lf.progress_bar.hide()
    if hasattr(lf, "progress_text_label"):
        lf.progress_text_label.hide()
    if hasattr(lf, "collapse_btn"):
        lf.collapse_btn.hide()
    if hasattr(lf, "_toolbar_layout") and lf._toolbar_layout.count() > 0:
        first_w = lf._toolbar_layout.itemAt(0).widget()
        if isinstance(first_w, QLabel) and first_w is not lf.log_title:
            first_w.hide()
    if hasattr(lf, "_search_input"):
        for act in lf._search_input.actions():
            act.setIcon(tinted_svg_icon(os.path.join(icons, "search.svg"), theme.text_muted, 16))
    lf.setStyleSheet(lf.styleSheet() + f"""
        QFrame#logContainer {{ background: transparent; border: none; border-radius: 0px; }}
        QFrame#logContainer QTextEdit#logEdit {{
            background-color: {theme.surface_input};
            border: 1px solid {theme.border_subtle};
            border-radius: 6px;
            color: {theme.text_secondary};
        }}
        QFrame#logContainer QLineEdit#searchInput {{
            background-color: {theme.surface_input};
            border: 1px solid {theme.border_default};
            border-radius: 6px;
            color: {theme.text_primary};
            padding-left: 4px;
            min-height: 24px;
            max-height: 24px;
        }}
        QFrame#logContainer QPushButton#levelChip {{
            background-color: transparent;
            border: 1px solid {theme.border_default};
            border-radius: 11px;
            color: {theme.text_muted};
            padding: 0 10px;
            min-height: 22px;
            max-height: 22px;
            font-size: 11px;
        }}
        QFrame#logContainer QPushButton#levelChip:checked {{
            background-color: {theme.accent_default};
            border-color: {theme.accent_default};
            color: {theme.text_on_accent};
            font-weight: 600;
        }}
        QFrame#logContainer QPushButton#logToolBtn {{
            background-color: transparent;
            border: 1px solid {theme.border_default};
            border-radius: 6px;
            color: {theme.text_secondary};
            padding: 0 10px;
            min-height: 24px;
            max-height: 24px;
        }}
        QFrame#logContainer QPushButton#logToolBtn:hover {{
            background-color: rgba(255, 255, 255, 10);
            border-color: {theme.border_strong};
        }}
    """)


# ------------------------------------------------------------------ Card 折叠箭头图标
_CARD_ARROW = {"open": "chevron-down.svg", "closed": "chevron-right.svg"}


def _set_card_arrow(card, expanded: bool) -> None:
    """把 Card 标题前缀的 ▼/▶ 文本换成 12px SVG chevron（仅视觉）。"""
    from ui.theme.tokens import module_dark_tokens
    from ui.utils.icon_utils import tinted_svg_icon
    btn = getattr(card, "_header_btn", None)
    if btn is None:
        return
    name = _CARD_ARROW["open" if expanded else "closed"]
    path = os.path.join(_icons_dir(), name)
    btn.setIcon(tinted_svg_icon(path, module_dark_tokens().text_muted, 12))
    text = btn.text()
    for arrow in ("▼", "▶"):
        if text.startswith(arrow):
            btn.setText(text[1:].lstrip())
            break


def style_cards(subpage) -> None:
    """左栏可折叠 Card：箭头文本 → SVG chevron，并随 toggled 更新。"""
    rail = subpage.left_rail
    for card in (rail.connection_card, rail.config_card, rail.module_config_card):
        if card is None:
            continue
        _set_card_arrow(card, card.is_expanded())
        card.toggled.connect(
            lambda expanded, c=card: _set_card_arrow(c, expanded))


# ------------------------------------------------------------------ 统一入口
def apply_subpage_extras(subpage) -> None:
    """子页装配末尾的纯视觉增强（仅作用于本页实例，不改主窗口/侧边栏）。"""
    style_run_bar(subpage.run_bar)
    watch_chip_zero(subpage.run_bar)
    style_result_table(subpage.detail_dock.result_table)
    style_cards(subpage)
    style_comboboxes(subpage)
    style_log_panel(subpage.detail_dock.log_panel)
    dut = subpage.left_rail.dut_panel
    for grid in dut._grids:
        style_form_rows(grid)
