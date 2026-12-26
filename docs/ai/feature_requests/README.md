# feature_requests — 历史方案索引

> 📌 何时读我：需要追溯某个功能的设计意图 / 迭代记录时。
> ⚠️ **本目录全部是历史方案文档**：落地状态以本表粗标，**与代码冲突时一律以代码与 `docs/ai/decisions/` ADR 为准**；不要把方案原文当作现状实现。
> 状态含义：`Done` 主要目标已落地 · `Partial` 部分落地 · `未确认` 未核实（按代码判断）。

## AIAssist

| 文件 | 主题 | 状态 | 落地线索 |
|---|---|---|---|
| [AIAssist_Architecture.md](./AIAssist/AIAssist_Architecture.md) | AI 助手总体架构 | Done | `core/ai/` + `ui/ai/` 存在；ADR 003 / 004 |
| [AIAssist_ImplementationPlan.md](./AIAssist/AIAssist_ImplementationPlan.md) | 分阶段实施计划 | Done | 阶段 0–5 均已落地 |
| [AIAssist_ActionCatalog.md](./AIAssist/AIAssist_ActionCatalog.md) | Action 目录与权限 | Done | `core/ai/actions/`（registry / dispatcher / handlers） |
| [AIAssist_PageScopedControlPlan.md](./AIAssist/AIAssist_PageScopedControlPlan.md) | 页级受控契约 | Done | `core/ai/page_contract.py` |
| [AIAssist_PageParamsAndUIActions.md](./AIAssist/AIAssist_PageParamsAndUIActions.md) | 页面参数与 UI Action | Done | `core/ai/ui_action_registry.py` |
| [AIAssist_DatalogVisibleWaveform.md](./AIAssist/AIAssist_DatalogVisibleWaveform.md) | 可见波形摘要 | Done | `core/ai/providers/waveform_provider.py` · `actions/handlers/query.py` |
| [AIAssist_KKLabAIMemoryArchivePlan.md](./AIAssist/AIAssist_KKLabAIMemoryArchivePlan.md) | KK_Lab AI 记忆归档 | Done | `core/ai/kk_lab_memory.py` · `ui/ai/kk_lab_memory_dialog.py` |
| [AIAssist_TaskSchedulingResumePlan.md](./AIAssist/AIAssist_TaskSchedulingResumePlan.md) | 任务调度与恢复 | Partial | resume 接线已落地；调度细节以代码为准 |
| [AIAssist_FeatureExtension_V1.md](./AIAssist/AIAssist_FeatureExtension_V1.md) | 功能扩展 V1 | 未确认 | 按代码判断 |
| [AIAssist_PromptContextMemoryPlan.md](./AIAssist/AIAssist_PromptContextMemoryPlan.md) | 提示词上下文记忆 | 未确认 | 按代码判断 |
| [AIAssist_FontSpec.md](./AIAssist/AIAssist_FontSpec.md) | 字体规范 | 未确认 | 按代码判断 |

## Codebase

| 文件 | 主题 | 状态 | 落地线索 |
|---|---|---|---|
| [Codebase_RefactorAssessment.md](./Codebase/Codebase_RefactorAssessment.md) | 巨石重构评估 | Done | ADR 005（8/8 Phase 完成） |
| [Codebase_RefactorAssessment_GLM52.md](./Codebase/Codebase_RefactorAssessment_GLM52.md) | 巨石重构评估（GLM52 版） | Done | 同上，结论以 ADR 005 为准 |

## InstrumentManager

| 文件 | 主题 | 状态 | 落地线索 |
|---|---|---|---|
| [InstrumentManager_Architecture.md](./InstrumentManager/InstrumentManager_Architecture.md) | 仪器管理架构 | Done | `core/instruments/instrument_manager.py` |
| [InstrumentManager_MigrationPlan.md](./InstrumentManager/InstrumentManager_MigrationPlan.md) | 迁移计划 | Done | 同上 |
| [InstrumentManager_RemainingFixPlan.md](./InstrumentManager/InstrumentManager_RemainingFixPlan.md) | 遗留修复计划 | Partial | 逐项以代码为准 |

## Orchestrator

| 文件 | 主题 | 状态 | 落地线索 |
|---|---|---|---|
| [Orchestrator_OptimizationPlan.md](./Orchestrator/Orchestrator_OptimizationPlan.md) | 编排优化计划 | Partial | `core/ai/sequence_patch.py` · `sequence_diff.py` 已落地 |

## Pages

| 文件 | 主题 | 状态 | 落地线索 |
|---|---|---|---|
| [newModuleTest.md](./Pages/newModuleTest.md) | Module Test 方案 | Done | `core/module_test/` · `ui/pages/module_test/` |
| [ModuleTest_DutModeManagement.md](./Pages/ModuleTest_DutModeManagement.md) | DUT 工作模式管理 | Done | `core/module_test/mode_manager.py` |

## SerialCom

| 文件 | 主题 | 状态 | 落地线索 |
|---|---|---|---|
| [SerialCom_MultiSessionArchitecture.md](./SerialCom/SerialCom_MultiSessionArchitecture.md) | 多会话架构 | Done | `ui/modules/serialCom_module/mixins/` |
| [SerialCom_ScriptSequenceDesign.md](./SerialCom/SerialCom_ScriptSequenceDesign.md) | 脚本序列设计 | Done | `core/serial_script/script_engine.py` |
| [SerialCom_AutoBaudrateDetection.md](./SerialCom/SerialCom_AutoBaudrateDetection.md) | 自动波特率 | Partial | 逻辑已落地，细节以代码为准 |
| [SerialCom_QuickCommands_UIStyle.md](./SerialCom/SerialCom_QuickCommands_UIStyle.md) | 快捷指令样式 | Partial | 同上 |
| [SerialCom_RX_DataVisualizationPlan.md](./SerialCom/SerialCom_RX_DataVisualizationPlan.md) | RX 数据可视化 | Partial | 同上 |

## UI

| 文件 | 主题 | 状态 | 落地线索 |
|---|---|---|---|
| [ExecutionLogs_CompositionRefactor.md](./UI/ExecutionLogs_CompositionRefactor.md) | 日志区组合重构 | Done | `ExecutionLogsFrame.wrap_with` |
| [AIAssistant_UI_Components.md](./UI/AIAssistant_UI_Components.md) | AI 面板组件 | Partial | `ui/ai/AI_Assistant_Weight.md` |
| [UI_OptimizationTracker.md](./UI/UI_OptimizationTracker.md) | UI 优化跟踪 | Partial | Option A 主题已落地 |
| [AI_Assistant_UI_Optimize.md](./UI/AI_Assistant_UI_Optimize.md) | AI 面板 UI 优化 | 未确认 | 按代码判断 |

## 维护规则

- 新方案文档放对应子目录，并在本表登记一行（主题 + 状态 + 落地线索）。
- 方案落地完成后把状态改为 `Done` 并补落地线索；被推翻的方案标 `Superseded` 并指向替代文档 / ADR。
- 方案正文**不**作为实现依据；实现变更以代码 + `AGENTS.md` + ADR 为准。
