# KK_Lab - AI 长期约定（Session Memory）

> 📌 何时读我：需要项目长期偏好 / 约定时**按需**读取（≤ 5 KB，非每次必读）。
> 写入规则：只记录**长期有效**的偏好与约定（每条 1–3 行）；**不记变更履历**（历史改动查 `git log`）、不记一次性调试步骤。
> 硬红线唯一事实源 = 根 [AGENTS.md](../../AGENTS.md)；坑点唯一事实源 = [03_GOTCHAS.md](./03_GOTCHAS.md) 索引 + [gotchas/](./gotchas/) 分域文件。

---

## 项目核心

- **KK_Lab**：PySide6 桌面工具，BES 芯片功耗 / PMU / Charger 测试。
- 平台：Windows 64-bit；Python ≥ 3.12；PowerShell 5.x（禁 `&&` / `||` / bash heredoc）。
- 入口：根 [AGENTS.md](../../AGENTS.md)（硬红线 + 加载 SOP）→ 命中子模块 `AGENTS.md`（就近继承）→ 按需 `docs/ai/` 专题。
- 流程：[09_WORKFLOW.md](./09_WORKFLOW.md)（调用 / 执行 / 回归）；勾选项与同步矩阵：[08_CHECKLISTS.md](./08_CHECKLISTS.md)。

## 长期约定

- 回复语言：**简体中文**（随用户语言切换）；代码注释**不主动增删**，保留原文件风格。
- `DEBUG_MOCK` 改完需重启应用，不得热切换。
- 打包：主程序 `python -m PyInstaller spec/kk_lab.spec --clean --noconfirm`；子工具 `spec/n6705c_datalog.spec`；资源路径 `sys._MEIPASS` fallback 到脚本目录。
- 结果落 `Results/`（文件名带时间戳）；资料放 `Temp_Docs/`。
- 文档体系：根 `AGENTS.md`（路由器）+ 子模块 `AGENTS.md`（局部就近）+ `docs/ai/`（跨模块专题）+ `.agents/skills/`（可复用操作流程）；**机器可判定的规则一律交给 lint / 测试，不占提示词**（见 [ADR 006](./decisions/006-ai-collab-architecture.md)）。
- 新坑点写入 `docs/ai/gotchas/<分域>.md` 并在 `03_GOTCHAS.md` 索引登记 §N；子模块只留精炼版 + `@see 03§N` 指针。
