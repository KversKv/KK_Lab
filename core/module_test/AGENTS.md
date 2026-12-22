# core/module_test — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../AGENTS.md) 与 [core/AGENTS.md](../AGENTS.md)。本文件覆盖 Module Test 编排、电学测试项不变量、通道自控与跨模块同步红线；UI 交互见 [ui/pages/module_test/AGENTS.md](../../ui/pages/module_test/AGENTS.md)，报告与导出见 [report/AGENTS.md](./report/AGENTS.md)。

## 加载指针

- UI 壳 / 表单 / 弹窗 → [ui/pages/module_test/AGENTS.md](../../ui/pages/module_test/AGENTS.md)
- HTML / XLSX / PDF 报告与单项保存聚合 → [report/AGENTS.md](./report/AGENTS.md)
- 示波器 16×时基与驱动坑 → [instruments/scopes/AGENTS.md](../../instruments/scopes/AGENTS.md)

## 🔴 跨模块同步与演进红线

- **BES LDO ↔ BES DCDC 双向同步**：更改任一侧同名测试项时，必须评估另一侧流程/参数/判定并在同次变更完成同步（或明确豁免，如 DCDC 无 dropout）。
- **Single 独立演进**：`single_ldo/` 与 `single_dcdc/` 持有独立 items 注册表、`single_*` key 与 Runner，仅共享 `_common.py`/`_runner_base.py` 框架，禁止改回继承或共享 BES 注册表。
- **Vout Scan ↔ PMU 双向同步**：`_common.py::run_vout_scan` 与 `core/pmu_test/output_voltage/` 保持前置校验/尾部饱和阈值、确认弹窗语义、异常前缀剔除、`finally` 恢复及 `_compute_valid_range`（以 PMU 为权威实现）一致；豁免 Vin 偏置与 Vout 测量源。

## Runner 生命周期与通道自控

- **双预检**：UI `_precheck()` 与 Runner `_run_impl()` 在建目录/触碰仪器前统一调 `validate_selected_items()`，非法位域/代码范围直接拒绝，禁静默截断。
- **固定执行序**：可选 `ModuleConfig`（用 DUT `device_addr`/`width_flag`，失败记日志不阻断）→ `_setup_vin_current_limit()`（`max_iload_ma/1000 + 0.1` A，经 `_common.vin_current_limit_a(cfg)`；豁免 `*_current_limit` 与 `vout_src_ch`）→ `_preload_iload()`（-1 mA CCLoad 1s 再 `teardown_load`）→ `_record_vout_baseline()`（记录 V0）→ 测试项 → 逐项 Vout 门禁（复测偏离 V0 超 ±20 mV 记 `[ERROR]` 中止，`nan` 仅 WARN 跳过）。
- **协作式停止**：`request_stop()` 置标志，`settle()` 按 50ms 切片，各阶段边界均检查停止；顶层异常必须 emit `failed` 防 UI 卡死 STOPPING；停止后保留 HTML/XLSX、跳过新 PDF。
- **通道自控与红线**：Vbat 通道（DUT 主供电）测试结束**不关闭**；非供电通道测试前先重置入位；`setup_meter_channel` 必须 `channel_on`；`setup_load_channel` 先设非 0 电流再 `channel_on`；`teardown_load` 仅 `channel_off` 不归零（硬红线 12）；`teardown_vin` 含 `vin_ch == vbat` 保护防误断 DUT。
- **通道职责分离**：`_common.vbat_channel(cfg)` 读 Vbat（旧配置回落 `vin_channel`）；新 `vin_channel` 仅 Dropout 与 Vout Scan 使用（旧配置缺 `vbat_channel` 时不回填新 Vin）。`force_channel`（外供源，常驻，旧配置回落 `vout_channel`）与 `vout_channel`（N6705C 电压表）分离。

## 示波器测量与 Transient 规约

- **Vout 测量唯一出口**：`_common.measure_vout()` + `setup_vout_meter()`（随 `volt_method` 走 N6705C 或示波器均值），禁止测试项直接 `measure_avg` 测 Vout。SCPI 写序必须**先 scale 后 offset**；`_SCOPE_VOUT_CACHE` 缓存入位，越 `[V0±200mV]` 窗时 `force=True` 重入位复测。示波器通道统一取 `cfg["scope_vout_channel"]`。
- **归中与初始时基**：全部示波器入位点 Vertical Offset 归中（V0 或实测均值，FFT `offset_db` 除外）；除 Noise / Transient 外的示波器项开局调 `setup_scope_timebase(ctx)`（5 ms/div）。
- **截图定格铁律**：任何 `capture_screen_png` 前须处于 STOP 定格态（`is_acquiring()` 感知原态 → `stop()` → settle → 截图 → `finally` 恢复）；有 DISPlay 测量后须等刷新再截（`_measure_with_autoscale` 返回即稳定 STOP 帧直接截，勿再 run/stop）。Transient 之后的项须显式 `set_channel_display(scope_ch, True)`，autoscale 失败外层先 `scope.run()` 再降级。
- **Load / Line Transient**：开局 `_reset_arb_state` 把**其它通道** ARB shape 置 `NONE` 防误触发（本项通道不置 NONE）；`set_arb_continuous(True)` 在形状配置后、`arb_on` 前；`TRIG:ARB:SOUR IMM` 在 INIT 前。每组两阶段时基：预览 `period/10×1.1` 做 `_measure_with_autoscale` → `run()` → 最终 `period/2` STOP 正式测量，Vdiv 按 `(kind, ch, vout)` 缓存于 `_TRANSIENT_VDIV_CACHE`（阶段二失败清缓存重确认一次）。Line 收尾不关 VIN，须 `set_voltage(vin_v)` 恢复正常输出。

## 关键测试项特殊约定

- **Vout Scan**：Vin 偏置走独立 `vin_channel` 并在 `finally` 调 `teardown_vin`；扫描全程 Vout 改读 Iload 通道电压（`_scan_vout()`，免示波器入位）；前置校验/尾部饱和经 `ctx.confirm_fn` 阻塞弹窗，寄存器默认值在 `finally` 兜底恢复。
- **Quiescent**：`iq_diff_measure` 外供 Vout = `V0 + iq_vout_offset_mv`；收尾必须先 `restore_dut_enable` 再 `channel_off(vout_src_ch)`（禁设 0V 仍开机拉低 VOUT）；DCDC 不配 load 通道；Single 页直测 Vbat 输入电流。
- **Dropout（LDO 独有）**：`step`/`direct` 双方式 + 多负载列表；`direct` 必须提醒并设 Vin 4-Wire Sense，仅 Vout 跌破 `V0×(1-vout_tol)` 触发计算；`ldo_dropout`/`ldo_current_limit` 归 `STANDALONE_ITEMS`。
- **Load Reg / Ripple / Line Reg**：Load Reg 逐点 Vout < 标称×70% 记 `[ERROR]` 中止本项（`passed=False`）；Ripple 复用 `load_reg_summary` 拐点算法剔除崩溃段计算指标（`collapse_vout_threshold_mv` 供报告标红）；Load Reg `use_ripple_sweep` 开启时跳过自测并经 `pending_follow` 从 Ripple CSV 回填；Line Reg 全程挂 1 mA 轻载；LDO 固定 `vin_v` 由 5 项共用（`ldo_vout_scan` 保留独立偏置）。
- **DCDC Switching Frequency**：AC 耦合 + `set_AutoRipple_test`，**收尾必须恢复 DC 耦合**。
- **判定与调试**：`judge.py` 仅对 `passed is None` 判 PASS/FAIL（不覆盖异常 FAIL），`judge_enabled=False` 跳过；`measured` 用 `list[dict]` 渲染正表；`MODULE_TEST_DEBUG=True` 写 `debug/` 逐节点截图与 `events.log`。
