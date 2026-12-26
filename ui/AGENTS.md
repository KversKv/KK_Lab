# ui/ — 局部 AI 协作指引（外壳层路由）

> 就近生效，继承根 [AGENTS.md](../AGENTS.md)。本文件覆盖 `ui/` 根（主窗口 / 导航 / 顶栏 / 主题 / 样式 / models / utils）；子包见下级 `AGENTS.md`。

## 加载指针

- 功能页 → [pages/AGENTS.md](./pages/AGENTS.md) · 连接 Mixin → [modules/AGENTS.md](./modules/AGENTS.md) · 通用控件 → [widgets/AGENTS.md](./widgets/AGENTS.md) · AI 面板 → [ai/AGENTS.md](./ai/AGENTS.md)
- 跨模块 UI 坑 → @see [03_GOTCHAS](../docs/ai/03_GOTCHAS.md) 索引 → `docs/ai/gotchas/qss_layout.md` / `threading.md`
- 主题与 QSS 契约 → @see [01_CONVENTIONS §6](../docs/ai/01_CONVENTIONS.md) · ADR [005](../docs/ai/decisions/005-monolith-refactor.md)

## 职责边界与依赖方向

- `main_window.py`（`MainWindow(MainWindowAiMixin, CleanupMixin, QMainWindow)`，`__init__(with_ai: bool = True)`）是唯一外壳入口；页面全部**函数内懒 import** `ui.pages.*`，禁在模块顶层 import 页面。
- `nav_controller.py` / `app_top_bar.py` / `instrument_status.py` 只依赖 `ui.utils.icon_utils` + `ui.widgets.*`，**禁** import `core/` 与 `instruments/`。
- `theme/` 仅 PySide6 + 懒 `resource_path`；`styles/` → `ui.widgets` + `ui.modules.execution_logs_module_frame` + `ui.theme`；`models/` 仅 QtCore/QtGui（**禁** `QtWidgets`）。
- 依赖方向：`pages/_sections → widgets → models → theme`。

## 关键契约

- **主题**：`ui.theme` 导出 `Theme / apply / apply_qss / configure_high_dpi / current_theme / dp / load_qss / refresh_style / set_theme / token_map` + `Tokens / StateSet / FontScale / dark_tokens / light_tokens`；`apply_qss(widget, name)` 是**全 `ui/` 唯一允许调 `setStyleSheet` 的白名单点**，控件代码禁裸像素常量（用 `dp()`）；`theme/legacy.py` 已废弃，新代码禁引用。
- **token**：组件与 QSS 一律经 `theme/tokens.py` 取值，**禁**再写 `#RRGGBB` 字面量。
- **导航**：`NavController(host)`，常量 `SIDEBAR_COLLAPSED_WIDTH=52` / `SIDEBAR_EXPANDED_WIDTH=187`；对外 `create_left_nav / create_submenus / setup_sidebar_hover / sync_sidebar_geometry / set_sidebar_pinned / set_sidebar_compact_hidden / update_density / setup_shortcuts / hide_all_submenus`（03§51）。
- **顶栏**：`AppTopBar` 信号 `compact_page_requested(str)`，`_TITLE_BAR_HEIGHT = 32`；窗口控制按钮用 ID 选择器钉死尺寸，禁在父级 QSS 写裸规则。
- **仪器状态**：`InstrumentStatusPanel(host)` 是控制器（非 QWidget），`create_bottom_widget / update_instrument_status / set_nav_collapsed / suppress_toasts`。
- **AI 桥接**：`MainWindowAiMixin` 提供 `_setup_ai_action_system` / `_ai_ui_invoke(action_id) -> (bool, str)` / `resolve_active_ai_page()`，能力集按鸭子类型取。
- **清理**：`CleanupMixin._cleanup_sub_ui(sub_ui, name)` / `_perform_close_cleanup()`；关窗须回收线程（03§39）。
- **独立运行**：`standalone.py` 的 `run_standalone_widget(...)` / `resize_and_center_window`；`__main__` 块须注入项目根 `sys.path`（03§22）。

## 局部坑点

- 无边框 CSD 最大化→还原顶部白条（03§38）；`rm` 禁 `close()`（03§43）。
- 紧凑 / 小窗视图切换后 `resize()` 被旧布局 minimum 顶回（03§34）。
