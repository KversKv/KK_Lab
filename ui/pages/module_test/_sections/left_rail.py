"""LeftRail — 左栏（仪器连接 Card + DUT 配置 Card + 运行中摘要条）。

- 连接区：复用宿主（子页基类）的连接 Mixin 构建（``build_*_connection_widgets``），
  只换容器为 ``Card``；Mixin 状态（仪器实例/连接态）仍归宿主；
- ``DutConfigPanel``：DUT 配置表单（分组单列 ``FormGrid``），字段/控件属性名/默认值
  与旧版完全一致（config IO 语义零变化）；``validate()`` 行内校验（红边+helper）；
- 运行中自动折叠：全部左栏卡片（含 Module Config）收起，显示一行摘要 chips，
  把纵向空间让给测试项与日志；结束后恢复原展开态。
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QDoubleSpinBox, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QSizePolicy, QSpinBox, QVBoxLayout, QWidget,
)

from core.module_test.result_model import compact_test_condition
from ui.pages.module_test._sections.module_config_panel import ModuleConfigPanel
from ui.theme import dp
from ui.widgets.card import Card
from ui.widgets.dark_combobox import DarkComboBox
from ui.widgets.form import FormGrid, FormRow
from ui.widgets.wheel_line_edit import HexWheelLineEdit

from lib.i2c.Bes_I2CIO_Interface import I2CWidthFlag


class DutConfigPanel(QWidget):
    """DUT 配置表单（字段与旧 _build_config_group 完全一致）。"""

    def __init__(self, module_type: str, parent: QWidget | None = None, *,
                 iic_enabled: bool = True):
        super().__init__(parent)
        self._module_type = module_type

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(6)

        # 全部 FormGrid 登记入 _grids（module_theme.style_form_rows 统一遍历）
        self._grids: list[FormGrid] = []

        # —— Basic Info ——
        root.addWidget(self._group_header("Basic Info", first=True))
        grid = self._new_grid()
        self._grid = grid  # 兼容旧引用（validate/module_theme）

        self.chip_name_edit = QLineEdit()
        self.chip_name_edit.setPlaceholderText("e.g. BES1307")
        self._row_chip = grid.add_row("Chip Name", self.chip_name_edit, required=True)

        self.chip_version_edit = QLineEdit()
        self.chip_version_edit.setPlaceholderText("e.g. Rev A / Rev B")
        grid.add_row("Chip Ver", self.chip_version_edit)

        self.module_name_edit = QLineEdit()
        self.module_name_edit.setPlaceholderText("e.g. LDO1 / DCDC_CORE")
        grid.add_row("Module", self.module_name_edit)

        self._test_condition_full = ""
        self.test_condition_edit = QLineEdit()
        self.test_condition_edit.setPlaceholderText("e.g. 25C nominal load")
        self.test_condition_edit.textEdited.connect(self._on_test_condition_edited)
        grid.add_row("Condition", self.test_condition_edit)

        self.operator_edit = QLineEdit()
        grid.add_row("Operator", self.operator_edit)
        root.addWidget(grid)

        # —— Electrical ——
        root.addWidget(self._group_header("Electrical"))
        elec_grid = self._new_grid()

        if module_type in ("ldo", "single_ldo"):
            self.vin_bias_spin = QDoubleSpinBox()
            self.vin_bias_spin.setRange(0.0, 60.0)
            self.vin_bias_spin.setDecimals(3)
            self.vin_bias_spin.setSingleStep(0.001)
            self.vin_bias_spin.setValue(3.8)
            elec_grid.add_row("Vin (V)", self.vin_bias_spin)

        self.vout_nominal_spin = QSpinBox()
        self.vout_nominal_spin.setRange(0, 6000)
        self.vout_nominal_spin.setValue(
            1800 if module_type in ("ldo", "single_ldo") else 1200)
        elec_grid.add_row("Vout Nom (mV)", self.vout_nominal_spin)

        # 设计的最大带载电流：测试开始前 Vbat 通道限流设为 (Max Iload + 0.1) A
        self.max_iload_spin = QSpinBox()
        self.max_iload_spin.setRange(0, 10000)
        self.max_iload_spin.setValue(400)
        elec_grid.add_row("Max Iload (mA)", self.max_iload_spin)

        # 电压测试方式：N6705C=Vout 通道电压表；scope=示波器输出通道平均值
        self.volt_method_combo = self._make_combo([])
        self.volt_method_combo.addItem("Power Supply", "n6705c")
        self.volt_method_combo.addItem("Scope", "scope")
        self.volt_method_combo.currentIndexChanged.connect(self._on_volt_method_changed)
        elec_grid.add_row("Volt Method", self.volt_method_combo)
        root.addWidget(elec_grid)

        # —— Channels ——
        root.addWidget(self._group_header("Channels"))
        ch_grid = self._new_grid()

        # Vbat 通道：DUT 主供电（原 Vin 通道角色，限流/偏置等既有逻辑均走此通道）
        self.vbat_ch_combo = self._make_combo([f"CH {i}" for i in range(1, 5)])
        ch_grid.add_row("Vbat CH", self.vbat_ch_combo)

        # Vin 通道：独立输入源，Dropout 与 Output Voltage Scan 输入偏置专用
        self.vin_ch_combo = self._make_combo([f"CH {i}" for i in range(1, 5)])
        self.vin_ch_combo.setCurrentIndex(1)
        self._row_vin = ch_grid.add_row("Vin CH", self.vin_ch_combo)

        self.vout_ch_combo = self._make_combo([f"CH {i}" for i in range(1, 5)])
        self.vout_ch_combo.setCurrentIndex(1)
        # 仅 N6705C 方式需要 Vout 电压测量通道（scope 方式走示波器通道）
        self._row_vout = ch_grid.add_row("Vout CH", self.vout_ch_combo)
        self._on_volt_method_changed(self.volt_method_combo.currentIndex())

        # quiescent 静态电流差分测量的 Vout 外供源通道（与测量方式无关）
        self.force_ch_combo = self._make_combo([f"CH {i}" for i in range(1, 5)])
        self.force_ch_combo.setCurrentIndex(1)
        self._row_force = ch_grid.add_row("Force CH", self.force_ch_combo)

        self.iload_ch_combo = self._make_combo([f"CH {i}" for i in range(1, 5)])
        self.iload_ch_combo.setCurrentIndex(2)
        ch_grid.add_row("Iload CH", self.iload_ch_combo)

        self.scope_vout_ch_combo = self._make_combo([f"CH {i}" for i in range(1, 5)])
        ch_grid.add_row("Scope CH", self.scope_vout_ch_combo)
        root.addWidget(ch_grid)

        # —— I2C（仅 BES 页面；Single 独立芯片无 I2C 接口）——
        self.device_addr_edit: HexWheelLineEdit | None = None
        self.width_flag_combo: DarkComboBox | None = None
        if iic_enabled:
            root.addWidget(self._group_header("I2C"))
            i2c_grid = self._new_grid()

            self.device_addr_edit = HexWheelLineEdit("0x00")
            self.device_addr_edit.setPlaceholderText("e.g. 0x62")
            i2c_grid.add_row("Device Addr", self.device_addr_edit)

            self.width_flag_combo = self._make_combo([])
            self.width_flag_combo.addItem("8-bit", int(I2CWidthFlag.BIT_8))
            self.width_flag_combo.addItem("10-bit", int(I2CWidthFlag.BIT_10))
            self.width_flag_combo.addItem("32-bit", int(I2CWidthFlag.BIT_32))
            self.width_flag_combo.setCurrentIndex(1)
            i2c_grid.add_row("Width Flag", self.width_flag_combo)
            root.addWidget(i2c_grid)
        else:
            # IIC 移除后 Force CH（quiescent 差分外供源）不再使用；
            # Single DCDC 的 Vin 通道（仅 Dropout/Vout Scan 用，两者均无）一并隐藏
            self._row_force.setVisible(False)
            if module_type == "single_dcdc":
                self._row_vin.setVisible(False)

        # —— Temp Chamber Test（单位统一进 Label：名称 (单位)，与上方输入框右齐）——
        self.temp_test_check = QCheckBox("Temp Chamber Test")
        self.temp_test_check.setChecked(False)
        self.temp_test_check.setProperty("switch", "true")
        self.temp_test_check.toggled.connect(self._on_temp_toggled)
        root.addWidget(self.temp_test_check)

        self._temp_panel = QWidget()
        temp_lay = QVBoxLayout(self._temp_panel)
        temp_lay.setContentsMargins(0, 0, 0, 0)
        temp_grid = self._new_grid()
        self._temp_grid = temp_grid

        self.temperature_edit = QLineEdit()
        self.temperature_edit.setPlaceholderText("e.g. -40, 25, 85")
        temp_grid.add_row("Temps (°C)", self.temperature_edit)

        self.temp_soak_spin = QSpinBox()
        self.temp_soak_spin.setRange(0, 36000)
        self.temp_soak_spin.setValue(300)
        temp_grid.add_row("Soak Time (s)", self.temp_soak_spin)

        self.temp_tolerance_spin = QSpinBox()
        self.temp_tolerance_spin.setRange(1, 20)
        self.temp_tolerance_spin.setValue(2)
        temp_grid.add_row("Tolerance (°C)", self.temp_tolerance_spin)

        self.temp_wait_spin = QSpinBox()
        self.temp_wait_spin.setRange(0, 36000)
        self.temp_wait_spin.setValue(1800)
        temp_grid.add_row("Timeout (s)", self.temp_wait_spin)

        temp_lay.addWidget(temp_grid)
        root.addWidget(self._temp_panel)
        self._on_temp_toggled(False)

    # ------------------------------------------------------------------ 测试条件
    def set_test_condition(self, text: str) -> None:
        """界面显示摘要，配置与报告保留 AI 给出的完整测试条件。"""
        self._test_condition_full = str(text).strip()
        self.test_condition_edit.setText(
            compact_test_condition(self._test_condition_full))

    def test_condition(self) -> str:
        return self._test_condition_full

    def _on_test_condition_edited(self, text: str) -> None:
        self._test_condition_full = text.strip()

    # ------------------------------------------------------------------ 构造辅助
    def _new_grid(self) -> FormGrid:
        """新建单列 FormGrid 并登记（标签右对齐宽度 88，编辑器整列拉伸）。"""
        grid = FormGrid(columns=1, label_width=dp(88))
        self._grids.append(grid)
        return grid

    @staticmethod
    def _group_header(text: str, *, first: bool = False) -> QWidget:
        """分组标题行：caption 文本 + 右侧细分隔线（复用 cardSeparator 样式）。"""
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0 if first else 4, 0, 0)
        lay.setSpacing(8)
        lbl = QLabel(text)
        lbl.setProperty("role", "caption")
        lay.addWidget(lbl)
        line = QFrame()
        line.setObjectName("cardSeparator")
        line.setFixedHeight(1)
        lay.addWidget(line, 1)
        return w

    def _make_combo(self, items: list[str]) -> DarkComboBox:
        """统一构造 DarkComboBox：Expanding 水平策略填满 FormGrid 列宽。"""
        combo = DarkComboBox()
        combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        if items:
            combo.addItems(items)
        return combo

    # ------------------------------------------------------------------ 联动
    def _on_temp_toggled(self, checked: bool) -> None:
        self._temp_panel.setVisible(checked)

    def _on_volt_method_changed(self, _index: int) -> None:
        """电压测试方式联动：仅 N6705C 方式显示 Vout CH 行。"""
        self._row_vout.setVisible(self.volt_method_combo.currentData() != "scope")

    # ------------------------------------------------------------------ 校验
    def validate(self) -> FormRow | None:
        """行内校验；返回第一个错误行（None = 通过）。不弹窗。"""
        for g in self._grids:
            g.clear_errors()
        if not self.chip_name_edit.text().strip():
            self._row_chip.set_error("Chip Name is required")
            return self._row_chip
        return None

    def summary(self) -> dict[str, str]:
        """运行摘要 chips 数据（芯片/模块/Vout/温度）。"""
        temp = (self.temperature_edit.text().strip()
                if self.temp_test_check.isChecked() else "25 °C")
        chip = self.chip_name_edit.text().strip() or "—"
        version = self.chip_version_edit.text().strip()
        if version:
            chip = f"{chip} ({version})"
        return {
            "Chip": chip,
            "Module": self.module_name_edit.text().strip() or "—",
            "Vout": f"{self.vout_nominal_spin.value()} mV",
            "Temp": temp or "25 °C",
        }


class LeftRail(QWidget):
    """左栏：仪器连接 Card + DUT 配置 Card + Module Config Card + 运行摘要条。"""

    def __init__(self, host, module_type: str, parent: QWidget | None = None, *,
                 iic_enabled: bool = True):
        """host: 子页基类实例（持有连接 Mixin，负责 build/bind 连接控件）。"""
        super().__init__(parent)
        self._host = host
        self.setObjectName("leftRail")
        self.setMinimumWidth(dp(280))
        self.setMaximumWidth(dp(360))

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        # —— 运行摘要条（运行中显示，替代折叠的卡片）——
        self._summary_bar = QWidget()
        summary_lay = QHBoxLayout(self._summary_bar)
        summary_lay.setContentsMargins(4, 4, 4, 4)
        summary_lay.setSpacing(6)
        self._summary_label = QLabel()
        self._summary_label.setProperty("role", "caption")
        self._summary_label.setWordWrap(True)
        summary_lay.addWidget(self._summary_label)
        self._summary_bar.setVisible(False)
        root.addWidget(self._summary_bar)

        # —— Instrument Connection Card（默认折叠，首屏直显 DUT Configuration）——
        self.connection_card = Card("Instrument Connection", collapsible=True,
                                    collapsed=True,
                                    settings_key=f"module_test/{module_type}/conn")
        self._build_connection(self.connection_card.content_layout)
        root.addWidget(self.connection_card)

        # —— DUT Configuration Card ——
        self.config_card = Card("DUT Configuration", collapsible=True,
                                settings_key=f"module_test/{module_type}/dut")
        self.dut_panel = DutConfigPanel(module_type, iic_enabled=iic_enabled)
        self.config_card.content_layout.addWidget(self.dut_panel)
        root.addWidget(self.config_card)

        # —— Module Config Card（测试前模块 I2C 配置；Single 无 I2C 不创建）——
        self.module_config_card: Card | None = None
        self.module_config_panel: ModuleConfigPanel | None = None
        if iic_enabled:
            self.module_config_card = Card(
                "Module Config", collapsible=True, collapsed=True,
                settings_key=f"module_test/{module_type}/modcfg")
            self.module_config_panel = ModuleConfigPanel()
            self.module_config_card.content_layout.addWidget(self.module_config_panel)
            root.addWidget(self.module_config_card)

        root.addStretch()
        self._saved_expansion: tuple[bool, bool, bool] | None = None

    # ------------------------------------------------------------------ 连接区
    def _build_connection(self, lay: QVBoxLayout) -> None:
        """复用宿主 Mixin 构建 N6705C / 示波器连接控件（标题行 + 控件组）。"""
        host = self._host
        lay.setSpacing(4)

        n_title_row = QHBoxLayout()
        n_title_row.setSpacing(8)
        n_title = QLabel("N6705C")
        n_title.setObjectName("cardTitle")
        n_title_row.addWidget(n_title)
        n_title_row.addStretch()
        lay.addLayout(n_title_row)
        host.build_n6705c_connection_widgets(lay, title_row=n_title_row)

        s_title_row = QHBoxLayout()
        s_title_row.setSpacing(8)
        s_title = QLabel("Oscilloscope")
        s_title.setObjectName("cardTitle")
        s_title_row.addWidget(s_title)
        s_title_row.addStretch()
        lay.addLayout(s_title_row)
        host.build_oscilloscope_connection_widgets(lay, title_row=s_title_row)

        host.bind_n6705c_signals()
        host.bind_oscilloscope_signals()

    # ------------------------------------------------------------------ 运行态
    def set_running(self, running: bool) -> None:
        """运行中：同步折叠全部卡片（含 Module Config）+ 显示摘要条；结束恢复原展开态。"""
        if running:
            modcfg_exp = (self.module_config_card.is_expanded()
                          if self.module_config_card is not None else False)
            self._saved_expansion = (self.connection_card.is_expanded(),
                                     self.config_card.is_expanded(),
                                     modcfg_exp)
            summary = self.dut_panel.summary()
            self._summary_label.setText("  ·  ".join(
                f"{k} {v}" for k, v in summary.items()))
            self.connection_card.set_expanded(False)
            self.config_card.set_expanded(False)
            if self.module_config_card is not None:
                self.module_config_card.set_expanded(False)
            self._summary_bar.setVisible(True)
        else:
            conn, dut, modcfg = self._saved_expansion or (False, True, False)
            self.connection_card.set_expanded(conn)
            self.config_card.set_expanded(dut)
            if self.module_config_card is not None:
                self.module_config_card.set_expanded(modcfg)
            self._summary_bar.setVisible(False)
            self._saved_expansion = None

    def show_connection(self) -> None:
        """展开仪器连接卡（滚动由子页 QScrollArea 负责）。"""
        self.connection_card.set_expanded(True)
