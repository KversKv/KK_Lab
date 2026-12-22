# ui/modules/ — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../AGENTS.md) 硬红线。仅存放可复用 UI 模块 / 连接 Mixin 的局部知识。

## 加载指针（AI 按需拉取）

- **新增 UI 页面如何使用 Mixin** → @see [docs/ai/06_PAGE_GUIDE.md](../../docs/ai/06_PAGE_GUIDE.md)
- **Qt / UI 通用规范** → @see [docs/ai/01_CONVENTIONS.md §6](../../docs/ai/01_CONVENTIONS.md)
- **跨模块坑** → @see [docs/ai/03_GOTCHAS.md](../../docs/ai/03_GOTCHAS.md)

## 本模块职责与边界

- **职责**：可复用 UI 组件与"搜索 + 连接 / 断开 + 状态指示"连接区域 Mixin、执行日志区、串口 / I2C 等通用面板。
- **上游**：`ui/pages/` 各功能页多继承混入。
- **下游**：`instruments/factory.py`（创建仪器）、`ui/styles/`（样式常量）、`resources/`（SVG 图标）。
- **铁律**：Mixin 本身**不直接**做阻塞 IO；搜索 / 连接走 `QThread + QObject` 后台 Worker。

## 接口契约（对外不可破坏）

- 连接 Mixin 统一提供：`_build_<instrument>_frame()` 返回 QWidget；内部维护仪器实例并暴露给页面。
- **ChamberConnectionMixin 连接态 = 推送 + 拉取双通道**：`init_chamber_connection` 末尾自动从 manager 补拉一次已有 chamber 会话（页面懒创建会错过 `session_connected` 广播），`build_chamber_connection_widgets` 末尾据拉取结果刷连接态 UI；公开 `sync_chamber_from_manager()`（对齐 `sync_n6705c_from_top` 语义，变化才 emit `chamber_connection_changed`），页面构造尾部 / 容器 `_sync_from_top` 应级联调用。
- 仪器实例必须通过 `instruments.factory.create_*` 获取，禁止直接 `new` 驱动类。
- 必须支持 `DEBUG_MOCK` 分支，使用 `instruments.mock.mock_instruments.MockXxx`。
- `ExecutionLogsFrame` 必须经工厂方法 `ExecutionLogsFrame.wrap_with(...)` 装配，禁止手写 `QSplitter` 样板。

## 局部约定

- **文件布局**：通用连接 Mixin 为 `*_module_frame.py`；串口模块在 `serialCom_module/` 子包；I2C 模块在 `IIC_Module/` 子包。
- **serialCom_module 拆分布局**：`serialCom_module_frame.py` 仅为装配薄壳（8 Mixin + `complete_serialComWidget` + demo）；样式常量/SVG 目录/`MODE_*`/`add_serial_port_item()` 统一在叶子模块 `serial_style.py`（其 `__main__` 判定改测入口脚本文件名，勿改回 `__name__` 判断）；对话框在 `dialogs/`、自定义控件在 `controls/`、独立浮窗在 `independent_window.py`、持久化在 `mixins/persistence_mixin.py`。**导入方向单向**：serial_style ← widgets/serial_log_panel/mixins/dialogs/controls ← frame；mixin 引用对话框/控件/浮窗一律方法内懒导入（对话框禁模块级 import frame/mixins）；新增懒加载子模块须同步 `spec/*` hiddenimports。**串口 IO 已下沉 `core/serial_io/`**（serial_backend 端口枚举/open_serial/参数映射 + serial_session(+manager) 会话管理）：serialCom_module 内禁止 `import serial`，一律 `from core.serial_io.serial_backend import ...`；`SerialSession/SerialSessionManager` 经本包 `__init__` 再导出兼容。
- **连接 Mixin 的仪器搜索走 core**：示波器 / 53230A 频率计的 VISA 扫描统一用 `core.instruments.visa_scan.VisaIdnScanWorker`（关键词常量在本文件 `_SCOPE_IDN_KEYWORDS` / `_COUNTER_IDN_KEYWORDS`），UI 禁止 `import pyvisa`；串口搜索统一用 `core.serial_io.serial_backend.list_serial_ports()`（温箱 / MCU IO / main_window AI 枚举同）。
- **串口热插拔**：`serialCom_module/serial_hotplug.py` 提供 `SerialPortHotplugMonitor` **模块级单例**（Windows `WM_DEVICECHANGE` 原生事件 + 600ms 去抖 + 后台 QThread 重扫，端口集合变化才广播 `ports_changed(list)`）。`SerialComMixin` 完整模式在 `complete_serialComWidget()` 尾部经 `_sc_start_port_hotplug()` 接入（`DEBUG_MOCK` 下不启用）；多页面共享同一单例，禁止各页面自建监控线程。串口下拉项填充统一走 `serial_style.add_serial_port_item()`（frame 有再导出；DisplayRole=端口号如 `COM3`，完整 `"{device} - {description}"` 存 `UserRole`+`ToolTipRole`，收起态只显示端口号；下拉委托渲染完整文本，且 `SerialDarkComboBox.showPopup()` 按 `itemData(i) or itemText(i)` 取弹层宽、上限 720px，**禁止**改回只按 `itemText` 取宽），热插拔回调据此静默重建 `_sc_port_combo` 并保留当前选择；端口增删不写日志（避免污染串口日志结构）；已连接端口被移除时经 `_sc_auto_disconnect_removed_port` 自动 Disconnect 三类连接（主面板 `_sc_do_disconnect` / 额外面板 `_sc_extra_panel_do_disconnect` / 独立浮窗 `disconnect_on_port_removed`），断开处各写一条 `[WARN]`。
- **样式**：复用 [ui/styles/](../styles/) 常量；通用图标优先用 `resources/modules/SVG_Common/` 下 SVG，不新增位图。
- **N6705C inline row**：下拉框限宽后行尾必须 `addStretch(1)`，确保 A/B、状态、搜索与连接按钮紧凑左对齐，剩余空间不得分配给标签。
- **日志区**：使用 `ExecutionLogsFrame.wrap_with(main_content, show_progress=..., stretch=(4, 1))`；禁止直接 `layout.addWidget(self.execution_logs)`，禁止 `setMaximumHeight`；含 Tab 的表格日志按等宽字体并保留连续空白渲染。**行内红粗标记**：页面用 `LOG_MARK_START/END`（`\x01/\x02`）包裹异常值，`_format_html` 渲染为红粗体（须在 `&nbsp;` 转换后注入）；复制/导出经 `strip_log_marks` 剥离保纯文本干净。
- **控件高度**：可复用控件（如 DarkComboBox）用自身 QSS ID 选择器钉死高度，不依赖父页面。
- **McuPwrResetConfigMixin 的 Status 行**：仅保留 GPIO 下拉 + “唤醒电平” High/Low 切换（`PolarityToggle(options=_STATUS_WAKE_LEVEL_OPTIONS)`），不再有 Pulse/Level 模式；`status_mode`/`mcu_status_toggle` 已移除。唤醒=`mcu_io.out(pin, active)`，睡眠=`mcu_io.out(pin, 1-active)`（`active = 1 if status_polarity == "rising"(High) else 0`）。`mcu_set_status(active=True/False)` 即按此映射输出电平。`status_polarity` 键仍复用 `rising/falling`（High=rising、Low=falling）以兼容页面读取。Ctrl 行仍保留 Pulse/Level `ModeToggle`。
- **MCU 家族共享会话**：`McuIoConnectionMixin`（含 `McuPwrResetConfigMixin`）与 `Ch9114GpioMixin` 接入 `InstrumentManager` 后，CH9114F 与 YD-RP2040 均走共享会话：CH9114F=`ch9114f:default`、YD-RP2040=`mcu_io:default`（`_mcu_io_target_session_id()` 按当前类型解析，`_is_mcu_io_family_session()` 判断家族联动）。搜索/连接/断开统一走 `manager.scan_async/connect_async/disconnect_async`；manager 为 None 时 Mixin 回退本地 worker 路径。断开时用 `_resolve_mcu_io_session_id()`（类型切换后按已持实例反查），防漏断旧会话。
- **SerialCom 多面板控制跟随**：顶部 Connect/Pause/Stop 按 `_sc_active_log_panel_index` 分发到聚焦面板（Refresh 保持全局端口扫描）；焦点切换 / 面板连接变化统一经 `_sc_sync_top_control_state()` 回同步按钮文本/图标/勾选，新增面板控制入口必须调用它。额外面板 `paused=True` 时在 `_sc_extra_panel_on_data` 入口丢数据（与主面板语义一致）。**未连接时 Pause/Stop 强制 `setEnabled(False)`**，使能唯一由 `_sc_sync_top_control_state()` 按聚焦面板连接态驱动（启动 / 连接 / 断开 / 焦点切换均须过此方法）。**Pause/Stop 互斥（后点生效）**：`_sc_on_pause(True)` 释放 `stopped`、`_sc_on_stop(True)` 释放 `paused`+`set_display_paused(False)`（主/额外面板同一语义），禁止两者同时勾选。**侧栏 Port 下拉连接态保持可选**：切换端口由 `_sc_on_port_switch_requested()`（legacy `serial_combo` 路径为 `_on_serial_port_switch_requested()`）走完整断开+重连，禁止再对 `_sc_port_combo`/`serial_combo` 做连接态 `setEnabled(False)`；config 的 `databit` 一律 int（侧栏写回曾用 `currentText()` 字符串导致 bytesize 报错，消费端须 `int()` 防御）。**侧栏真值保鲜**：`_sc_sidebar_load_focus()` 焦点切换前先把控件值冲回旧绑定目标；`_sc_remove_specific_panel()` 必须维护 `_sc_sidebar_bound_index`（被移除置 None 禁回写、其后前移）并在焦点回退主面板时显式 `_sc_sidebar_load_focus(force_primary=True)`，否则主面板 Port 会被空真值清空（`-` 按钮统一走 `_sc_remove_specific_panel`，禁另写裸 pop）。**主面板改名**：标题真值 = `_sc_primary_panel_title`（`ui.primary_panel_title` 持久化，采集/恢复/重置三端同步），右键 Settings 走 `_PanelSettingsDialog(name_only=True)` 仅改名，串口参数入口仍在侧栏不重复。主面板右键（日志区+本体）与额外面板同语义：Connect/Disconnect + Settings（无 Remove），本体菜单统一走 `_sc_panel_body_context_menu(fill, global_pos)`。
- **SerialCom Clear All 按钮**：工具栏 Chart 左侧 `_sc_clear_all_btn`（trash.svg 28×28，同 +/- 按钮风格），`_sc_clear_all_logs()` 一键清空主面板+额外内嵌面板+独立浮窗（浮窗走公开 `clear_logs()`，禁直接碰 `_panel`）；**仅多串口同时连接（`_sc_connected_serial_count() >= 2`）时可见**，可见性唯一由 `_sc_sync_clear_all_btn_state()` 驱动：主/额外面板经 `_sc_sync_top_control_state()` 尾部级联，浮窗经 `_IndependentSerialWindow.connection_changed` 信号（connect/disconnect 成功均须 emit），面板增删 / 浮窗打开与 destroyed（`_sc_on_independent_window_destroyed`）/ 持久化恢复也须调用。
- **SerialCom 多开串口记忆**：持久化 JSON 含 `extra_panels`（内嵌面板 config）与 `independent_windows`（浮窗 config+`geometry`）；重开时 `_sc_apply_persisted_state` 尾部调 `_sc_restore_persisted_panels()` 恢复布局/几何，**只恢复布局不自动回连**（历史 `connected` 键读取后丢弃，`auto_connect` 强制置 False，恢复后面板/浮窗均保持未连接）。改面板 config 结构须同步采集（`_sc_collect_persisted_state`）与恢复（`log_panel_mixin`）两端。侧栏勾选/选中态（show_time/show_send/line_by_line/line_ending/sidebar_visible）与主面板组件 `show_timestamp` 在 `_sc_apply_persisted_state` 尾部统一回放，新增持久化键须同端补齐。
- **SerialCom 发送归属**：主面板发送与脚本执行固定走 `_sc_primary_send()`（primary 会话或主连接），**禁止**用 `serial_send()`/manager active 分发（聚焦主面板但 primary session 不存在时 active 会漂移到额外面板造成错板发送）；`_sc_on_primary_panel_clicked` 在 `set_active_session` 失败时须 `manager.clear_active_session()`。额外面板 `session_id` = `extra_{panel["uid"]}`（uid 建面板时生成），禁用列表索引/端口拼接（索引前移撞车）；`_sc_extra_panel_connect` 开头必须先 remove 旧 session 再建。**发送框默认显示最新历史**，发送后保留刚发送内容，便于重复发送。
- **SerialCom baud 可编辑态**：切换唯一入口 `_sc_set_baud_editable()`（`setEditable` 会销毁重建 `lineEdit`，`editingFinished` 须按新对象重绑）；端口恢复匹配（`_sc_try_restore_last_port`/hotplug）一律 `_sc_port_name_of(...) ==` 精确比较，禁 `startswith`/`in`（COM3 会误配 COM30）。读线程 `SerialReadWorker` 结束（含异常）发 `finished`：三处读线程装配（主/额外/浮窗）必须 `worker.finished.connect(thread.quit)` + `thread.finished.connect(worker.deleteLater)`，主面板再经 `_on_serial_read_thread_finished` 复位引用保证可重建。`_sc_do_disconnect` 统一停脚本、清 `_sc_rx_line_buf`/flush timer。
- **SerialCom Auto-Baud 重扫垃圾隔离**：重扫在活连接上切候选波特率，驱动会积压错误波特率下的帧错误垃圾（多为 0x00）；`_sc_on_auto_baud_thread_cleanup` 重启读线程前必须 `reset_input_buffer()`，否则日志出现大段假 `[RX(HEX)] 00`（03§46）。禁止在显示层过滤全 00 段（违反保留原始 HEX 契约）。
- **SerialCom 日志面板统一组件 `serial_log_panel.py:SerialLogPanel`**：主面板 / 额外内嵌面板 / 独立浮窗三处共用同一实现（工具栏/过滤/append/着色/批量刷新/auto-scroll/状态栏），差异仅经构造参数（`filter_mode=full|simple`、`status_bar=primary|basic|rxtx`、`show_save_button` 等）与钩子（`entry_renderer`/`ntp_timestamp_provider`/`raw_appended`/`export_fast_path`/`save_toggled`/`clicked`）注入。**ASCII 显示统一走组件模块级 `ascii_display_text()` + `split_ascii_hex_segments()`**：可打印文本按行 `[RX]`，二进制段（非法 UTF-8/控制字符，如芯片握手帧）独立成行 `[RX(HEX)] BE 19 ...`（大写空格分隔），夹在二进制间且不含换行的可打印空洞（帧内 `0x50='P'` 等）须整体并入 HEX 段防劈帧，禁止改回丢弃不可打印字符或行内 `\xHH` 转义；主面板 HEX 段输出前先刷行缓冲保时序，二进制不进缓冲、不等 Auto Flush。**Show Raw HEX 开关**（侧栏 RX Config，真值 `_sc_show_raw_hex`，`ui.show_raw_hex` 持久化，默认开）：关闭时二进制段不显示 [RX(HEX)]（渲染层丢弃，主/额外/浮窗三处跟随，浮窗走公开 `set_show_raw_hex()`；新建面板/浮窗须继承当前值），HEX Format 模式不受影响。主面板经 `_build_sc_log_area`、额外面板经 `_build_extra_log_panel`（dict facade 别名组件属性）装配；**改日志/滚动/过滤逻辑只动组件一处，禁止在 Mixin/浮窗另起平行实现**。**对齐空格渲染**：`QTextEdit.append` 会折叠连续空格/丢行首空格，显示 HTML 统一在 `render_entry()` 出口经 `preserve_html_spaces()` 转 `&nbsp;`（高亮匹配之后），保留固件 `%4u/%9u` 对齐；raw/落盘文本不受影响，禁止在 append_log 入口提前转义（会破坏含空格关键词高亮）。
- **SerialCom 三处容器均带 Save 按钮，保存状态各自独立**：主面板 = Mixin 单份 `_sc_save_handle/_path`（`filter_save_mixin._sc_on_save_toggle`）；额外面板 = dict 内 `save_handle/save_path/save_keep_timestamp`（`_sc_extra_panel_on_save_toggle/_start_save/_stop_save/_write_save`）；独立浮窗 = `_IndependentSerialWindow` 自管（`_on_save_toggle/_start_save/_stop_save/_write_save_line`）。写入统一走组件 `raw_appended` 钩子；移除面板（`_sc_on_remove_log_panel`/`_sc_remove_specific_panel`）、`close_serial()`、浮窗 `closeEvent` 必须先 stop save 再清理。
- **SerialCom auto-scroll 冻结坑**：`QTextEdit` 贴底时 append 会被 Qt 自动钉底并触发 `valueChanged(max)`，"回底自动恢复"检测会误杀刚关闭的 auto-scroll（按钮关不掉=失效）。组件内统一防护：append 期间置 `appending` 守卫（滚动检测直接 return），且 auto-scroll 关闭时 append 后先 `setValue(prev_value)`；达到 `maximumBlockCount` 后顶部裁行会使同数值对应不同内容，须再以首可见行 `QTextCursor` 为锚，按 `cursorRect` 位移补偿，禁止只恢复滚动条数值。**auto-scroll 切换仅限真实用户输入**：append/裁行/延迟布局的 `valueChanged` 会在 `appending` 守卫之外异步到达，"回底自动恢复"曾因此误开；`_on_user_scroll` 须以 `isSliderDown()` / 按住左键 / viewport+滚动条 eventFilter 记录的近期 Wheel/KeyPress/MousePress 时间戳判定用户驱动，禁止只凭 value 位置切换。**翻阅期间冻结视图**：auto-scroll 关闭时顶部裁行会把用户正在读的内容挤出缓冲区、滚动条到顶后视图被迫前移（貌似仍在自动滚动），故 `_sync_doc_block_cap()` 在 auto-scroll 关闭时把 `maximumBlockCount` 提到 `max_lines*4` 暂停裁行、恢复时回到 `max_lines`；append/按钮/set_auto_scroll/set_max_lines/用户滚动切换均须过此方法，禁止直接写死 `setMaximumBlockCount(max_lines)`。

- **SerialCom Filter 视图切换**：替换 `QTextDocument` 必须继承原 `defaultFont`；取消过滤时，非 auto-scroll 视图按首可见行锚恢复，禁止只恢复滚动条数值。Before/After 输入宽度按 `sizeHint()` 自洽，回车直接应用过滤，主面板值经 `ui.filter_before/filter_after` 持久化。

- **SerialCom 更新日志**：用户可见功能或修复收尾必须同步 `dialogs/settings_dialog.py` 的 `_UPDATE_LOG_ENTRIES`，英文/中文条目一一对应，新日期置前。

## 局部坑点

> 详细背景见 [docs/ai/03_GOTCHAS.md](../../docs/ai/03_GOTCHAS.md)。

- **§22 直接运行入口**：凡带 `if __name__ == "__main__":` Demo 块、且顶部 `from ui.* / instruments.*` 导入的文件，必须在**最顶部**注入项目根 `sys.path`，否则 `python ui\modules\xxx.py` 会 `ModuleNotFoundError: No module named 'ui'`。参考 [keysight_53230a_module_frame.py](./keysight_53230a_module_frame.py) 前 13 行。
- **§6.4 ExecutionLogsFrame**：必须与主内容一起放入 `QSplitter(Qt.Vertical)`，手柄用隐式样式；统一走 `wrap_with` 工厂，禁止绕过。
- **§24 高度级联**：嵌入页面时，父页面 QSS 的裸 `QComboBox { min-height }` 会穿透进模块内部；模块自身控件须用 ID 选择器自洽（见 §24.1）。
- **§23 SVG 渲染**：模块内 SVG 图标禁止 `setDevicePixelRatio`，直接用逻辑大小渲染。
- **§5 VISA 地址**：搜索按钮扫描 → 下拉框选择 → 传给 `factory.create_*`，禁止硬编码地址；扫描前预填项统一经 `core.instruments.address_presets.get_address_preset` 读 `resources/instrument_addresses.json`（缺失为空串，禁在 UI 写字面地址）。
- **连接按钮 enable 状态必须成对恢复**：manager 异步路径在 `connect_async` 前 `setEnabled(False)` 后，所有状态同步出口（`sync_*_from_top` / `*_top_changed` / `connection_failed` 处理器）都必须 `setEnabled(True)`；否则按钮停在 disabled，`_xxx_disconnect_style` 里的 `QPushButton:disabled` 规则生效，Disconnect 红底被灰底覆盖（示波器在 module_test 页曾因此不变红，N6705C 因有 `_on_mixin_manager_connected` 恢复而正常）。
- **manager 断开失败也要恢复按钮**：`disconnect_async` 失败时 manager 发 `disconnect_failed(session_id, error)` 而非 `session_disconnected`，会话仍 connected；MCU 家族 Mixin 的 `_on_*_manager_disconnect_failed` 需把按钮恢复为已连接态（search 禁用、connect 可点），否则按钮永久卡 disabled。
- **电源通道动态化（2026-11，N6705CConnectionMixin）**：页面在构建通道下拉时统一调 `register_power_channel_combo(combo, text_fmt="CH {}", with_data=False)`（data 型下拉 `with_data=True`），连接状态变化经 `_update_n6705c_connect_button_state` 汇聚点自动按实例 `VALID_CHANNELS`（N6705C=1-4 / IT2705=1-8）重建并保留仍有效选择，未连接回退 1-4；弱引用跟踪，行/控件销毁自动剔除。连接卡片标题同理走 `register_power_title_card(card, default_title=..., connected_fmt="{model}...")`，已连接显示真实型号（`get_power_analyzer_model`）。示波器通道下拉**禁止**登记（scope 通道恒 1-4，与电源无关）。
