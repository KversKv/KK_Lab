# ui/pages/module_test — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../../AGENTS.md) 与 [ui/pages/AGENTS.md](../AGENTS.md)。本文件仅涵盖 **UI 容器 / 主题 / 表单 / 弹窗交互**；电学测试项编排与门禁见 [core/module_test/AGENTS.md](../../../core/module_test/AGENTS.md)，报告与导出见 [core/module_test/report/AGENTS.md](../../../core/module_test/report/AGENTS.md)。

## 加载指针

- 测试项电学流程 / 通道自控 / 双向同步红线 → [core/module_test/AGENTS.md](../../../core/module_test/AGENTS.md)
- HTML / XLSX / PDF 报告与单项保存聚合 → [core/module_test/report/AGENTS.md](../../../core/module_test/report/AGENTS.md)
- 实验室真机 VISA 地址 → [resources/instrument_addresses.json](../../../resources/instrument_addresses.json)（真机验证优先 DSOX4034A）

## 容器与子页契约

- `ModuleTestUI` 透传 `n6705c_top / mso64b_top / chamber_ui / instrument_manager / ui_action_registry`；`TEST_TAB_MAP` = `ldo=0 / dcdc=1 / single_ldo=2 / single_dcdc=3`，对外暴露 `set_current_test / get_current_test / _sync_from_top`。
- 懒加载替换 `QStackedWidget` 占位页期间必须 `blockSignals`，防 `currentChanged` 误绑占位页；未构建子页属性为 `None`，外部直引前先 `set_current_test`。
- 共享基类 [_base_subpage.py](./_base_subpage.py) 统一管理被测配置、运行态（`RunState` + `_apply_run_state()` 单一入口）与 AI 契约；`prompt_config_manager_once()` 默认非模态 InfoBanner（`force_dialog=True` 才弹窗）。
- Single 页特殊点：`IIC_ENABLED=False`（无 I2C / Module Config / Vout Scan，隐藏 Force CH；Single DCDC 同步隐藏 Vin CH）；AI 配置仅允许 `volt_method` 为 `n6705c`/`scope`。
- `widgets.py` 为旧入口 re-export shim、`_PillSwitcher` 已废弃，均勿新增引用。

## 主题与布局铁律

- **主题统一**：色值一律走 `ui/theme/` + `apply_qss(w, name)`，禁内联 `setStyleSheet` 与裸 `#RRGGBB`；`module_dark_tokens()` 采用 Option A 冷黑曜石 + Precision Teal（与主窗口外壳一致，不影响 `dark_tokens()`）。
- **装配入口**（[_sections/module_theme.py](./_sections/module_theme.py)）：顶层容器 `objectName="ModuleTestShell"` 调 `apply_shell_theme`；子页 `objectName="ModuleTestSubPage"` 单次合并注入 `apply_qss_theme`（`["controls", "table", "module_dark"]`，禁连续多次覆盖调用）+ `apply_subpage_extras(self)`。右侧竖分割器固定 `objectName="moduleRightSplitter"`，`TestPlanPanel` / `DetailDock` 卡片化（`testPlanPanel` / `detailDockCard`）屏蔽主窗裸 `QFrame` 边框。启停按钮固定 `primaryStartBtn`/`stopBtn`，严禁把 `START_BTN_STYLE` 嵌进 `#xxx{...}` 块。
- **CommandBar 子控件居中**：带背景的 `configNameChip` / `StatusPill` 加入 `QHBoxLayout` 须 `addWidget(w, 0, Qt.AlignVCenter)`，防纵向拉伸顶满 48px 标题栏。
- **LeftRail 滚动与防白隙**：左栏必须挂在 `left_scroll`（`QScrollArea` 宽 = `left_rail.min/maxWidth + 竖滚动条宽`，禁横向滚动），且 `LeftRail` 须设 `objectName="leftRail"` 并在 `module_dark.qss` 钉 `$surface_page` 背景（防懒加载页卡片间隙刷白）。
- **DUT 表单**：`DutConfigPanel` 为分组单列 `FormGrid(columns=1, label_width=dp(88))`，新分组必须走 `_new_grid()`；搜索框内嵌 SVG 按 16px 渲染（@see 03§36）。
- **日志区**：用 `LogPanel`（限批 flush / 20000 行上限）+ 多选 chips `_LevelChipsFilter`。

## 交互与配置坑点

- **通道下拉动态化**：DUT 5 组电源下拉（vbat/vin/vout/force/iload）经 `_register_dut_channel_combos` 统一登记（`scope_vout_ch_combo` 不登记）；`ItemParamsDialog` 通道参数经 `power_channels` 传入；`volt_method` 文案显示 `"Power Supply"`（cfg 值恒 `"n6705c"`）。
- **配置兼容与长短分离**：`DutConfigPanel` 保存完整 `test_condition` 原文、输入框与目录仅用 48 字符 `compact_test_condition()`；芯片版本目录为 `<root>/<chip>/[version/]<cfg>.json`，BES1860 经 `normalize_chip_identity()` 归一。
- **表格逐项染色被全局 QSS 覆盖**：`get_table_qss()` 的 `color` 优先级高于 `ForegroundRole`，需要 `setForeground` 逐项染色的 `QTableWidget` 须设实例级 `setStyleSheet("QTableWidget { color: palette(text); }")`。
- **示波器连接联动**：子页基类必须覆写 `_on_mso64b_top_changed` 追加 `_refresh_scope_item_state()`（`is_test_running` 时跳过）；未接示波器时 `(scope)` 项保持可勾选，启动时由 `_missing_instruments(cfg)` 统一拦截弹窗。
- **ItemParamsDialog 语义**：无 `base_key` 的项级参数（`reg_addr/msb/lsb/min/max_code` 等）`get_override()` 必须全量返回（禁 diff 丢弃联动值）；`JudgeCriteriaTab` OK 时原地写回 `judge_criteria[item_key]`；follow-switch QCheckBox 文案须写 `&&`，创建编辑器后立即调 `_on_follow_toggled()` 同步禁用态。
- **运行态保护**：`_enter_run_state` 锁定勾选并按 `item_started` 更新状态列；`confirm_request` 弹中文 QMessageBox（继续/中止，默认+Esc=中止，`apply_qss(box, "dialog")`）并调 `respond_confirm`。
