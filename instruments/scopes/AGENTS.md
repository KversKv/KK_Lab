# instruments/scopes — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../AGENTS.md) 与 [instruments/AGENTS.md](../AGENTS.md)。本文件覆盖示波器基类契约、DSOX4034A 16×时基实测规律与 `DSOXFastCapture`。

## 基类契约与品牌差异

- 所有示波器继承 [base.py](./base.py) `OscilloscopeBase`（保持 `capture_screen` / `measure_channel` 等 API 兼容）；新增型号须同步 `factory.py` + 自动识别关键字（@see ADR 002）。
- 截图指令差异：DSOX4034A 用 `:DISP:DATA? PNG, COLor`；MSO64B 用 `HARDCopy` 系列（@see 03§15）。

## DSOX4034A 等待与测量坑

- **RUN 态重捕 = `16×时基`**：改时基 / Vertical Scale / DISPlay 测量添加项在 RUN 态都会触发 DSOX 全屏重捕，须等 `max(settle_s, 16×时基)`（下限 1s，时基 >10ms/div 下限 2.5s）；上层勿假设 0.2s 有效。MSO64B 走 `MEASUrement:IMMed` 不受此限。
- **STOP 态零等待**：`_meas_refresh_s` 在 STOP 态（`is_acquiring()==False`）返回 0（冻结帧直接算，不触发重捕），多值测量可「先 `stop()` 定格再连测」规避重复等待。
- **两阶段时基**：大时基扫描先切预览时基（`周期/10×1.1`）完成 autoscale 等调参，再 `run()` 切最终时基做正式测量与截图。

## `DSOXFastCapture`（[keysight/dsox_fast_capture.py](./keysight/dsox_fast_capture.py)）

- 组合复用 DSOX4034A 实例（不经 factory、无 Qt），用于无触发源的强制触发时基扫描：`STOP → 改时基 → *OPC? → SINGle → 微预填 → FORCe(失败回退 *TRG) → 轮询 OPER:COND? bit3 清零`（连续 3 次解析失败回退 `:RSTate?`）。
- 一次性配置 `HEADer OFF` / `REFerence LEFT` / `SWEep NORMal` / `STATistics OFF` / 最小点数；每点动态设 VISA timeout（超时重试 1 次），`read_measurements()` 单条复合查询批量读值（`9.9E+37` 置 `None`）。
- **状态污染注意**：`configure_once()` 改全局状态（如 `HEADer OFF`）且不自动复位，勿与依赖 `HEADer ON` 的脚本混用。
