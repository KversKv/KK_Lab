# ui/pages/charger_test — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../../AGENTS.md) 与 [ui/pages/AGENTS.md](../AGENTS.md)。

## 接口契约

- `ChargerTestUI` 透传 `n6705c_top / chamber_ui / instrument_manager / ui_action_registry`；`TEST_TAB_MAP` = `config_traverse=0 / status_register=1 / iterm=2 / regulation_voltage=3`；四子页实现 `AIControllablePage` 与懒加载。
- 温箱高低温联动走注入的 `chamber_ui`，禁在页内直连温箱。

## 局部约定与坑点

- **ConfigMemory 顺序**：`apply(..., silent=True)` 内 `msb/lsb` 必须先于 `min/max_code` 恢复（`_update_code_range` 按位宽重设范围）；I2C 地址回填统一用 `_to_hex`。
- **iterm 采集双路径**：`_ItermTestWorker.single_iterm_test` 按 `callable(getattr(inst, "read_mmem_data", None))` 分支——N6705C 走原生 DLOG；IT2705 走 ELOG 流式采样，须先 `arb_stop → set_arb_trigger_source(ch,"BUS") → arb_on → start_elog → trg` 重同步（避免 IMM 触发提前起跑楼梯波），产物统一 `{label: {"time", "values"}}`（mV/mA，按短者截齐）。
