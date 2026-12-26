# KK_Lab — TRAE 规则（薄入口）

> **唯一事实源**：所有加载 SOP、全项目硬红线与子模块地图均以根 [AGENTS.md](../../AGENTS.md) 为准；本文件不重复抄写硬红线，防止双份漂移。

## 1. 开工义务

1. **先读根 [AGENTS.md](../../AGENTS.md)**，并按其「加载决策 SOP」就近继承读取命中子模块的 `AGENTS.md`（禁通读全量）。
2. 按根 `AGENTS.md` 分发索引表拉取命中的 `docs/ai/` 深度专题。
3. 实施工程优化路线中的代码任务时，先读 [工程审查与优化落地计划](../../docs/plans/工程审查与优化落地计划.md)，收尾按验收证据更新进度表。

## 2. 栈与分层速览

Win / PySide6 · Py3.12+ · pyvisa · pyqtgraph · Modbus · PyInstaller；分层 `main → ui ↔ core → instruments → lib`。

## 3. 收尾同步（详见 `docs/ai/08_CHECKLISTS.md`；流程 skill `closeout-sync`）

目录→`DIRECTORY_STRUCTURE.txt`；资源→`spec/kk_lab.spec`；页面→`helps/`；依赖→`requirements.txt`；决策→`docs/ai/decisions/`；长期约定→`docs/ai/memory.md`（不记变更履历）；新坑→`docs/ai/gotchas/<分域>.md` + `03_GOTCHAS.md` 索引登记 §N；子模块局部约定→命中级 `AGENTS.md`。
