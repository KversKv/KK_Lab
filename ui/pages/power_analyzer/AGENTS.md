# ui/pages/power_analyzer — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../../AGENTS.md) 与 [ui/pages/AGENTS.md](../AGENTS.md)。本文件覆盖 `Power Control`（Suite / Analyser / Arb Set）；Datalog 子包细则见 [datalog/AGENTS.md](./datalog/AGENTS.md)。

## 加载指针

- Datalog 子包 → [datalog/AGENTS.md](./datalog/AGENTS.md) · [power_analyzer_datalog_ui_usage.md](./power_analyzer_datalog_ui_usage.md)
- 电源驱动与 IT2705/N6705C 协议坑 → [instruments/power/AGENTS.md](../../../instruments/power/AGENTS.md)
- 巨石重构背景 → @see ADR [005-monolith-refactor](../../../docs/ai/decisions/005-monolith-refactor.md)

## 接口契约（对外不可破坏）

- **双型号强制适配**：所有增删改必须同时兼容 **N6705C**（1–4 通道）与 **IT2705**（1–8 通道），内部键与会话 ID 保留 `n6705c`，用户可见名为 `Power Control`。
- **`N6705CTop`（[power_analyzer_top.py](./power_analyzer_top.py)）**：A/B 双台仪器连接共享中枢，经 factory 按 `*IDN?` 识别型号并展示真实型号。
- **通道事实源与模块门禁**：以实例 `VALID_CHANNELS` 动态重建 UI；按 `is_channel_supported(ch)`（N6781A/N6784A、IT27814/E）直接隐藏空槽/未知/失败通道且禁参与采集，内部列表保留完整物理索引。
- **`N6705CSuiteWindow`（[power_analyzer_suite_ui.py](./power_analyzer_suite_ui.py)）**：无边框多页容器（`_SUITE_PAGES` 注册表），共享同一 `N6705CTop` + `InstrumentManager`；嵌入 MainWindow 为一级菜单，暴露 `analyser_page` / `datalog_page` 与 `page_changed`（启动即建两子页，datalog 自动连接随即触发）。
- **`set_compact_mode(compact)`**：主窗口最小视图契约（命名语义不可改）——True 时仅保留 Quick Setup（未连可用仪器保持折叠禁展开 + 英文空态），套件同步隐藏标题栏与分割线。
- **Analyser 主壳拆分**：`power_analyzer_analyser_ui.py` 装配 `analyser_view_setting / batch / consumption / arb` 四 Mixin + `widgets.py`；根布局为 `QScrollArea + _content_widget`（`minWidth=640`），`resizeEvent` 响应式调整间距（紧凑态不介入）。

## Arb Set 面板契约（`analyser_view_arb.py`）

- 通道选择独立于全局通道（`_arb_current_device/_channel` + `_arb_param_store`）；IT2705 禁用 `cdwell/udef`，`SEQ` 全局占位禁用；下发走 `_ArbRunWorker`（QThread + `instrument_manager.io_lock`），顺序 `set_arb_* → continuous/repeat → terminate_last → arb_on`。
- UDEF 点编辑器（`_arb_udef_points`）支持表/图双向联动与 N6705C 面板 CSV 导入导出（`%arbtype=arbuservolt/arbusercurr` + `VALUE,TIME,TRIGGER`）；预设落 `user_data/n6705c/arb_presets.json`。
- **AI 契约**：实现 `AIControllablePage`，扁平顶层键（`arb_device/channel/type/shape/params/udef_points/continuous/repeat_count/terminate_last`）；落地仅回填并展开面板，下发经 `power_analyser.arb_run`；异形状残留 params 忽略，非法未知键拒绝。
- **互斥 QRadioButton 坑**：对已选项 `setChecked(False)` 无效，结束方式回填必须走 `_arb_set_terminate_last` 显式二选一。

## 局部约定与坑点

- **外壳与圆角描边**：Analyser / Suite 顶栏采用 Option A 冷黑曜石 + Precision Teal（不改全局 `dark_tokens()`）；通道 Card 与输入框用 `widgets.RoundedFrame`（1.5px 抗锯齿描边，动态改色走 `set_rounded_style()`），禁退回 QSS 嵌套 `border-radius`。
- **通道配色与布局**：按槽位仪器实例取色（IT2705 事实源 `widgets.py::IT2705_CHANNEL_ACCENTS`，禁全局型号开关或 B 槽 `+4` 偏移）；`quad` 视图按物理通道 4 个一组 2×2（A/B 不混排）；操作经 `_activate_setting_action` 绑定，回读仅取 `_poll_channel_keys`。
- **Quick Setup 通道同步组**：存 `_batch_sync_groups`（最小通道为主，从通道禁输并镜像值）；覆盖态唯一入口 `_apply_batch_sync_ui()` 须在 `_apply_dynamic_channel_constraints` 末尾调用。
- **Dirty 跟踪用 `textEdited` 禁 `textChanged`**：防止 ConfigMemory 程序化 `setText` 阻断仪器快照回写；可编辑数值框统一用 `SelectAllLineEdit`（`WheelLineEdit` 别名）。
- **Tab 盒模型一致**：通道按钮模拟 Tab 时 active/inactive/disabled 的 padding/border/margin 须一致，连接用同背景色 `border-bottom` 禁 `none`（@see 03§25）。
- **QScrollArea 紧凑态 `minimumSizeHint()` 坑**：`QScrollArea(widgetResizable)` 默认 hint 恒 ~68×68；紧凑态须经重写 `minimumSizeHint()` 直取 `_content_widget` 并将 `_content_widget.setMinimumWidth(0)`（退出恢复 640）。
