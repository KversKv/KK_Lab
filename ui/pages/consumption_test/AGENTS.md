# ui/pages/consumption_test — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../../AGENTS.md) 与 [ui/pages/AGENTS.md](../AGENTS.md)。

## 加载指针

- 编排内核 → [core/consumption_test/](../../../core/consumption_test/)（controller + workers）· @see [07_TEST_GUIDE](../../../docs/ai/07_TEST_GUIDE.md)

## 架构与接口契约

- **拆分完毕（ADR 005 收尾）**：`consumption_test.py` 为薄壳，装配 8 视图 Mixin（`view_config / view_panels / view_results / view_device / view_chip_config / view_mcu / view_test_exec / view_ai`）+ `widgets.py`；MCU Worker 在 `core/consumption_test/workers/mcu_workers.py`。新增方法按职责落对应 Mixin，勿回堆主壳。
- **复用与下载**：混入 `N6705CConnectionMixin` + `SerialComMixin(MODE_INLINE)` + `ExecutionLogsFrame`；固件下载走 `lib/download_tools/`（dldtool.exe），禁在 UI 直调。
- **`<chip>.yaml` 顶层 key**：5 个电源轨（`Vcore / VcoreM / VcoreL / VANA / VHPPA`）+ 2 个测试前配置（`vbat_pre_test` / `power_pre_distribution`，结构 `{enabled, commands}`，常量在 `view_panels._PRE_CONFIG_AREAS`）。
- **`AutoTestWorker` 预配置与恢复差异**：
  - `vbat_pre_test` 在 Step 8.5（Vbat 总流前）执行，**不快照不恢复**；
  - `power_pre_distribution` 在 Step 10.5（外供稳定后、主配置前）执行，写前快照原值并在 Step 14.5 恢复（每 BIN 独立快照→下发→恢复；中途停止不恢复）；失败记日志不中断，主 I2C 不可用时临时自建关闭。
- **高低温外供电（`high_low_temp_test_ui.py`）**：`ext_power={enabled, rails}`，Worker 每温度点先 `VMETer` 测自输出电压（`rail_vouts`，不上曲线）再切 `PS2Q` 上电测流（`rails`），`channel_off` 放 `finally`。

## 局部约定与坑点

- **MCU 共享会话**：CH9114F / YD-RP2040 走注入的 `_instrument_manager`（`ch9114f:default` / `mcu_io:default`，绑 `disconnect_failed`），manager 为 `None` 回退本地 Worker。
- **ConfigMemory `silent=True` 恢复**：主页面（`consumption_test/main`）允许纯 UI 联动槽触发并在控制方式变更后补 `_update_available_channels()`；`silent=False`（AI 路径）保持全 `blockSignals`。
- **电源连接禁直连驱动类**：`view_device._connect_device` 无 manager 回退必须走 `create_power_analyzer(visa, analyzer_type="auto")`（禁 `N6705C(visa)` 硬校验，兼容 IT2705）；通道选项经 `_update_available_channels` 按 `VALID_CHANNELS` 动态刷新，日志显示 `get_power_analyzer_model`。
- `HighLowTempConsumptionTestUI` 的 AI 受控接入已评估推迟（双仪器+温箱且契约非标准），勿强行混入当前页面契约。
