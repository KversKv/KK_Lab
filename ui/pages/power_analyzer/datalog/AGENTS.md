# ui/pages/power_analyzer/datalog — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../../../AGENTS.md) 与 [ui/pages/power_analyzer/AGENTS.md](../AGENTS.md)。本文件是 Datalog 子包、设置对话框与帮助引导的唯一协作指引。

## 架构与入口

- **拆分结构**：`datalog_ui.py` 主壳 + 9 个视图 Mixin（`view_connection / layout / channel_config / plot / recording / markers / labels / time_offset / import_export`）+ `helpers / widgets / workers / standalone`；上层 `power_analyzer_datalog_ui.py` 仅为兼容 shim。
- **独立运行入口**：`_StandaloneDatalogWindow`（`standalone.py`，Win32 `nativeEvent` 无边框 + `_StandaloneTitleBar`），`__main__` 勿直接实例化 `N6705CDatalogUI`。
- **布局骨架**：`left_rail` 单图标栏 + `left_panel_host`（`settings_panel` / `instrument_panel` 互斥单开，统一走 `_show_left_panel(which)`）+ `center_col_layout`（chart+meas 与 Channel Config 强制同宽，禁挂回 `main_area`）+ 右侧通高 `label_card` + `bottom_bar`。
- **视觉色域**：Datalog 画布与专属弹窗保留 `#020817` 深海蓝，禁批量去蓝；`N6705CDatalogUI` 及纯 `QWidget` 自建标题栏必须保留 `setAttribute(Qt.WA_StyledBackground, True)`。

## 采集、AI 摘要与对外钩子

- **Datalog 双路径**：N6705C 走原生 DLOG；IT2705 走 **ELOG 外部记录仪**（`configure/start/fetch_elog_records/stop_elog`），不伪造 `.dlog`；混合连接并行采集。通道数据键前缀随槽位形态（A 单机无前缀，B 单机/双机带前缀），一律经 `_parse_ch_label` / `_unit_prefix_for_ch` 反推，禁硬编码 `""`/`"B"`。
- **IT2705 ELOG 采样三律**（`workers.py`）：① 同通道 V/I 同记录共用时间轴；② 单批 `fetch_elog_records` 失败仅跳过记日志，禁上抛终止录制；③ ≥600s 长超时仅对有 `read_mmem_data` 的原生 DLOG 单元生效，ELOG 保持默认 10s。
- **AI 波形与 Stage Resample 分工**：
  - 所有 AI 波形入口统一经 `_ai_waveform_data()` 取**有效时间**（raw + 时差）；合并 CSV 导入恢复时差后须同步扣减通道与锚定标签时间防双重偏移。
  - 右下角 Preview 仅后台调 `build_waveform_digest()` 绘制可见通道段（禁跑 Stage Resample 或二次单位换算）；Stage Resample 仅服务导出（`core/n6705c/datalog_resample.py`，参数存 `datalog_settings.json.stage_resample`），二者共享线程互斥不共享算法。
- **对外钩子**：
  - `get_capture_pixmap()`：纵向合成 `chart_frame + measurement_card + channel_config_outer`（gap 6，目标 QPixmap 须同步 `grab()` 的 DPR 并用逻辑坐标绘制）。
  - `get_waveform_summary_pixmap()`：与 AI 摘要统一经 `detect_event_result()` 消费 `AISettings`（默认 `pelt`），禁在 UI 或 `datalog_settings.json` 另存算法参数副本。
  - `set_labels_panel_visible(visible)` / `is_labels_panel_visible()` / `labels_panel_toggled(bool)`：供三处标题栏（Standalone / Suite / MainWindow）接入；显隐门禁一律用 `not widget.isHidden()`，**禁用 `isVisible()`**（QStackedWidget 切页祖先隐藏会误判）。
- **设置 / 帮助 / 更新日志同步义务**：
  - 设置对话框 [power_analyzer_settings_dialog.py](../power_analyzer_settings_dialog.py)（7 标签，配置落 `user_data/n6705c/datalog_settings.json`）禁 import 主页面，EN/ZH 开关用本包 `widgets.py::MiniSlideToggle`（禁导入 `SerialComMixin` 污染独立打包）。
  - **新增/改动 Datalog 功能必须同步**：① [helps/datalog.html](../../../../helps/datalog.html) 与 `_start_guide_tour` 引导步骤；② 设置对话框 `_UPDATE_LOG_ENTRIES`（EN/ZH 1:1，新日期置前）。

## 局部坑点

- **连接管理三律 + Pending 签名**：连接/断连/刷新收尾统一走 `_after_slot_states_synced`（签名必须包含 `_pending_connects`，否则 `session_connected` 抢跑后去重跳过导致卡片卡死 `Connecting...`）；`_find_next_free_slot` 跳过 pending；单独监听 `connection_failed` 恢复按钮态。
- **Mixin 虚函数遮蔽**：`N6705CDatalogUI` 以 `QWidget` 居首，Mixin 的 `eventFilter` 会被遮蔽（@see 03§44），已在类首显式绑定 `PlotViewMixin.eventFilter`（内部禁 `super().eventFilter`）。
- **通道门禁禁判 `isEnabled()`**：录制遮罩会临时禁用父卡片导致子控件 `isEnabled()==False` 清空可见集；一律用 `view_recording.py::_cb_supported`（`WA_ForceDisabled`）。
- **图表交互与坐标**：横轴 `_update_x_limits()` 必设 `maxXRange`；左轴隐藏、band 均分（`_compute_band_edges`）、8 格纵网格随 `_on_range_changed` 重定位、零线经 `_update_band_zero_lines()` 维护。右键菜单唯一入口为 `sigMouseClicked → _on_chart_clicked`（禁在 press/InfiniteLine 另弹双菜单）；`SignalProxy` 延迟导致十字线残留，`_on_mouse_moved` 须用 `QCursor.pos()` 复核光标在控件内。
- **MEASUREMENT 与 Channel Config 布局**：结果表左上角经 `_apply_meas_corner_title` 画标题（`setHorizontalHeaderLabels` 后重调），高度唯一走 `_apply_meas_table_height`；`_instruments_tab` 禁设固定 `minHeight` 且 Active 末尾保留 `addStretch()`；行内输入框设纵向 `Expanding`，末单元格用 `OUT_FRAME_LAST_STYLE`；固定高输入框样式须含完整 `padding/border/font`；rail 图标 `zoom ≤ 1.15`。
- **窗口几何 / 气泡 / IP 归一化**：`_clamped_window_geometry` 仅超屏截断禁按 margin 压尺寸；`GuideTourOverlay` 文本高用 `QFontMetrics.boundingRect` 显式计算（禁信 `adjustSize()`），高亮坐标经 `mapToGlobal` 中转；`_InstrumentEditDialog._on_save` 须先归一化 IP 剥离已有 `TCPIP0::` 包裹。
- 波形解析与单位事实源在 `instruments/power/keysight/n6705c_datalog_process.py`，禁在 UI 重复实现。
