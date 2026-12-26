# 09 - 任务工作流 SOP（调用 / 执行 / 回归）⭐

> 📌 何时读我：用户要求"按 SOP 做"或大型任务开工时；定义调用 / 执行 / 回归三阶段流程。
> ⚠️ **加载规则以根 [AGENTS.md](../../AGENTS.md) 的「加载决策 SOP」为唯一事实源**；本文件只定义**流程顺序**，不定义必读清单。

> 本文件定义 AI 接入 KK_Lab 的**标准作业流程（SOP）**：
> - **调用期**：任务开始前怎么判定范围、怎么加载。
> - **执行期**：动手时的纪律。
> - **回归期**：任务收尾的自检、验证、沉淀。
>
> 与 [08_CHECKLISTS.md](./08_CHECKLISTS.md) 的关系：
> - `08` 是**点**（单项勾选条目 + 同步矩阵唯一事实源）；
> - `09` 是**线**（从接任务到交付的顺序流程）。
> 两者配合使用，不重复。

---

## 0. 触发口令（用户侧）

用户只要说 **"按 SOP 做"** / **"走 09_WORKFLOW"** / **"开始任务前先读文档"**，
AI 就必须完整执行下列三阶段。

---

## 一、调用期（Task Intake）

### 1.1 铁律加载（强制，零例外）

| AI 环境 | 入口文件 | 说明 |
|---|---|---|
| 通用入口 | [AGENTS.md](../../AGENTS.md) | **硬红线与加载 SOP 唯一事实源** |
| TRAE IDE | [.trae/rules/project-rules.md](../../.trae/rules/project-rules.md) | 薄入口，只放指针，不重复红线 |

两者同源：`project-rules.md` 仅指向根 `AGENTS.md`；出现分歧时**以根 `AGENTS.md` 为准**。

### 1.2 范围判定与就近加载

按根 `AGENTS.md`「加载决策 SOP」执行，本文件不重复清单：

1. 判定任务涉及的**子模块路径** → 就近读取该路径的 `AGENTS.md`（沿路径叠加，下层覆盖上层），并向用户报告 `已读 <路径>/AGENTS.md`。
2. 查根 `AGENTS.md`【分发索引表】加载命中行的 `docs/ai/` 专题；涉及坑点时先读 [03_GOTCHAS.md](./03_GOTCHAS.md) **索引**，再按 §N 只读命中的 [gotchas/ 分域文件](./gotchas/)。
3. 全程只加载命中文档，**禁止预防性通读**。

### 1.3 长期约定（按需，非必读）

[memory.md](./memory.md) 只保留长期偏好与约定（≤ 5 KB，**不含变更流水**；历史改动查 `git log`）。仅在需要项目偏好 / 约定时读取。

### 1.4 代码上下文探查

- 优先**语义检索**（找相关实现）与**精确检索**（按符号 / 字符串定位）；
- 避免反复整文件读取，先定位再精读；
- 改动前至少确认：相关文件、导入、现有风格、上下游调用方。

### 1.5 不确定则提问

- 多方案分歧、影响面大、可能违反硬红线 → **先向用户提问确认**，不要硬猜。
- 记住：提问 < 猜错 < 重做。

---

## 二、执行期（Task Doing）

### 2.1 分层纪律

分层与依赖方向以根 `AGENTS.md` **硬红线 #2** 为准（`main.py → ui/ ←→ core/ → instruments/ → lib/`；`ui/` 禁阻塞 IO；`core/` 与 `instruments/` 禁 `QtWidgets`）。分层由 `tests/test_architecture_layers.py` 机器校验，无需手工背条文。

### 2.2 编辑偏好

- **优先编辑已有文件**，非必要不新建。
- **不主动新增说明性 `*.md` / README**（除非用户要求）；架构要求的 `AGENTS.md` / `decisions/NNN-*.md` / `docs/ai/gotchas/*.md` 按本 SOP 创建。
- 新增图标必须是 **SVG**，按归属放入 `resources/` 对应子文件夹；新目录同步到 [spec/kk_lab.spec](../../spec/kk_lab.spec) 的 `datas`。
- 跨线程通信只用 Qt Signal / Slot。
- 异常带 `exc_info=True`；UI 层给 `QMessageBox` / 状态栏可读提示。
- **大文件编辑 / EOF 追加防劈裂**：向文件末尾追加前先确认真实最后一行；替换锚点必须全局唯一（禁止用 `def close` / `format_current` / `return f"... A"` 等多类共用的尾部模板单独作锚点，防止误插入其他类中间）；编辑后用精确检索复核类边界。

### 2.3 工具使用

- 独立的搜索 / 读取 / 诊断操作尽量**并行**调用。
- 长耗时命令（`python main.py` 等）用**后台方式**运行，避免阻塞会话。
- 终端命令一律 **PowerShell** 语法（禁 `&&` / `||` / bash heredoc）。

### 2.4 只改相关文件

- 与任务无关的文件 **不碰**。
- 动到公共 Mixin / 样式 / 工厂时，显式列出受影响页面并在回归期逐一 smoke test。

---

## 三、回归期（Task Closeout）

### 3.1 通用自检（每次必过）

对照 [08_CHECKLISTS.md](./08_CHECKLISTS.md) 的「✅ 通用」段落（已按根 `AGENTS.md` 硬红线编号对齐）逐项勾选。

### 3.2 专项 Checklist

按任务类型勾 [08_CHECKLISTS.md](./08_CHECKLISTS.md) 对应段落：**仪器 / UI 页面 / 测试流程 / 重构 / 打包**。
可复用的操作流程见 `.agents/skills/`：`add-instrument-driver` / `add-ui-page` / `release-version` / `closeout-sync`。

### 3.3 功能验证

1. **Mock 模式 smoke test**：`debug_config.DEBUG_MOCK = True` 启动，走一遍主链路。
2. **真机验证**（有硬件时）：核心操作一次跑通。
3. **公共组件改动** → 列出受影响页面，**逐一**回归。
4. **打包验证**（若动了资源 / DLL / spec）：
   ```powershell
   python -m PyInstaller spec/kk_lab.spec --clean --noconfirm
   ```

### 3.4 静态检查

先执行 `python -m pip install -e ".[dev]"`，再运行统一质量门禁：

```powershell
python -m ruff check .
python -m mypy
python -m pytest -m "not qt"
$env:QT_QPA_PLATFORM="offscreen"; python -m pytest -m qt
```

Ruff 覆盖语法错误 + 裸 `except`（`E722`），Mypy 仅检查 `core/module_test` 的纯数据模型；文档、分层与红线存量（`print` / `setFixedHeight` / `'@py'` / Emoji）由 `tests/test_ai_docs.py`、`tests/test_redline_ratchets.py`、`tests/test_architecture_layers.py` 把关。扩展检查范围时同步更新 [02_COMMANDS.md](./02_COMMANDS.md) 与 CI 工作流。

### 3.5 文档沉淀（按需，不强制）

| 触发条件 | 沉淀位置 |
|---|---|
| 架构级 / 方向性决策 | 新增 [docs/ai/decisions/NNN-xxx.md](./decisions/)（ADR 编号顺延） |
| 新踩的坑 / 规避技巧 | 追加到对应 [docs/ai/gotchas/*.md](./gotchas/) 分域文件，并在 [03_GOTCHAS.md](./03_GOTCHAS.md) 索引登记 §N |
| 长期有效的偏好 / 约定 | 写入 [memory.md](./memory.md)（不记变更履历，历史查 `git log`） |
| 新增命令 / 工具 | 更新 [02_COMMANDS.md](./02_COMMANDS.md) |
| 新功能分组 / 页面 | 按需更新 [00_OVERVIEW.md](./00_OVERVIEW.md) 目录速览 |

> ⚠️ 文档沉淀仅写**长期有效**的内容；一次性调试步骤、临时脚本**不要**写进来。

### 3.5.1 工程清单同步矩阵

以 [08_CHECKLISTS.md §工程清单同步](./08_CHECKLISTS.md) 为**唯一事实源**，回归期逐项核对；本文件不重复抄写矩阵，防止双份漂移。

### 3.6 汇报与确认

交付时给用户一段结构化摘要：

```
【变更摘要】
- 改动文件：xxx、yyy
- 核心逻辑：...
- 验证方式：Mock smoke / 真机 / 打包
- 风险 / 待办：...
- 是否需要 git commit？（默认否，等用户指令）
```

**除非用户明确说"提交"，否则不 `git commit`。**

---

## 四、流程图（速记）

```
┌────────────┐     ┌────────────┐     ┌────────────┐
│  调用期     │ ──▶ │  执行期     │ ──▶ │  回归期     │
│ Intake     │     │ Doing      │     │ Closeout   │
├────────────┤     ├────────────┤     ├────────────┤
│ 铁律加载    │     │ 分层纪律    │     │ 通用自检    │
│ 范围判定    │     │ 编辑偏好    │     │ 专项 CL     │
│ 就近加载    │     │ 工具并行    │     │ 功能验证    │
│ 长期约定    │     │ 只改相关    │     │ 静态检查    │
│ 代码探查    │     │             │     │ 文档沉淀    │
│ 不确定提问   │     │             │     │ 汇报确认    │
└────────────┘     └────────────┘     └────────────┘
```

---

## 五、常见反例（不要做）

| ❌ 反例 | ✅ 正例 |
|---|---|
| 上来直接改代码，不判定范围 / 不读命中 `AGENTS.md` | 先按根 SOP 判定范围、就近加载，再动手 |
| 预防性通读 `docs/ai/` 全量 | 只读命中行 + 命中的分域坑点文件 |
| UI 页面里直接 `visa.open_resource(...)` | 通过 `core/` + QThread + `factory.create_xxx` |
| 改完不测就说"完成" | Mock smoke / 真机 / 公共组件全回归 |
| 任务完成主动 `git commit` | 等用户明确指令 |
| 主动新建 `README.md` 解释改动 | 写进汇报摘要；长期约定写 `docs/ai/memory.md` |
| 改了 spec 不验证打包 | `PyInstaller --clean --noconfirm` 走一遍 |

---

## 六、与其他文档的引用关系

- 上游入口（红线 / 加载 SOP 事实源）：[AGENTS.md](../../AGENTS.md)
- TRAE 薄入口：[.trae/rules/project-rules.md](../../.trae/rules/project-rules.md)
- 长期约定：[memory.md](./memory.md)
- 勾选项与同步矩阵：[08_CHECKLISTS.md](./08_CHECKLISTS.md)
- 坑点索引：[03_GOTCHAS.md](./03_GOTCHAS.md) → [gotchas/](./gotchas/)
- 平级专题：[00_OVERVIEW.md](./00_OVERVIEW.md) ~ [07_TEST_GUIDE.md](./07_TEST_GUIDE.md)、[10_VERSIONING.md](./10_VERSIONING.md)
- 下游沉淀：[decisions/](./decisions/)
- 可复用流程：`.agents/skills/`
