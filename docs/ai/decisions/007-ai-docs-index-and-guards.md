# ADR 007 - AI 协作文档体系：索引化 + Skills + 机器守卫

- **状态**：Accepted
- **日期**：2026-12-26
- **范围**：根 `AGENTS.md`、子模块 `AGENTS.md`（31 个）、`docs/ai/`（00–10 / memory / decisions / gotchas / feature_requests）、`.agents/skills/`、`tests/test_ai_docs.py` · `tests/test_redline_ratchets.py` · `tests/test_architecture_layers.py`、`pyproject.toml`、`.github/workflows/quality.yml`、`DIRECTORY_STRUCTURE.txt`
- **关联**：[ADR 006](./006-ai-collab-architecture.md)（路由器 + 分层就近加载）、[agents_md_architecture_review.md](../../plans/agents_md_architecture_review.md)

---

## 背景

ADR 006 建立了「根路由器 + 子模块就近 + `docs/ai/` 专题」三层架构，方向正确，但执行层遗留问题：

1. **自相矛盾**：`09_WORKFLOW` 仍要求「必读三件套 + 每次读 memory」，与根 SOP「禁止预防性通读」冲突。
2. **大文件让按需加载落空**：`03_GOTCHAS`（64.5 KB / 51 节）与 `memory.md`（54.7 KB）几乎每次都被整份拉入。
3. **文档腐化**：约 300 处相对链接失效、95 处 `file:///` 本机绝对路径；同一规则在 4–5 处各存一份并已开始漂移。
4. **红线全靠自觉**：可机器判定的红线（`print` / 裸 `except` / `setFixedHeight` / `'@py'` / Emoji / 分层）没有机器检查，存量违规会被 AI 照着邻近代码学。

## 决策

1. **加载规则单一事实源**：根 `AGENTS.md` 定义加载 SOP 与硬红线；`09_WORKFLOW` 只定义流程顺序；`08_CHECKLISTS` 只做勾选项 + 同步矩阵；其余位置一律指针，不复制条文。
2. **坑点索引化**：`03_GOTCHAS.md` 改为索引（每节一行：§N + 标题 + 分域），正文拆到 `docs/ai/gotchas/` 七个分域文件（visa / packaging / runtime / threading / qss_layout / ai / serial）；**§N 编号永不重排**，既有 `@see 03§N` 指针继续有效。
3. **memory 只留长期约定**：删除变更履历（历史查 `git log`），硬红线与坑点改为指针。
4. **流程转 Skills**：新增驱动 / 新增页面 / 发版 / 收尾同步抽到 `.agents/skills/`（按 description 触发）；`05`–`07` / `10` 只保留参考信息。
5. **机器能查的一律机器查**：文档 lint + 红线棘轮 + 分层守卫进 pytest 与 CI；提示词只保留机器无法判定的约束。
6. **覆盖补齐**：`ui/` · `ui/widgets/` · `ui/ai/` · `core/orchestrator/` · `tests/` 建局部 `AGENTS.md`；`feature_requests/` 加状态索引与横幅（历史方案不得当作现状）。

## 影响

- **链接**：293 处修复；失效链接 0，`file:///` 链接 0。
- **体积**：`memory.md` 54.7 KB → 1.9 KB；`03_GOTCHAS` 索引 7.0 KB，正文按域拆分（最大 `qss_layout.md` 31.5 KB）。
- **守卫**：ruff 增 `E722`；三个守卫测试随 pytest / CI 运行；6 个超预算子模块 `AGENTS.md` 转为「只减不增」棘轮。
- **新增文件**：`docs/ai/gotchas/*.md`（7）· `.agents/skills/*/SKILL.md`（4）· 子模块 `AGENTS.md`（5）· `docs/ai/feature_requests/README.md` · `tests/test_ai_docs.py` · `tests/test_redline_ratchets.py` · `tests/test_architecture_layers.py`。

## 遗留

- 存量未清零：`setFixedHeight`（215 处）· `print`（生产域 103 处）· `'@py'`（11 处）· Emoji（20 处），靠棘轮逐步收敛。
- `qss_layout.md` 仍偏大（15 节），后续可再拆 QSS 与布局/控件两域。
- 真机验收与 CI 实跑需外部条件。

## 相关

- [ADR 006](./006-ai-collab-architecture.md) · [03_GOTCHAS 索引](../03_GOTCHAS.md) · [09_WORKFLOW](../09_WORKFLOW.md) · [08_CHECKLISTS](../08_CHECKLISTS.md)
