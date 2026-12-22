# instruments/audioPrecision — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../AGENTS.md) 与 [instruments/AGENTS.md](../AGENTS.md)。本文件覆盖 APx525 / APx500 API 约束与 VM-SSH 交互式调试链路；PSRR UI 与会话管理见 [ui/pages/pmu_test/AGENTS.md](../../ui/pages/pmu_test/AGENTS.md)。

## 实机调试前置必读

- 涉及 APx525 / APx500、VMware Guest、SSH 或共享目录调试前，先读 [APx525_VM_AI_Debug_Runbook.md](./APx525_VM_AI_Debug_Runbook.md)。
- 边界铁律：仪器控制在 Windows Guest 内执行，Host 仅改代码并经 SSH 远程触发；不假设主机直连 APx USB，不混用 Host/Guest 路径，不得覆盖唯一 APx 测试项目；连接失败或 Demo Mode 须停止等人工处理，不用模拟结果顶替。

## APx500 5.0 PSRR API 约束

- **可写属性**：`AnalogInput/AnalogOutput.ChannelCount`、`InputEqChannels[i].Eq="None"`、`OutputEq.Eq="None"`、`Generator.Waveform="Sine"`；`InputChannelCount` / `InputEq` / `OutputEq` / `Generator.Type|AnalogType` 不可直接赋值。
- **固定停留 Signal Path Setup**：禁切 Signal Analyzer / DC Level / Bench Mode，禁调 `Start()` / Sequence（会弹模态框在会话 0 崩溃，@see 03§41）；`AnalogOutput.ChannelCount=1` + `OutputChannelIndex` 选通道，扫频只改 `SignalPathSetup.Generator.Frequency`。
- **实时监控采集**：启用 `SignalMonitorsEnabled`，DC/Level 读 `SignalMeters.LevelMeter`，FFT 读 `FftSpectrumSignalMonitor.FFTSpectrum`；**必须用 `GetAllXValues/GetAllYValues(ch, VerticalAxis.Left)`**（`GetXValues/GetValues` 受显示范围裁剪会漏低频点；目标频率须高于首个正频率 bin）。
- **单帧双通道与映射**：每次切频后 VIN `run=True`（应用 `fft_length/window/averages` + `ResetAverages`）采双通道，VOUT `run=False` 复用同帧；`vin/vout_input_channel` 为 1 基且禁止相同，FFT API 转 0 基，本地与 Guest 保持一致。
- **解耦与拼接**：`configure_psrr_measurement(..., generator_on=None)` 不改发生器开关；`stop_sweep` 靠独立读线程置 Event 在频点边界软取消（APx 调用留主线程）；`apx_psrr_guest.py` 由 SSH Worker 拼接 `psrr_analysis.py + apx500_driver.py` 运行，禁当独立脚本导入。

## VM 交互式 DEBUG 调用链

1. Host 拼接三文件并经 SSH 上传至 Guest `C:\Windows\Temp\KK_Lab\apx_psrr_<token>.py`。
2. Host 起本地 socket + `ssh -N -R` 反向隧道，Guest 回连该端口传输 Base64 JSON 命令与事件。
3. Host 经 SSH PowerShell 创建临时计划任务（`-LogonType Interactive -RunLevel Highest`）拉起 `py -3.12 -u`，使 APx 运行在 VM 当前交互桌面而非隔离会话 0，`connect()` 显式设 `apx.Visible=True`。
4. 结束顺序：OUTPUT OFF → disconnect → 停止并注销计划任务 → 关隧道 → 删 Guest 临时脚本与日志。
