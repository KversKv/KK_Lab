# ui/widgets/ — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../AGENTS.md) 与 [ui/AGENTS.md](../AGENTS.md)。本文件覆盖通用控件。

## 加载指针

- 页面侧用法 → @see [ui/pages/AGENTS.md](../pages/AGENTS.md) · [06_PAGE_GUIDE](../../docs/ai/06_PAGE_GUIDE.md)
- 跨模块 UI 坑 → @see [03_GOTCHAS](../../docs/ai/03_GOTCHAS.md) 索引 → `docs/ai/gotchas/qss_layout.md`

## 职责边界

- 纯 UI 层：仅依赖 PySide6 / pyqtgraph / `ui.theme` / `ui.utils.icon_utils` / `ui.models.result_model` / `ui.modules.execution_logs_module_frame` / `resource_path` / `log_config`。
- **禁** import `core/` 与 `instruments/`；**禁**在控件内做阻塞 IO（`instrument_state_poller` 由外部注入 IO 回调，IO 永不在 UI 线程）。

## 公共契约

- `__init__.py` 用 `__getattr__` 懒导出 16 个名字（`PlotWidget / DarkComboBox / SidebarNavButton / SidebarSubMenu / ProgressButton / SpinningSearchButton / *button_style / apply_search_button / update_connect_button_state / SCROLLBAR_STYLE / SCROLL_AREA_STYLE / START_BTN_STYLE / create_start_btn / update_start_btn_state`）；新增控件按需登记，勿改成 eager import。
- 复用控件：`DarkComboBox`（用自身 `#objectName` 钉高，03§24.1）· `WheelLineEdit / HexWheelLineEdit / UnitWheelLineEdit`（聚焦才滚，纯文本 / 逗号列表禁用）· `Card`（旧名 `CollapsibleGroupBox` 由引用方 shim）· `FormRow / FormGrid` · `GroupsTableEditor(+GroupColumn)` · `EmptyState` · `InfoBanner` · `StatusPill(+Delegate)` · `Toast / ToastNotification` · `RunControlBar` · `Segmented` · `PlotWidget`。
- 信号：`banner.actionTriggered(str) / dismissed()` · `card.toggled(bool)` · `instrument_state_poller.state_ready(dict,int) / finished()` · `progress_button.clicked() / stop_clicked()` · `result_table.locateRequested(str)` · `run_control_bar.startRequested / pauseRequested / stopRequested` · `segmented.currentChanged(str)` · `sidebar_submenu.item_clicked(str)`。
- 配置记忆：`ConfigMemory`（去抖自动保存 + `aboutToQuit` 兜底 + `restore()`，落 `user_data/page_configs/<ns>.json`）；入口 `bind` / `bind_interface` / `watch` / `save_now`。
- 自绘：`rounded_paint.draw_rounded_frame` / `install_connection_button_painting`（亮边圆角用 1.5px QPainter 抗锯齿描边，禁 1px QSS `border-radius` 断口）；`badge_delegate.draw_pill_badge`（组件内零裸色值）。

## 局部坑点

- 高度单一权威：禁 `setFixedHeight()`、父级 QSS 禁裸 `min-height`（红线 #8，03§24）；QSS 盒模型总高 = `content + padding + 2×border`。
- `QComboBox.setView()` 后首次 `showPopup()` 高度不足：Qt 内部 `sizeHintForRow` 不含 CSS padding；须自定义 delegate 补足高度 + `showPopup()` 前 `view.setMinimumHeight(...)` + 隐藏多余 `QComboBoxPrivateScroller`（参照 `dark_combobox.py`）。
- SVG 图标禁 `QPixmap.setDevicePixelRatio()`（03§23）；`QLineEdit.addAction` 内嵌图标按 16px 渲染（03§36）。
- `setVisible` 须在 `addWidget` 之后调用，否则构造期闪现独立小窗（03§31）。
- `log_panel.py` 只包装增强 `ExecutionLogsFrame`，不改其内部实现；`run_control_bar` 暂停按钮为占位（core 无 pause API）。
