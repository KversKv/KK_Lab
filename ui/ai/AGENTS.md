# ui/ai/ — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../AGENTS.md) 与 [ui/AGENTS.md](../AGENTS.md)。本文件覆盖 AI 助手面板层；服务侧见 [core/ai/AGENTS.md](../../core/ai/AGENTS.md)。

## 加载指针

- 服务 / Action / Profile / 波形摘要 → @see [core/ai/AGENTS.md](../../core/ai/AGENTS.md) · ADR [003](../../docs/ai/decisions/003-ai-assist-titlebar.md) · [004](../../docs/ai/decisions/004-ai-action-registry.md)
- 布局与配色还原参考 → [AI_Assistant_Weight.md](./AI_Assistant_Weight.md)
- 坑点 → @see [03_GOTCHAS](../../docs/ai/03_GOTCHAS.md) 索引 §26 / §27 / §50 → `docs/ai/gotchas/ai.md`

## 职责边界

- UI 层只做展示 / 采集 / 注入回调：**禁**触碰 `instruments/` 与 `lib/`，**禁**阻塞 IO。
- 允许 import `core.ai.*`（服务、schema、dispatcher、profiles、prompt_manager、curator、algorithms 等）；**禁**在 UI 层实现业务 / 仪器逻辑。
- `MODULE_VERSION` 在 `__init__.py`（当前 `0.5.0`），单独迭代时 +1（见 [10_VERSIONING](../../docs/ai/10_VERSIONING.md)）。

## 公共契约

- `AIAssistPanel(service: AIService, parent=None)`：信号 `request_close / request_open / pick_requested` + 任务托盘 `cancel_requested(str) / view_requested(str) / stop_requested(str)`；注入点 `set_waveform_provider_callback / set_waveform_range_getter / set_waveform_marker_getter / set_config_apply_callback / set_script_apply_callback / set_draft_preview_getters / attach_picked_context / on_page_changed / confirm_action`。
- `ChatView(QScrollArea)`：信号 `feedback_submitted(str,str) / curate_requested(str,str) / manage_memory_requested()`；`ActionConfirmCard` 信号 `run_clicked / reject_clicked / allow_session_clicked / allow_clicked`。
- 对话框 `ActionConfirmDialog / AISettingsDialog / ConfigPreviewDialog / ScriptPreviewDialog / CurateDialog / KKLabMemoryDialog / KKLabMemoryManagerDialog`：**parent 必传**，OK/Cancel `default/autoDefault` 显式二元化（红线 #5）；统一走 `dialog_theme.apply_ai_dialog_theme`（防首帧闪白）。
- `ElementPicker(QObject)`：`toggle / start / cancel / pick_at / copy_name_at`（`Ctrl+Shift+C`，纯 UI，禁碰仪器逻辑）。
- `panel_state.load_panel_state() -> (bool, int)` / `save_panel_state` / `clamp_width`（240~1200，默认 360，落 `user_data/ai/ui_state.json`）。
- 纯函数模块：`markdown_renderer`（`parse_markdown_incremental / split_markdown_blocks / render_markdown / render_block / render_table / render_inline` + `MarkdownBlock`）、`transcript_exporter.build_export_markdown`。

## 局部坑点

- 上下文自我污染与强制重试闪退（03§26）：worker `finished` 槽链再起 worker 必须 `QTimer.singleShot(>=50ms)`。
- 流式长回复逐 token 重建控件 / 附件线程双向析构卡顿（03§50）：只增量渲染未闭合尾部，闭合块冻结。
- AI 落盘只写 `get_user_data_dir()` 下的 `.local` / `user_data/ai/`，禁写只读 `resources/`（03§27）。
