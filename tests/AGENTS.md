# tests/ — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../AGENTS.md)。本文件覆盖测试与诊断脚本的命名、标记、隔离约定。

## 加载指针

- 质量门禁命令 → @see [02_COMMANDS §7](../docs/ai/02_COMMANDS.md) · CI [quality.yml](../.github/workflows/quality.yml)
- 测试流程设计 → @see [07_TEST_GUIDE](../docs/ai/07_TEST_GUIDE.md)
- AI Eval 回归集 → [ai_eval/README.md](./ai_eval/README.md)

## 命名与收集约定

- `test_*.py` = 自动收集（pytest `testpaths = ["tests"]`）；其余前缀一律**手工脚本**，不进入自动收集：
  - `check_*` / `verify_*` 一次性校验 · `diag_*` / `debug_*` / `_debug_*` 诊断 · `bench_*` 基准 · `gen_*` / `extract_*` 生成抽取 · `tmp_*` / `_tmp_*` 临时（用完删）· `_smoke*` / `smoke_*` / `_profile_*` / `_run_*` 冒烟 / 计时 / 追踪。
- 需排除的 `test_*` 手工 GUI 脚本登记在 [conftest.py](./conftest.py) 的 `collect_ignore`。
- 标记由 `conftest.py` 自动打：源码含 `PySide6` 或 `^\s*(from|import)\s+ui(\.|\s|$)` → `qt`，否则 `unit`（`--strict-markers`，勿自造标记）。

## 隔离约定（必须）

- **user_data 隔离**：会写 `user_data/` 的测试必须 monkeypatch `get_user_data_dir` 到 `tmp_path`（参照 `core/ai/test_async_tool_dispatch.py` 的 `_isolated_user_data`、`test_ai_assist_panel_usage.py` 的 `isolated_store`），**禁**污染真实 `user_data/`。
- **仪器 stub**：无硬件时用 `instruments.mock.mock_instruments.MockXxx` 或置 `DEBUG_MOCK = True`（改完复原）；冒烟脚本须在 import UI 前 stub `InstrumentManager.connect_async`，保证接真机的机器上也稳定。
- **Qt 离屏**：`os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")` + `QApplication.instance() or QApplication([])`；`QApplication` 全局只能建一次（03§19）。
- 产物落 `Results/` 或 `tmp_path`；CSV / XLSX / PDT / PDF **禁入 git 追踪路径**（红线 #13）。

## 目录结构

`core/`（core 单测）· `core/ai/`（AI 服务 / Action 单测）· `refactor/`（重构守卫 + `_namecheck.py`）· `ai_eval/`（AI 回归用例 `cases/*.json`）· `debug_shots/` · `_report_smoke/` · `_w1_baseline/` · `_w2_baseline/`（QSS 基准）。

## 局部坑点

- `ConfigMemory.bind` / `watch` / `restore` / `save_now` 会写盘，冒烟脚本必须禁用，否则覆写用户配置。
- 页面嵌 `QStackedWidget` 收不到 `closeEvent`，线程回收靠显式 cleanup（03§39）。
