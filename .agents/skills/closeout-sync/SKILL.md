---
name: closeout-sync
description: 在 KK_Lab 任何改动收尾时使用。覆盖工程清单同步矩阵（DIRECTORY_STRUCTURE / spec / helps / requirements）、文档沉淀（ADR / 坑点分域 / memory / 命令）、AGENTS.md 就近维护与篇幅预算、质量门禁与文档 lint、汇报摘要与提交纪律。
---

# 收尾同步（操作流程）

> 同步矩阵**唯一事实源** = [08_CHECKLISTS.md](../../../docs/ai/08_CHECKLISTS.md)「工程清单同步」；流程顺序见 [09_WORKFLOW.md](../../../docs/ai/09_WORKFLOW.md) §3；防膨胀铁律见根 [AGENTS.md](../../../AGENTS.md)「收尾维护规则」。

## 1. 工程清单同步矩阵（逐项核对）

| 触发条件 | 必须同步 |
|---|---|
| 新增 / 删除 / 重命名目录或顶层重要文件（含 `.py` / `.md` / 资源子目录） | [DIRECTORY_STRUCTURE.txt](../../../DIRECTORY_STRUCTURE.txt) |
| 新增 `resources/` 子目录 / `lib/` 新 DLL / `chips/` 子目录 / 任何运行时进包资源 | [spec/kk_lab.spec](../../../spec/kk_lab.spec) 的 `datas`（必要时 `hiddenimports`） |
| 新增 / 重命名功能页面或顶层功能入口 | [helps/](../../../helps/) 对应 HTML |
| 源码 import 新第三方包或锁定版本变动 | [requirements.txt](../../../requirements.txt) |
| 仅 `docs/ai/*.md` / `AGENTS.md` / `.trae/rules/*` 等纯文档 | 只同步 `DIRECTORY_STRUCTURE.txt`；spec / helps / requirements 不改 |

> `DIRECTORY_STRUCTURE.txt` 与 `requirements.txt` 是历史盲区，必须主动核对，不默认"没碰过就不用改"。

## 2. 文档沉淀（按需，只写长期有效内容）

- 架构级 / 方向性决策 → 新增 `docs/ai/decisions/NNN-xxx.md`（编号顺延）。
- 新坑点 → 追加到对应 `docs/ai/gotchas/<分域>.md` 末尾，§N 顺延，并在 [03_GOTCHAS.md](../../../docs/ai/03_GOTCHAS.md) 索引登记一行。
- 长期偏好 / 约定 → [memory.md](../../../docs/ai/memory.md)（**不记变更履历**，历史查 `git log`）。
- 新增 lint / test 命令 → 更新 [02_COMMANDS.md](../../../docs/ai/02_COMMANDS.md) 与根 `AGENTS.md`。
- 新功能分组 / 页面 → 按需更新 [00_OVERVIEW.md](../../../docs/ai/00_OVERVIEW.md)。

## 3. AGENTS.md 就近维护

- 只维护**本次真正改动所在那一级** `AGENTS.md`；跨模块坑写 `docs/ai/gotchas/`。
- 三不写：不复述父级红线与坑点正文（只留 `@see 03§N` 指针）；不写功能说明书 / 源码复述；不留事故流水账。
- 篇幅预算：单条 bullet ≤ 300 字；中间路由层 ≤ 4 KB，叶子模块 ≤ 5 KB；长协议 / 字段表抽到同目录 `REFERENCE.md`。

## 4. 验证

```powershell
python -m ruff check .
python -m mypy
python -m pytest -m "not qt"
$env:QT_QPA_PLATFORM="offscreen"; python -m pytest -m qt
```

文档与红线由 `tests/test_ai_docs.py`（链接 / 绝对路径 / 篇幅 / §N / 子模块地图）、`tests/test_redline_ratchets.py`（`print()` / `setFixedHeight` / `'@py'` / Emoji 存量只减不增）、`tests/test_architecture_layers.py`（分层）把关。

## 5. 汇报与提交纪律

- 交付给用户结构化摘要：改动文件 / 核心逻辑 / 验证方式 / 风险待办 / 是否需要 commit。
- **不主动 `git commit`**；用户明确要求提交后，若 `user_data/` 有未提交改动，单独追加一次 `chore(user_data): 同步 user_data 运行期配置`（禁混入业务提交）。
