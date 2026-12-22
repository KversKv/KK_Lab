# ui/pages/pmu — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../../AGENTS.md) 与 [ui/pages/AGENTS.md](../AGENTS.md)。本目录为 PMU 芯片配置页容器，具体芯片规则下沉各自子目录。

## 子页地图

- `pmu_1811/`（主力页，LDO/BUCK/SW 三层分离）→ [pmu_1811/AGENTS.md](./pmu_1811/AGENTS.md)
- `pmu_1860_ui.py`（占位页，改动前确认是否需完整实现）

## 容器约定

- 新增 PMU 芯片页建 `pmu_<型号>/` 子包，仿 `pmu_1811/` 按 `models / workers / page+widgets` 三层组织并就近建 `AGENTS.md`。
- 寄存器与电压表统一走 `chips/`，禁在页面层硬编码寄存器地址。
