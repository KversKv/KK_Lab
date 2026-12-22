# ui/pages/pmu_test — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../../AGENTS.md) 与 [ui/pages/AGENTS.md](../AGENTS.md)。本文件覆盖 PMU Test 容器及 DCDC 效率 / Output Voltage / Is Gain / OSCP / CLK / PSRR / FT Calibration Check；**GPADC 细则见 [gpadc_test/AGENTS.md](./gpadc_test/AGENTS.md)**，APx525 驱动与 VM-SSH 调试见 [instruments/audioPrecision/AGENTS.md](../../../instruments/audioPrecision/AGENTS.md)。

## 加载指针

- GPADC 子页与算法/曲线/FT/多通道/GIF → [gpadc_test/AGENTS.md](./gpadc_test/AGENTS.md)
- APx525 驱动与 VM 交互式调试链 → [instruments/audioPrecision/AGENTS.md](../../../instruments/audioPrecision/AGENTS.md)
- 编排算法与 Worker → [core/pmu_test/](../../../core/pmu_test/) · @see [07_TEST_GUIDE](../../../docs/ai/07_TEST_GUIDE.md)

## 容器与通用契约

- `PMUTestUI` 透传 `n6705c_top / mso64b_top / chamber_ui / instrument_manager / ui_action_registry`；`TEST_TAB_MAP` 共 **8 个子页**（`dcdc_efficiency=0 / output_voltage=1 / is_gain=2 / oscp=3 / gpadc_test=4 / clk_test=5 / psrr=6 / ft_calib_check=7`，同步 `nav_controller.pmu_test_tab_map`）。
- **新增子页 5 处登记**：`TEST_TAB_MAP` / `_TAB_LABELS` / `_SUBPAGE_ATTRS` / `_build_subpage` / `_connect_subpage_signals`；子页懒加载未建时属性为 `None`，分发接口须守卫。公共 Mixin/样式改动需回归全部 8 个子页。
- **ConfigMemory 特例**：`oscp` 用 `bind` 覆写 device/register 十六进制文本防转 int 丢格式；`clk` 先恢复 `iic_msb/lsb` 再恢复 `reg_min/max/step`。
- **通道动态化**：电源通道下拉统一 `register_power_channel_combo`（`gpadc_multi_temp_panel.ChannelEditDialog` 经 `power_channels` 传入）；示波器通道（isGain / psrr / clk）恒 1–4 禁登记。

## 各子页核心不变量

### DCDC Efficiency
- 支持 Linear / Log / Custom；Custom 键 `custom_points`（A 列表，兼容 `*_ma` / 逗号串），复用 Log X 轴；`generate_current_points` 必含 `end_current_a`；表格 QSS 挂容器防 AI 高亮清空。

### Output Voltage（Vout Scan 权威实现）
- **与 Module Test 双向同步（硬规则）**：`output_voltage_worker.py` / `output_voltage_analysis.py` 与 `core/module_test/_common.py::run_vout_scan` 保持前置校验/尾部饱和阈值、中文确认弹窗（`confirm_request` + `threading.Event`）、异常前缀剔除、`finally` 恢复及 `compute_valid_range`（相邻压差中位数 85% 连续 2 点判死区/饱和，不误杀 MSB 单点跳变）一致；改动须同步双方代码与 `AGENTS.md`。
- 仪器操作前校验位域/代码范围；仅完整未停、无前置失败且有有效数据时 `test_finished(True, ...)`。
- `vmeter_mode=VMETer/CCLoad`：VMeter 须 `channel_on`；CCLoad 先关→设 -1 mA→开（禁 0 mA 开机）；`close_channel_after` 默认 `False`。

### PSRR（UI / J2120A / 会话）
- `measurement_method=mso64b_j2120a/audio_precision`；J2120A 激励键 `afg_amplitude_mvpp`；对数扫频用 `Start/End/Points` + `include_endpoints`/`ap_include_endpoints`（优先于旧频点列表）。
- AP 模式（`ap_connection_mode=local/vm_ssh`，默认 `vm_ssh` profile `testvm`）：必须先手动 Connect（成功后只读 `query_only` 同步实际 OUTPUT；禁用 Connect 前先移焦点防跳到 Project Path）→ 手动 OUTPUT ON（锁测量方式与输出参数）→ 扫频（不改 OUTPUT；Stop 仅发 `stop_sweep` 软取消，禁 `terminate()/disconnect()`；Disconnect 先关发生器）。
- SSH 持久会话必须 `python -c` 单行 Base64 bootstrap，禁 `python -` 保持 stdin 打开导致 Guest 永久等 EOF；快速截图经 `get_capture_widget()` 仅截 `result_container`。
- Recent Tests 上限 10（仅成功有频点结果深拷贝），历史图展示期间切模式/回填配置不得覆盖其坐标轴与限值。

### FT Calibration Check & Output Voltage Check
- **容器 `ft_calib_check_ui.py`**：嵌入 `GPADCTestUI(ft_only=True)`（独立 ConfigMemory `pmu_test/ft_calib_gpadc`，`ui_action_registry=None`防重注册）+ `FtCalibOvCheckUI`；容器按 `currentWidget()` 分发 AI/导出契约，经 `start_relay/stop_relay` 中继启停（`pmu_test_ui._connect_subpage_signals` 有专用分支）。
- **OV Check（`ft_calib_ov_check_ui.py` + `core/pmu_test/ft_calib_ov/`）**：
  - 芯片库落 `user_data/ft_calib_ov_chips/chip_library.json`（原子写，不进 ConfigMemory）；当前为单 rail 校准（`selected_rails` 单元素），行内编辑校验通过写回库、运行中禁编辑。
  - EFUSE 双链路（`EFuseScriptCaller` / I2C 直读；Mock 下 script 降级直读）；`signed` 与 `sign_bit` 互斥；`|err| ≤ tol` 判 PASS，EFUSE 读失败中止整轮，`finally` 按寄存器去重逆序恢复。
  - 测压支持页内私有 DMM 连接卡（`ft_calib_ov_dmm_card.py`，34461A 构造即连接必须异步 Worker）或 N6705C VMeter（禁 CCLoad）。
