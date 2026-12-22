# core/ai/ — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../AGENTS.md) 与 [core/AGENTS.md](../AGENTS.md)。仅存放 AI 子系统局部知识。

## 加载指针（AI 按需拉取）

- **Action Registry / 权限 / 审计设计** → @see ADR [004-ai-action-registry](../../docs/ai/decisions/004-ai-action-registry.md)
- **AI Assist 顶栏方案** → @see ADR [003-ai-assist-titlebar](../../docs/ai/decisions/003-ai-assist-titlebar.md)
- **跨模块坑** → @see [docs/ai/03_GOTCHAS.md](../../docs/ai/03_GOTCHAS.md)
- **功能需求原始文档** → @see [docs/ai/feature_requests/AIAssist/](../../docs/ai/feature_requests/AIAssist/)

## 本模块职责与边界

- **职责**：AI 对话、日志 / 波形分析、草案生成、受控动作执行、经验沉淀。
- **上游**：`ui/ai/`（面板、确认框、预览对话框）。
- **下游**：`core/instruments/`（InstrumentManager）、`instruments/factory.py`、`chips/`、`user_data/ai/`。
- **铁律**：`core/ai/` **禁止** import `PySide6.QtWidgets`；动作 handler 通过 `ActionDeps` 注入回调间接操作 UI / 仪器，保持 `core` 不反向依赖 `ui`。

## 接口契约（对外不可破坏）

- `AIService` 信号：`response_started / response_delta / response_finished / analysis_ready / draft_ready / action_requested / action_result`。
- 动作链路固定：`Dispatcher.prepare()` 在主线程完成校验/权限/确认，`execute_prepared()` 按 `ActionSpec.run_in_background` 在前/后台执行并写审计；`dispatch()` 保持同步兼容。
- 风险四级：`low` / `medium` / `high`（确认） / `critical`（默认禁）。
- 本机可写 AI 配置一律走 `get_user_data_dir()` 下的 `.local` 文件，禁止写 `resources/`。
- 波形事件算法默认 `pelt`（LTTB+PELT）；Datalog 摘要图与 AI 摘要统一经 `detect_event_result()` 消费 `AISettings`，禁止另设算法参数副本；事件感知降采样须以 `include_baseline=False` 排除 PELT 基线段。

## 局部约定

- PELT 自动模式处理长波形时，平台检测使用原始窗口统计，LTTB 仅定位瞬态；各段原始索引闭区间互不重叠，报告限段时仍须覆盖末点。

- **传输层**：`newapi_client.py` 走内网 New API 网关；`httpx` 必须 `trust_env=False` 绕系统代理；各页 `max_tokens` 统一 131072（128K，GLM 推理模型防推理耗尽）；推理字段兼容 `reasoning` / `reasoning_content`（智谱系为后者）。
- **草案仅草案**：生成 → 预览 → 本地校验 → 确认 → apply；`script` 草案 error 禁 apply、warning 二次确认。
- **序列草案两步流（agent 模式，orchestrator）**：新建完整序列调 `generate_sequence_draft(sequence=…)`；局部修改优先调 `patch_sequence_draft(ops=…)`，按上下文稳定 `uid` 改参/插入/删除/移动（保留 `path` 兼容，移动禁止进入自身子树），避免多步下标漂移。两者均在本地反序列化 + preflight 后登记完整 `script_draft`（patch 定位 error 同样阻止登记并回显），再调 `apply_test_config_draft(draft_id)` 经确认载入画布。`SequenceContextProvider` 摘要须含 `uid`，params 超 6 项须标注 `+N more params`；节点目录过滤旧版 `IfElse/IfThenElse` 与 `unsupported_reason` 非空节点。
- **序列确认 Diff**：非空画布预览统一走 `sequence_diff.py`，按 `uid` 递归比较参数、父级与位置；空画布由 UI 回退节点树摘要。本模块保持纯逻辑，禁 Qt。
- **流式仅 chat 模式**：`agent / analysis / draft` 仍走非流式。
- Single LDO / DCDC 配置草案仅登记 `changes`，按目标子页校验应用；禁止将只读目录和完整旧快照回灌。
- **模型选择优先级**：`set_model_override` > Profile > 默认。
- **工具轮次上限按 profile 可配**：`max_tool_rounds`（缺省 `_MAX_TOOL_ROUNDS=5`），send/resume 进 agent 时读入 `_agent_max_rounds`；datalog=12（Stage Resample 标定闭环需多轮，5 轮曾中途截断）。
- **Tools 动态裁剪**：`ToolFilterContext` 注入已连接仪器类型、page_key 与串口状态；`to_tools()` 无上下文仍全量。scope/chamber 按连接类型或专用页保留；serial 需管理器且已连接或位于 `kk_serials`；I2C 仅硬件调试页白名单；发现、连接与切页入口始终保留。
- **电源 AI 动作**：`query_instrument` 禁分号/换行且仅允许单条查询；`read_power_channel` 聚合读取；`configure_power_channel` 为 high、单确认、单租约 + `io_lock`，关输出优先、开输出最后，部分失败须报告已执行步骤及未自动回滚；N6705C CCLoad（兼容 `CCL/CCLO/CCLOAD`，大小写不敏感）开态设 0 A、关态以 0 A 开机均前置拒绝，`configure_power_channel` 与 `set_instrument_current` 共用校验。
- **硬件工具后台串行**：仅阻塞硬件 IO 标 `run_in_background=True`；`InstrumentManager.*_async`（内部创建 `QThread`）与 `find_sessions` / capabilities 等纯内存快照查询禁设 True，UI 回调与 `chamber_wait_stable` 同样保持 False；`_ToolWorker` 结果信号须连接 `AIService` 绑定槽（禁 lambda，防止回调留在 Worker 线程），主线程回灌后延时 ≥50ms 推进；cancel 以批次号废止后续调用与旧回调。
- **Datalog Stage Resample 三阶段闭环**（profiles.py datalog 规则 5）：无 Marker 先问用户 5 段描述 → t0/t1 小窗标定 params → 去窗全波形一次提取 → apply 落地；`resample_waveform_stages` 点数保护按评估网格 n/jump>60000 计，jump 足够大放行全波形。
- **SerialSessionManager 是每页面实例**，非全局单例；解析当前活动页的 `_sc_session_manager`。
- **历史污染防控**：凡"声称已执行控制类动作"的轮次必须强制真 `tool_call`，禁止文字假装完成（见 §26）。
- **领域经验落点**：页面级长期经验（被测对象背景、电压域划分、典型波形形态等）写 `docs/kk_lab_ai_memory/<归类>/<page_key>/memory.md`（项目级）或 `.local.md`（本机），由 `read_summary()` 自动注入 system 段，**禁止**为此改 `profiles.py` 的 `system_prompt`（那里只写页面能力边界与铁律）。`_entries_to_summary` 会过滤 `页面/来源/稳定性/类型/风险等级/关联项/验证方式` 等元数据字段行，只送 `摘要/内容/适用条件/现象/原因/处理办法` 等要点（每条上限 12 行、每类取最近 12 条），故经验务必写进 `内容` / `适用条件` 而非塞在标题或元数据里。

## 局部坑点

> 详细背景见 [docs/ai/03_GOTCHAS.md](../../docs/ai/03_GOTCHAS.md)。

- **§26 上下文自我污染**：AI 首轮真调工具后编造"已弹确认框"叙述入 history 回灌，后续轮照抄不发 `tool_call`。修复靠 `_looks_like_fake_execution` + `_FORCE_TOOL_NUDGE` + `_agent_forced_retry`，且仅 `_agent_rounds == 0` 触发。
- **§26 强制重试闪退**：worker `finished` 槽链里用 `singleShot(0)` 再起新 worker，会与首轮 QThread `finished→deleteLater` 清理竞态 → 无声闪退（faulthandler 为空）。必须用 `singleShot(≥50ms)`。
- **§27 AI 经验写盘**：`resources/` 打包后只读；纠偏片段 / 快捷指令 / 项目规则写 `user_data/ai/*.local.json` / `.local.md`，加载侧按 `id` / `page_key` 合并，本机优先。
- **波形摘要时效**：`prompt_manager.build_messages` 的 `waveform_context` 放在**本轮 user 消息开头**并附时效声明，防止模型锚定历史 Marker 旧值。
- **波形摘要裁剪三律（2026-12-01「AI 读不到内容」事故）**：① `format_waveform_digest` 形状点每通道封顶 `_SHAPE_POINTS_CAP=1500`（事件感知降采样事件区全密度，点数可远超 base_points，实测 18917 点≈360KB 单行）；② 波形裁剪走 `_clip_waveform_context`——结构化摘要（统计/事件/段落/Marker）优先保全，形状点只分剩余预算；③ `clip_context_block` 遇超预算单行**跳过继续**收其它行，禁整体中止（否则一行超大把摘要裁成只剩标题+省略标记）。
- **§28 推理模型空回复误报「无受控能力」**：datalog 等纯分析页（无 CAP_* 契约能力但注册了 UI 动作）仍进 agent 模式；推理模型（glm-5.2-fp8）若 `max_tokens` 过小（如 2048），推理耗尽全部 output token 导致 content 为空 → `_empty_response_fallback()` 误报「未声明任何 AI 受控能力」。修复四管齐下：① datalog profile `max_tokens` 提至 8192；② profile system_prompt 显式声明波形分析无需工具；③ `_empty_response_fallback` 检查 `_last_had_waveform` 标记，波形场景不报「无能力」而是引导重试；④ **超时同步放大**：`max_tokens` 提高后推理耗时翻倍，全局 `timeout_seconds=60` 不够——新增 `AISettings.model_timeouts` 按模型配置超时，glm-5.x-fp8 默认 180s，`_make_client(model)` 按 `timeout_for(model)` 解析。
- **§29 推理耗尽空响应排查三件套**：orchestrator 页复现"流式响应为空"——GLM 长任务（序列草案生成）reasoning 在 content/tool_calls 输出前耗尽 max_tokens（当时 4096）；且智谱流式推理字段为 `reasoning_content` 非 `reasoning`，未兼容时 reasoning 累计也为空 → 三者全空误报。修复：① 全页 max_tokens 统一 131072，超时默认同步 300s；② `_parse_chunk`/`_parse` 兼容 `reasoning_content`；③ 空响应报错带 `finish_reason`+`max_tokens`。另：trace 的 `mode` 字段在失败路径固定记 `chat`（`_on_failed`），不代表真实请求模式，排查勿当真。
- **§50 AI 长回复 / 附件卡顿**：流式增量禁止逐 token 全量重建 Markdown/表格控件；80ms 合并后仅解析未提交后缀，闭合块冻结、唯一尾部原地富渲染，结束先补齐未 flush 增量再定型。附件读取/PDF 解析走 QThread；Worker/QThread 延后 50ms 回收并保留 Worker 引用，防双向析构互等 GIL。
