# 06 - UI 页面参考

> 📌 何时读我：需要查页面分包、页面契约、参考页面、反模式等**参考信息**时。
> ⚠️ 操作流程与骨架已抽到 skill `.agents/skills/add-ui-page/SKILL.md`（按 description 触发）；本文件只保留参考信息，避免双份漂移。

---

## 1. 页面分包

```
ui/pages/
├── power_analyzer/     # 以 N6705C 为主的页面（下分 datalog/）
├── oscilloscope/       # 示波器相关
├── pmu/                # PMU 芯片控制页（下分 pmu_1811/）
├── pmu_test/           # PMU 子测试（下分 gpadc_test/）
├── charger_test/       # Charger 子测试
├── chamber/            # 温箱
├── module_test/        # 模块测试（LDO / DCDC）
├── orchestrator/       # 可视化编排
├── vmin_hunter/        # Vmin 扫描
├── consumption_test/   # 独立功能
└── gpio/               # DUT GPIO
```

新页面有对应分类就放进去；全新大类新建子包并加 `__init__.py`。

## 2. 页面必备契约

- **继承**：多继承 `QWidget` + `ui/modules/` 连接 Mixin（`n6705c_module_frame` / `oscilloscope_module_frame` / `chamber_module_frame` / `mcu_io_module_frame` / `keysight_53230a_module_frame` / `ch9114f_gpio_module_frame`）。
- **样式**：复用 `ui/styles/` + `get_page_base_qss()` + `apply_qss(widget, name)`，间距用 `dp()`；禁散写大段 `setStyleSheet`；**禁** `setFixedHeight()`、父级 QSS 禁裸 `min-height`（红线 #8，03§24）。
- **日志区**：`ExecutionLogsFrame.wrap_with(...)` + `QSplitter(Qt.Vertical)`（红线 #7）。
- **文案**：数值 `QLabel` 带单位（红线 #6）；UI 文本一律专业简洁英文、无 Emoji（红线 #4）；`QDialog` 必传 `parent=self`（红线 #5）。
- **执行链**：UI 读参数 → `core/<feature>/` 编排（`QObject + moveToThread`）→ Signal/Slot 回写；禁槽函数阻塞 IO / `time.sleep` / 子线程直接改控件。
- **子页懒加载**：占位 tab + `_ensure_subpage`（03§45），未建子页属性为 `None` 须守卫。
- **可选接入**：`ConfigMemory`（配置自动记忆）、`AIControllablePage`（AI 受控，详见 [ui/pages/AGENTS.md](../../ui/pages/AGENTS.md)）。
- **帮助同步**：每页在 `helps/` 有对应 HTML；改动页面功能必须同步更新帮助与引导步骤。

## 3. 参考页面

| 需求 | 参考 |
|---|---|
| N6705C 单台连接 | [power_analyzer_analyser_ui.py](../../ui/pages/power_analyzer/power_analyzer_analyser_ui.py) |
| 示波器自动识别 | [oscilloscope_base_ui.py](../../ui/pages/oscilloscope/oscilloscope_base_ui.py) |
| Tab 多子测试整合 | [pmu_test_ui.py](../../ui/pages/pmu_test/pmu_test_ui.py) · [charger_test_ui.py](../../ui/pages/charger_test/charger_test_ui.py) |
| 温箱 + 电源联动 | [consumption_test.py](../../ui/pages/consumption_test/consumption_test.py) |
| 可视化编排 | [orchestrator_ui.py](../../ui/pages/orchestrator/orchestrator_ui.py) |

## 4. 反模式（禁止）

- ❌ 页面里直接 `N6705C(resource)`（须经 `instruments.factory.create_*`）
- ❌ 槽函数里 `time.sleep(5)` / 阻塞 IO
- ❌ 子线程直接 `self.label.setText(...)`
- ❌ 样式写成内嵌长字符串 / 用 `setFixedHeight()` 钉高
- ❌ 忘记写 `helps/` HTML 或忘记在 `main_window.py` 注册入口
