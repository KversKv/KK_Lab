# core/ai/ — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../AGENTS.md) 与 [core/AGENTS.md](../AGENTS.md)。本文件覆盖 AI 对话、草案、受控动作、波形摘要与推理模型坑点。

## 加载指针

- Action Registry / 顶栏设计 → @see ADR [004](../../docs/ai/decisions/004-ai-action-registry.md) · ADR [003](../../docs/ai/decisions/003-ai-assist-titlebar.md)
- 跨模块坑 → @see [docs/ai/03_GOTCHAS.md](../../docs/ai/03_GOTCHAS.md) §26 / §27 / §28 / §29 / §50

## 核心契约

- **边界与信号**：禁 `QtWidgets`，动作经 `ActionDeps` 回调操作 UI/仪器；`AIService` 固定信号 `response_started / response_delta / response_finished / analysis_ready / draft_ready / action_requested / action_result`。
- **动作链路与风险**：`Dispatcher.prepare()`（主线程校验/权限/确认）→ `execute_prepared()`（按 `ActionSpec.run_in_background` 前/后台执行并写审计）；四级风险 `low / medium / high(确认) / critical(默认禁)`。
- **可写落点**：本机 AI 配置/纠偏/规则一律写 `get_user_data_dir()` 下的 `.local` 文件，禁写只读 `resources/`（@see 03§27）。
- **波形算法唯一入口**：默认 `pelt`（LTTB+PELT），统一经 `detect_event_result()` 消费 `AISettings`（禁另设参数副本）；降采样传 `include_baseline=False`；长波形平台用原始窗口统计，各段闭区间不重叠且覆盖末点。

## 传输、草案与工具规约

- **传输与模型参数**：`newapi_client.py` 走内网网关，`httpx` 必须 `trust_env=False`；全页 `max_tokens=131072`、默认超时 `300s`（支持 `AISettings.model_timeouts` 按模型覆写）；推理字段同时兼容 `reasoning` / `reasoning_content`；模型优先级 `set_model_override > Profile > 默认`；流式仅 chat 模式；`max_tool_rounds` 按 profile 配（默认 5，datalog=12）。
- **草案仅草案**：生成 → 预览 → 本地校验 → 确认 → apply（`script` error 禁 apply，warning 二次确认）；Single LDO/DCDC 仅登记 `changes` 不回灌旧快照。
- **序列草案两步流（orchestrator）**：新建调 `generate_sequence_draft`，局部改优先 `patch_sequence_draft(ops=...)` 按稳定 `uid` 操作（禁移入自身子树），preflight 登记后经 `apply_test_config_draft` 确认载入；非空画布 Diff 走 `sequence_diff.py`；摘要含 `uid`（params >6 注 `+N more params`），过滤 `IfElse/IfThenElse` 与 `unsupported_reason` 节点。
- **Tools 裁剪与串口作用域**：`ToolFilterContext` 按已连仪器（含电源/会话态、隐去 4 项冗余原子读）、`page_key`（隔离 Datalog 6 项、Orchestrator 状态、Single 无 I2C）、`has_page_ui_actions`、串口及意图/状态（记忆管理 5 项、调度/诊断/任务/产物）裁剪；`SerialSessionManager` 为每页实例（`_sc_session_manager`）。
- **上下文分层与预算**：`project_prompt`/`user_prompt`/`.local` 剥 HTML 注释；全局规则按能力/页面条件注入，按模型档位注 1 行协作提示；重型 SOP 走 `profile.playbooks` 按需匹配；`RuntimeStateProvider`（时间/仪器/串口/UI动作/页面状态/活跃任务/会话附件/近60s错误）、实时画布与 `extra_context` 贴近 `user` 保前缀缓存；历史附件经 `SessionAttachmentStore`+`read_session_attachment` 回读；Agent 历史持久化紧凑 `action_trail`，trace 聚合记录 `usage`/`tool_names`/`tools_tokens`；`fit_messages` 扣 `tools_tokens`；`analyze_logs` 走精简 `system_override`。
- **电源与硬件后台工具**：`query_instrument` 禁分号/换行；`configure_power_channel` 为 high 单确认+`io_lock`（先关后开、部分失败报已执行步），与 `set_instrument_current` 共用 CCLoad 0A 拒绝。仅阻塞硬件 IO 标 `run_in_background=True`；`_ToolWorker` 绑 `AIService` 绑定槽（禁 lambda），延 ≥50ms 推进，cancel 凭批次号废止旧回调。
- **Datalog Stage Resample**：无 Marker 先问 5 段 → 小窗标定 → 去窗全波形提取 → apply；点数保护按 `n/jump > 60000`。
- **领域经验落点**：页面长期经验写 `docs/kk_lab_ai_memory/<归类>/<page_key>/memory.md`（或 `.local.md`），**禁改 `profiles.py` `system_prompt`**；要点写进 `内容`/`适用条件`（`_entries_to_summary` 会剥离元数据行）。

## 局部坑点

- **假执行与重试闪退（03§26）**：靠 `_looks_like_fake_execution` + `_FORCE_TOOL_NUDGE` 仅在 `_agent_rounds==0` 强制重试；worker `finished` 槽链重启 worker 必须 `QTimer.singleShot(>=50ms)`（禁 `0` 致竞态无声闪退）。
- **波形摘要时效与裁剪**：`waveform_context` 置 `user` 开头附时效声明；① 实时发送默认 300 点/通道（硬封顶 `_SHAPE_POINTS_CAP=1500`），非波形意图跳过自动构建；② `_clip_waveform_context` 优先保结构化摘要；③ `clip_context_block` 遇超预算单行跳过继续。
- **推理耗尽空响应（03§28 / §29）**：`_empty_response_fallback` 检查 `_last_had_waveform` 避免纯分析页误报「无受控能力」，报错需带 `finish_reason` + `max_tokens`；注意 `_on_failed` 写 trace 的 `mode` 固定为 `chat`，排查勿当真。
- **长回复与附件卡顿（03§50）**：流式 80ms 合并且仅增量渲染未闭合尾部（冻结闭合块），结束先 flush 再定型；附件/PDF 解析走 QThread 并延后 50ms 回收 Worker 引用防 GIL 死锁。
