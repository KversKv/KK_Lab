# KK_Lab - AI Agents 协作指引（通用入口 · 路由器）

> 本文件是 KK_Lab 全项目 **AI 协作唯一总入口与硬红线事实源**，同时承担路由职责。深度知识按需从 `docs/ai/` 与命中子模块 `AGENTS.md` 拉取，**禁止预防性通读全量文档**。

---

## 🔴 加载决策 SOP（每次任务第一步，禁止跳过）

1. **判定任务涉及的【子模块路径】**（如 `ui/pages/pmu_test/gpadc_test`、`core/module_test`、`instruments/power`）。
2. **就近继承读取命中路径的 `AGENTS.md`**（沿路径从上到下叠加，下层覆盖上层同名约定），并**向用户报告**：`已读 <路径>/AGENTS.md`。
3. **查下方【分发索引表】**，加载命中行的「必读」深度文档（命中多行取并集；跨层改动加读 `04_ARCHITECTURE`；无匹配默认 `09_WORKFLOW` + `03_GOTCHAS`）。
4. 子模块 `AGENTS.md` 中出现 `@see docs/ai/xx` 时按需追加；全程只加载命中文档。
5. UI 文本一律使用专业简洁的英语，不包含中文。

### 收尾维护规则（防膨胀铁律）

- **只维护本次真正改动所在的那一级 `AGENTS.md`**，跨模块坑写入 [docs/ai/03_GOTCHAS.md](./docs/ai/03_GOTCHAS.md)。
- **三不写**：不复述父级红线与 `03_GOTCHAS`（只留 `@see 03§N` 指针）；不写功能说明书/源码复述；不留事故流水账（只保留当前生效的约束/禁令）。
- **篇幅预算**：单条 bullet ≤ 2 句（≤120 字）；中间路由层 ≤ 4 KB，叶子模块 ≤ 5 KB；长硬件协议/字段表抽至同目录 `REFERENCE.md` 按需引用。
- 改动完成前核对 [docs/ai/08_CHECKLISTS.md](./docs/ai/08_CHECKLISTS.md) 的【同步矩阵】。

---

## 🔴 硬红线（贯穿全项目，任何任务都适用）

1. 禁 `print()`，统一 `log_config.get_logger(__name__)`；异常带 `exc_info=True`，禁裸 `except:`。
2. 分层：`main.py → ui/ ←→ core/ → instruments/ → lib/`；`ui/` 禁阻塞 IO（走 `core/` 或 QThread + Signal/Slot）；`instruments/` 与 `core/` 禁依赖 `QtWidgets`。
3. 仪器统一走 `instruments/factory.py` 创建；新驱动必配 `MockXxx`（`instruments/mock/`）；VISA 禁写死 `'@py'`；地址禁硬编码（实验室预填唯一事实源 = `resources/instrument_addresses.json`）。
4. 图标仅 SVG 入 `resources/`；`.ico` 仅窗口/打包用；禁使用 Emoji 表情符号。
5. `QDialog` 必传 `parent=self`；OK/Cancel 显式二元化 `default/autoDefault`。
6. 数值 `QLabel` 必含单位：`名称 (单位)`。
7. `ExecutionLogsFrame` 必经 `ExecutionLogsFrame.wrap_with(...)` 配 `QSplitter(Qt.Vertical)`。
8. 控件高度单一权威：父级 QSS 禁裸 `min-height`；按钮/控件钉死高度用纯 QSS `#objectName` 的 `min-height == max-height`，**禁用 `setFixedHeight()`**。QSS 盒模型总高 = `content + padding + 2×border`（如目标 35px、border 1px、padding 0 时取 `33px`）；在 `page_extra` 末尾按 `#objectName` 覆盖，勿改共享常量。
9. 中文→简体；不增删无关注释；**不主动 `git commit`**。
10. 版本号唯一事实源 = [version.py](./version.py)，禁止写死版本号字符串。
11. 新增 DEBUG 临时文件禁放根目录，统一放 `./tests/`。
12. N6705C / IT2705 CCLoad 模式禁止开启态设 0mA 或以 0mA 开机（0mA 点应关闭通道；先设非 0 再 `channel_on`）。
13. **CSV / XLSX / PDT / PDF 禁入 git 追踪路径**（DLP 落盘即加密损坏）：资料放 `Temp_Docs/`，运行产物放 `Results/`。
14. **示波器等待规范**：RUN 态改时基/量程或 DISPlay 测量会触发全屏重捕，须等 `16×时基`（下限 1s，时基 >10ms/div 下限 2.5s）；大时基用「预览时基调参 → `run()` → 最终时基正式测量」两阶段（详见 `instruments/scopes/AGENTS.md`）。
15. 系统禁止使用 `pythonw.exe`。
16. **`user_data/` 必随提交**：完成用户要求的 `git commit` 后，若 `user_data/` 有未提交改动，单独追加一次提交：`chore(user_data): 同步 user_data 运行期配置`（禁混入业务提交）。

---

## 🗺️ 子模块地图（就近加载路由）

| 子模块路径 | 职责 | 局部 `AGENTS.md` | 深度专题 `@see` |
|---|---|---|---|
| `core/` | 业务编排 / Worker / 串口 IO / VISA 扫描 | [core/AGENTS.md](./core/AGENTS.md) | 07_TEST_GUIDE · 04_ARCHITECTURE |
| `core/ai/` | AI 助手 / Action / Profile / 波形摘要 | [core/ai/AGENTS.md](./core/ai/AGENTS.md) | decisions/003 · 004 · 03§26 |
| `core/module_test/` | Module Test 编排 / 电学测试项 / 报告导出 | [core/module_test/AGENTS.md](./core/module_test/AGENTS.md) · [report/AGENTS.md](./core/module_test/report/AGENTS.md) | 07_TEST_GUIDE |
| `instruments/` | 仪器驱动基类 / Factory / Mock | [instruments/AGENTS.md](./instruments/AGENTS.md)（下分 `power/` · `scopes/` · `audioPrecision/`） | 05_INSTRUMENT_GUIDE |
| `lib/i2c/` | BES USB-I2C 封装与 eFuse 脚本 | [lib/i2c/AGENTS.md](./lib/i2c/AGENTS.md) | 03§11 · 04_ARCHITECTURE |
| `ui/modules/` | 可复用连接 Mixin / 日志框 | [ui/modules/AGENTS.md](./ui/modules/AGENTS.md) · [serialCom_module/AGENTS.md](./ui/modules/serialCom_module/AGENTS.md) | 06_PAGE_GUIDE · 01§6 |
| `ui/pages/` | 各功能页面 View | [ui/pages/AGENTS.md](./ui/pages/AGENTS.md) + 全部子页（含 `pmu/pmu_1811/` · `pmu_test/gpadc_test/` · `power_analyzer/datalog/`） | 06_PAGE_GUIDE · 01§6 |
| `ui/widgets/` · `spec/` | 通用控件 / PyInstaller 打包 | 走根文件 + 分发表 | 03_GOTCHAS · 08_CHECKLISTS |

---

## 运行 / 打包 / 质量门禁

> 项目自带虚拟环境 `.venv/`，命令前先激活；详细命令与 PowerShell 5.x 注意事项见 [02_COMMANDS.md](./docs/ai/02_COMMANDS.md)。

```powershell
.\.venv\Scripts\Activate.ps1
python main.py
python -m PyInstaller spec/kk_lab.spec --clean --noconfirm
python -m ruff check .; python -m mypy; python -m pytest -m "not qt"; $env:QT_QPA_PLATFORM="offscreen"; python -m pytest -m qt
```

---

## 分发索引表（`docs/ai/` 按需加载）

| 任务类型 | 必读（Must-Read） | 可选 |
|---|---|---|
| **新增 / 修改仪器驱动** | [05_INSTRUMENT_GUIDE](./docs/ai/05_INSTRUMENT_GUIDE.md) · [04_ARCHITECTURE](./docs/ai/04_ARCHITECTURE.md) · [03_GOTCHAS](./docs/ai/03_GOTCHAS.md) | [01_CONVENTIONS](./docs/ai/01_CONVENTIONS.md) |
| **新增 / 修改 UI 页面 / 控件** | [06_PAGE_GUIDE](./docs/ai/06_PAGE_GUIDE.md) · [01_CONVENTIONS §6](./docs/ai/01_CONVENTIONS.md) · [03_GOTCHAS](./docs/ai/03_GOTCHAS.md) | [04_ARCHITECTURE](./docs/ai/04_ARCHITECTURE.md) |
| **新增 / 修改测试流程** | [07_TEST_GUIDE](./docs/ai/07_TEST_GUIDE.md) · [04_ARCHITECTURE](./docs/ai/04_ARCHITECTURE.md) · [08_CHECKLISTS](./docs/ai/08_CHECKLISTS.md) | [01_CONVENTIONS](./docs/ai/01_CONVENTIONS.md) |
| **PyInstaller 打包 / spec** | [03_GOTCHAS](./docs/ai/03_GOTCHAS.md) · [08_CHECKLISTS](./docs/ai/08_CHECKLISTS.md) · [02_COMMANDS](./docs/ai/02_COMMANDS.md) | — |
| **排查 Bug / 回归报错** | [03_GOTCHAS](./docs/ai/03_GOTCHAS.md) · [09_WORKFLOW](./docs/ai/09_WORKFLOW.md) · [memory.md](./docs/ai/memory.md) | [decisions/](./docs/ai/decisions/) |
| **重构 / 架构与分层调整** | [04_ARCHITECTURE](./docs/ai/04_ARCHITECTURE.md) · [00_OVERVIEW](./docs/ai/00_OVERVIEW.md) · [decisions/](./docs/ai/decisions/) | [01_CONVENTIONS](./docs/ai/01_CONVENTIONS.md) |
| **新增依赖 / 环境配置** | [02_COMMANDS](./docs/ai/02_COMMANDS.md) · [08_CHECKLISTS](./docs/ai/08_CHECKLISTS.md) | — |
| **版本号 / 发版** | [10_VERSIONING](./docs/ai/10_VERSIONING.md) | [08_CHECKLISTS](./docs/ai/08_CHECKLISTS.md) |
| **按 SOP 走 / 大任务开工** | [09_WORKFLOW](./docs/ai/09_WORKFLOW.md) · [08_CHECKLISTS](./docs/ai/08_CHECKLISTS.md) | 上述所有 |
| **纯文档 / 规则维护** | [08_CHECKLISTS §同步矩阵](./docs/ai/08_CHECKLISTS.md) · [.trae/rules/project-rules.md](./.trae/rules/project-rules.md) | — |
| **工程审查 / 优化路线实施** | [工程审查与优化落地计划](./docs/plans/工程审查与优化落地计划.md)（收尾更新进度表） | — |

---

## 编辑与 Shell 速记

- **文件追加 / 替换防劈裂**：追加 EOF 前先确认真实末行；替换锚点必须全局唯一（禁用 `def close` / `format_current` 等通用尾模板单独作锚点），改后 `Grep` 复核类边界（详见 [09_WORKFLOW §2.2](./docs/ai/09_WORKFLOW.md)）。
- **PowerShell 5.1 语法**：禁 `&&` / `||`（用 `;` 并检查 `$LASTEXITCODE`）和 bash heredoc `<<'EOF'`（多行消息改用多个 `-m` 或临时文件）。
