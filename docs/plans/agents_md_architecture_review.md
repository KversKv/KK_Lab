# KK_Lab AGENTS.md 架构审查报告

> 审查范围：根 `AGENTS.md` + 26 个子模块 `AGENTS.md` + `docs/ai/`（00–10、memory、decisions）+ `.trae/rules/project-rules.md`。
> 方法：通读骨架文件 + 脚本审计（链接完整性、篇幅预算、覆盖率、git 改动频次、红线机械化程度）。审计脚本：audit_agents.py

---

## 1. 结论

**整体架构方向是对的，不用推倒重来。**「根路由器 + 子模块 `AGENTS.md` 就近继承 + `docs/ai` 深度专题」本质上就是**渐进式披露（progressive disclosure）**，也贴合 AGENTS.md 这个跨工具开放约定（Codex、Antigravity、Cursor、Copilot 等都会读它）。同类规模的项目里，这套设计算是比较靠前的。

真正的问题在**执行层**，不在框架：

1. **自相矛盾**：旧版 SOP（09_WORKFLOW）还在要求“每次都读三件套 + memory”，和根 SOP 的“禁止预防性通读”冲突。
2. **两个大文件让按需加载落空**：`03_GOTCHAS`（64 KB）和 `memory.md`（54 KB）几乎每次都会被拉进来。
3. **文档腐化**：约 135 处相对链接失效，规则在多个文件里各存一份，并已开始各自漂移。
4. **规则全靠 AI 自觉**：可以机器检查的红线没有机器检查，存量代码大量违规，AI 会照着邻近代码学。

改进方向一句话：**从“纯文档治理”升级为“文档 + Skills + Lint/CI 四件套”**。凡是机器能查的规则，都不该占提示词。

---

## 2. 现状画像

| 维度 | 数据 |
|---|---|
| `AGENTS.md` 数量 / 总量 | 27 个 / ≈ 98 KB（根 8.7 KB，每轮常驻） |
| `docs/ai` 核心专题 | 00–10 共 ≈ 138 KB，其中 **03_GOTCHAS 64.5 KB（51 节）** |
| `memory.md` | 54.7 KB / 107 行，**单行最长 1777 字** |
| `feature_requests/` | ≈ 700 KB 方案文档（未路由，但能被 grep 命中） |
| 近 90 天改动最多 | `ui/pages/pmu_test`（41 次）、`power_analyzer`（37）、`03_GOTCHAS`（26）、`ui/modules`（23） |
| 篇幅预算（中间层 ≤ 4 KB / 叶子 ≤ 5 KB） | **8 / 26 超标** |
| 单条 bullet ≤ 120 字 | **220 / 339 条超标（65%）**，最长 474 字 |

---

## 3. 做得好的地方（建议保留）

- **根文件定位清楚**：只放加载 SOP、硬红线、子模块地图、分发索引，基本没有堆知识。
- **就近继承 + 下层覆盖上层**：和 AGENTS.md 社区约定一致；子模块文件结构统一（加载指针 / 契约 / 局部坑）。
- **`@see 03§N` 指针**：局部文件只放精炼版，指向唯一事实源。审计未发现越界的 §N 引用（全部 ≤ §51）。
- **防膨胀铁律**：“三不写 + 篇幅预算 + 只维护改动所在那一级”，方向非常正确。
- **ADR 留痕**：ADR 006 记录了架构演进原因，后来的 AI 能理解“为什么这样设计”。
- **TRAE 薄入口**：`project-rules.md` 只指向根文件，不重复抄写，避免双份漂移，做法正确。
- **改动热点和子模块文件对得上**：改动最多的几个目录都已经有局部 `AGENTS.md`，说明拆分粒度合理。

---

## 4. 问题清单

### P0：直接影响 AI 的行为或 token 开销

#### 4.1 09_WORKFLOW 与根 SOP 冲突
- [09_WORKFLOW.md#L42](../ai/09_WORKFLOW.md#L42) 要求“必读三件套（每次都读）”（00 / 03 / 08），§1.2 又要求读 `memory.md`。
- 根 `AGENTS.md` 却写着“禁止预防性通读全量文档”。
- AI 一旦触发“按 SOP 做”，会一次拉进 ≈ 130 KB（约 4 万 token），这正是 ADR 006 想消除的问题。
- 同一文件里还有残留：“三者铁律对齐”实际只列了两个入口；`SearchCodebase` / `AskUserQuestion` / `blocking=false` 是 TRAE 专有工具名，Antigravity 等其他工具读到会困惑。

#### 4.2 `03_GOTCHAS` 单体太大，按需加载退化成全量加载
- 分发索引表 11 行里有 **5 行**把整份 03 列为“必读”，无匹配时也默认读 03。
- 结果是大多数任务都会加载 64 KB，其中 90% 与当前任务无关。

#### 4.3 `memory.md` 已从“长期记忆”退化成“变更流水账”
- 文件头自己规定“每条 1–3 行”，但“变更履历”单行动辄 1500+ 字。
- 这部分和 `git log` 完全重复，还违反根文件“不留事故流水账”的规定。
- 头部又写着“每次任务调用期恢复长期记忆”，也就是每次都会被读。

#### 4.4 链接大面积失效（约 135 处）

| 文件 | 失效数 | 原因 |
|---|---|---|
| [memory.md](../ai/memory.md) | 111 | 相对深度错误：写成 `../`，应为 `../../`；另有 `ui/theme.py` 文件已不存在 |
| [03_GOTCHAS.md](../ai/03_GOTCHAS.md) | ≈ 20 | 写成 `../../../`，应为 `../../` |
| 03 / 05 / 06 / 02 / 04 / 00 | 46 处 `file:///d:/...` | 本机绝对路径，换机器或换盘符就失效 |
| [006-ai-collab-architecture.md](../ai/decisions/006-ai-collab-architecture.md) | 2 | 写成 `../../`，应为 `../../../` |
| memory.md 第 30、65 行 | — | 引用 `project-rules.md §8`，该章节已不存在 |

### P1：结构性隐患

#### 4.5 同一条规则存了多份，已开始漂移
- **硬红线**：根 `AGENTS.md`、`memory.md`「必守铁律」、09 §2.1 和 §3.1、08「通用」，共 4–5 份。
- **同步矩阵**：08、09 §3.5.1、`project-rules.md` §3，共 3 份。
- **漂移实例**：08 和 09 都写“未主动新增 `*.md`”，但子模块 `AGENTS.md` / `REFERENCE.md` 体系本身就要求新建 md；memory 第 8 条也是同样的旧表述。

#### 4.6 预算规则定得太严，实际没人遵守
- 120 字 / bullet 只有 35% 达标。一条永远达不到的规则会让 AI 学会无视规则。
- 建议二选一：放宽到符合实际的值（例如 ≤ 300 字），或者交给 lint 强制执行。

#### 4.7 红线没有机械化，存量违规会被 AI 照着学

| 红线 | 机器检查 | 存量情况 |
|---|---|---|
| #1 禁 `print()` / 禁裸 `except` | ruff 只开了 `E9/F63/F7` | `core/ui/instruments` 下有 **72 处** `print(`（含 demo 块） |
| #8 禁 `setFixedHeight()` | 无 | `ui/` 下有 **216 处** |
| #2 分层（core/instruments 禁 QtWidgets） | 无 | 目前 0 处，但没有防回归手段 |
| #3 禁 `'@py'`、#4 禁 Emoji、#5 `QDialog` 必传 parent | 无 | — |

AI 改代码时最强的信号是**邻近代码**，不是文档。存量违规越多，文档红线越没有说服力。

#### 4.8 覆盖空洞（ADR 006 的“第二批”尚未完成）

| 目录 | 规模 | 现状 |
|---|---|---|
| `ui/ai/` | 7.4k 行 / 15 文件 | 只能落到根文件 |
| `ui/widgets/` | 4.6k 行 / 26 文件 | 只能落到根文件（ConfigMemory、WheelLineEdit 等共享控件） |
| `ui/`（main_window / nav_controller） | 5.3k 行 | 只能落到根文件（03§38/§45/§51 都在这里） |
| `core/orchestrator/` | 3.1k 行 / 21 文件 | 只有 `core/AGENTS.md` 里一条 bullet |
| `tests/` | 132 文件 | `test_` / `check_` / `debug_` / `bench_` / `diag_` 脚本混放，缺少命名和标记约定 |

### P2：可以优化

- **约 700 KB 方案文档**（`docs/ai/feature_requests/`、`.trae/documents/`）没有标注状态（Draft / Done / Superseded）。AI 一 grep 就可能读到过期方案并当成现状。
- **跨模块同步红线只靠文本约束**（BES LDO ↔ DCDC、Vout Scan ↔ PMU `_compute_valid_range`），可以用契约测试锁定。
- 根红线 #12（CCLoad 0 mA）、#14（示波器 16× 时基）属于领域规则。因为会被多个调用方触及，放在根文件可以接受；但正文已在 `instruments/scopes`、`instruments/power` 里，根文件可以压缩成一句加指针。

---

## 5. 有没有更好的框架？

| 方案 | 适合承载 | 评价 |
|---|---|---|
| **当前：AGENTS.md 路由 + 嵌套 + docs** | 约束、契约、坑点 | 跨工具通用，作为主干**保留** |
| **按路径自动触发的规则**（glob 触发，例如 Cursor `.mdc` 的 `globs`、Claude Code 的路径规则、Antigravity 规则触发器） | 子模块局部约束 | 不再依赖 AI 自觉执行 SOP；缺点是各工具格式不统一。建议只做薄壳指向 `AGENTS.md`，不复制内容 |
| **Skills（`SKILL.md`）** | **操作流程**：新增驱动、新增页面、发版、打包、收尾同步 | 靠 description 触发、按需加载，最适合“怎么做”这类知识。工程里已有 `.agents/skills/` 先例 |
| **Lint / 架构测试 / CI** | **可机器判定的红线** | 零 token、零遗忘、可防回归，**收益最高** |
| 向量检索 / MCP 知识库 | 超大文档库 | 当前规模（< 1 MB）不需要，过度设计 |

**推荐的目标形态**：

```mermaid
flowchart TD
    A["根 AGENTS.md：路由 + 不可机检的红线"] --> B["子模块 AGENTS.md：局部约束与契约"]
    A --> C["Skills：新增驱动 / 新增页面 / 发版 / 收尾同步"]
    A --> D["docs/ai：GOTCHAS 索引 + 分域专题 + ADR"]
    E["Lint + 架构测试 + 文档 Lint（CI）"] -.强制执行.-> A
    E -.防腐化.-> B
    E -.防腐化.-> D
```

分工原则：**AGENTS.md 管“不能做什么、契约是什么”，Skills 管“怎么做”，CI 管“机器能查的一律由机器查”，docs 管“为什么”。**

---

## 6. 改进路线（按投入产出排序）

| 阶段 | 内容 | 工作量 | 收益 |
|---|---|---|---|
| **0. 止血** | ① 批量修复约 135 处链接，清除 `file:///d:/` 绝对路径；② 09 删掉“必读三件套 / 每次读 memory”，改为“以根 SOP 为准”，工具名改为中性表述；③ 硬红线和同步矩阵只保留一份（根文件 / 08），其余位置改成指针；④ 删除 `project-rules §8` 等失效引用，修正“未主动新增 md”的表述 | 半天 | 去掉矛盾，单次加载大约少 4 万 token |
| **1. 瘦身大文件** | ① `03_GOTCHAS` 拆成**索引**（每节一行：§N + 标签 + 所属模块）加分域文件（qss_layout / threading / visa / packaging / ai / serial），**§N 编号保持不变**，现有指针不会断；分发表改为只读索引。② `memory.md` 只保留“长期偏好与约定”（≤ 5 KB），变更履历迁入归档或直接依赖 `git log` | 1 天 | 按需加载真正生效 |
| **2. 文档 Lint 进 CI** | 在 `tests/` 下加 `test_ai_docs.py`：检查链接可解析、禁 `file:///`、篇幅预算、§N 存在、子模块地图和磁盘上的 `AGENTS.md` 一致，并接入 `quality.yml` | 半天 | 防止再次腐化 |
| **3. 红线机械化** | ruff 加 `T20`（print）、`E722`、`BLE001`，demo 块和存量用 `per-file-ignores` 豁免；用 `import-linter` 声明分层契约；`setFixedHeight` / `'@py'` / Emoji 用棘轮测试锁住（数量不得超过基线，只减不增） | 1 天 | 零 token 强制执行，存量逐步收敛 |
| **4. 流程转 Skills** | 把 05/06/07/10 中的操作步骤抽成 `add-instrument-driver`、`add-ui-page`、`release-version`、`closeout-sync` 等 skill；05–07 只保留参考信息 | 1 天 | 流程按需触发，根文件和专题更薄 |
| **5. 补齐覆盖** | 新建 `ui/AGENTS.md`（main_window / nav / 主题）、`ui/widgets/`、`ui/ai/`、`core/orchestrator/`、`tests/`（脚本命名与标记约定）；方案文档加状态标记，已完成的归档 | 1 天 | 消除覆盖盲区 |

> [!TIP]
> 建议先做阶段 0 和阶段 2：止血之后立刻用 CI 锁住，否则修好的链接和去重的结果很快会再次漂移。

> [!NOTE]
> 嵌套 `AGENTS.md` 能否被**自动加载**，各工具表现不同：有的会按路径逐级合并，有的只读根文件。根文件里“手动就近读取”的 SOP 是可移植的兜底方案，建议保留。

---

## 7. 实施状态（2026-12-26 已全部落地）

| 阶段 | 状态 | 落地内容 |
|---|---|---|
| **0 止血** | ✅ | 脚本批量修复 **293 处**失效 / `file:///` 链接（含报告漏计的 `feature_requests/` 约 180 处）；`09_WORKFLOW` 改为「加载以根 SOP 为准」并去掉工具专有名；硬红线只在根 `AGENTS.md` 保留一份，`08` 改为按红线编号勾选；同步矩阵唯一事实源 = `08`；删除 `project-rules §8` 失效引用与「未主动新增 md」旧表述 |
| **1 瘦身** | ✅ | `03_GOTCHAS.md` 改为**索引**（51 行，每节一行）+ `docs/ai/gotchas/` 7 个分域文件（visa / packaging / runtime / threading / qss_layout / ai / serial），**§N 编号不变**；`memory.md` 删除变更履历，54.7 KB → **1.9 KB** |
| **2 文档 Lint** | ✅ | `tests/test_ai_docs.py`：链接可解析、禁 `file:///`、bullet ≤ 300 字、路由层 ≤ 4 KB / 叶子 ≤ 5 KB（超标文件只减不增）、§N 索引与分域文件一致、`03§N` 指针可解析、子模块地图与磁盘 `AGENTS.md` 一致；`quality.yml` 新增独立步骤 |
| **3 红线机械化** | ✅ | ruff 增 `E722`（裸 `except`，当前 0 违规）；`tests/test_redline_ratchets.py`：`print()` / `setFixedHeight()` / 写死 `'@py'` / Emoji 存量**只减不增**（基线内嵌）；`tests/test_architecture_layers.py`：`core/` 与 `instruments/` 禁 `QtWidgets`、禁 import `ui`，`ui/models/` 禁 `QtWidgets` |
| **4 流程转 Skills** | ✅ | `.agents/skills/`：`add-instrument-driver` · `add-ui-page` · `release-version` · `closeout-sync`；`05`–`07` / `10` 只保留参考信息 |
| **5 补齐覆盖** | ✅ | 新增 `ui/` · `ui/widgets/` · `ui/ai/` · `core/orchestrator/` · `tests/` 的 `AGENTS.md`（根地图已登记）；`feature_requests/README.md` 状态索引 + 28 篇方案文档加状态横幅 |

**修复后实测**：失效链接 **0**（唯一残留为行内代码中的正则片段，非链接）；`file:///` 链接 **0**；`03_GOTCHAS` 索引 **7.0 KB**（正文按域拆分，单域最大 `qss_layout.md` 31.5 KB）；`memory.md` **1.9 KB**；6 个超预算子模块 `AGENTS.md` 转为「只减不增」棘轮。

**未做（需外部条件）**：真机验收、CI 实际跑通验证、`setFixedHeight` / `print` 存量清零（当前靠棘轮逐步收敛）。
