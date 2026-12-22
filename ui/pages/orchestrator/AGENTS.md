# ui/pages/orchestrator — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../../AGENTS.md) 与 [ui/pages/AGENTS.md](../AGENTS.md)。

## 加载指针

- 编排引擎 → [core/orchestrator/](../../../core/orchestrator/)（compiler / executor / nodes / document / serialization）
- 序列草案与 Diff 契约 → [core/ai/AGENTS.md](../../../core/ai/AGENTS.md)

## 接口契约与局部约定

- **UI 与执行解耦**：视图/元数据放 `node_metadata.py` 与 `sequence_canvas.py`，节点执行放 `core/orchestrator/nodes/`（无 QtWidgets），画布操作禁直发 SCPI；`ExecutorThread` 经 QtCore 信号驱动 UI。
- **文档与序列化**：三栏（`SequenceCanvas / NodePalette / PropertyPanel`）经 `OrchestratorDocument v3` 同步；读写走 `core/orchestrator/serialization`（含 v2 迁移），路径走 `core/orchestrator/paths`，产物经 `RunHistoryWriter` 落 run folder。
- **新增节点与仪器**：`core/orchestrator/nodes/` 继承 `BaseNode` 注册 `NODE_REGISTRY` + `node_metadata.py` 登记元数据；仪器 capability 经 `InstrumentResolver` 获取 adapter/lease，不直接持仪器。
- **AI 序列落地与断点**：必须走 `SequenceCanvas.apply_ai_sequence()`（覆盖前 `clone_sequence` 压入最多 10 层撤销栈，`Undo AI Apply` 运行中禁用）；断点/单步走 `breakpoints.py` 的 `BreakpointSet / StepRunState`。
