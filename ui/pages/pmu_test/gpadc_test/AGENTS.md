# ui/pages/pmu_test/gpadc_test — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../../../AGENTS.md) 与 [ui/pages/pmu_test/AGENTS.md](../AGENTS.md)。本文件是 GPADC 子页、7 职责 Mixin 与核心测试流的唯一协作指引。

## 架构与业务边界

- **拆分布局**：`gpadc_test_ui.py` 为薄壳（信号/常量/日志/入口不变）；实现按职责落本目录 `toggle_switch.py`、`search_gif_renderer.py` 与 `mixins/`（`layout / execution / acquisition / plotting / recent_tests / export / config_ai`），方法名不变，跨 Mixin 经 `self` 互访。
- **执行边界**：七类测试统一由 `core/pmu_test/gpadc/gpadc_runner.py::GPADCTestRunner.run(kind, config)` + `GPADCAcquisition` 执行；`_start_test` 仅装配 runner、`TestWorker` 与弱引用 `_WorkerSignalRelay`，禁再把页面方法当业务入口（旧 `_run_*` 仅兼容转发）。

## 🔴 线程与硬件铁律

- **停止测试禁在 UI 线程 `thread.wait()`**：主线程阻塞会同时断供 UART 数据泵槽函数致界面死锁；`_stop_test` 只做 `request_stop() + quit()`，收尾交 `thread.finished`；Worker 内所有等待循环（含 `_next_uart_log_line`、稳温 sleep）须逐片查 `stop_check`。
- **Worker 线程禁直调基类 `set_system_status` / UI 日志**：跨线程改 QWidget 致 SIGABRT；页面已覆写 `set_system_status` 走 `system_status_requested` 信号，数据日志走 `_emit_worker_data_lines`（`worker.log` 信号），勿绕过。
- **扫压通道状态管理**：`force_voltage / linearity_traverse / temp_consistency / ft_calib_check / multi_ch_temp`（扫压通道）由 `GPADCTestRunner.run()` 统一快照电压/模式/开关，置 PS2Q 开输出并在 `finally` 恢复（单项失败不阻断其余恢复；1000CNT / high_low_temp 不处理）。
- **I2C 唯一获取口**：一律经 `_ensure_device_i2c()`（懒建并同步快照 `iic_speed`），禁直建 `I2CInterface()`。
- **高低温温箱异常恢复**：单温度点异常经 `TestWorker.wait_user_confirm`（信号 + `threading.Event` 可响应 Stop）弹重试/中止框，重试前重开温箱串口（`TemperatureStabilizer(max_read_failures=12)`）；可选 `current_monitor={enabled,channel}` 在 Worker 读流，异常不混入温箱重试。

## 算法、离群筛选与指标口径

- **处理流水线**：采样后先跑 `filter_mean_deviation`（离群筛选，`outlier_filter`）再跑 `ALGORITHM_REGISTRY`（`gpadc_analysis.py` 纯函数注册表，自动生成 UI 参数、必填 `principle`）；分组聚合算法声明 `length_divisor` 按 `Points × 除数` 扩原始采样。**FT 测试项禁用离群筛选与采样算法**（保 `raw↔volt` 配对）。
- **指标卡唯一计算口（`gpadc_analysis.py`）**：
  - `compute_force_voltage_metrics`：INL 拟合残差（低于 4×噪声底标黄）、Step NL、σ、ENOB（`fs=2^n_bits`，禁按 P-P/扫描范围）、GAIN/OFFSET 按 `ref_mode`（`none` 显 Slope/Intercept，`spec`/`batch_nominal`≥3 颗 DUT）；有效点 <3 全卡 N/A；X 轴优先 SMU 回读。
  - `compute_detailed_stats`：AVG 全量均值（5% 截尾进 tooltip）、STD `ddof=1`、noise-free、Raw MIN/MAX + Outliers；`metrics_options` 随配置持久化。
- **日志格式**：浮点 ≤2 位小数（**例外：Voltage 列与扫压表头 3 位**）；表格经 `format_log_table` 右对齐并带 `[DATA]`/`[MEAS]` 标签（FT 校准确认用 `[MEAS]`，勿改回 `[CHECK]`）；轨码 0/65535 偏离批均值 ≥100 用 `LOG_MARK_START/END` 标红粗。

## 专项子测试约束

- **`linearity_traverse`（仅 IIC）**：N/P Link 对角 vs 独立矩阵；Shared `Auto Best` 仅 Link 生效（`coarse_fine` 默认 / `unimodal`，finalists 加强复测与并列 ambiguous 标注）；只画 Error 多曲线、不入 Recent，`finally` 按 P→N 恢复原值。
- **Auto Best GIF 导出**：按 `evaluated_values` 经 `build_linearity_auto_search_timeline` 回放（禁按排序 groups）；`search_gif_renderer.py` 离屏双面板不改当前图；`gpadc_gif.encode_search_gif_frames` 后台原子写（需 `PIL.GifImagePlugin`），导出中禁新测试。
- **`TEST_MULTI_CH_TEMP`（`gpadc_multi_temp.py` + `gpadc_multi_temp_panel.py`）**：纯回调注入 runner，禁在函数内直触仪器；通道切换用 YAML 命令文本（`parse_iic_command_text`）；`pre_config.restore_after` 在 `finally` 恢复原值 + 温箱回 25°C；配置存取 `user_data/gpadc_configs/`；编辑框用 `dialog.qss` 的 `#cfgSection`（禁直调 `setStyleSheet`）。
- **`TEST_FT_CALIB_CHECK`（`gpadc_ft_check.py`）**：`divider_ratio` 还原 DUT 电压至源域比对；`parse_raw_lsb_value` 求值 `base±offset` 不覆盖输入原文；独立 `_ft_cards` 与传输+误差子图（Recent 仅 Load 不 Compare）。

## 绘图、悬浮、Recent 与一键截图

- **子图与导出**：单次曲线 Min-Max 偏差画在 X 轴联动 3:1 下方子图（`ImageExporter` **只指定 width** 防裁剪）；1000CNT 以 AVG 为中心画逐样本分布（±1 STD，指标卡附十六进制）。
- **逐点悬浮禁用 `QToolTip`**：用自控 `_fv_preview_label`（`Qt.ToolTip` 标志，移动跟随、Leave/清理隐藏），兼容 force_voltage 与 1000CNT 双模式。
- **Recent Tests**：会话内 `_recent_test_records`（自动命名 `芯片_通道_CASE_序号`，`id % 8` 稳定配色）；列表选中用 `selectedItems()` 禁 `currentItem()`，重建时保留勾选与选中态；Curve View 与图表右键菜单双向同步。
- **一键截图 `get_capture_pixmap()`**：纵向合成 `metrics_row`（须 `WA_StyledBackground` + `#metricsRow` transparent 防灰底）+ `chart_panel`，不含 TEST LOG 与 Recent 栏。
