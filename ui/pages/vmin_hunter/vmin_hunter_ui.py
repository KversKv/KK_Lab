#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VminHunter UI 页面

用于探测芯片能稳定工作的最低电压边界 (Vmin)。
布局参考 Consumption Test：
- 左侧配置列：设备连接 / Test Config / Channel Config
- 右侧监控区：电压点遍历结果表 + 死机记录
- 底部 Execution Logs (UART 日志 / 死机检测)

注意：本页面仅实现 UI 与交互层；真正的遍历引擎、校准、死机判定与恢复
属于 core 层编排，应通过 QThread + Signal/Slot 异步执行，UI 层不得阻塞 IO。
"""

import os
import json

from resource_path import get_resource_base

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QPushButton, QLabel, QLineEdit, QFrame, QCheckBox, QTabWidget,
    QScrollArea, QFileDialog, QDoubleSpinBox,
    QMessageBox, QTableWidget, QTableWidgetItem, QHeaderView, QTextEdit,
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont

from ui.modules.n6705c_module_frame import N6705CConnectionMixin
from ui.modules.chamber_module_frame import ChamberConnectionMixin
from ui.modules.mcu_io_module_frame import McuPwrResetConfigMixin
from ui.modules.serialCom_module.serialCom_module_frame import (
    SerialComMixin, MODE_FULL,
)
from ui.modules.execution_logs_module_frame import ExecutionLogsFrame
from ui.widgets.config_memory import ConfigMemory
from ui.widgets.dark_combobox import DarkComboBox
from ui.widgets.wheel_line_edit import WheelLineEdit, HexWheelLineEdit
from ui.styles import get_page_base_qss, SCROLLBAR_STYLE
from ui.theme import Colors, Radius
from ui.utils.icon_utils import tinted_svg_icon as _tinted_svg_icon
from core.vmin_hunter import (
    SleepVminConfig,
    EngineHooks,
    SleepVminEngine,
    SleepVminRunner,
    SleepWakeLogStrategy,
)
from lib.i2c.Bes_I2CIO_Interface import I2CWidthFlag
from log_config import get_logger

logger = get_logger(__name__)


_PAGE_SVGS_DIR = os.path.join(
    get_resource_base(),
    "resources", "pages", "vmin_hunter_SVGs"
)

_TEST_MODES = [
    ("internal", "Internal Voltage (IIC)"),
    ("external", "External Supply (N6705C)"),
]

CURRENT_LIMIT_DEFAULT_MA = 20.0
CURRENT_LIMIT_MIN_MA = 0.1
CURRENT_LIMIT_MAX_MA = 5000.0


class VminHunterUI(N6705CConnectionMixin, ChamberConnectionMixin,
                   McuPwrResetConfigMixin, SerialComMixin, QWidget):
    """Vmin 探底测试页面。

    多继承 N6705CConnectionMixin / ChamberConnectionMixin /
    McuPwrResetConfigMixin / SerialComMixin
    复用仪器连接逻辑，与 GPADC / Consumption Test 保持一致的连接交互。
    """

    mcu_io_connection_status_changed = Signal(bool)

    # ConfigMemory 命名空间（子类覆盖以独立存一份上次配置）
    _CONFIG_MEMORY_NS = "vmin_hunter/main"

    def __init__(self, n6705c_top=None, instrument_manager=None, parent=None):
        QWidget.__init__(self, parent)
        self.init_n6705c_connection(
            n6705c_top=n6705c_top,
            instrument_manager=instrument_manager,
        )
        self.init_chamber_connection(instrument_manager=instrument_manager)
        self.init_mcu_pwr_reset_config(instrument_manager=instrument_manager)
        self.init_serial_connection(mode=MODE_FULL, baudrate=921600, prefix="DUT")

        self._vcorel_enabled = False
        self._temp_enabled = False
        self._runner = None
        self._sweep_context = None
        # 判活正则：匹配实际 DUT 日志 sleep_pin_irqhandler: ... sleep=<0/1>
        self._wake_pattern = r"sleep_pin_irqhandler:.*\bsleep=0\b"
        self._sleep_pattern = r"sleep_pin_irqhandler:.*\bsleep=1\b"

        self._setup_style()
        self._create_layout()
        self._bind_signals()

        self.sync_n6705c_from_top()

        # 上次配置自动记忆：UI 构建完成后静默回填（仅控件值，不触发连接）
        self._config_memory = ConfigMemory(self._CONFIG_MEMORY_NS, self)
        self._config_memory.bind_interface(
            self._collect_config,
            lambda cfg: self._apply_config(cfg, silent=True),
        )
        self._config_memory.watch(self)
        self._config_memory.restore()

    # ------------------------------------------------------------------
    # 样式
    # ------------------------------------------------------------------
    def _setup_style(self):
        self.setFont(QFont("Segoe UI", 9))
        self.setObjectName("VminHunterRoot")
        cb_icons = self._get_checkmark_path("5d45ff")
        page_extra = f"""
        VminHunterUI#VminHunterRoot {{
            background-color: {Colors.bg_secondary};
            border: none;
            border-radius: 0px;
        }}

        QSplitter#vhMainSplitter {{
            border: none;
        }}

        QFrame#vhPanel {{
            background-color: {Colors.bg_card};
            border: 1px solid {Colors.border_primary};
            border-radius: {Radius.card}px;
        }}

        QFrame#vhSubCard {{
            background-color: {Colors.bg_panel};
            border: 1px solid {Colors.border_secondary};
            border-radius: {Radius.widget}px;
        }}

        QLineEdit {{
            background-color: #0a1733;
            color: #eaf2ff;
            border: 1px solid #27406f;
            border-radius: 8px;
            padding: 6px 10px;
            min-height: 22px;
            selection-background-color: #4f46e5;
        }}

        QLineEdit:hover {{
            border: 1px solid #3c5fa1;
        }}

        QDoubleSpinBox {{
            background-color: #0a1733;
            color: #eaf2ff;
            border: 1px solid #27406f;
            border-radius: 8px;
            padding: 6px 10px;
            min-height: 22px;
            selection-background-color: #4f46e5;
        }}

        QDoubleSpinBox:hover {{
            border: 1px solid #3c5fa1;
        }}

        QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
            width: 0px;
            height: 0px;
            border: none;
        }}

        QLineEdit:focus {{
            border: 1px solid #4cc9f0;
            background-color: #0d1f42;
        }}

        QLineEdit:disabled {{
            background-color: {Colors.disabled_bg};
            border: 1px solid {Colors.disabled_border};
            color: {Colors.disabled_text};
        }}

        QCheckBox::indicator {{
            width: 16px;
            height: 16px;
            image: url("__UNCHECKED__");
        }}

        QCheckBox::indicator:checked {{
            image: url("__CHECKED__");
        }}

        QTabWidget#vhSweepTabs::pane {{
            background-color: {Colors.bg_panel};
            border: 1px solid {Colors.border_secondary};
            border-radius: {Radius.widget}px;
            top: -1px;
        }}

        QTabWidget#vhSweepTabs QTabBar {{
            qproperty-drawBase: 0;
            left: 6px;
        }}

        QTabWidget#vhSweepTabs QTabBar::tab {{
            background-color: {Colors.bg_card};
            color: #6c80a6;
            border: 1px solid {Colors.border_secondary};
            border-bottom: 2px solid {Colors.border_secondary};
            border-top-left-radius: 8px;
            border-top-right-radius: 8px;
            padding: 5px 18px;
            font-size: 11px;
            font-weight: 600;
        }}

        QTabWidget#vhSweepTabs QTabBar::tab:selected {{
            background-color: {Colors.bg_panel};
            color: #ffffff;
            border: 1px solid #4f7bd0;
            border-bottom: 2px solid #7c5cff;
        }}

        QTabWidget#vhSweepTabs QTabBar::tab:hover:!selected {{
            color: #aebdda;
            border-color: #345594;
        }}

        QTabWidget#vhSweepTabs QLineEdit {{
            background-color: #0a1733;
            border: 1px solid #27406f;
            border-radius: 8px;
            padding: 6px 10px;
            min-height: 22px;
            color: #eaf2ff;
        }}

        QTabWidget#vhSweepTabs QLineEdit:focus {{
            border: 1px solid #4cc9f0;
        }}

        QLabel#sweepFieldLabel {{
            color: #9fb4d8;
            font-size: 11px;
        }}

        QLabel#vhSweepHeader {{
            color: #eaf2ff;
            font-size: 12px;
            font-weight: 600;
        }}

        QLabel#sweepHint {{
            color: #6f84a8;
            font-size: 10px;
        }}
        """.replace("__UNCHECKED__", cb_icons["unchecked"]).replace("__CHECKED__", cb_icons["checked"])
        self.setStyleSheet(get_page_base_qss() + page_extra)

    def _get_checkmark_path(self, accent_color):
        safe_name = accent_color.replace("#", "").replace(" ", "")
        icons_dir = os.path.join(get_resource_base(), "resources", "icons")
        return {
            "checked": os.path.join(icons_dir, f"checked_{safe_name}.svg").replace("\\", "/"),
            "unchecked": os.path.join(icons_dir, f"unchecked_{safe_name}.svg").replace("\\", "/"),
        }

    # ------------------------------------------------------------------
    # 布局
    # ------------------------------------------------------------------
    def _create_layout(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(16, 12, 16, 12)
        main_layout.setSpacing(12)

        main_layout.addLayout(self._create_header())

        body_layout = QHBoxLayout()
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(10)

        left_column = QVBoxLayout()
        left_column.setSpacing(10)
        left_column.addWidget(self._create_connection_panel())
        left_column.addWidget(self._create_test_config_panel())
        left_column.addStretch()

        left_inner = QWidget()
        left_inner.setObjectName("vhLeftInner")
        left_inner.setStyleSheet(
            "QWidget#vhLeftInner { background: transparent; border: none; }"
        )
        left_inner.setLayout(left_column)

        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        left_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        left_scroll.setFixedWidth(340)
        left_scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }" + SCROLLBAR_STYLE
        )
        left_scroll.setWidget(left_inner)

        right_column = QVBoxLayout()
        right_column.setContentsMargins(0, 0, 0, 0)
        right_column.setSpacing(10)
        right_column.addWidget(self._create_channel_config_panel())
        right_column.addWidget(self._create_action_row())
        right_column.addWidget(self._create_result_panel(), 1)

        right_widget = QWidget()
        right_widget.setObjectName("vhRightWidget")
        right_widget.setStyleSheet(
            "QWidget#vhRightWidget { background: transparent; border: none; }"
        )
        right_widget.setLayout(right_column)

        body_layout.addWidget(left_scroll)
        body_layout.addWidget(right_widget, 1)

        body_widget = QWidget()
        body_widget.setObjectName("vhBodyWidget")
        body_widget.setStyleSheet(
            "QWidget#vhBodyWidget { background: transparent; border: none; }"
        )
        body_widget.setLayout(body_layout)

        splitter, self.execution_logs = ExecutionLogsFrame.wrap_with(
            body_widget, show_progress=True, stretch=(1, 0), sizes=[600, 140]
        )
        splitter.setObjectName("vhMainSplitter")
        self.log_edit = self.execution_logs.log_edit

        main_layout.addWidget(splitter, 1)

    def _create_header(self):
        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(8)

        icon_label = QLabel()
        icon_label.setPixmap(
            _tinted_svg_icon(os.path.join(_PAGE_SVGS_DIR, "crosshair.svg"), "#fbbf24", 22).pixmap(22, 22)
        )
        icon_label.setFixedSize(22, 22)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self.page_title = QLabel("VminHunter")
        self.page_title.setObjectName("pageTitle")
        self.page_subtitle = QLabel("Hunt the lowest stable operating voltage (Vmin) of the chip.")
        self.page_subtitle.setObjectName("pageSubtitle")
        title_col.addWidget(self.page_title)
        title_col.addWidget(self.page_subtitle)

        header_layout.addWidget(icon_label, 0, Qt.AlignTop)
        header_layout.addLayout(title_col)
        header_layout.addStretch()

        self.import_config_btn = QPushButton("Import Config")
        self.export_config_btn = QPushButton("Export Config")
        io_btn_style = """
            QPushButton {
                background-color: #1a2750;
                color: #c8d8f8;
                border: 1px solid #22376a;
                border-radius: 6px;
                padding: 4px 14px;
                font-size: 12px;
                font-weight: 600;
                min-height: 24px;
                max-height: 28px;
            }
            QPushButton:hover { background-color: #243760; border: 1px solid #2f4a80; }
            QPushButton:pressed { background-color: #14203f; }
        """
        for btn, tip in (
            (self.import_config_btn, "Import VminHunter configuration from JSON file"),
            (self.export_config_btn, "Export current VminHunter configuration to JSON file"),
        ):
            btn.setStyleSheet(io_btn_style)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(tip)
            header_layout.addWidget(btn, 0, Qt.AlignVCenter)

        return header_layout

    # ------------------------------------------------------------------
    # 连接面板
    # ------------------------------------------------------------------
    def _create_connection_panel(self):
        panel = QFrame()
        panel.setObjectName("vhPanel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        layout.addLayout(self._section_title("settings.svg", "Device Connection", "#7da2d6"))

        n6705c_card = QFrame()
        n6705c_card.setObjectName("vhSubCard")
        n6705c_layout = QVBoxLayout(n6705c_card)
        n6705c_layout.setContentsMargins(8, 6, 8, 6)
        n6705c_layout.setSpacing(6)

        title_row = QHBoxLayout()
        title_row.setSpacing(6)
        tag = QLabel("N6705C")
        tag.setStyleSheet(
            "color: #00f5c4; font-weight: 700; font-size: 11px;"
            " background: transparent; border: none;"
        )
        title_row.addWidget(tag)
        title_row.addStretch()
        n6705c_layout.addLayout(title_row)

        self.build_n6705c_connection_widgets(n6705c_layout, title_row=title_row)

        layout.addWidget(n6705c_card)

        uart_card = QFrame()
        uart_card.setObjectName("vhSubCard")
        uart_layout = QVBoxLayout(uart_card)
        uart_layout.setContentsMargins(8, 6, 8, 6)
        uart_layout.setSpacing(6)

        uart_header = QHBoxLayout()
        uart_tag = QLabel("UART (DUT Log) @ 921600")
        uart_tag.setStyleSheet(
            "color: #f2994a; font-weight: 700; font-size: 11px;"
            " background: transparent; border: none;"
        )
        uart_header.addWidget(uart_tag)
        uart_header.addStretch()
        uart_layout.addLayout(uart_header)

        self.build_serial_connection_widgets(uart_layout)

        layout.addWidget(uart_card)

        mcu_card = QFrame()
        mcu_card.setObjectName("vhSubCard")
        mcu_layout = QVBoxLayout(mcu_card)
        mcu_layout.setContentsMargins(8, 6, 8, 6)
        mcu_layout.setSpacing(6)

        mcu_header = QHBoxLayout()
        mcu_tag = QLabel("MCU PWR / RESET")
        mcu_tag.setStyleSheet(
            "color: #c98bff; font-weight: 700; font-size: 11px;"
            " background: transparent; border: none;"
        )
        mcu_header.addWidget(mcu_tag)
        mcu_header.addStretch()
        mcu_layout.addLayout(mcu_header)

        self.build_mcu_pwr_reset_config_widgets(mcu_layout, title_row=mcu_header)

        layout.addWidget(mcu_card)

        self.chamber_card = QFrame()
        self.chamber_card.setObjectName("vhSubCard")
        chamber_layout = QVBoxLayout(self.chamber_card)
        chamber_layout.setContentsMargins(8, 6, 8, 6)
        chamber_layout.setSpacing(6)

        chamber_header = QHBoxLayout()
        chamber_tag = QLabel("Chamber")
        chamber_tag.setStyleSheet(
            "color: #5b9cf5; font-weight: 700; font-size: 11px;"
            " background: transparent; border: none;"
        )
        chamber_header.addWidget(chamber_tag)
        chamber_header.addStretch()
        chamber_layout.addLayout(chamber_header)

        self.build_chamber_connection_widgets(chamber_layout)

        layout.addWidget(self.chamber_card)
        self.chamber_card.setVisible(False)
        return panel

    # ------------------------------------------------------------------
    # Test Config 面板
    # ------------------------------------------------------------------
    def _create_test_config_panel(self):
        panel = QFrame()
        panel.setObjectName("vhPanel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        layout.addLayout(self._section_title("activity.svg", "Test Config", "#5b9cf5"))

        form = QGridLayout()
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(8)

        form.addWidget(self._field_label("Test CNT"), 0, 0)
        self.test_cnt_input = WheelLineEdit("1", wheel_step=1)
        self.test_cnt_input.setToolTip("Number of test iterations per condition")
        form.addWidget(self.test_cnt_input, 0, 1)

        form.addWidget(self._field_label("Test Mode"), 1, 0)
        self.test_mode_combo = DarkComboBox(bg="#091426", border="#17345f")
        for key, label in _TEST_MODES:
            self.test_mode_combo.addItem(label, key)
        # 默认 External Supply (N6705C)
        _ext_idx = self.test_mode_combo.findData("external")
        if _ext_idx >= 0:
            self.test_mode_combo.setCurrentIndex(_ext_idx)
        # 避免滚轮在页面滚动时误改 Test Mode（程序 setCurrentIndex 不受影响）
        self.test_mode_combo.installEventFilter(self)
        form.addWidget(self.test_mode_combo, 1, 1)

        layout.addLayout(form)

        # ---- 温度控制 ----
        temp_row = QHBoxLayout()
        temp_row.setSpacing(6)
        self.temp_enable_cb = QCheckBox("Temperature Control")
        self.temp_enable_cb.setStyleSheet("color: #dbe7ff; font-size: 11px; font-weight: 600;")
        temp_row.addWidget(self.temp_enable_cb)
        temp_row.addStretch()
        layout.addLayout(temp_row)

        self.temp_points_input = QLineEdit("-40, 25, 85")
        self.temp_points_input.setToolTip("Temperature points (°C), comma separated")
        self.temp_points_input.setEnabled(False)
        layout.addWidget(self._labeled("Temp Points (°C)", self.temp_points_input))

        # ---- 监测通道 ----
        ch_title = QLabel("Monitor Channels")
        ch_title.setObjectName("fieldLabel")
        layout.addWidget(ch_title)

        ch_row = QHBoxLayout()
        ch_row.setSpacing(12)
        self.vcorem_cb = QCheckBox("VcoreM (required)")
        self.vcorem_cb.setChecked(True)
        self.vcorem_cb.setEnabled(False)
        self.vcorem_cb.setStyleSheet("color: #dbe7ff; font-size: 11px; font-weight: 600;")
        self.vcorel_cb = QCheckBox("VcoreL (optional)")
        self.vcorel_cb.setStyleSheet("color: #dbe7ff; font-size: 11px; font-weight: 600;")
        ch_row.addWidget(self.vcorem_cb)
        ch_row.addWidget(self.vcorel_cb)
        ch_row.addStretch()
        layout.addLayout(ch_row)

        # ---- 电压扫描配置 (选项卡: VcoreM / VcoreL) ----
        sweep_title = QLabel("Voltage Sweep Configuration")
        sweep_title.setObjectName("vhSweepHeader")
        layout.addWidget(sweep_title)

        self.voltage_default_input = WheelLineEdit("0.80", wheel_step=0.01)
        self.voltage_default_input.setToolTip("Default voltage (V): restore/wake voltage between sleep points")
        self.voltage_start_input = WheelLineEdit("0.80", wheel_step=0.01)
        self.voltage_start_input.setToolTip("Sweep start voltage (V), typically the higher voltage")
        self.voltage_end_input = WheelLineEdit("0.60", wheel_step=0.01)
        self.voltage_end_input.setToolTip("Sweep end voltage (V), typically the lower voltage")
        self.voltage_step_input = WheelLineEdit("0.05", wheel_step=0.01)
        self.voltage_step_input.setToolTip("Sweep step (V), positive value; sweep direction is from Start to End")

        self.vcorel_default_input = WheelLineEdit("0.80", wheel_step=0.01)
        self.vcorel_default_input.setToolTip("VcoreL default voltage (V): restore/wake voltage between sleep points")
        self.vcorel_start_input = WheelLineEdit("0.80", wheel_step=0.01)
        self.vcorel_start_input.setToolTip("VcoreL sweep start voltage (V)")
        self.vcorel_end_input = WheelLineEdit("0.60", wheel_step=0.01)
        self.vcorel_end_input.setToolTip("VcoreL sweep end voltage (V)")
        self.vcorel_step_input = WheelLineEdit("0.05", wheel_step=0.01)
        self.vcorel_step_input.setToolTip("VcoreL sweep step (V), positive value")

        self.sweep_tabs = QTabWidget()
        self.sweep_tabs.setObjectName("vhSweepTabs")

        self._vcorem_sweep_tab = self._build_sweep_tab(
            self.voltage_default_input, self.voltage_start_input,
            self.voltage_end_input, self.voltage_step_input,
        )
        self._vcorel_sweep_tab = self._build_sweep_tab(
            self.vcorel_default_input, self.vcorel_start_input,
            self.vcorel_end_input, self.vcorel_step_input,
        )
        self.sweep_tabs.addTab(self._vcorem_sweep_tab, "VcoreM Sweep")
        self.sweep_tabs.currentChanged.connect(self._update_sweep_hint)
        layout.addWidget(self.sweep_tabs)

        self.sweep_hint = QLabel()
        self.sweep_hint.setObjectName("sweepHint")
        self.sweep_hint.setWordWrap(True)
        layout.addWidget(self.sweep_hint)
        self._update_sweep_hint(0)

        return panel

    def _update_sweep_hint(self, _index=0):
        widget = self.sweep_tabs.currentWidget()
        channel = "VcoreL" if widget is getattr(self, "_vcorel_sweep_tab", None) else "VcoreM"
        self.sweep_hint.setText(
            f"Define the default voltage and the automatic sweep range parameters "
            f"for the {channel} channel. Adjust values with precision."
        )

    # ------------------------------------------------------------------
    # Channel Config 面板 (IIC 控制字)
    # ------------------------------------------------------------------
    def _create_channel_config_panel(self):
        panel = QFrame()
        panel.setObjectName("vhPanel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        layout.addLayout(self._section_title("settings.svg", "Channel Config", "#15d1a3"))

        n6705c_row = QGridLayout()
        n6705c_row.setHorizontalSpacing(8)
        n6705c_row.setVerticalSpacing(6)

        n6705c_row.addWidget(self._field_label("VcoreM Ch"), 0, 0)
        self.vcorem_channel_combo = DarkComboBox(bg="#091426", border="#17345f")
        self.vcorem_channel_combo.addItems(["1", "2", "3", "4"])
        self.vcorem_channel_combo.setCurrentIndex(1)
        n6705c_row.addWidget(self.vcorem_channel_combo, 0, 1)
        n6705c_row.addWidget(self._field_label("Current Limit (mA)"), 0, 2)
        self.vcorem_ilimit_spin = self._make_current_limit_spin()
        n6705c_row.addWidget(self.vcorem_ilimit_spin, 0, 3)

        vcorel_ch_label = self._field_label("VcoreL Ch")
        n6705c_row.addWidget(vcorel_ch_label, 1, 0)
        self.vcorel_channel_combo = DarkComboBox(bg="#091426", border="#17345f")
        self.vcorel_channel_combo.addItems(["1", "2", "3", "4"])
        self.vcorel_channel_combo.setCurrentIndex(1)
        n6705c_row.addWidget(self.vcorel_channel_combo, 1, 1)
        vcorel_ilimit_label = self._field_label("Current Limit (mA)")
        n6705c_row.addWidget(vcorel_ilimit_label, 1, 2)
        self.vcorel_ilimit_spin = self._make_current_limit_spin()
        n6705c_row.addWidget(self.vcorel_ilimit_spin, 1, 3)
        self._vcorel_n6705c_widgets = [
            vcorel_ch_label, self.vcorel_channel_combo,
            vcorel_ilimit_label, self.vcorel_ilimit_spin,
        ]

        n6705c_row.setColumnStretch(1, 1)
        n6705c_row.setColumnStretch(3, 1)
        layout.addLayout(n6705c_row)

        self._vcorem_iic = self._create_iic_group(
            "VcoreM", required=True,
            defaults={"device": "0x27", "width": I2CWidthFlag.BIT_10,
                      "sleep": "0x133", "sleep_msb": "7", "sleep_lsb": "0",
                      "normal": "0x132", "normal_msb": "7", "normal_lsb": "0"})
        layout.addWidget(self._vcorem_iic["card"])

        self._vcorel_iic = self._create_iic_group(
            "VcoreL", required=False,
            defaults={"device": "0x62", "width": I2CWidthFlag.BIT_8,
                      "sleep": "0x24", "sleep_msb": "7", "sleep_lsb": "0",
                      "normal": "0x26", "normal_msb": "7", "normal_lsb": "0"})
        layout.addWidget(self._vcorel_iic["card"])
        self._vcorel_iic["card"].setVisible(False)
        for w in self._vcorel_n6705c_widgets:
            w.setVisible(False)

        return panel

    def _make_current_limit_spin(self):
        spin = QDoubleSpinBox()
        spin.setDecimals(1)
        spin.setRange(CURRENT_LIMIT_MIN_MA, CURRENT_LIMIT_MAX_MA)
        spin.setSingleStep(1.0)
        spin.setValue(CURRENT_LIMIT_DEFAULT_MA)
        spin.setToolTip("Output current limit applied when this channel turns on.")
        return spin

    def _create_iic_group(self, name, required, defaults):
        card = QFrame()
        card.setObjectName("vhSubCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(6)

        header = QHBoxLayout()
        tag = QLabel(f"{name} IIC" + ("" if required else " (optional)"))
        tag.setStyleSheet(
            "color: #9cabff; font-weight: 700; font-size: 11px;"
            " background: transparent; border: none;"
        )
        header.addWidget(tag)
        header.addStretch()
        layout.addLayout(header)

        grid = QGridLayout()
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(6)

        device_input = HexWheelLineEdit(defaults["device"])
        width_combo = DarkComboBox(bg="#091426", border="#17345f")
        width_combo.addItem("8 BIT", I2CWidthFlag.BIT_8)
        width_combo.addItem("10 BIT", I2CWidthFlag.BIT_10)
        width_combo.addItem("32 BIT", I2CWidthFlag.BIT_32)
        width_default = defaults.get("width", I2CWidthFlag.BIT_8)
        width_idx = width_combo.findData(width_default)
        if width_idx >= 0:
            width_combo.setCurrentIndex(width_idx)

        sleep_input = HexWheelLineEdit(defaults["sleep"])
        sleep_msb_input = WheelLineEdit(defaults["sleep_msb"], wheel_step=1)
        sleep_lsb_input = WheelLineEdit(defaults["sleep_lsb"], wheel_step=1)
        normal_input = HexWheelLineEdit(defaults["normal"])
        normal_msb_input = WheelLineEdit(defaults["normal_msb"], wheel_step=1)
        normal_lsb_input = WheelLineEdit(defaults["normal_lsb"], wheel_step=1)

        grid.addWidget(self._inline_field_label("Device Addr"), 0, 0)
        grid.addWidget(device_input, 0, 1)
        grid.addWidget(self._inline_field_label("Bit Width"), 0, 2)
        grid.addWidget(width_combo, 0, 3)

        grid.addWidget(self._inline_field_label("Sleep Addr"), 1, 0)
        grid.addWidget(sleep_input, 1, 1)
        grid.addWidget(self._inline_field_label("MSB"), 1, 2)
        grid.addWidget(sleep_msb_input, 1, 3)
        grid.addWidget(self._inline_field_label("LSB"), 1, 4)
        grid.addWidget(sleep_lsb_input, 1, 5)

        grid.addWidget(self._inline_field_label("Normal Addr"), 2, 0)
        grid.addWidget(normal_input, 2, 1)
        grid.addWidget(self._inline_field_label("MSB"), 2, 2)
        grid.addWidget(normal_msb_input, 2, 3)
        grid.addWidget(self._inline_field_label("LSB"), 2, 4)
        grid.addWidget(normal_lsb_input, 2, 5)

        grid.setColumnStretch(1, 2)
        grid.setColumnStretch(3, 1)
        grid.setColumnStretch(5, 1)
        layout.addLayout(grid)

        return {
            "card": card,
            "device": device_input,
            "width": width_combo,
            "sleep": sleep_input,
            "sleep_msb": sleep_msb_input,
            "sleep_lsb": sleep_lsb_input,
            "normal": normal_input,
            "normal_msb": normal_msb_input,
            "normal_lsb": normal_lsb_input,
        }

    def _set_iic_group_enabled(self, group, enabled):
        for key in ("device", "width", "sleep", "sleep_msb", "sleep_lsb",
                    "normal", "normal_msb", "normal_lsb"):
            group[key].setEnabled(enabled)

    # ------------------------------------------------------------------
    # 右侧：操作按钮 + 结果表
    # ------------------------------------------------------------------
    def _create_action_row(self):
        panel = QFrame()
        panel.setObjectName("vhPanel")
        layout = QHBoxLayout(panel)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(10)

        self.start_btn = QPushButton("Start Hunt")
        self.start_btn.setCursor(Qt.PointingHandCursor)
        self.start_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {Colors.accent_primary};
                color: white;
                border: none;
                border-radius: 8px;
                padding: 8px 22px;
                font-weight: 700;
                font-size: 13px;
            }}
            QPushButton:hover {{ background-color: {Colors.accent_hover}; }}
            QPushButton:pressed {{ background-color: {Colors.accent_pressed}; }}
            QPushButton:disabled {{ background-color: {Colors.disabled_btn_bg}; color: {Colors.disabled_text}; }}
        """)

        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setCursor(Qt.PointingHandCursor)
        self.stop_btn.setEnabled(False)
        self.stop_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: #2a1320;
                color: {Colors.error};
                border: 1px solid #4d2436;
                border-radius: 8px;
                padding: 8px 22px;
                font-weight: 700;
                font-size: 13px;
            }}
            QPushButton:hover {{ background-color: #3a1a2c; }}
            QPushButton:disabled {{ background-color: {Colors.disabled_btn_bg}; color: {Colors.disabled_text}; border: 1px solid {Colors.disabled_btn_border}; }}
        """)

        self.export_result_btn = QPushButton("⤓ Export Results")
        self.export_result_btn.setCursor(Qt.PointingHandCursor)
        self.export_result_btn.setStyleSheet("""
            QPushButton {
                background-color: #1a2750;
                color: #c8d8f8;
                border: 1px solid #22376a;
                border-radius: 8px;
                padding: 8px 16px;
                font-weight: 600;
            }
            QPushButton:hover { background-color: #243760; }
        """)

        layout.addWidget(self.start_btn)
        layout.addWidget(self.stop_btn)

        self.sleep_probe_cb = QCheckBox("睡眠电压探测")
        self.sleep_probe_cb.setChecked(True)
        self.sleep_probe_cb.setStyleSheet(
            "color: #dbe7ff; font-size: 11px; font-weight: 600;"
            " background: transparent; border: none;"
        )
        self.wake_popup_cb = QCheckBox("唤醒电压弹窗")
        self.wake_popup_cb.setStyleSheet(
            "color: #dbe7ff; font-size: 11px; font-weight: 600;"
            " background: transparent; border: none;"
        )
        layout.addWidget(self.sleep_probe_cb)
        layout.addWidget(self.wake_popup_cb)

        layout.addStretch()

        self.vmin_summary_label = QLabel("Vmin: --")
        self.vmin_summary_label.setStyleSheet(
            f"color: {Colors.success}; font-size: 13px; font-weight: 700;"
            " background: transparent; border: none;"
        )
        layout.addWidget(self.vmin_summary_label)
        layout.addWidget(self.export_result_btn)

        return panel

    def _create_result_panel(self):
        panel = QFrame()
        panel.setObjectName("vhPanel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        layout.addLayout(self._section_title("crosshair.svg", "Sweep Results", "#fbbf24"))

        self.result_table = QTableWidget(0, 7)
        self.result_table.setHorizontalHeaderLabels([
            "Voltage (V)", "Temp (°C)", "Channel", "Pass/CNT", "Status",
            "Flag Log", "Note",
        ])
        self.result_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.result_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.result_table.verticalHeader().setVisible(False)
        header = self.result_table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.Stretch)
        self.result_table.setStyleSheet("""
            QTableWidget {
                background-color: #07111f;
                border: 1px solid #1a2d57;
                border-radius: 8px;
                gridline-color: #16274d;
                color: #dbe7ff;
            }
            QHeaderView::section {
                background-color: #0d1a38;
                color: #8eb0e3;
                border: none;
                border-bottom: 1px solid #1a2d57;
                padding: 6px;
                font-weight: 700;
            }
        """ + SCROLLBAR_STYLE)
        layout.addWidget(self.result_table, 1)

        return panel

    # ------------------------------------------------------------------
    # 小工具
    # ------------------------------------------------------------------
    def _section_title(self, svg_name, text, color):
        row = QHBoxLayout()
        row.setSpacing(6)
        icon = QLabel()
        icon.setPixmap(
            _tinted_svg_icon(os.path.join(_PAGE_SVGS_DIR, svg_name), color, 16).pixmap(16, 16)
        )
        icon.setFixedSize(16, 16)
        title = QLabel(text)
        title.setObjectName("sectionTitle")
        row.addWidget(icon)
        row.addWidget(title)
        row.addStretch()
        return row

    def _field_label(self, text):
        label = QLabel(text)
        label.setObjectName("fieldLabel")
        return label

    def _sweep_field(self, text, widget):
        box = QVBoxLayout()
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(3)
        label = QLabel(text)
        label.setObjectName("sweepFieldLabel")
        box.addWidget(label)
        box.addWidget(widget)
        return box

    def _build_sweep_tab(self, default_input, start_input, end_input, step_input):
        tab = QWidget()
        tab.setObjectName("vhSweepTab")
        tab.setStyleSheet("QWidget#vhSweepTab { background: transparent; }")
        grid = QGridLayout(tab)
        grid.setContentsMargins(10, 10, 10, 8)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)

        grid.addLayout(self._sweep_field("Default (V)", default_input), 0, 0)
        grid.addLayout(self._sweep_field("Sweep Start (V)", start_input), 0, 1)
        grid.addLayout(self._sweep_field("Step (V)", step_input), 1, 0)
        grid.addLayout(self._sweep_field("Sweep End (V)", end_input), 1, 1)

        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        return tab

    def _inline_field_label(self, text):
        label = QLabel(text)
        label.setObjectName("fieldLabel")
        label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        return label

    def _labeled(self, text, widget):
        container = QWidget()
        container.setObjectName("vhLabeled")
        container.setStyleSheet(
            "QWidget#vhLabeled { background: transparent; border: none; }"
        )
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        layout.addWidget(self._field_label(text))
        layout.addWidget(widget)
        return container

    # ------------------------------------------------------------------
    # 信号绑定
    # ------------------------------------------------------------------
    def _bind_signals(self):
        self.bind_n6705c_signals()
        self.bind_chamber_signals()
        self.bind_serial_signals()
        self.serial_data_received.connect(self._on_uart_data_received)

        self.temp_enable_cb.toggled.connect(self._on_temp_toggled)
        self.vcorel_cb.toggled.connect(self._on_vcorel_toggled)

        self.import_config_btn.clicked.connect(self._import_config)
        self.export_config_btn.clicked.connect(self._export_config)
        self.export_result_btn.clicked.connect(self._export_results)

        self.start_btn.clicked.connect(self._on_start_clicked)
        self.stop_btn.clicked.connect(self._on_stop_clicked)

    # ------------------------------------------------------------------
    # 槽函数
    # ------------------------------------------------------------------
    def _on_temp_toggled(self, checked):
        self._temp_enabled = checked
        self.temp_points_input.setEnabled(checked)
        if hasattr(self, "chamber_card"):
            self.chamber_card.setVisible(checked)

    def _on_vcorel_toggled(self, checked):
        self._vcorel_enabled = checked
        self._vcorel_iic["card"].setVisible(checked)
        self._set_iic_group_enabled(self._vcorel_iic, checked)
        for w in self._vcorel_n6705c_widgets:
            w.setVisible(checked)
        if checked:
            if self.sweep_tabs.indexOf(self._vcorel_sweep_tab) < 0:
                self.sweep_tabs.addTab(self._vcorel_sweep_tab, "VcoreL Sweep")
            self.sweep_tabs.setCurrentWidget(self._vcorel_sweep_tab)
        else:
            idx = self.sweep_tabs.indexOf(self._vcorel_sweep_tab)
            if idx >= 0:
                self.sweep_tabs.removeTab(idx)

    def _on_start_clicked(self):
        try:
            params = self._read_params()
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid Config", str(exc))
            return

        logger.info("VminHunter start requested: %s", params)

        if params["test_mode"] != "external":
            QMessageBox.information(
                self, "Not Implemented",
                "Currently only External Supply (N6705C) sleep Vmin sweep is implemented.",
            )
            return

        try:
            self._start_external_sleep_sweep(params)
        except ValueError as exc:
            QMessageBox.warning(self, "Cannot Start", str(exc))

    def _on_mcu_pr_reset_enable_toggled(self, checked):
        # 勾选仅控制自动流程是否执行 RESET 步骤；未勾选时仍可切换 IO / 手动配置
        pass

    def _on_mcu_pr_status_enable_toggled(self, checked):
        # 勾选仅控制自动流程是否执行 Status 步骤；未勾选时仍可切换 IO / 手动配置
        pass

    def _mcu_pr_quick_set(self, name, state):
        """未勾选 enable 时回退直接读行内 combo，保证手动配置随时可用。"""
        cfg = self.get_mcu_pwr_reset_config()
        channel = cfg.get(f"{name}_channel")
        if channel is None:
            combo = getattr(self, f"mcu_pr_{name}_combo", None)
            channel = combo.currentText() if combo is not None else None
        pin = self._mcu_pr_pin_index(channel)
        if pin is None:
            self._mcu_io_log(f"[MCU] {name} channel invalid, quick set skipped.")
            return
        self._mcu_pr_run_state(name, pin, state)

    def _start_external_sleep_sweep(self, params):
        n6705c = self.get_n6705c_instance()
        if n6705c is None:
            raise ValueError("Power supply not connected.")
        if not self.is_mcu_io_connected or self.mcu_io is None:
            raise ValueError("MCU IO (Status control) not connected.")

        mcu_cfg = self.get_mcu_pwr_reset_config()
        if not mcu_cfg["status_enabled"] or mcu_cfg["status_channel"] is None:
            raise ValueError("MCU Status GPIO is not enabled/configured.")
        status_pin = self._mcu_pr_pin_index(mcu_cfg["status_channel"])
        if status_pin is None:
            raise ValueError("Invalid MCU Status GPIO channel.")

        status_polarity = mcu_cfg["status_polarity"]
        iic_all = params["channel_config"]["iic"]
        vcorel_enabled = bool(params["monitor_channels"].get("VcoreL", False))

        reset_pin = None
        reset_active = None
        if mcu_cfg.get("reset_enabled") and mcu_cfg.get("reset_channel") is not None:
            reset_pin = self._mcu_pr_pin_index(mcu_cfg["reset_channel"])
            if reset_pin is not None:
                reset_active = 1 if mcu_cfg.get("reset_polarity") == "rising" else 0

        poweron_pin = self._mcu_pr_pin_index(mcu_cfg.get("poweron_channel"))

        n6705c_cfg = params["channel_config"]["n6705c"]
        sweep_m = params["voltage_sweep"]
        phases = [{
            "name": "VcoreM",
            "channel": n6705c_cfg["VcoreM_channel"],
            "current_limit_ma": n6705c_cfg["VcoreM_current_limit_ma"],
            "default_voltage": sweep_m["default"],
            "sleep_points": sorted(params["voltage_points"], reverse=True),
            "fixed_channel": None,
            "fixed_voltage": None,
        }]

        if vcorel_enabled:
            sweep_l = params["vcorel_voltage_sweep"] or {}
            vcorel_channel = n6705c_cfg["VcoreL_channel"]
            vcorel_default = sweep_l.get("default", sweep_m["default"])
            phases[0]["fixed_channel"] = vcorel_channel
            phases[0]["fixed_voltage"] = vcorel_default
            phases.append({
                "name": "VcoreL",
                "channel": vcorel_channel,
                "current_limit_ma": n6705c_cfg["VcoreL_current_limit_ma"],
                "default_voltage": vcorel_default,
                "sleep_points": sorted(params["vcorel_voltage_points"], reverse=True),
                "fixed_channel": n6705c_cfg["VcoreM_channel"],
                "fixed_voltage": sweep_m["default"],
            })

        self._sweep_context = {
            "n6705c": n6705c,
            "status_pin": status_pin,
            "status_polarity": status_polarity,
            "iic_all": iic_all,
            "vcorel_enabled": vcorel_enabled,
            "reset_pin": reset_pin,
            "reset_active": reset_active,
            "poweron_pin": poweron_pin,
            "test_cnt": params["test_cnt"],
            "phases": phases,
            "phase_index": 0,
        }

        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.result_table.setRowCount(0)
        self.vmin_summary_label.setText("Vmin: hunting...")
        self.execution_logs.append_log("[START] External sleep Vmin sweep started")
        self._start_sweep_phase(0)

    def _start_sweep_phase(self, phase_index):
        ctx = self._sweep_context
        phases = ctx["phases"]
        if phase_index >= len(phases):
            self._sweep_context = None
            self._on_engine_finished(True, "")
            return

        ctx["phase_index"] = phase_index
        phase = phases[phase_index]
        channel = phase["channel"]
        current_limit_ma = phase["current_limit_ma"]
        default_voltage = phase["default_voltage"]
        sleep_points = phase["sleep_points"]

        config = SleepVminConfig(
            wake_voltage=max(default_voltage, *sleep_points)
            if sleep_points else default_voltage,
            default_voltage=default_voltage,
            sleep_points=sleep_points,
            channel=channel,
            test_cnt=ctx["test_cnt"],
            temperature=None,
        )
        hooks = self._build_external_hooks(
            ctx["n6705c"], ctx["status_pin"], ctx["status_polarity"],
            ctx["iic_all"], current_limit_ma,
            vcorel_enabled=ctx["vcorel_enabled"],
            reset_pin=ctx["reset_pin"], reset_active=ctx["reset_active"],
            poweron_pin=ctx.get("poweron_pin"),
            fixed_channel=phase["fixed_channel"],
            fixed_voltage=phase["fixed_voltage"],
        )

        # 判活正则：优先串口设置里的 alive_rule，回退到页面默认
        rule = getattr(self, "_serial_alive_rule", None) or {}
        strategy = SleepWakeLogStrategy(
            wake_pattern=rule.get("wake_pattern") or self._wake_pattern,
            sleep_pattern=rule.get("sleep_pattern") or self._sleep_pattern,
            alive_pattern=rule.get("alive_pattern", ""),
            require_full_cycle=False,
        )
        engine = SleepVminEngine(config, hooks, strategy=strategy)
        self._runner = SleepVminRunner(engine)
        engine.log_message.connect(self.append_log)
        engine.result_row.connect(self.append_result_row)
        engine.vmin_found.connect(self.set_vmin_summary)
        engine.finished.connect(self._on_phase_finished)

        fixed_note = ""
        if phase["fixed_channel"] is not None:
            fixed_note = (
                f" (fix CH{phase['fixed_channel']}={phase['fixed_voltage']:.3f}V)"
            )
        self.execution_logs.append_log(
            f"[PHASE {phase_index + 1}/{len(phases)}] Sweep {phase['name']} "
            f"default={default_voltage:.3f}V ch={channel} "
            f"ilimit={current_limit_ma}mA points={sleep_points}{fixed_note}"
        )
        self._runner.start()

    def _on_phase_finished(self, ok, message):
        ctx = self._sweep_context
        if ctx is None:
            self._on_engine_finished(ok, message)
            return

        self._runner = None
        next_index = ctx["phase_index"] + 1
        stopped = bool(ctx.get("stop_requested"))
        if not ok or stopped or next_index >= len(ctx["phases"]):
            self._sweep_context = None
            if stopped:
                ok = False
                message = message or "Stopped by user."
            self._on_engine_finished(ok, message)
            return

        self._start_sweep_phase(next_index)

    def _build_external_hooks(self, n6705c, status_pin, status_polarity, iic_all,
                              current_limit_ma=CURRENT_LIMIT_DEFAULT_MA,
                              vcorel_enabled=False, reset_pin=None,
                              reset_active=None, poweron_pin=None,
                              fixed_channel=None, fixed_voltage=None):
        active = 1 if status_polarity == "rising" else 0
        try:
            current_limit_ma = float(current_limit_ma)
        except (TypeError, ValueError):
            current_limit_ma = CURRENT_LIMIT_DEFAULT_MA
        current_limit = current_limit_ma / 1000.0

        min_value = 0x0F
        writes = self._collect_internal_supply_writes(iic_all, vcorel_enabled)

        def set_voltage(channel, voltage):
            n6705c.set_voltage(channel, voltage)

        def output_on(channel):
            n6705c.set_current_limit(channel, current_limit)
            n6705c.channel_on(channel)
            if fixed_channel is not None and fixed_voltage is not None:
                n6705c.set_voltage(fixed_channel, fixed_voltage)
                n6705c.channel_on(fixed_channel)

        def output_off(channel):
            n6705c.channel_off(channel)

        def status_wake():
            self.mcu_io.out(status_pin, active)

        def status_sleep():
            self.mcu_io.out(status_pin, 1 - active)

        def reset_dut():
            self.mcu_io.pulse(
                reset_pin, width_ms=100, active=reset_active, release_high_z=False
            )

        def release_pins():
            # 收尾把 PWR/RESET/Status 控制 IO 释放为高阻，避免一直驱动 DUT
            pins = {status_pin, poweron_pin, reset_pin}
            for p in pins:
                if p is not None:
                    self.mcu_io.in_pull(p, "none")

        def init_internal_supply():
            from lib.i2c.i2c_interface_x64 import I2CInterface
            i2c = I2CInterface()
            ui_logs = []
            for w in writes:
                logger.info(
                    "IIC 配低 %s: device=0x%02X reg=0x%X [%d:%d]=0x%X width=%s",
                    w["name"], w["device_addr"], w["reg_addr"],
                    w["msb"], w["lsb"], min_value, w["width_flag"],
                )
                i2c.write(
                    w["device_addr"], w["reg_addr"], min_value,
                    w["width_flag"], w["msb"], w["lsb"],
                )
                read_back = None
                try:
                    read_back = i2c.read(
                        w["device_addr"], w["reg_addr"], w["width_flag"]
                    )
                except Exception:
                    logger.warning(
                        "IIC 回读失败 %s: device=0x%02X reg=0x%X",
                        w["name"], w["device_addr"], w["reg_addr"],
                        exc_info=True,
                    )
                if read_back is None:
                    logger.error(
                        "IIC 核查 %s 失败：回读为空 device=0x%02X reg=0x%X",
                        w["name"], w["device_addr"], w["reg_addr"],
                    )
                    ui_logs.append(f"[IIC] {w['name']} read-back failed")
                    continue
                width = w["msb"] - w["lsb"] + 1
                field = (read_back >> w["lsb"]) & ((1 << width) - 1)
                logger.info(
                    "IIC 回读 %s: device=0x%02X reg=0x%X = 0x%X, [%d:%d]=0x%X",
                    w["name"], w["device_addr"], w["reg_addr"], read_back,
                    w["msb"], w["lsb"], field,
                )
                if field == min_value:
                    logger.info(
                        "IIC 核查 %s 通过：[%d:%d]=0x%X 符合预期",
                        w["name"], w["msb"], w["lsb"], field,
                    )
                    ui_logs.append(
                        f"[IIC] {w['name']} [{w['msb']}:{w['lsb']}]"
                        f"=0x{field:X} OK"
                    )
                else:
                    logger.error(
                        "IIC 核查 %s 失败：[%d:%d]=0x%X 期望0x%X",
                        w["name"], w["msb"], w["lsb"], field, min_value,
                    )
                    ui_logs.append(
                        f"[IIC] {w['name']} [{w['msb']}:{w['lsb']}]"
                        f"=0x{field:X} FAIL (expect 0x{min_value:X})"
                    )
            return ui_logs

        hooks_kwargs = dict(
            set_voltage=set_voltage,
            output_on=output_on,
            status_sleep=status_sleep,
            status_wake=status_wake,
            output_off=output_off,
            release_pins=release_pins,
        )
        if writes:
            hooks_kwargs["init_internal_supply"] = init_internal_supply
        if reset_pin is not None and reset_active is not None:
            hooks_kwargs["reset"] = reset_dut

        return EngineHooks(**hooks_kwargs)

    def _collect_internal_supply_writes(self, iic_all, vcorel_enabled):
        groups = [("VcoreM", iic_all.get("VcoreM"))]
        if vcorel_enabled:
            groups.append(("VcoreL", iic_all.get("VcoreL")))

        writes = []
        for name, cfg in groups:
            if not cfg:
                continue
            device_addr = self._parse_int(cfg.get("device_addr"))
            if device_addr is None:
                logger.warning("IIC %s 设备地址无效，跳过配低: %r",
                               name, cfg.get("device_addr"))
                continue
            try:
                width_flag = I2CWidthFlag(int(cfg.get("bit_width")))
            except (TypeError, ValueError):
                width_flag = I2CWidthFlag.BIT_8

            for prefix in ("sleep", "normal"):
                reg_addr = self._parse_int(cfg.get(f"{prefix}_ctrl_addr"))
                msb = self._parse_int(cfg.get(f"{prefix}_msb"))
                lsb = self._parse_int(cfg.get(f"{prefix}_lsb"))
                if reg_addr is None or msb is None or lsb is None:
                    logger.warning(
                        "IIC %s.%s 控制字不完整，跳过: addr=%r msb=%r lsb=%r",
                        name, prefix, cfg.get(f"{prefix}_ctrl_addr"),
                        cfg.get(f"{prefix}_msb"), cfg.get(f"{prefix}_lsb"),
                    )
                    continue
                writes.append({
                    "name": f"{name}.{prefix}",
                    "device_addr": device_addr,
                    "reg_addr": reg_addr,
                    "width_flag": width_flag,
                    "msb": msb,
                    "lsb": lsb,
                })
        logger.info("IIC 配低收集到 %d 条写入: %s",
                    len(writes), [w["name"] for w in writes])
        return writes

    @staticmethod
    def _parse_int(text):
        if text is None:
            return None
        s = str(text).strip()
        if not s:
            return None
        try:
            return int(s, 0)
        except ValueError:
            try:
                return int(s)
            except ValueError:
                return None

    def _on_engine_finished(self, ok, message):
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        if not ok and message:
            self.execution_logs.append_log(f"[ERROR] Engine finished with error: {message}")
        self._runner = None

    def _on_stop_clicked(self):
        logger.info("VminHunter stop requested")
        if self._sweep_context is not None:
            self._sweep_context["stop_requested"] = True
        if self._runner is not None and self._runner.is_running():
            self._runner.stop()
            self.execution_logs.append_log("[STOP] Stop requested; finishing current step...")
        else:
            self.start_btn.setEnabled(True)
            self.stop_btn.setEnabled(False)
            self.execution_logs.append_log("[STOP] VminHunter sweep stopped")

    def eventFilter(self, obj, event):
        # 吞掉 Test Mode 下拉的滚轮事件，防止页面滚动时误切换；
        # 用户点击展开后仍可正常选择，程序 setCurrentIndex 也不受影响
        if obj is getattr(self, "test_mode_combo", None) and event.type() == event.Type.Wheel:
            return True
        return super().eventFilter(obj, event)

    # ------------------------------------------------------------------
    # UART 日志桥接（供 SerialComMixin 回调）
    # ------------------------------------------------------------------
    def append_log(self, message: str):
        if hasattr(self, "execution_logs") and self.execution_logs is not None:
            self.execution_logs.append_log(message)

    def _on_uart_data_received(self, data: bytes):
        try:
            text = data.decode("utf-8", errors="replace").rstrip("\r\n")
        except Exception:
            text = repr(data)
        if not text:
            return
        if self._runner is not None and self._runner.is_running():
            for line in text.splitlines():
                if line:
                    self._runner.feed_uart_line(line)
        # 始终打印 DUT 原始日志到 Logs，便于 DEBUG（运行中喂引擎判活的同时不丢失）
        self.append_log(f"[DUT] {text}")

    # ------------------------------------------------------------------
    # 参数读取 / 配置导入导出
    # ------------------------------------------------------------------
    def _parse_float_list(self, text, field):
        items = [s.strip() for s in text.split(",") if s.strip()]
        result = []
        for item in items:
            try:
                result.append(float(item))
            except ValueError:
                raise ValueError(f"{field} contains invalid value: {item!r}")
        if not result:
            raise ValueError(f"{field} must not be empty")
        return result

    def _parse_voltage_sweep(self, default_input=None, start_input=None,
                             end_input=None, step_input=None, prefix="Voltage"):
        default_input = default_input or self.voltage_default_input
        start_input = start_input or self.voltage_start_input
        end_input = end_input or self.voltage_end_input
        step_input = step_input or self.voltage_step_input

        def _to_float(text, field):
            try:
                return float(text.strip())
            except ValueError:
                raise ValueError(f"{field} must be a number")

        default_v = _to_float(default_input.text(), f"{prefix} Default")
        start = _to_float(start_input.text(), f"{prefix} Start")
        end = _to_float(end_input.text(), f"{prefix} End")
        step = _to_float(step_input.text(), f"{prefix} Step")

        if step <= 0:
            raise ValueError(f"{prefix} Step must be positive")
        if start == end:
            raise ValueError(f"{prefix} Start must differ from End")

        direction = -1.0 if start > end else 1.0
        signed_step = step * direction

        points = []
        eps = step / 1000.0
        v = start
        while (direction < 0 and v >= end - eps) or (direction > 0 and v <= end + eps):
            points.append(round(v, 6))
            v += signed_step
            if len(points) > 10000:
                raise ValueError(f"{prefix} sweep range/step produces too many points (>10000)")

        if not points:
            raise ValueError(f"{prefix} sweep produced no points")
        return default_v, start, end, step, points

    def _read_params(self):
        try:
            test_cnt = int(self.test_cnt_input.text().strip())
        except ValueError:
            raise ValueError("Test CNT must be an integer")
        if test_cnt <= 0:
            raise ValueError("Test CNT must be positive")

        v_default, v_start, v_end, v_step, voltage_points = self._parse_voltage_sweep()

        vcorel_sweep = None
        vcorel_points = []
        if self._vcorel_enabled:
            (vl_default, vl_start, vl_end, vl_step,
             vcorel_points) = self._parse_voltage_sweep(
                default_input=self.vcorel_default_input,
                start_input=self.vcorel_start_input,
                end_input=self.vcorel_end_input,
                step_input=self.vcorel_step_input,
                prefix="VcoreL Voltage",
            )
            vcorel_sweep = {
                "default": vl_default,
                "start": vl_start,
                "end": vl_end,
                "step": vl_step,
            }

        params = {
            "test_cnt": test_cnt,
            "test_mode": self.test_mode_combo.currentData(),
            "test_items": {
                "sleep_probe": self.sleep_probe_cb.isChecked(),
                "wake_popup": self.wake_popup_cb.isChecked(),
            },
            "temperature": {
                "enable": self._temp_enabled,
                "points": self._parse_float_list(self.temp_points_input.text(), "Temp Points")
                if self._temp_enabled else [],
            },
            "monitor_channels": {
                "VcoreM": True,
                "VcoreL": self._vcorel_enabled,
            },
            "voltage_sweep": {
                "default": v_default,
                "start": v_start,
                "end": v_end,
                "step": v_step,
            },
            "voltage_points": voltage_points,
            "vcorel_voltage_sweep": vcorel_sweep,
            "vcorel_voltage_points": vcorel_points,
            "channel_config": {
                "n6705c": {
                    "VcoreM_channel": int(self.vcorem_channel_combo.currentText()),
                    "VcoreL_channel": int(self.vcorel_channel_combo.currentText()),
                    "VcoreM_current_limit_ma": self.vcorem_ilimit_spin.value(),
                    "VcoreL_current_limit_ma": self.vcorel_ilimit_spin.value(),
                },
                "iic": {
                    "VcoreM": self._read_iic_group(self._vcorem_iic),
                    "VcoreL": self._read_iic_group(self._vcorel_iic),
                },
            },
            "uart": {
                "port": self.get_selected_serial_port() or "",
                "baudrate": int(self._serial_baudrate),
            },
            "alive_rule": getattr(self, "_serial_alive_rule", None) or {
                "wake_pattern": self._wake_pattern,
                "sleep_pattern": self._sleep_pattern,
            },
        }
        return params

    def _read_iic_group(self, group):
        return {
            "device_addr": group["device"].text().strip(),
            "bit_width": int(group["width"].currentData()),
            "sleep_ctrl_addr": group["sleep"].text().strip(),
            "sleep_msb": group["sleep_msb"].text().strip(),
            "sleep_lsb": group["sleep_lsb"].text().strip(),
            "normal_ctrl_addr": group["normal"].text().strip(),
            "normal_msb": group["normal_msb"].text().strip(),
            "normal_lsb": group["normal_lsb"].text().strip(),
        }

    def _collect_config(self):
        """ConfigMemory 采集入口：输入暂无效（编辑中途）时返回空 dict 跳过本次保存。"""
        try:
            return self._read_params()
        except ValueError:
            return {}

    def _export_config(self):
        try:
            params = self._read_params()
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid Config", str(exc))
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export VminHunter Config", "vmin_hunter_config.json",
            "JSON Files (*.json)"
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(params, f, indent=2, ensure_ascii=False)
            self.execution_logs.append_log(f"[EXPORT] Config exported: {path}")
        except OSError:
            logger.error("Failed to export VminHunter config", exc_info=True)
            QMessageBox.critical(self, "Export Failed", "Unable to write config file.")

    def _import_config(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Import VminHunter Config", "", "JSON Files (*.json)"
        )
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError):
            logger.error("Failed to import VminHunter config", exc_info=True)
            QMessageBox.critical(self, "Import Failed", "Unable to read config file.")
            return
        self._apply_config(data)
        self.execution_logs.append_log(f"[INFO] Config imported: {path}")

    def _apply_config(self, data, silent=False):
        """silent=True 时不弹部分回填失败警告（供 ConfigMemory 静默恢复用）。"""
        try:
            self.test_cnt_input.setText(str(data.get("test_cnt", 1)))
            mode = data.get("test_mode", "external")
            for i in range(self.test_mode_combo.count()):
                if self.test_mode_combo.itemData(i) == mode:
                    self.test_mode_combo.setCurrentIndex(i)
                    break

            temp = data.get("temperature", {})
            self.temp_enable_cb.setChecked(bool(temp.get("enable", False)))
            if temp.get("points"):
                self.temp_points_input.setText(", ".join(str(p) for p in temp["points"]))

            test_items = data.get("test_items", {})
            self.sleep_probe_cb.setChecked(bool(test_items.get("sleep_probe", True)))
            self.wake_popup_cb.setChecked(bool(test_items.get("wake_popup", False)))

            channels = data.get("monitor_channels", {})
            self.vcorel_cb.setChecked(bool(channels.get("VcoreL", False)))

            sweep = data.get("voltage_sweep")
            if isinstance(sweep, dict):
                if "default" in sweep:
                    self.voltage_default_input.setText(str(sweep["default"]))
                if "start" in sweep:
                    self.voltage_start_input.setText(str(sweep["start"]))
                if "end" in sweep:
                    self.voltage_end_input.setText(str(sweep["end"]))
                if "step" in sweep:
                    self.voltage_step_input.setText(str(sweep["step"]))
            else:
                vp = data.get("voltage_points", [])
                if isinstance(vp, list) and len(vp) >= 2:
                    try:
                        floats = [float(v) for v in vp]
                        v_start = floats[0]
                        v_end = floats[-1]
                        if len(floats) >= 2:
                            v_step = abs(floats[1] - floats[0])
                        else:
                            v_step = abs(v_start - v_end)
                        if v_step <= 0:
                            v_step = abs(v_start - v_end) or 0.05
                        self.voltage_start_input.setText(str(v_start))
                        self.voltage_end_input.setText(str(v_end))
                        self.voltage_step_input.setText(str(round(v_step, 6)))
                    except (TypeError, ValueError):
                        logger.warning("Legacy voltage_points failed to convert", exc_info=True)

            vcorel_sweep = data.get("vcorel_voltage_sweep")
            if isinstance(vcorel_sweep, dict):
                if "default" in vcorel_sweep:
                    self.vcorel_default_input.setText(str(vcorel_sweep["default"]))
                if "start" in vcorel_sweep:
                    self.vcorel_start_input.setText(str(vcorel_sweep["start"]))
                if "end" in vcorel_sweep:
                    self.vcorel_end_input.setText(str(vcorel_sweep["end"]))
                if "step" in vcorel_sweep:
                    self.vcorel_step_input.setText(str(vcorel_sweep["step"]))

            self._apply_channel_and_link_config(data)
        except (TypeError, ValueError):
            logger.error("Failed to apply VminHunter config", exc_info=True)
            if not silent:
                QMessageBox.warning(self, "Import Warning", "Config partially applied; some fields invalid.")

    def _apply_channel_and_link_config(self, data):
        ch_cfg = data.get("channel_config", {})
        n6705c_cfg = ch_cfg.get("n6705c", {})
        if n6705c_cfg.get("VcoreM_channel") is not None:
            idx = self.vcorem_channel_combo.findText(str(n6705c_cfg["VcoreM_channel"]))
            if idx >= 0:
                self.vcorem_channel_combo.setCurrentIndex(idx)
        if n6705c_cfg.get("VcoreL_channel") is not None:
            idx = self.vcorel_channel_combo.findText(str(n6705c_cfg["VcoreL_channel"]))
            if idx >= 0:
                self.vcorel_channel_combo.setCurrentIndex(idx)
        if n6705c_cfg.get("VcoreM_current_limit_ma") is not None:
            try:
                self.vcorem_ilimit_spin.setValue(float(n6705c_cfg["VcoreM_current_limit_ma"]))
            except (TypeError, ValueError):
                logger.warning("Invalid VcoreM current limit in config", exc_info=True)
        if n6705c_cfg.get("VcoreL_current_limit_ma") is not None:
            try:
                self.vcorel_ilimit_spin.setValue(float(n6705c_cfg["VcoreL_current_limit_ma"]))
            except (TypeError, ValueError):
                logger.warning("Invalid VcoreL current limit in config", exc_info=True)

        iic = ch_cfg.get("iic", {})
        self._apply_iic_group(self._vcorem_iic, iic.get("VcoreM", {}))
        self._apply_iic_group(self._vcorel_iic, iic.get("VcoreL", {}))

        uart = data.get("uart", {})
        if uart.get("port") and hasattr(self, "serial_combo"):
            port_text = str(uart["port"])
            idx = self.serial_combo.findText(port_text, Qt.MatchStartsWith)
            if idx >= 0:
                self.serial_combo.setCurrentIndex(idx)
            else:
                self.serial_combo.addItem(port_text)
                self.serial_combo.setCurrentText(port_text)
        if uart.get("baudrate"):
            try:
                self._serial_baudrate = int(uart["baudrate"])
            except (TypeError, ValueError):
                pass

        alive = data.get("alive_rule")
        if isinstance(alive, dict) and (alive.get("wake_pattern") or alive.get("sleep_pattern")):
            self._serial_alive_rule = dict(alive)

    def _apply_iic_group(self, group, data):
        if not isinstance(data, dict):
            return
        line_mapping = {
            "device": "device_addr",
            "sleep": "sleep_ctrl_addr",
            "sleep_msb": "sleep_msb",
            "sleep_lsb": "sleep_lsb",
            "normal": "normal_ctrl_addr",
            "normal_msb": "normal_msb",
            "normal_lsb": "normal_lsb",
        }
        for widget_key, data_key in line_mapping.items():
            if data.get(data_key) is not None:
                group[widget_key].setText(str(data[data_key]))

        if data.get("bit_width") is not None:
            try:
                width_flag = I2CWidthFlag(int(data["bit_width"]))
            except (TypeError, ValueError):
                width_flag = None
            if width_flag is not None:
                idx = group["width"].findData(width_flag)
                if idx >= 0:
                    group["width"].setCurrentIndex(idx)

    def _export_results(self):
        if self.result_table.rowCount() == 0:
            QMessageBox.information(self, "No Results", "There are no sweep results to export yet.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Results", "vmin_hunter_results.csv", "CSV Files (*.csv)"
        )
        if not path:
            return
        try:
            import csv
            with open(path, "w", encoding="utf-8", newline="") as f:
                writer = csv.writer(f)
                headers = [
                    self.result_table.horizontalHeaderItem(c).text()
                    for c in range(self.result_table.columnCount())
                ]
                writer.writerow(headers)
                for r in range(self.result_table.rowCount()):
                    row = [
                        self.result_table.item(r, c).text() if self.result_table.item(r, c) else ""
                        for c in range(self.result_table.columnCount())
                    ]
                    writer.writerow(row)
            self.execution_logs.append_log(f"[EXPORT] Results exported: {path}")
        except OSError:
            logger.error("Failed to export VminHunter results", exc_info=True)
            QMessageBox.critical(self, "Export Failed", "Unable to write results file.")

    # ------------------------------------------------------------------
    # 结果回填 (供 core 层通过 Signal/Slot 调用)
    # ------------------------------------------------------------------
    def append_result_row(self, voltage, temp, channel, pass_cnt, status,
                          note="", flag_log=""):
        row = self.result_table.rowCount()
        self.result_table.insertRow(row)
        values = [
            f"{voltage:.3f}" if isinstance(voltage, (int, float)) else str(voltage),
            str(temp),
            str(channel),
            str(pass_cnt),
            str(status),
            str(flag_log),
            str(note),
        ]
        for col, value in enumerate(values):
            item = QTableWidgetItem(value)
            item.setTextAlignment(Qt.AlignCenter)
            if col == 4:
                if str(status).upper() in ("FAIL", "CRASH", "HANG"):
                    item.setForeground(Qt.red)
                elif str(status).upper() == "PASS":
                    item.setForeground(Qt.green)
            if col == 5 and value:
                # Flag Log 内容可能很长受列宽截断，悬浮 Tooltip 显示完整内容
                item.setToolTip(str(flag_log).replace(" | ", "\n"))
            self.result_table.setItem(row, col, item)
        self.result_table.scrollToBottom()

    def set_vmin_summary(self, vmin):
        if vmin is None:
            self.vmin_summary_label.setText("Vmin: --")
        else:
            self.vmin_summary_label.setText(f"Vmin: {vmin:.3f} V")
