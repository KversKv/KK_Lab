import os
from resource_path import get_resource_base

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QFrame, QButtonGroup,
    QScrollArea, QSizePolicy, QApplication,
)
from PySide6.QtCore import (
    Qt, Signal, QEvent, QPoint, QTimer, QRect, QRectF, QSize,
    QPropertyAnimation, QEasingCurve,
)
from PySide6.QtGui import (
    QColor, QShortcut, QKeySequence, QCursor, QPainter, QLinearGradient,
)

from ui.utils.icon_utils import tinted_svg_icon
from ui.widgets.sidebar_nav_button import SidebarNavButton
from ui.widgets.sidebar_submenu import SidebarSubMenu
from log_config import get_logger

logger = get_logger(__name__)

_PAGE_SVGS_DIR = os.path.join(
    get_resource_base(),
    "resources", "pages", "main_window_SVGs"
)

_SUBMENU_HIDE_DELAY = 220
SIDEBAR_COLLAPSED_WIDTH = 52
SIDEBAR_EXPANDED_WIDTH = 187
_SIDEBAR_ANIMATION_DURATION = 180
_SIDEBAR_COLLAPSE_DELAY = 150
_SIDEBAR_EXPAND_INTENT_DELAY = 90
_SIDEBAR_SHADOW_WIDTH = 14
_NAV_ROOT_HORIZONTAL_MARGIN = 6
_NAV_ICON_LEFT_MARGIN = 11
_PIN_ICON_SVG = os.path.join(
    get_resource_base(), "resources", "icons_svg", "window", "pin.svg"
)

# ── 密度令牌（按窗口高度切换，逻辑像素）──
_DENSITY_COMFORTABLE_MIN = 800
_DENSITY_COMPACT_MIN = 700
_DENSITY_HYSTERESIS = 12  # 滞回带，避免阈值附近来回抖动

# 密度 → 按钮内部布局 margins（内容区恒定 24px，容纳 18px 图标 + 文字行）
_DENSITY_BUTTON_MARGINS = {
    "comfortable": (_NAV_ICON_LEFT_MARGIN, 6, 7, 6),
    "compact": (_NAV_ICON_LEFT_MARGIN, 4, 7, 4),
    "dense": (_NAV_ICON_LEFT_MARGIN, 2, 7, 2),
}

# 密度 → 导航容器 layout spacing
_DENSITY_LAYOUT_SPACING = {"comfortable": 6, "compact": 4, "dense": 3}

# left_nav 三段式 + 密度令牌 QSS；按钮高度由 min-height == max-height 钉死。
_LEFT_NAV_QSS = """
QFrame#leftNav {
    background-color: transparent;
    border: none;
    border-radius: 0px;
}
QWidget#navHeader {
    background: transparent;
    border: none;
}
QPushButton#sidebarPinButton {
    min-height: 28px;
    max-height: 28px;
    padding: 0px;
    background: transparent;
    border: none;
    border-radius: 6px;
}
QPushButton#sidebarPinButton:hover {
    background-color: #252c3a;
}
QPushButton#sidebarPinButton:checked {
    background-color: rgba(20, 184, 166, 36);
}
QLabel#navLogo {
    color: #f3f6fc;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 1px;
    padding: 0px;
    border: none;
    background: transparent;
}
QScrollArea#navScrollArea {
    background: transparent;
    border: none;
}
QWidget#navScrollContent {
    background: transparent;
}
SidebarGroupHeader {
    background: transparent;
    border: none;
}
SidebarNavButton[density="comfortable"] {
    min-height: 36px;
    max-height: 36px;
    padding: 0px;
}
SidebarNavButton[density="compact"] {
    min-height: 32px;
    max-height: 32px;
    padding: 0px;
}
SidebarNavButton[density="dense"] {
    min-height: 28px;
    max-height: 28px;
    padding: 0px;
}
"""


class SidebarGroupHeader(QWidget):
    def __init__(self, text, parent=None):
        super().__init__(parent)
        self._text = text
        self._progress = 0.0
        self._visible_width = SIDEBAR_COLLAPSED_WIDTH
        self.setObjectName("navGroupHeader")
        self.setProperty("groupName", text)
        self.setFixedHeight(16)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_reveal_progress(self, progress, visible_width):
        self._progress = max(0.0, min(1.0, progress))
        self._visible_width = max(0, visible_width)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        line_color = QColor("#2a3140")
        line_color.setAlphaF(1.0 - self._progress)
        visible_width = min(self.width(), self._visible_width)
        line_width = max(0.0, visible_width - 16.0)
        line_left = (visible_width - line_width) / 2.0
        if line_width > 0.0 and line_color.alpha() > 0:
            painter.fillRect(QRectF(line_left, 7.5, line_width, 1.0), line_color)
        if self._progress > 0.0:
            text_color = QColor("#8d96a6")
            text_color.setAlphaF(self._progress)
            painter.setPen(text_color)
            font = painter.font()
            font.setBold(True)
            font.setPointSize(8)
            painter.setFont(font)
            painter.drawText(
                QRectF(8.0, 0.0, max(0.0, self.width() - 8.0), 16.0),
                Qt.AlignLeft | Qt.AlignVCenter,
                self._text,
            )
        painter.end()


class _SidebarShadowStrip(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self._progress = 0.0
        self.setFixedWidth(_SIDEBAR_SHADOW_WIDTH)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    def set_progress(self, progress):
        self._progress = max(0.0, min(1.0, progress))
        self.update()

    def paintEvent(self, event):
        gradient = QLinearGradient(0.0, 0.0, float(self.width()), 0.0)
        start = QColor(0, 0, 0, round(90 * self._progress))
        end = QColor(0, 0, 0, 0)
        gradient.setColorAt(0.0, start)
        gradient.setColorAt(1.0, end)
        painter = QPainter(self)
        painter.fillRect(self.rect(), gradient)
        painter.end()


class NavController:
    nav_page_requested = None

    def __init__(self, host):
        self._host = host
        self._submenu_bindings = {}
        self._hovered_submenu_button = None

        self.pmu_submenu = None
        self.charger_submenu = None
        self.consumption_submenu = None
        self.module_test_submenu = None
        self.collection_submenu = None
        self.pmu_tool_submenu = None
        self.vmin_hunter_submenu = None

        # 密度令牌状态：comfortable / compact / dense（由 update_density 驱动）
        self._density = "comfortable"
        self._density_widgets = []
        self._nav_layout = None
        self.nav_scroll_area = None

        self._sidebar_overlay = None
        self._sidebar_host = None
        self._sidebar_shadow = None
        self._left_nav = None
        self._status_panel = None
        self._sidebar_animation = None
        self._sidebar_target_expanded = False
        self._sidebar_presentation_expanded = False
        self._sidebar_compact_hidden = False
        self._sidebar_pinned = False
        self._pending_submenu = None
        self._group_headers = []
        self._pin_shortcut = None
        self.pin_button = None
        self._sidebar_expand_timer = QTimer(self._host)
        self._sidebar_expand_timer.setSingleShot(True)
        self._sidebar_expand_timer.setInterval(_SIDEBAR_EXPAND_INTENT_DELAY)
        self._sidebar_expand_timer.timeout.connect(self._confirm_sidebar_expand)
        self._sidebar_collapse_timer = QTimer(self._host)
        self._sidebar_collapse_timer.setSingleShot(True)
        self._sidebar_collapse_timer.setInterval(_SIDEBAR_COLLAPSE_DELAY)
        self._sidebar_collapse_timer.timeout.connect(self._collapse_sidebar_if_needed)
        self._submenu_hide_timer = QTimer(self._host)
        self._submenu_hide_timer.setSingleShot(True)
        self._submenu_hide_timer.setInterval(_SUBMENU_HIDE_DELAY)
        self._submenu_hide_timer.timeout.connect(self._hide_submenu_if_needed)

        self.current_pmu_test_key = None
        self.current_charger_test_key = None
        self.current_consumption_test_key = "auto_test"
        self.current_module_test_key = "ldo"
        self.current_collection_key = "mcu_io"
        self.current_pmu_tool_key = "1811"
        self.current_vmin_hunter_key = "hunt"

        self.module_test_tab_map = {
            "ldo": 0, "dcdc": 1, "single_ldo": 2, "single_dcdc": 3,
        }

        self.vmin_hunter_tab_map = {"hunt": 0, "single_test": 1}

        self.pmu_test_tab_map = {
            "dcdc_efficiency": 0,
            "output_voltage": 1,
            "is_gain": 2,
            "oscp": 3,
            "gpadc_test": 4,
            "clk_test": 5,
            "psrr": 6,
            "ft_calib_check": 7,
        }

        self.charger_test_tab_map = {
            "config_traverse": 0,
            "status_register": 1,
            "iterm": 2,
            "regulation_voltage": 3,
        }

        self.consumption_test_tab_map = {
            "auto_test": 0,
            "high_low_temp": 1,
        }

    def create_left_nav(self):
        """构建 left_nav 三段式：Logo（固定）/ 导航滚动区（唯一伸缩）/ 底部状态面板。

        底部状态面板由 MainWindow 向返回的 root_layout 末尾追加（固定段，
        不压缩、不进滚动区）。导航按钮/分组标题高度由密度令牌 QSS
        （min-height == max-height）钉死；高度不足时滚动区出纵向滚动条，
        而非整体等比压缩控件。
        """
        left_nav = QFrame()
        left_nav.setFixedWidth(SIDEBAR_EXPANDED_WIDTH)
        left_nav.setObjectName("leftNav")
        left_nav.setStyleSheet(_LEFT_NAV_QSS)

        root_layout = QVBoxLayout(left_nav)
        root_layout.setContentsMargins(
            _NAV_ROOT_HORIZONTAL_MARGIN, 8, _NAV_ROOT_HORIZONTAL_MARGIN, 10
        )
        root_layout.setSpacing(4)

        # ── 段 1：固定头部槽位；收起时裁切到 Pin 图标，展开后露出标题
        header = QWidget()
        header.setObjectName("navHeader")
        header.setFixedHeight(28)
        header.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(6, 0, 0, 0)
        header_layout.setSpacing(12)
        self.pin_button = QPushButton()
        self.pin_button.setObjectName("sidebarPinButton")
        self.pin_button.setCheckable(True)
        self.pin_button.setFixedWidth(28)
        self.pin_button.setIconSize(QSize(16, 16))
        self.pin_button.setCursor(Qt.PointingHandCursor)
        self.pin_button.setToolTip("Pin sidebar (Ctrl+B)")
        self.pin_button.setIcon(tinted_svg_icon(_PIN_ICON_SVG, "#8d96a6", 16))
        header_layout.addWidget(self.pin_button, 0, Qt.AlignLeft | Qt.AlignVCenter)
        logo_label = QLabel("NAVIGATION")
        logo_label.setObjectName("navLogo")
        logo_label.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        header_layout.addWidget(logo_label, 0, Qt.AlignLeft | Qt.AlignVCenter)
        header_layout.addStretch(1)
        root_layout.addWidget(header)

        # ── 段 2：导航滚动区（唯一伸缩段；横向 AlwaysOff + widgetResizable，
        #    滚动条 gutter 稳定，不引起横向抖动）
        scroll_area = QScrollArea()
        scroll_area.setObjectName("navScrollArea")
        scroll_area.setFrameShape(QFrame.NoFrame)
        scroll_area.setWidgetResizable(True)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll_area.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        nav_container = QWidget()
        nav_container.setObjectName("navScrollContent")
        nav_layout = QVBoxLayout(nav_container)
        nav_layout.setContentsMargins(0, 0, 0, 0)
        nav_layout.setSpacing(_DENSITY_LAYOUT_SPACING[self._density])
        self._nav_layout = nav_layout

        self._add_group_title("INSTRUMENTS", nav_layout, first=True)

        self.n6705c_power_analyzer_btn = SidebarNavButton(
            "Power Control", "", os.path.join(_PAGE_SVGS_DIR, "zap.svg")
        )
        self.n6705c_power_analyzer_btn.setChecked(True)

        self.oscilloscope_btn = SidebarNavButton(
            "Oscilloscope", "", os.path.join(_PAGE_SVGS_DIR, "activity.svg")
        )

        self.chamber_btn = SidebarNavButton(
            "Chamber", "", os.path.join(_PAGE_SVGS_DIR, "thermometer.svg")
        )

        self._register_nav_button(self.n6705c_power_analyzer_btn, nav_layout)
        self._register_nav_button(self.oscilloscope_btn, nav_layout)
        self._register_nav_button(self.chamber_btn, nav_layout)

        self._add_group_title("AUTOMATION", nav_layout)

        self.pmu_test_btn = SidebarNavButton(
            "PMU Test", "", os.path.join(_PAGE_SVGS_DIR, "sliders.svg")
        )
        self._register_nav_button(self.pmu_test_btn, nav_layout)

        self.charger_test_btn = SidebarNavButton(
            "Charger Test", "", os.path.join(_PAGE_SVGS_DIR, "battery.svg")
        )
        self._register_nav_button(self.charger_test_btn, nav_layout)

        self.module_test_btn = SidebarNavButton(
            "Module Test", "", os.path.join(_PAGE_SVGS_DIR, "module_test.svg")
        )
        self._register_nav_button(self.module_test_btn, nav_layout)

        self.consumption_test_btn = SidebarNavButton(
            "Consumption Test", "", os.path.join(_PAGE_SVGS_DIR, "gauge.svg")
        )
        self._register_nav_button(self.consumption_test_btn, nav_layout)

        self.vmin_hunter_btn = SidebarNavButton(
            "VminHunter", "", os.path.join(_PAGE_SVGS_DIR, "crosshair.svg")
        )
        self._register_nav_button(self.vmin_hunter_btn, nav_layout)

        self._add_group_title("TOOLS", nav_layout)

        self.pmu_btn = SidebarNavButton(
            "PMU", "", os.path.join(_PAGE_SVGS_DIR, "cpu-bolt.svg")
        )
        self._register_nav_button(self.pmu_btn, nav_layout)

        self.collection_btn = SidebarNavButton(
            "Collection", "", os.path.join(_PAGE_SVGS_DIR, "terminal.svg")
        )
        self._register_nav_button(self.collection_btn, nav_layout)

        self.gpio_btn = SidebarNavButton(
            "GPIO", "", os.path.join(_PAGE_SVGS_DIR, "toggle-left.svg")
        )
        self._register_nav_button(self.gpio_btn, nav_layout)

        self._add_group_title("ORCHESTRATION", nav_layout)

        self.orchestrator_btn = SidebarNavButton(
            "Orchestrator", "", os.path.join(_PAGE_SVGS_DIR, "network.svg")
        )
        self._register_nav_button(self.orchestrator_btn, nav_layout)

        self.nav_button_group = QButtonGroup(self._host)
        self.nav_button_group.setExclusive(True)
        self.nav_button_group.addButton(self.n6705c_power_analyzer_btn)
        self.nav_button_group.addButton(self.oscilloscope_btn)
        self.nav_button_group.addButton(self.chamber_btn)
        self.nav_button_group.addButton(self.pmu_test_btn)
        self.nav_button_group.addButton(self.charger_test_btn)
        self.nav_button_group.addButton(self.module_test_btn)
        self.nav_button_group.addButton(self.consumption_test_btn)
        self.nav_button_group.addButton(self.vmin_hunter_btn)
        self.nav_button_group.addButton(self.orchestrator_btn)
        self.nav_button_group.addButton(self.pmu_btn)
        self.nav_button_group.addButton(self.collection_btn)
        self.nav_button_group.addButton(self.gpio_btn)

        self._refresh_nav_arrow_state()

        # 末尾 stretch 把按钮顶到上方；高度不足时由滚动条接管而非压缩按钮
        nav_layout.addStretch(1)
        scroll_area.setWidget(nav_container)
        root_layout.addWidget(scroll_area, 1)
        self.nav_scroll_area = scroll_area

        return left_nav, root_layout

    def setup_sidebar_hover(self, overlay, host, status_panel):
        self._sidebar_overlay = overlay
        self._sidebar_host = host
        self._sidebar_shadow = _SidebarShadowStrip(host)
        self._left_nav = self._host.left_nav
        self._status_panel = status_panel
        overlay.setMouseTracking(True)
        overlay.setAttribute(Qt.WA_Hover, True)

        self._sidebar_animation = QPropertyAnimation(overlay, b"geometry", self._host)
        self._sidebar_animation.setDuration(_SIDEBAR_ANIMATION_DURATION)
        self._sidebar_animation.setEasingCurve(QEasingCurve.OutCubic)
        self._sidebar_animation.valueChanged.connect(self._sync_sidebar_frame)
        self._sidebar_animation.finished.connect(self._on_sidebar_animation_finished)

        host.installEventFilter(self._host)
        overlay.installEventFilter(self._host)
        settings = self._host._main_window_settings()
        pinned = settings.value("sidebar/pinned", False, type=bool)
        self.pin_button.toggled.connect(self.set_sidebar_pinned)
        self.set_sidebar_pinned(pinned, persist=False)
        self.sync_sidebar_geometry()

    def _sync_sidebar_frame(self, geometry):
        self._update_sidebar_visuals(geometry.width())

    def _all_submenus(self):
        names = (
            "pmu_submenu", "charger_submenu", "consumption_submenu",
            "module_test_submenu", "collection_submenu", "pmu_tool_submenu",
            "vmin_hunter_submenu",
        )
        return tuple(
            submenu for name in names
            if (submenu := getattr(self, name, None)) is not None
        )

    def _update_sidebar_visuals(self, width):
        if self._sidebar_overlay is None:
            return
        distance = SIDEBAR_EXPANDED_WIDTH - SIDEBAR_COLLAPSED_WIDTH
        progress = max(0.0, min(1.0, (width - SIDEBAR_COLLAPSED_WIDTH) / distance))
        self._sidebar_presentation_expanded = width == SIDEBAR_EXPANDED_WIDTH
        for header in self._group_headers:
            x = header.mapTo(self._sidebar_overlay, QPoint(0, 0)).x()
            header.set_reveal_progress(
                progress,
                max(0, width - x - _NAV_ROOT_HORIZONTAL_MARGIN - 1),
            )
        for button in self.nav_button_group.buttons():
            x = button.mapTo(self._sidebar_overlay, QPoint(0, 0)).x()
            button.set_visible_rail_width(
                max(0, width - x - _NAV_ROOT_HORIZONTAL_MARGIN - 1)
            )
        if self._status_panel is not None:
            self._status_panel.set_visible_rail_width(width)
        if self._sidebar_shadow is not None:
            self._sidebar_shadow.setGeometry(
                width, 0, _SIDEBAR_SHADOW_WIDTH, self._sidebar_host.height()
            )
            self._sidebar_shadow.set_progress(progress)
            self._sidebar_shadow.setVisible(
                not self._sidebar_pinned
                and not self._sidebar_compact_hidden
                and width > SIDEBAR_COLLAPSED_WIDTH
            )
            self._sidebar_shadow.raise_()
        self._sidebar_overlay.raise_()

    def _animate_sidebar(self, expanded):
        if (
            self._sidebar_overlay is None
            or self._sidebar_compact_hidden
            or self._sidebar_pinned
        ):
            return
        target_width = SIDEBAR_EXPANDED_WIDTH if expanded else SIDEBAR_COLLAPSED_WIDTH
        if self._sidebar_target_expanded == expanded:
            if (
                self._sidebar_animation.state() == QPropertyAnimation.Running
                and self._sidebar_animation.endValue().width() == target_width
            ):
                return
            if self._sidebar_overlay.width() == target_width:
                self._update_sidebar_visuals(target_width)
                return
        self._sidebar_target_expanded = expanded
        self._sidebar_overlay.raise_()
        if not expanded:
            self._pending_submenu = None
            self.hide_all_submenus()

        end = QRect(0, 0, target_width, self._sidebar_host.height())
        current = self._sidebar_overlay.geometry()
        if current == end:
            self._update_sidebar_visuals(target_width)
            self._on_sidebar_animation_finished()
            return
        self._sidebar_animation.stop()
        distance = SIDEBAR_EXPANDED_WIDTH - SIDEBAR_COLLAPSED_WIDTH
        duration = max(
            60,
            int(_SIDEBAR_ANIMATION_DURATION * abs(target_width - current.width()) / distance),
        )
        self._sidebar_animation.setDuration(duration)
        self._sidebar_animation.setStartValue(current)
        self._sidebar_animation.setEndValue(end)
        self._sidebar_animation.start()

    def _schedule_sidebar_expand(self):
        if self._sidebar_pinned or self._sidebar_compact_hidden:
            return
        if (
            self._sidebar_target_expanded
            and self._sidebar_animation.state() == QPropertyAnimation.Running
        ):
            return
        if self._sidebar_overlay.width() == SIDEBAR_EXPANDED_WIDTH:
            self._animate_sidebar(True)
        elif not self._sidebar_expand_timer.isActive():
            self._sidebar_expand_timer.start()

    def _confirm_sidebar_expand(self):
        if (
            not self._cursor_in_sidebar_or_submenu()
            or self._cursor_in_resize_border()
        ):
            return
        self._animate_sidebar(True)

    def _on_sidebar_enter(self):
        if self._sidebar_pinned or self._sidebar_compact_hidden:
            return
        self._sidebar_collapse_timer.stop()
        if not self._cursor_in_sidebar_or_submenu() or self._cursor_in_resize_border():
            return
        self._schedule_sidebar_expand()

    def _on_sidebar_leave(self, obj=None):
        self._sidebar_expand_timer.stop()
        if not self._cursor_in_sidebar_or_submenu():
            self._pending_submenu = None
        self._schedule_sidebar_collapse()

    def _schedule_sidebar_collapse(self):
        if self._sidebar_pinned or self._sidebar_compact_hidden:
            return
        delay = (
            _SUBMENU_HIDE_DELAY
            if any(submenu.isVisible() for submenu in self._all_submenus())
            else _SIDEBAR_COLLAPSE_DELAY
        )
        self._sidebar_collapse_timer.start(delay)

    def _cursor_in_sidebar_or_submenu(self):
        widget = QApplication.widgetAt(QCursor.pos())
        while widget is not None:
            if widget is self._sidebar_overlay or widget in self._all_submenus():
                return True
            widget = widget.parentWidget()
        return False

    def _cursor_in_resize_border(self):
        if self._sidebar_overlay is None:
            return False
        local = self._sidebar_overlay.mapFromGlobal(QCursor.pos())
        return 0 <= local.x() < self._host._resize_border and local.y() >= 0

    def _collapse_sidebar_if_needed(self):
        if self._cursor_in_sidebar_or_submenu():
            return
        self._animate_sidebar(False)

    def _hide_submenu_if_needed(self):
        if self._hovered_submenu_button is not None:
            return
        if any(submenu.is_hovered() for submenu in self._all_submenus()):
            return
        self.hide_all_submenus()

    def _on_sidebar_animation_finished(self):
        if self._sidebar_overlay is None:
            return
        target_width = (
            SIDEBAR_EXPANDED_WIDTH if self._sidebar_target_expanded
            else SIDEBAR_COLLAPSED_WIDTH
        )
        if self._sidebar_overlay.width() != target_width:
            return
        self._update_sidebar_visuals(target_width)
        if not self._sidebar_target_expanded or self._pending_submenu is None:
            return
        button = self._pending_submenu
        self._pending_submenu = None
        if button.underMouse() or self._hovered_submenu_button is button:
            self._show_submenu_for(button)

    def _request_submenu(self, button):
        if button not in self._submenu_bindings:
            return
        self._pending_submenu = button
        if (
            self._sidebar_pinned
            or self._sidebar_overlay.width() == SIDEBAR_EXPANDED_WIDTH
        ):
            self._pending_submenu = None
            self._show_submenu_for(button)
        else:
            self._schedule_sidebar_expand()

    def sync_sidebar_geometry(self):
        if self._sidebar_overlay is None or self._sidebar_host is None:
            return
        height = self._sidebar_host.height()
        self._left_nav.setGeometry(0, 0, SIDEBAR_EXPANDED_WIDTH, height)
        current_width = self._sidebar_overlay.width()
        if self._sidebar_animation.state() == QPropertyAnimation.Running:
            start = self._sidebar_animation.startValue()
            start.setHeight(height)
            self._sidebar_animation.setStartValue(start)
            end = self._sidebar_animation.endValue()
            end.setHeight(height)
            self._sidebar_animation.setEndValue(end)
        else:
            current_width = (
                SIDEBAR_EXPANDED_WIDTH if self._sidebar_target_expanded
                else SIDEBAR_COLLAPSED_WIDTH
            )
        self._sidebar_overlay.setGeometry(0, 0, current_width, height)
        self._update_sidebar_visuals(current_width)

    def _apply_sidebar_slot_width(self):
        width = (
            SIDEBAR_EXPANDED_WIDTH if self._sidebar_pinned
            else SIDEBAR_COLLAPSED_WIDTH
        )
        slot = self._host.left_nav_slot
        slot.setFixedWidth(width)
        splitter = self._host.main_splitter
        total = splitter.width()
        if total > 0:
            splitter.setSizes([width, max(400, total - width)])
        self._host._apply_ai_panel_width_limit()

    def set_sidebar_pinned(self, pinned, persist=True):
        pinned = bool(pinned)
        self._sidebar_pinned = pinned
        self._sidebar_animation.stop()
        self._sidebar_expand_timer.stop()
        self._sidebar_collapse_timer.stop()
        self._submenu_hide_timer.stop()
        self._pending_submenu = None
        self.hide_all_submenus()
        self._sidebar_target_expanded = pinned
        self.pin_button.blockSignals(True)
        self.pin_button.setChecked(pinned)
        self.pin_button.blockSignals(False)
        self.pin_button.setToolTip(
            "Unpin sidebar (Ctrl+B)" if pinned else "Pin sidebar (Ctrl+B)"
        )
        self.pin_button.setIcon(
            tinted_svg_icon(_PIN_ICON_SVG, "#2dd4bf" if pinned else "#8d96a6", 16)
        )
        if persist:
            settings = self._host._main_window_settings()
            settings.setValue("sidebar/pinned", pinned)
            settings.sync()
        if self._sidebar_compact_hidden:
            return
        self._apply_sidebar_slot_width()
        self.sync_sidebar_geometry()
        if self._sidebar_shadow is not None and pinned:
            self._sidebar_shadow.hide()

    def set_sidebar_compact_hidden(self, hidden):
        self._sidebar_compact_hidden = hidden
        self._sidebar_expand_timer.stop()
        self._sidebar_collapse_timer.stop()
        self._submenu_hide_timer.stop()
        self._sidebar_animation.stop()
        self._pending_submenu = None
        self._hovered_submenu_button = None
        self.hide_all_submenus()
        if hidden:
            if self._sidebar_shadow is not None:
                self._sidebar_shadow.hide()
            self._sidebar_overlay.hide()
            self._host.left_nav_slot.hide()
            return
        self._host.left_nav_slot.show()
        self._sidebar_overlay.show()
        self._sidebar_target_expanded = self._sidebar_pinned
        self._apply_sidebar_slot_width()
        self.sync_sidebar_geometry()

    def _collapse_after_navigation(self):
        if self._sidebar_pinned or self._sidebar_compact_hidden:
            return
        self._sidebar_expand_timer.stop()
        self._sidebar_collapse_timer.stop()
        self._pending_submenu = None
        self._animate_sidebar(False)

    def _add_group_title(self, text, layout, first=False):
        header = SidebarGroupHeader(text)
        self._group_headers.append(header)
        layout.addWidget(header)

    def _register_nav_button(self, btn, layout):
        """登记导航按钮：垂直 Fixed + 密度属性。

        解除 SidebarNavButton 构造里 setFixedHeight(48) 的硬约束
        （QWIDGETSIZE_MAX = 16777215），高度统一交给密度 QSS
        （min-height == max-height），保证 28/32/36px 档位不被压缩。
        """
        btn.setProperty("density", self._density)
        btn.setMinimumHeight(0)
        btn.setMaximumHeight(16777215)
        btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._density_widgets.append(btn)
        layout.addWidget(btn)

    def update_density(self, height):
        """按窗口高度切换密度令牌（阈值 800/700，带 12px 滞回防临界抖动）。"""
        cur = self._density
        h = int(height)
        if cur == "comfortable":
            if h < _DENSITY_COMFORTABLE_MIN - _DENSITY_HYSTERESIS:
                new = "compact" if h >= _DENSITY_COMPACT_MIN else "dense"
            else:
                new = cur
        elif cur == "dense":
            if h >= _DENSITY_COMPACT_MIN + _DENSITY_HYSTERESIS:
                new = "comfortable" if h >= _DENSITY_COMFORTABLE_MIN else "compact"
            else:
                new = cur
        else:  # compact
            if h >= _DENSITY_COMFORTABLE_MIN + _DENSITY_HYSTERESIS:
                new = "comfortable"
            elif h < _DENSITY_COMPACT_MIN - _DENSITY_HYSTERESIS:
                new = "dense"
            else:
                new = cur
        if new != cur:
            self._apply_density(new)

    def _apply_density(self, density):
        """应用密度：同步按钮内边距、容器 spacing 并重刷 QSS。"""
        self._density = density
        margins = _DENSITY_BUTTON_MARGINS[density]
        if self._nav_layout is not None:
            self._nav_layout.setSpacing(_DENSITY_LAYOUT_SPACING[density])
            self._nav_layout.invalidate()
        for w in self._density_widgets:
            w.setProperty("density", density)
            if isinstance(w, SidebarNavButton):
                inner = w.layout()
                if inner is not None:
                    inner.setContentsMargins(*margins)
            w.style().unpolish(w)
            w.style().polish(w)
            w.updateGeometry()

    def _refresh_nav_arrow_state(self):
        nav_buttons = [
            self.n6705c_power_analyzer_btn,
            self.oscilloscope_btn,
            self.chamber_btn,
            self.pmu_test_btn,
            self.charger_test_btn,
            self.consumption_test_btn,
            self.module_test_btn,
            self.vmin_hunter_btn,
            self.orchestrator_btn,
            self.pmu_btn,
            self.collection_btn,
            self.gpio_btn,
        ]
        for btn in nav_buttons:
            if hasattr(btn, "set_arrow_visible"):
                btn.set_arrow_visible(btn.isChecked())
            elif hasattr(btn, "arrow_label"):
                btn.arrow_label.setVisible(btn.isChecked())
            elif hasattr(btn, "right_arrow_label"):
                btn.right_arrow_label.setVisible(btn.isChecked())

    def create_submenus(self):
        self.pmu_submenu = SidebarSubMenu([
            ("dcdc_efficiency", "DCDC Efficiency"),
            ("output_voltage", "Output Voltage"),
            ("is_gain", "Is_gain"),
            ("oscp", "OSCP"),
            ("gpadc_test", "GPADC Test"),
            ("clk_test", "CLK Test"),
            ("psrr", "PSRR TEST"),
            ("ft_calib_check", "FT Calibration Check"),
        ], parent=self._host)
        self.pmu_submenu.item_clicked.connect(self._on_pmu_submenu_clicked)
        self.pmu_test_btn.installEventFilter(self._host)
        self.pmu_submenu.installEventFilter(self._host)

        self.charger_submenu = SidebarSubMenu([
            ("config_traverse", "Config Traverse Test"),
            ("status_register", "Status Register Test"),
            ("iterm", "Iterm Test"),
            ("regulation_voltage", "Regulation Voltage Test"),
        ], parent=self._host)
        self.charger_submenu.item_clicked.connect(self._on_charger_submenu_clicked)
        self.charger_test_btn.installEventFilter(self._host)
        self.charger_submenu.installEventFilter(self._host)

        self.consumption_submenu = SidebarSubMenu([
            ("auto_test", "Auto Test"),
            ("high_low_temp", "High-Low Temperature Test"),
        ], parent=self._host)
        self.consumption_submenu.item_clicked.connect(self._on_consumption_submenu_clicked)
        self.consumption_test_btn.installEventFilter(self._host)
        self.consumption_submenu.installEventFilter(self._host)

        self.module_test_submenu = SidebarSubMenu([
            ("ldo", "BES LDO"),
            ("dcdc", "BES DCDC"),
            ("single_ldo", "Single LDO"),
            ("single_dcdc", "Single DCDC"),
        ], parent=self._host)
        self.module_test_submenu.item_clicked.connect(self._on_module_test_submenu_clicked)
        self.module_test_btn.installEventFilter(self._host)
        self.module_test_submenu.installEventFilter(self._host)

        self.collection_submenu = SidebarSubMenu([
            ("mcu_io", "MCU IO"),
            ("kk_serials", "KK Serials"),
            ("i2c_control", "IIC Control"),
        ], parent=self._host)
        self.collection_submenu.item_clicked.connect(self._on_collection_submenu_clicked)
        self.collection_btn.installEventFilter(self._host)
        self.collection_submenu.installEventFilter(self._host)

        self.pmu_tool_submenu = SidebarSubMenu([
            ("1811", "1811"),
            ("1860", "1860"),
        ], parent=self._host)
        self.pmu_tool_submenu.item_clicked.connect(self._on_pmu_tool_submenu_clicked)
        self.pmu_btn.installEventFilter(self._host)
        self.pmu_tool_submenu.installEventFilter(self._host)

        self.vmin_hunter_submenu = SidebarSubMenu([
            ("hunt", "Vmin Hunt"),
            ("single_test", "Single Vmin Test"),
        ], parent=self._host)
        self.vmin_hunter_submenu.item_clicked.connect(self._on_vmin_hunter_submenu_clicked)
        self.vmin_hunter_btn.installEventFilter(self._host)
        self.vmin_hunter_submenu.installEventFilter(self._host)

        self._submenu_bindings = {
            self.pmu_test_btn: (self.pmu_submenu, "current_pmu_test_key"),
            self.charger_test_btn: (self.charger_submenu, "current_charger_test_key"),
            self.consumption_test_btn: (
                self.consumption_submenu, "current_consumption_test_key"
            ),
            self.module_test_btn: (self.module_test_submenu, "current_module_test_key"),
            self.collection_btn: (self.collection_submenu, "current_collection_key"),
            self.pmu_btn: (self.pmu_tool_submenu, "current_pmu_tool_key"),
            self.vmin_hunter_btn: (
                self.vmin_hunter_submenu, "current_vmin_hunter_key"
            ),
        }

    def _hide_other_submenus(self, except_submenu):
        for submenu in (self.pmu_submenu, self.charger_submenu,
                        self.consumption_submenu, self.module_test_submenu,
                        self.collection_submenu, self.pmu_tool_submenu,
                        self.vmin_hunter_submenu):
            if submenu and submenu is not except_submenu and submenu.isVisible():
                submenu.force_hide()

    def _show_submenu_for(self, button):
        binding = self._submenu_bindings.get(button)
        if binding is None:
            return
        submenu, current_key_attr = binding
        self._submenu_hide_timer.stop()
        self._sidebar_collapse_timer.stop()
        self._hide_other_submenus(submenu)
        submenu.set_current_item(getattr(self, current_key_attr))
        submenu.adjustSize()
        button_pos = button.mapToGlobal(QPoint(0, 0))
        margins = submenu.outer_layout.contentsMargins()
        overlay_right = self._sidebar_overlay.mapToGlobal(
            QPoint(self._sidebar_overlay.width(), 0)
        ).x()
        x = overlay_right + 4 - margins.left()
        y = button_pos.y() - margins.top()
        screen = QApplication.screenAt(button_pos) or QApplication.primaryScreen()
        if screen is not None:
            available = screen.availableGeometry()
            x = min(max(x, available.left()), available.right() - submenu.width() + 1)
            y = min(max(y, available.top()), available.bottom() - submenu.height() + 1)
        submenu.move(x, y)
        submenu.show()
        submenu.raise_()

    def _show_pmu_submenu(self):
        self._show_submenu_for(self.pmu_test_btn)

    def _show_charger_submenu(self):
        self._show_submenu_for(self.charger_test_btn)

    def _show_consumption_submenu(self):
        self._show_submenu_for(self.consumption_test_btn)

    def _show_module_test_submenu(self):
        self._show_submenu_for(self.module_test_btn)

    def _show_collection_submenu(self):
        self._show_submenu_for(self.collection_btn)

    def _show_pmu_tool_submenu(self):
        self._show_submenu_for(self.pmu_btn)

    def _show_vmin_hunter_submenu(self):
        self._show_submenu_for(self.vmin_hunter_btn)

    def _finish_submenu_navigation(self, submenu):
        submenu.force_hide()
        self._hovered_submenu_button = None
        self._collapse_after_navigation()

    def _on_pmu_submenu_clicked(self, test_key):
        logger.debug("PMU submenu clicked: %s", test_key)
        self.current_pmu_test_key = test_key
        self.pmu_submenu.set_current_item(test_key)
        self.pmu_test_btn.setChecked(True)
        self._refresh_nav_arrow_state()
        self._host._create_pmu_test_ui(selected_test=test_key)
        self._finish_submenu_navigation(self.pmu_submenu)

    def _on_charger_submenu_clicked(self, test_key):
        logger.debug("Charger submenu clicked: %s", test_key)
        self.current_charger_test_key = test_key
        self.charger_submenu.set_current_item(test_key)
        self.charger_test_btn.setChecked(True)
        self._refresh_nav_arrow_state()
        self._host._create_charger_test_ui(selected_test=test_key)
        self._finish_submenu_navigation(self.charger_submenu)

    def _on_consumption_submenu_clicked(self, test_key):
        logger.debug("Consumption submenu clicked: %s", test_key)
        self.current_consumption_test_key = test_key
        self.consumption_submenu.set_current_item(test_key)
        self.consumption_test_btn.setChecked(True)
        self._refresh_nav_arrow_state()
        self._host._create_consumption_test_ui(selected_test=test_key)
        self._finish_submenu_navigation(self.consumption_submenu)

    def _on_module_test_submenu_clicked(self, test_key):
        logger.debug("Module Test submenu clicked: %s", test_key)
        self.current_module_test_key = test_key
        self.module_test_submenu.set_current_item(test_key)
        self.module_test_btn.setChecked(True)
        self._refresh_nav_arrow_state()
        self._host._create_module_test_ui(selected_test=test_key)
        self._finish_submenu_navigation(self.module_test_submenu)

    def _on_collection_submenu_clicked(self, sub_key):
        logger.debug("Collection submenu clicked: %s", sub_key)
        self.current_collection_key = sub_key
        self.collection_submenu.set_current_item(sub_key)
        self.collection_btn.setChecked(True)
        self._refresh_nav_arrow_state()
        self._host._create_collection_ui(selected_key=sub_key)
        self._finish_submenu_navigation(self.collection_submenu)

    def _on_pmu_tool_submenu_clicked(self, sub_key):
        logger.debug("PMU tool submenu clicked: %s", sub_key)
        self.current_pmu_tool_key = sub_key
        self.pmu_tool_submenu.set_current_item(sub_key)
        self.pmu_btn.setChecked(True)
        self._refresh_nav_arrow_state()
        self._host._create_pmu_ui(selected_key=sub_key)
        self._finish_submenu_navigation(self.pmu_tool_submenu)

    def _on_vmin_hunter_submenu_clicked(self, test_key):
        logger.debug("VminHunter submenu clicked: %s", test_key)
        self.current_vmin_hunter_key = test_key
        self.vmin_hunter_submenu.set_current_item(test_key)
        self.vmin_hunter_btn.setChecked(True)
        self._refresh_nav_arrow_state()
        self._host._create_vmin_hunter_ui(selected_test=test_key)
        self._finish_submenu_navigation(self.vmin_hunter_submenu)

    def handle_event_filter(self, obj, event):
        event_type = event.type()
        if obj is self._sidebar_host and event_type == QEvent.Resize:
            self.sync_sidebar_geometry()
            return False
        if obj is self._sidebar_overlay:
            if event_type == QEvent.Enter:
                self._on_sidebar_enter()
            elif event_type == QEvent.Leave:
                self._on_sidebar_leave(obj)
            elif event_type == QEvent.HoverMove:
                if self._cursor_in_resize_border():
                    self._sidebar_expand_timer.stop()
                elif (
                    self._cursor_in_sidebar_or_submenu()
                    and self._sidebar_overlay.width() < SIDEBAR_EXPANDED_WIDTH
                ):
                    self._schedule_sidebar_expand()
            return False
        if obj in self._submenu_bindings:
            if event_type == QEvent.Enter:
                self._hovered_submenu_button = obj
                self._submenu_hide_timer.stop()
                self._request_submenu(obj)
            elif event_type == QEvent.Leave:
                if self._hovered_submenu_button is obj:
                    self._hovered_submenu_button = None
                self._submenu_hide_timer.start()
            return False
        if obj in self._all_submenus():
            if event_type == QEvent.Enter:
                self._submenu_hide_timer.stop()
                self._sidebar_collapse_timer.stop()
            elif event_type == QEvent.Leave:
                self._submenu_hide_timer.start()
                self._schedule_sidebar_collapse()
        return False

    def handle_nav_button_clicked(self, sender):
        self._pending_submenu = None
        if sender == self.n6705c_power_analyzer_btn:
            self.pmu_submenu.hide()
            self.charger_submenu.hide()
            self.consumption_submenu.hide()
            self.module_test_submenu.hide()
            self.collection_submenu.hide()
            self.pmu_tool_submenu.hide()
            self.vmin_hunter_submenu.hide()
            self._host._create_n6705c_suite_ui()

        elif sender == self.oscilloscope_btn:
            self.pmu_submenu.hide()
            self.charger_submenu.hide()
            self.consumption_submenu.hide()
            self.module_test_submenu.hide()
            self.collection_submenu.hide()
            self.pmu_tool_submenu.hide()
            self.vmin_hunter_submenu.hide()
            self._host._create_oscilloscope_ui()

        elif sender == self.chamber_btn:
            self.pmu_submenu.hide()
            self.charger_submenu.hide()
            self.consumption_submenu.hide()
            self.module_test_submenu.hide()
            self.collection_submenu.hide()
            self.pmu_tool_submenu.hide()
            self.vmin_hunter_submenu.hide()
            self._host._create_thermal_chamber_ui()

        elif sender == self.pmu_test_btn:
            self.charger_submenu.hide()
            self.consumption_submenu.hide()
            self.module_test_submenu.hide()
            self.collection_submenu.hide()
            self.pmu_tool_submenu.hide()
            self.vmin_hunter_submenu.hide()
            self._host._create_pmu_test_ui(selected_test=self.current_pmu_test_key)
            if sender.underMouse():
                self._request_submenu(self.pmu_test_btn)

        elif sender == self.charger_test_btn:
            self.pmu_submenu.hide()
            self.consumption_submenu.hide()
            self.module_test_submenu.hide()
            self.collection_submenu.hide()
            self.pmu_tool_submenu.hide()
            self.vmin_hunter_submenu.hide()
            self._host._create_charger_test_ui(selected_test=self.current_charger_test_key)
            if sender.underMouse():
                self._request_submenu(self.charger_test_btn)

        elif sender == self.module_test_btn:
            self.pmu_submenu.hide()
            self.charger_submenu.hide()
            self.consumption_submenu.hide()
            self.collection_submenu.hide()
            self.pmu_tool_submenu.hide()
            self.vmin_hunter_submenu.hide()
            self._host._create_module_test_ui(selected_test=self.current_module_test_key)
            if sender.underMouse():
                self._request_submenu(self.module_test_btn)

        elif sender == self.consumption_test_btn:
            self.pmu_submenu.hide()
            self.charger_submenu.hide()
            self.module_test_submenu.hide()
            self.collection_submenu.hide()
            self.pmu_tool_submenu.hide()
            self.vmin_hunter_submenu.hide()
            self._host._create_consumption_test_ui(selected_test=self.current_consumption_test_key)
            if sender.underMouse():
                self._request_submenu(self.consumption_test_btn)

        elif sender == self.vmin_hunter_btn:
            self.pmu_submenu.hide()
            self.charger_submenu.hide()
            self.consumption_submenu.hide()
            self.module_test_submenu.hide()
            self.collection_submenu.hide()
            self.pmu_tool_submenu.hide()
            self._host._create_vmin_hunter_ui(selected_test=self.current_vmin_hunter_key)
            if sender.underMouse():
                self._request_submenu(self.vmin_hunter_btn)

        elif sender == self.orchestrator_btn:
            self.pmu_submenu.hide()
            self.charger_submenu.hide()
            self.consumption_submenu.hide()
            self.module_test_submenu.hide()
            self.collection_submenu.hide()
            self.pmu_tool_submenu.hide()
            self.vmin_hunter_submenu.hide()
            self._host._create_orchestrator_ui()

        elif sender == self.pmu_btn:
            self.pmu_submenu.hide()
            self.charger_submenu.hide()
            self.consumption_submenu.hide()
            self.module_test_submenu.hide()
            self.collection_submenu.hide()
            self.vmin_hunter_submenu.hide()
            self._host._create_pmu_ui(selected_key=self.current_pmu_tool_key)
            if sender.underMouse():
                self._request_submenu(self.pmu_btn)

        elif sender == self.collection_btn:
            self.pmu_submenu.hide()
            self.charger_submenu.hide()
            self.consumption_submenu.hide()
            self.module_test_submenu.hide()
            self.pmu_tool_submenu.hide()
            self.vmin_hunter_submenu.hide()
            self._host._create_collection_ui(selected_key=self.current_collection_key)
            if sender.underMouse():
                self._request_submenu(self.collection_btn)

        elif sender == self.gpio_btn:
            self.pmu_submenu.hide()
            self.charger_submenu.hide()
            self.consumption_submenu.hide()
            self.module_test_submenu.hide()
            self.collection_submenu.hide()
            self.pmu_tool_submenu.hide()
            self.vmin_hunter_submenu.hide()
            self._host._create_gpio_ui()

        self._refresh_nav_arrow_state()
        if sender not in self._submenu_bindings:
            self._hovered_submenu_button = None
            self._collapse_after_navigation()

    def setup_shortcuts(self):
        shortcuts = [
            ("Ctrl+1", self.n6705c_power_analyzer_btn),
            ("Ctrl+2", self.oscilloscope_btn),
            ("Ctrl+3", self.chamber_btn),
            ("Ctrl+4", self.pmu_test_btn),
            ("Ctrl+5", self.charger_test_btn),
            ("Ctrl+6", self.consumption_test_btn),
            ("Ctrl+7", self.vmin_hunter_btn),
            ("Ctrl+8", self.orchestrator_btn),
            ("Ctrl+9", self.gpio_btn),
            ("Ctrl+0", self.collection_btn),
        ]
        for key_seq, btn in shortcuts:
            sc = QShortcut(QKeySequence(key_seq), self._host)
            sc.activated.connect(btn.click)
            tooltip = btn.toolTip()
            shortcut_hint = f"  [{key_seq}]"
            if shortcut_hint not in (tooltip or ""):
                btn.setToolTip((tooltip or btn.title_label.text()) + shortcut_hint)
        self._pin_shortcut = QShortcut(QKeySequence("Ctrl+B"), self._host)
        self._pin_shortcut.setContext(Qt.ApplicationShortcut)
        self._pin_shortcut.activated.connect(self.pin_button.toggle)

    def hide_all_submenus(self):
        for submenu in (self.pmu_submenu, self.charger_submenu,
                        self.consumption_submenu, self.module_test_submenu,
                        self.collection_submenu, self.pmu_tool_submenu,
                        self.vmin_hunter_submenu):
            if submenu and submenu.isVisible():
                submenu.force_hide()
