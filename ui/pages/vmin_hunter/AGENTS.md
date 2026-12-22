# ui/pages/vmin_hunter — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../../AGENTS.md) 与 [ui/pages/AGENTS.md](../AGENTS.md)。

## 加载指针

- 探底引擎 → [core/vmin_hunter/](../../../core/vmin_hunter/)（`alive_checker` / `sleep_vmin_engine`）· `docs/ai/VminHunter/ViminHunterStructure.md`

## 接口契约与局部约定

- `VminHunterContainerUI`（`vmin_hunter_container.py`）：懒加载 Tab 容器，`TEST_TAB_MAP = {"hunt": 0, "single_test": 1}`，透传 `set_current_test()` 与 `sync_n6705c_from_top()`；混入 `N6705C / Chamber / McuPwrReset / SerialCom(MODE_FULL)`。
- `SleepVminEngine`（core）：QThread 编排，硬件动作经 `EngineHooks` 注入；判活策略在 `alive_checker`（UI 只展示不判定死机）。
- `VminSingleTestUI` 继承 `VminHunterUI`：仅覆写配置区/参数读写，`voltage_points=[vmin]` 复用父类 `_start_external_sleep_sweep`；通道/串口恢复走父类 `_apply_channel_and_link_config`。
- **McuPwrResetConfigMixin 覆写**：本页置空 `_on_mcu_pr_reset/status_enable_toggled` 并覆写 `_mcu_pr_quick_set`，未勾选 enable 时仍允许切 IO 与手动配置，勾选仅控制自动流程是否执行该步骤。
