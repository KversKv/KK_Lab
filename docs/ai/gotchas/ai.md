# 03 坑点 · AI 助手（§N 索引见 [03_GOTCHAS.md](../03_GOTCHAS.md)）

> 📌 何时读我：改 `core/ai/` / `ui/ai/`、agent 轮次、流式渲染、AI 落盘位置时。
> §N 编号全局稳定、**永不重排**；跨文件引用一律写 `03§N`。
> 本文件是 [03_GOTCHAS.md](../03_GOTCHAS.md) 索引登记的分域正文，坑点唯一事实源。

---

## 26. AI Agent「上下文自我污染」与「强制重试启新 worker 的时序闪退」

**现象 A（多次设置不生效）**：新对话第一次让 AI"打开通道 1"能真控制仪器，第二次起 AI 只回"✅ CH1 输出已开启，系统已弹出确认框…"之类文字，但**不再发 tool_call**，仪器不动。

**根因 A —— 上下文自我污染**：AI 第一次真调工具成功后，它编造的"系统已弹出确认框/确认后即执行"叙述被写入 `history` 并由 `PromptManager.build_messages` 原样回灌；第二次起模型照抄这段文本、不再发 `tool_call` → `ActionDispatcher` 无动作可执行。

**修复 A —— 动作轮强制要求 tool_call**（[ai_service.py](../../../core/ai/ai_service.py)）：
- `_looks_like_fake_execution(content)` 识别"嘴上执行"关键词；
- 仅当 `_agent_rounds == 0 and not _agent_forced_retry`（真·首轮、一次工具都没调过）才触发，避免误判多轮真执行后的合法总结；
- 回灌 `_FORCE_TOOL_NUDGE` 强约束提示，`_agent_forced_retry=True`，重跑一轮逼模型改用工具。

**现象 B（强制重试后窗口闪退）**：实施修复 A 后，触发强制重试时进程**无声退出**（非 segfault，`faulthandler` 抓不到栈、写文件为空 → 这是关键判据：空 faulthandler ≈ Qt 内部状态损坏 abort，而非野指针）。

**根因 B —— QThread 清理时序竞争**：强制重试在首轮 worker 的 `finished` 回调链里用 `QTimer.singleShot(0, ...)` 再起新 worker，回调被排到**首轮 QThread 的 `finished → _cleanup_thread`（deleteLater）之前**，二者交织破坏 Qt 线程对象状态。

**修复 B**：把重试延后量从 `0ms` 改为 `QTimer.singleShot(50, self._run_forced_retry)`，让首轮线程的 `finished`/`deleteLater` 先排空，竞争消失。`_run_forced_retry` 为独立延后入口（先 `_teardown_thread` 再 `_run_next_agent_round`）。

**规则**：
- AI 历史回灌是污染传播路径；凡"声称已执行控制类动作"的轮次必须强制走真 tool_call，禁止用文字假装完成。
- 在 worker `finished` 信号槽链里**再起新 QThread worker**，必须用**带正延迟**的 `singleShot`（≥50ms）或等首轮线程 `finished` 完全处理后再启动，禁止 `singleShot(0)` 直接重入，否则与上一轮线程清理竞态导致闪退。
- 排查"无声闪退"时：`faulthandler` 输出为空往往指向 Qt 线程/对象生命周期问题，而非 C 段错误；用分步 `logger.warning` 埋点夹逼定位（注意 `StreamHandler` 默认每条 flush，最后一条日志可信）。

## 27. AI 经验沉淀写盘：`resources/` 打包后只读，必须写本机 `.local` 覆盖文件

**现象**：开发态把 AI「一键沉淀」的纠偏片段、快捷指令、项目规则直接写回随包的 `resources/ai/nudges.json` 看似可行；PyInstaller 打包（frozen）后，`resources/` 落在只读安装目录（甚至 `_MEI` 临时解包目录），运行时写入会 `PermissionError` 或写到临时目录被下次启动丢弃。

**根因**：随包资源是只读发布物；用户态可写数据必须落在 `get_user_data_dir()`（`user_data/`），二者不能混。

**修复（本机 `.local` 覆盖方案）**：
- 随包只读：`resources/ai/nudges.json`（出厂片段库）。
- 本机可写：`user_data/ai/nudges.local.json` / `quick_actions.local.json` / `project_rules.local.md` / `user_prompt.md` 与 `tests/ai_eval/cases/local_*.json`。
- 加载侧合并：[nudges.py](../../../core/ai/nudges.py) 按 `id` 合并（本机优先覆盖随包）；[profiles.py](../../../core/ai/profiles.py) 按 `page_key` 合并快捷指令；[prompt_manager.py](../../../core/ai/prompt_manager.py) 把本机项目规则插在「项目层之后、Profile 之前」。
- 写入侧统一走 [curator.py](../../../core/ai/curator.py)，只写 `.local`；`reset_local()` 只删本机沉淀，不动随包出厂项。

**规则**：
- 凡运行时需写入的 AI 配置/经验，一律写 `get_user_data_dir()` 下的 `.local` 文件，禁止写 `resources/`。
- 「随包出厂 + 本机覆盖」按稳定主键（`id` / `page_key`）合并，本机优先；删除/重置只作用于本机层。

## 50. AI 流式长回复逐 token 重建控件 / 附件线程双向析构卡顿

**现象**：Single DCDC 附件生成多表格测试序列时，UI 连续数十秒不响应，内存可涨数 GiB；PDF 附件选择也有秒级停顿。

**根因与修复**：
- `ChatView.append_stream_delta` 旧实现每个增量都销毁并重建全部 Markdown / 代码 / 表格控件，长回复形成二次增长的布局与 DeferredDelete 队列。现保留 80ms 合并节流，并由 `_MarkdownBubble` 仅扫描未提交后缀：闭合块进入 `_committed_blocks` 永久冻结，唯一活跃尾部原地渲染 Styled HTML / 更新代码编辑器；结束先补齐未 flush 增量再定型，全文不一致才回退全量渲染。禁止重绘已提交块，智能粘底不得抢用户滚动条。
- PDF/文本读取在 [ai_assist_panel.py](../../../ui/ai/ai_assist_panel.py) 统一走 `_AttachmentWorker`，解析期间禁止发送；`pypdf` 首次导入还会扫描 PATH 中的 `jbig2dec`，必须留在后台线程。
- PySide6 下主线程析构 QThread 等待工作线程、工作线程析构 Worker 又等待 GIL 可形成死锁；Worker/QThread 回收延后 50ms，并在定时回调闭包中保留 Worker 引用，禁止同帧跨线程 `deleteLater` 后立刻释放包装对象。

