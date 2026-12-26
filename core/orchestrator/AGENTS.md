# core/orchestrator/ — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../AGENTS.md) 与 [core/AGENTS.md](../AGENTS.md)。本文件覆盖可视化编排引擎（纯逻辑 + QtCore 执行器）。

## 加载指针

- UI 侧（画布 / 面板）→ @see [ui/pages/orchestrator/AGENTS.md](../../ui/pages/orchestrator/AGENTS.md)
- 架构 → @see [04_ARCHITECTURE](../../docs/ai/04_ARCHITECTURE.md) · ADR [005](../../docs/ai/decisions/005-monolith-refactor.md)

## 职责边界

- **仅 QtCore**：`executor.py` 是唯一 Qt 依赖（`QObject / QThread / Signal`），**禁** `QtWidgets`（红线 #2）；其余模块为纯 Python。
- **禁** import `ui/`；`instruments` 仅 `adapters/mock.py` 与 `nodes/instrument_nodes.py` 函数内懒 import；`lib` 仅 `resolver.py` 懒 import `lib.i2c`。
- 落盘路径经 `resource_path.get_user_data_dir()`；`DEBUG_MOCK` 决定 adapter 形态。

## 公共契约

- 包级 `__all__`：`InstrumentResolver / ResultStore / build_dry_run_summary / build_sequence_hash / clone_sequence / compile_sequence / load_sequence / load_sequence_data / load_sequence_file / preflight_validate / save_sequence / save_sequence_file`。
- `nodes.__all__`：`BaseNode / register_node / NODE_REGISTRY / get_node_class / get_all_node_types / get_nodes_by_category` + 全部节点类；新增节点用 `@register_node`，**节点内禁 QtWidgets**。
- 执行：`OrchestratorExecutor(QObject)` 信号 `step_started(str,str) / step_finished(str,str,bool,float,str) / data_recorded(dict) / progress_updated(int,int) / log_message(str) / finished(bool,str) / error(str)`；`ExecutorThread.finished(bool,str)` + `start(nodes, context) / stop() / is_running()`。
- 上下文：`ExecutionContext` + 控制流异常 `BreakLoop / ContinueLoop / StopExecution / TestResultException`；`context.py` 用受限 AST 求值（`_safe_eval_node` + `_SAFE_OPERATORS / _SAFE_FUNCTIONS` 白名单），**禁** `eval`。
- 校验与解析：`validation.preflight_validate / PreflightResult / ValidationIssue` · `schema.validate_param_schema / ParamIssue` · `resolver`（`collect_required_capabilities / collect_required_instrument_keys / ResolvedInstruments`，`ResolvedInstrument.close_if_owned()` 仅 `owned` 才 `close()`）。
- 序列化：`serialization.CURRENT_SEQUENCE_VERSION = 2`；`document.OrchestratorDocument`（v3 wrapper）+ `load_document_file / save_document_file`；`snapshot`（`clone_node / clone_sequence / canonical_sequence_data / build_sequence_hash / write_sequence_snapshot`）。
- 结果与历史：`result_store`（`ResultStore / ResultField / ResultRow / ResultViewState / export_csv / export_xlsx / export / build_manifest / build_default_result_path`）· `reports.build_html_report` · `history`（`RunHistoryWriter / RunArtifacts / create_run_id`）。
- 其它：`breakpoints.BreakpointSet / StepRunState` · `macros.OrchestratorMacro` · `sweep.SweepAxis / SweepPlan` · `remote.HeadlessRunRequest` · `events.ExecutionEvent / append_event_jsonl` · `paths`（模板目录 / 最近序列）。

## 局部坑点

- 长阻塞仪器调用须支持停止检查（`instrument_nodes._call_with_stop_check`）；子节点失败 / 停止 / 异常**必须**向上传递，不得吞掉。
- 仪器一律经 `InstrumentResolver` 取 adapter / lease，禁在节点里长期持有自建实例。
