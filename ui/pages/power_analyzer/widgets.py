#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
from resource_path import get_resource_base
from ui.widgets.wheel_line_edit import WheelLineEdit
from PySide6.QtWidgets import QWidget, QHBoxLayout, QFrame
from PySide6.QtCore import Qt, Signal, QPropertyAnimation, Property, QRectF, QEasingCurve
from PySide6.QtGui import QFont, QPainter, QColor, QPen, QPainterPath


CHANNEL_COLORS = {
    1: {"accent": "#d4a514", "bg": "#1a1708", "border": "#3d2e08"},
    2: {"accent": "#18b67a", "bg": "#081a14", "border": "#0a3d28"},
    3: {"accent": "#2f6fed", "bg": "#081028", "border": "#0c2a5e"},
    4: {"accent": "#d14b72", "bg": "#1a080e", "border": "#3d0c22"},
    5: {"accent": "#00bcd4", "bg": "#071a1d", "border": "#07424a"},
    6: {"accent": "#ff9800", "bg": "#1d1407", "border": "#573306"},
    7: {"accent": "#ab47bc", "bg": "#190b1d", "border": "#4a1c54"},
    8: {"accent": "#8bc34a", "bg": "#121a08", "border": "#3b521b"},
}

CHANNEL_THEMES = {
    1: {
        "accent": "#d4a514", "accent_hover": "#e3b729",
        "accent_soft": "#342808", "accent_border": "#7a5e12", "text_dim": "#c9b06a"
    },
    2: {
        "accent": "#18b67a", "accent_hover": "#21c487",
        "accent_soft": "#0a2a20", "accent_border": "#14694b", "text_dim": "#7bc7a8"
    },
    3: {
        "accent": "#2f6fed", "accent_hover": "#4680f0",
        "accent_soft": "#0c2048", "accent_border": "#264d9b", "text_dim": "#8db4ff"
    },
    4: {
        "accent": "#d14b72", "accent_hover": "#df5f85",
        "accent_soft": "#34111d", "accent_border": "#7e2f47", "text_dim": "#d79ab1"
    },
    5: {
        "accent": "#00bcd4", "accent_hover": "#26c6da",
        "accent_soft": "#073038", "accent_border": "#08788a", "text_dim": "#7bcbd6"
    },
    6: {
        "accent": "#ff9800", "accent_hover": "#ffa726",
        "accent_soft": "#3a2508", "accent_border": "#9a5f08", "text_dim": "#d6ad72"
    },
    7: {
        "accent": "#ab47bc", "accent_hover": "#ba68c8",
        "accent_soft": "#321238", "accent_border": "#753184", "text_dim": "#ca9bd2"
    },
    8: {
        "accent": "#8bc34a", "accent_hover": "#9ccc65",
        "accent_soft": "#253510", "accent_border": "#5d7f31", "text_dim": "#b3cc8b"
    },
}

IT2705_CHANNEL_ACCENTS = (
    "#4079fa", "#00c800", "#eae203", "#bd0303",
    "#00b9d5", "#ad1ec2", "#ff5a00", "#05a770",
)


def _make_it2705_theme(accent):
    color = QColor(accent)
    return {
        "accent": accent,
        "accent_hover": color.lighter(115).name(),
        "accent_soft": color.darker(350).name(),
        "accent_border": color.darker(170).name(),
        "text_dim": color.lighter(145).name(),
        "bg": color.darker(700).name(),
        "border": color.darker(300).name(),
    }


IT2705_CHANNEL_THEMES = {
    channel: _make_it2705_theme(accent)
    for channel, accent in enumerate(IT2705_CHANNEL_ACCENTS, start=1)
}
IT2705_CHANNEL_COLORS = {
    channel: {key: theme[key] for key in ("accent", "bg", "border")}
    for channel, theme in IT2705_CHANNEL_THEMES.items()
}


def is_it2705_instrument(instance):
    identity = getattr(instance, "_kk_lab_idn", "") or type(instance).__name__
    return "IT2705" in str(identity).upper()


def channel_theme_for_instrument(instance, channel):
    themes = IT2705_CHANNEL_THEMES if is_it2705_instrument(instance) else CHANNEL_THEMES
    return themes[channel]


def channel_colors_for_instrument(instance, channel):
    colors = IT2705_CHANNEL_COLORS if is_it2705_instrument(instance) else CHANNEL_COLORS
    return colors[channel]


CONTENT_BG = "#090b0e"
TAB_BAR_BG = "#090b0e"
INACTIVE_TAB_BG = "#11141a"
INACTIVE_TAB_HOVER_BG = "#252c3a"

ROOT_BG = "#090b0e"
PANEL_BG = "#12151c"
PANEL_BORDER = "#262c38"
CARD_BG = "#12151c"
CARD_BORDER = "#262c38"
INPUT_BG = "#1a1f29"
INPUT_BORDER = "#2f3747"
DISABLED_BG = "#11141a"
DISABLED_BORDER = "#202631"
DISABLED_TEXT = "#4b5565"
DISABLED_BTN_BG = "#11141a"
DISABLED_BTN_BORDER = "#262c38"
MUTED_TEXT = "#8d96a6"
LABEL_DIM = "#a1abb9"
PREFIX_TEXT = "#8d96a6"
UNIT_TEXT = "#8d96a6"
VALUE_OFF_COLOR = "#596273"
MODE_INACTIVE_TEXT = "#a1abb9"
CONTAINER_RADIUS = "8px"
CHANNEL_CARD_RADIUS = "8px"
WIDGET_RADIUS = "6px"


class RoundedFrame(QFrame):
    """抗锯齿圆角容器；radii 顺序为左上、右上、右下、左下。"""

    def __init__(self, background_color, border_color, radius=0, parent=None, draw_top_border=True):
        super().__init__(parent)
        self._radii = (0.0, 0.0, 0.0, 0.0)
        self._border_width = 1.5
        self._draw_top_border = draw_top_border
        self.set_rounded_style(background_color, border_color, radius)

    @staticmethod
    def _radius_values(radius):
        if isinstance(radius, (tuple, list)):
            return tuple(float(str(value).removesuffix("px")) for value in radius)
        value = float(str(radius).removesuffix("px"))
        return (value, value, value, value)

    def set_rounded_style(self, background_color, border_color, radius=None, draw_top_border=None):
        self._background_color = QColor(background_color)
        self._border_color = QColor(border_color)
        if radius is not None:
            self._radii = self._radius_values(radius)
        if draw_top_border is not None:
            self._draw_top_border = draw_top_border
        self.update()

    @staticmethod
    def _rounded_path(rect, radii):
        tl, tr, br, bl = radii
        left, top = rect.left(), rect.top()
        right, bottom = rect.right(), rect.bottom()
        path = QPainterPath()
        path.moveTo(left + tl, top)
        path.lineTo(right - tr, top)
        if tr:
            path.arcTo(right - 2 * tr, top, 2 * tr, 2 * tr, 90, -90)
        else:
            path.lineTo(right, top)
        path.lineTo(right, bottom - br)
        if br:
            path.arcTo(right - 2 * br, bottom - 2 * br, 2 * br, 2 * br, 0, -90)
        else:
            path.lineTo(right, bottom)
        path.lineTo(left + bl, bottom)
        if bl:
            path.arcTo(left, bottom - 2 * bl, 2 * bl, 2 * bl, 270, -90)
        else:
            path.lineTo(left, bottom)
        path.lineTo(left, top + tl)
        if tl:
            path.arcTo(left, top, 2 * tl, 2 * tl, 180, -90)
        else:
            path.lineTo(left, top)
        path.closeSubpath()
        return path

    @staticmethod
    def _border_path_without_top(rect, radii):
        tl, tr, br, bl = radii
        left, top = rect.left(), rect.top()
        right, bottom = rect.right(), rect.bottom()
        path = QPainterPath()
        path.moveTo(left + tl, top)
        if tl:
            path.arcTo(left, top, 2 * tl, 2 * tl, 90, 90)
        else:
            path.lineTo(left, top)
        path.lineTo(left, bottom - bl)
        if bl:
            path.arcTo(left, bottom - 2 * bl, 2 * bl, 2 * bl, 180, 90)
        else:
            path.lineTo(left, bottom)
        path.lineTo(right - br, bottom)
        if br:
            path.arcTo(right - 2 * br, bottom - 2 * br, 2 * br, 2 * br, 270, 90)
        else:
            path.lineTo(right, bottom)
        path.lineTo(right, top + tr)
        if tr:
            path.arcTo(right - 2 * tr, top, 2 * tr, 2 * tr, 0, 90)
        else:
            path.lineTo(right, top)
        return path

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        inset = self._border_width / 2.0
        rect = QRectF(self.rect()).adjusted(inset, inset, -inset, -inset)
        fill_path = self._rounded_path(rect, self._radii)
        painter.fillPath(fill_path, self._background_color)
        stroke_path = (
            fill_path if self._draw_top_border
            else self._border_path_without_top(rect, self._radii)
        )
        pen = QPen(self._border_color, self._border_width)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(stroke_path)


class SelectAllLineEdit(WheelLineEdit):
    """双击全选 + 滚轮步进调值的输入框。

    Qt 默认双击按"词"选择，小数点会被当作词分隔符（如 "3.8000" 双击只选中 "8000"），
    数值输入场景重写为双击即全选整框内容。
    滚轮默认以 0.01 步进调值（set_wheel_step 可改，置 None/0 禁用）；
    仅控件聚焦时生效，未聚焦 / 禁用 / 只读时事件传回父级，不影响页面滚动。
    实现统一沉淀在 ui.widgets.wheel_line_edit.WheelLineEdit，本类仅为兼容别名。
    """


class SlideToggle(QWidget):
    clicked = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._checked = False
        self._knob_x = 3.0
        self._accent_color = QColor("#14b8a6")
        self._off_bg = QColor("#252c3a")
        self._off_border = QColor("#3c4659")
        self._knob_color = QColor("#a1abb9")
        self.setFixedSize(64, 28)
        self.setCursor(Qt.PointingHandCursor)

        self._animation = QPropertyAnimation(self, b"knob_x", self)
        self._animation.setDuration(180)
        self._animation.setEasingCurve(QEasingCurve.InOutCubic)

    def _get_knob_x(self):
        return self._knob_x

    def _set_knob_x(self, val):
        self._knob_x = val
        self.update()

    knob_x = Property(float, _get_knob_x, _set_knob_x)

    def isChecked(self):
        return self._checked

    def setChecked(self, checked):
        if self._checked == checked:
            return
        self._checked = checked
        end = self.width() - self.height() + 3.0 if checked else 3.0
        self._animation.stop()
        self._animation.setStartValue(self._knob_x)
        self._animation.setEndValue(end)
        self._animation.start()

    def setAccentColor(self, color_str):
        self._accent_color = QColor(color_str)
        self.update()

    def mousePressEvent(self, event):
        if not self.isEnabled():
            return
        if event.button() == Qt.LeftButton:
            self.setChecked(not self._checked)
            self.clicked.emit(self._checked)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)

        w, h = self.width(), self.height()
        radius = h / 2.0
        knob_d = h - 6.0

        disabled = not self.isEnabled()

        if disabled:
            bg = QColor("#11141a")
            border = QColor("#262c38")
            knob_color = QColor("#596273")
        elif self._checked:
            bg = self._accent_color
            border = self._accent_color
            knob_color = QColor("#ffffff")
        else:
            bg = self._off_bg
            border = self._off_border
            knob_color = self._knob_color

        border_pen = QPen(border, 1.5)
        border_pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(border_pen)
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(0.75, 0.75, w - 1.5, h - 1.5), radius, radius)

        font = p.font()
        font.setPixelSize(10)
        font.setWeight(QFont.Bold)
        p.setFont(font)

        if disabled:
            p.setPen(QColor("#596273"))
            p.drawText(QRectF(knob_d + 6, 0, w - knob_d - 16, h), Qt.AlignVCenter | Qt.AlignRight, "OFF")
        elif self._checked:
            p.setPen(QColor("#031e1b"))
            p.drawText(QRectF(8, 0, w - knob_d - 10, h), Qt.AlignVCenter | Qt.AlignLeft, "ON")
        else:
            p.setPen(QColor("#8d96a6"))
            p.drawText(QRectF(knob_d + 6, 0, w - knob_d - 16, h), Qt.AlignVCenter | Qt.AlignRight, "OFF")

        p.setPen(Qt.NoPen)
        p.setBrush(knob_color)
        p.drawEllipse(QRectF(self._knob_x, 3.0, knob_d, knob_d))

        p.end()


class ChannelTabBar(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._border_color = "#14305e"
        self._active_tab_rect = None
        self._draw_bottom_border = True
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(f"background-color: {TAB_BAR_BG};")

        self._inner_layout = QHBoxLayout(self)
        self._inner_layout.setContentsMargins(0, 0, 0, 0)
        self._inner_layout.setSpacing(0)

    def set_border_color(self, color):
        self._border_color = color
        self.update()

    def set_active_tab_rect(self, rect):
        self._active_tab_rect = rect
        self.update()

    def set_draw_bottom_border(self, enabled):
        enabled = bool(enabled)
        if self._draw_bottom_border != enabled:
            self._draw_bottom_border = enabled
            self.update()

    def layout(self):
        return self._inner_layout

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self._draw_bottom_border:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, False)
        pen = QPen(QColor(self._border_color), 1)
        p.setPen(pen)

        y = self.height() - 1

        if self._active_tab_rect:
            r = self._active_tab_rect
            if r.left() > 0:
                p.drawLine(0, y, r.left(), y)
            if r.right() < self.width():
                p.drawLine(r.right(), y, self.width(), y)
        else:
            p.drawLine(0, y, self.width(), y)

        p.end()


_ICONS_DIR = os.path.join(
    get_resource_base(),
    "resources", "icons"
)

_PAGE_SVGS_DIR = os.path.join(
    get_resource_base(),
    "resources", "pages", "n6705c_power_analyzer_SVGs"
)

_ZAP_ICON_PATH = os.path.join(_PAGE_SVGS_DIR, "zap.svg")


def _get_checkmark_path(accent_color):
    safe_name = accent_color.replace("#", "").replace(" ", "")
    icons_dir = _ICONS_DIR
    return {
        "checked": os.path.join(icons_dir, f"checked_{safe_name}.svg").replace("\\", "/"),
        "unchecked": os.path.join(icons_dir, f"unchecked_{safe_name}.svg").replace("\\", "/"),
    }


def _format_current(current_A):
    abs_i = abs(current_A)
    if abs_i >= 1:
        return f"{current_A:.3f} A"
    elif abs_i >= 1e-3:
        return f"{current_A*1e3:.3f} mA"
    elif abs_i >= 1e-6:
        return f"{current_A*1e6:.3f} \u00b5A"
    elif abs_i >= 1e-9:
        return f"{current_A*1e9:.3f} nA"
    else:
        return f"{current_A:.3e} A"


# Quick Setup 同步组配色（边框/选中边框 成对，按组索引循环取色）
SYNC_GROUP_COLORS = [
    ("#7c3aed", "#a78bfa"),
    ("#0891b2", "#22d3ee"),
    ("#c2410c", "#fb923c"),
    ("#047857", "#34d399"),
    ("#be185d", "#f472b6"),
    ("#a16207", "#facc15"),
]


def _batch_channel_button_style(synced=False, sync_color=None):
    if synced:
        border, checked_border = sync_color or SYNC_GROUP_COLORS[0]
    else:
        border, checked_border = "#1e3050", "#3a5a90"
    return f"""
        QPushButton {{
            background-color: #111d36; color: #7a8fb5;
            border: 1px solid {border}; border-radius: {WIDGET_RADIUS};
            padding: 3px 0px; font-size: 11px; font-weight: 600;
        }}
        QPushButton:checked {{ background-color: #1a2a50; color: #c0d0f0; border: 1px solid {checked_border}; }}
        QPushButton:hover {{ background-color: #182844; }}
        QPushButton:disabled {{ background-color: #0b1730; color: {DISABLED_TEXT}; border: 1px solid {DISABLED_BTN_BORDER}; }}
    """


def collapsible_header_style(collapsed):
    if collapsed:
        return f"""
            QPushButton {{
                background-color: {PANEL_BG}; color: {MUTED_TEXT};
                border: 1px solid {PANEL_BORDER}; border-radius: {WIDGET_RADIUS};
                padding: 8px 16px; font-size: 12px; font-weight: 700; text-align: left;
            }}
            QPushButton:hover {{ background-color: #0e1f3d; color: #b8d0f0; }}
        """
    else:
        return f"""
            QPushButton {{
                background-color: {PANEL_BG}; color: #b8d0f0;
                border: 1px solid {PANEL_BORDER}; border-bottom: none;
                border-top-left-radius: {WIDGET_RADIUS}; border-top-right-radius: {WIDGET_RADIUS};
                border-bottom-left-radius: 0px; border-bottom-right-radius: 0px;
                padding: 8px 16px; font-size: 12px; font-weight: 700; text-align: left;
            }}
            QPushButton:hover {{ background-color: #0e1f3d; color: #d0e4ff; }}
        """
