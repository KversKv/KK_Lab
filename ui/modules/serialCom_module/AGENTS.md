# ui/modules/serialCom_module — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../../AGENTS.md) 与 [ui/modules/AGENTS.md](../AGENTS.md)。本文件是 SerialCom（KK Serial Console）全部行为契约与铁律的**唯一事实源**。

## 模块定位与文件地图

- 独立入口：`python -m ui.modules.serialCom_module.serialCom_module_frame`（内嵌=暗色，独立/冻结=Apple 浅色）；对外仅 `SerialComMixin` + `complete_serialComWidget()`，`SerialSession/SerialSessionManager` 真身在 `core/serial_io/`（`__init__` 再导出兼容）。

| 文件/目录 | 职责 |
|---|---|
| `serialCom_module_frame.py` | 装配薄壳（8 Mixin + demo，不放业务逻辑） |
| `serial_style.py` | 叶子：样式切换/导出、SVG 目录、`MODE_*`、`add_serial_port_item()` |
| `mixins/` | connection / toolbar / log_panel / filter_save / send / chart / script / persistence |
| `serial_log_panel.py` | **三端统一日志组件 `SerialLogPanel`**（主面板 / 额外内嵌 / 独立浮窗） |
| `independent_window.py` | `_IndependentSerialWindow` 独立串口浮窗 |
| `serial_hotplug.py` / `serial_diag_log.py` / `file_dialog_memory.py` | 热插拔单例 / 后台诊断日志 / 文件对话框目录记忆 |
| `controls/` / `dialogs/` / `widgets.py` | `send_area.py`、`save_controller.py`、自定义控件与对话框 |
| `serial_chart_*.py` | RX 可视化（model / parser / controller / dialog） |

## 架构与导入铁律

- **导入单向**：`serial_style` ← widgets / serial_log_panel / mixins / dialogs / controls ← frame；mixin 引用对话框/控件/浮窗一律**方法内懒导入**，dialogs 禁模块级 import frame/mixins；新增懒加载子模块同步 `spec/*` hiddenimports。
- **禁 `import serial`**：IO 全部走 `core/serial_io/`，配置打开走 `serial_backend.open_serial_from_config()`，脚本走 `core.serial_script`。
- **样式切换**：优先级 `KK_SERIALCOM_STYLE` > 运行入口文件名（`_is_serialcom_frame_main()`，勿改回 `__name__`）> 默认 dark；两套样式须同时导出 `_SERIALCOM_STYLE_EXPORTS` 白名单符号。
- **读线程生命周期**：三处装配统一走 `core.serial_io.read_worker.start_serial_read()/stop_serial_read()`；`wait()` 超时禁止丢引用或主线程 close 句柄；`close_serial()` 先停读线程再 `cleanup_all()`。

## 三端同步与核心不变量

- **日志逻辑唯一入口 = `SerialLogPanel`**：主/额外/浮窗仅经构造参数与钩子注入差异，禁另起平行实现。
  - ASCII/HEX 切段走 `ascii_display_text()` + `split_ascii_hex_segments()`（二进制间无换行可打印字节并入 HEX 防劈帧；`Show Raw HEX` 仅渲染层隐藏 `[RX(HEX)]`，不影响 HEX 模式）。
  - 空格对齐经 `preserve_html_spaces()` 在高亮匹配**之后**转 `&nbsp;`；`clear_logs()` 保留已应用 Filter（仅隐藏 Filter 行才重置）。
  - Display 设置（字体/字号/换行/缓冲行数/自动滚动）走 `_sc_apply_display_settings()` 三端同步并持久化，改字体/换行只走组件方法。
- **多面板控制与发送归属**：
  - 顶部 Connect/Pause/Stop 跟随 `_sc_active_log_panel_index`，按钮状态唯一由 `_sc_sync_top_control_state()` 驱动（未连接禁用 Pause/Stop；Pause/Stop 互斥，后点生效）。
  - 主面板发送/脚本固定走 `_sc_primary_send()`（禁走 `serial_send()`/manager active，防错板发送）；额外面板 `session_id = f"extra_{uid}"`（禁索引/端口拼接），连接前先 remove 旧 session。
  - 端口下拉连接态保持可选（切换触发完整断开重连）；端口匹配一律 `_sc_port_name_of(...) ==` 精确比对（禁 `startswith`/`in`）；`databit` 一律 `int`。
  - 侧栏焦点切换前先将控件值冲回旧绑定目标；移除面板统一走 `_sc_remove_specific_panel()` 同步 `_sc_sidebar_bound_index`（禁裸 pop）；baud 可编辑切换唯一入口 `_sc_set_baud_editable()`（重绑新 `lineEdit` 信号）。
- **Clear All / Save / 持久化**：
  - `_sc_clear_all_btn` 仅在已连接串口数 ≥ 2 时显示，唯一由 `_sc_sync_clear_all_btn_state()` 驱动；清空浮窗走公开 `clear_logs()`。
  - 三端 Save 状态各自独立（统一走 `SerialSaveController` + `raw_appended`）；移除面板 / `close_serial` / 浮窗 `closeEvent` 必须先停 Save 再清理。
  - 持久化（`extra_panels` / `independent_windows` / `display_*` / `filter_history` / `send_history` / `primary_panel_title`）**只恢复布局不自动回连**（`auto_connect=False`）；增删键须同步采集/恢复/重置。
- **独立浮窗同步边界**：
  - 共享项：发送区（`controls/send_area.py`，各端独立 50 条 MRU）、`SerialSaveController`、`serial_menu_style()`、热插拔/端口切换重连、`always_on_top`（Windows 用 `SetWindowPos` 防闪烁，禁位取反清掉关闭钮）。
  - 明确精简项（不要求同步）：Quick Commands / Scripts / Chart / Auto-Baud / NTP / 全局焦点路由 / 自动与临时保存。
  - Panel Settings RX/TX 仅放面板级项（`Auto Flush`/`System Log` 主面板专属，`Show Raw HEX` 全局共享）。

## 局部坑点与收尾义务

- **热插拔**：共享 `SerialPortHotplugMonitor` 单例（禁各页自建线程）；下拉填充统一 `add_serial_port_item()`（DisplayRole=端口号，UserRole=完整描述，弹层宽按 `itemData` 算上限 720px）；端口拔出自动断开三类连接并记 `[WARN]`。
- **Auto-Baud 重扫垃圾**：`_sc_on_auto_baud_thread_cleanup` 重启读线程前必须 `reset_input_buffer()`，禁在显示层过滤全 00 段（@see 03§46）。
- **Auto-scroll 冻结与防闪烁**：append 期间置 `appending` 守卫 + auto-scroll 关时以首可见行 `QTextCursor` 锚补偿位移 + 经 `_sync_doc_block_cap()` 临时扩至 `4×max_lines` 防裁行挤出视口；`_on_user_scroll` 须校验真实用户输入事件。Filter 增量 append / Before-After 周期刷新禁套 `setUpdatesEnabled(False/True)`；替换 `QTextDocument` 须继承 `defaultFont`。
- **诊断日志与对话框**：`serial_diag_log.py` 仅记 `record_system()` 与 logger WARNING+，**禁写 RX/TX 数据行**；文件对话框统一走 `file_dialog_memory.py`；输入槽弹模态框经 `QTimer.singleShot(0, self, bound_method)` 投递（@see 03§48）。
- **Update Log 义务**：用户可见功能或修复收尾必须同步 [dialogs/settings_dialog.py](./dialogs/settings_dialog.py) 的 `_UPDATE_LOG_ENTRIES`（EN/ZH 一一对应，新日期置前）。
- 本地历史文档：`serialCom_module_frame.md`（行号与 session 归属已过时，以本文件为准）、`chartVisualization.md`。
