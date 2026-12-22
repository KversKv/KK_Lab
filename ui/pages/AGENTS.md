# ui/pages/ — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../AGENTS.md)。本文件沉淀全部功能页共性约定；改动具体子页前须再读对应子目录 `AGENTS.md`。

## 加载指针

- 新增/修改页面规范 → @see [06_PAGE_GUIDE](../../docs/ai/06_PAGE_GUIDE.md) · [01_CONVENTIONS §6](../../docs/ai/01_CONVENTIONS.md) · ADR [005](../../docs/ai/decisions/005-monolith-refactor.md)
- 跨模块 UI 坑 → @see [03_GOTCHAS](../../docs/ai/03_GOTCHAS.md) §22 / §23 / §24 / §25 / §45

## 子页就近指引

`chamber/` · `charger_test/` · `consumption_test/` · `gpio/` · `module_test/` · `orchestrator/` · `oscilloscope/` · `pmu/`（下分 `pmu_1811/`）· `pmu_test/`（下分 `gpadc_test/`）· `power_analyzer/`（下分 `datalog/`）· `vmin_hunter/`。

## 页面通用契约

- **继承与执行链**：页面多继承 `QWidget` + `ui/modules/` 连接 Mixin；参数传 `core/<feature>/` controller/worker，仅通过 Signal/Slot 更新 UI，禁在槽函数阻塞 IO 或 `time.sleep`。
- **子页懒加载范式（03§45）**：多子页容器先放占位 widget，首次选中经 `_ensure_subpage` 构建替换；未建子页属性为 `None`，分发/清理接口必须对 `None` 守卫。
- **配置自动记忆（ConfigMemory）**：`__init__` 尾部接 `ConfigMemory("<group>/<ns>")`，接口页走 `bind_interface` + `apply(..., silent=True)`（跳过 AI 高亮与日志）+ `watch(self)`；容器另记 `current_tab`。
- **AI 受控契约**：接入页实现 `AIControllablePage` 并以 `apply_config_to_controls` 作为单一写入口（含线程边界校验与临时高亮）。
- **页面帮助同步义务**：每页在 [helps/](../../helps/) 有对应 HTML（datalog 为内嵌 `DatalogHelpDialog` + `GuideTourOverlay`）；**新增或改动页面功能必须同步更新帮助手册与引导步骤**。

## 视觉、控件与共性坑

- **双层色域**：应用外壳（顶栏 / 导航 / AI 面板 / 子页签）统一 Option A 冷黑曜石 + Precision Teal；高密度波形/仪表盘页（`Datalog` / `Oscilloscope`）保留深海蓝画布，禁批量去蓝。复用 [ui/styles/](../styles/) 与 `get_page_base_qss()`，禁散写大段 `setStyleSheet`。
- **滚轮调值输入框**：数值/寄存器地址统一用 [ui/widgets/wheel_line_edit.py](../widgets/wheel_line_edit.py)（`WheelLineEdit` / `HexWheelLineEdit` / `UnitWheelLineEdit`，聚焦才滚；纯文本/逗号列表禁用）。
- **多单位输入**：物理量 label 须含单位；支持多单位的输入框维护「上次单位」记忆并动态刷新 label。
- **高频 UI 坑索引**：`get_page_base_qss()` 禁全局 `min-height`（03§24）；`DarkComboBox` 用自身 `#objectName` 钉高（03§24.1）；按钮模拟 Tab 保持 active/inactive 盒模型一致、禁 `border-bottom: none`（03§25）；SVG 禁 `setDevicePixelRatio`（03§23）。
