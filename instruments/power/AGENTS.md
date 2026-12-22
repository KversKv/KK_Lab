# instruments/power — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../AGENTS.md) 与 [instruments/AGENTS.md](../AGENTS.md)。本文件覆盖 N6705C / IT2705 SCPI 协议、通道探测、ELOG 采样与 ARB 波形实测坑。

## SCPI 手册速查（勿重复提取 PDF）

- **IT2700 系列**：直接 grep [tests/_it2700_prog_guide.txt](../../tests/_it2700_prog_guide.txt)（源 PDF 在 `Temp_Docs/IT2705/`）。
- **N6705C 系列**：直接 grep [keysight/n6705c_programming_guide/](./keysight/n6705c_programming_guide/)（源 PDF 在 `Temp_Docs/N6705C_编程指南.pdf`）。

## 通道探测与 Datalog 解析

- **模块查询与门禁**：factory 创建后必须刷新 `channel_module_models` 并提供 `is_channel_supported(ch)`（空槽/未知/失败仅禁用该通道，Mock 同步）。N6705C 逐通道查 `:SYSTem:CHANnel:MODel? (@ch)`；IT2705 先批量 `:SYSTem:CHANnel:STATus? (@1..8)`，**仅对状态 `1` 的通道查 `MODel?`**（禁查空槽、禁短格式与 `SYST:MOD:MOD?`）。
- **N6705C Datalog 解析**：二进制 + CSV 统一走 [keysight/n6705c_datalog_process.py](./keysight/n6705c_datalog_process.py)（@see 03§14）；CSV 解码按 `utf-8-sig → gbk → latin-1` 回退，禁写死 utf-8。

## IT2705 真机实测规约（[itech/it2705.py](./itech/it2705.py)）

- **对 N6705C 的 parity 方法**：`set_sense_mode`=`SENS ON/OFF,(@ch)`，`set_voltagemode`=`EMUL VMETer`，`prepare_force_*/restore_channels_to_vmeter` 同语义；`set_channel_range(_off)` 为 **no-op**（IT2700 无电流量程 SCPI，调用侧勿删）。
- **开路基线**：VMETer+ON 开路饱和在 `-20.4 V`；超量程/负值写 `VOLT` 被仪器静默拒绝（`VOLT?` 不变）。
- **PS 限流前提 = 电压优先**：`CURR:LIM` 仅在 `FUNC VOLT` 下生效，且优先级不随 `EMUL` 重置；`set_mode(PS*)` 已自动补写 `FUNC VOLT`。`CURR?` 在电压优先下镜像 `CURR:LIM`，电流优先下才是电流定值。
- **`MEAS:*?` 耗时 = `SENS:APER` 积分时间**：面板可设至 20.48s 导致 VISA 10s 超时并污染后续 socket 缓冲；`measure_*` 已封装临时压至 `0.02s`（`MEAS_APER_FAST`，5s TTL 缓存）再恢复；输出 OFF 返回 `nan` 抛 `ValueError`；`FETC:*?` 仅读缓存不能替代实时测量。
- **ELOG 外部记录仪（波形采样唯一可行路径）**：内部 DLOG 无 SCPI 数据读回口且 `SENS:DLOG:TIME` 仅整数秒。ELOG 规则：`SENS:ELOG:PER` 实测 `20us–60s`；`FETC:ELOG?` **仅运行中可读、ABOR 即清空**（收尾先排空再 ABOR）；分块 ≤20000、逐通道取（多通道超时）；`start_elog` 一次切 `FORM REAL`+`FORM:BORD NORM`、`stop_elog` 恢复 `FORM ASC`；FUNC 配置跳过空槽防报 502。

## ARB 波形（N6705C / IT2705）

- 全波形方法统一带 `arb_type="VOLT"|"CURR"`；`ABOR:TRAN` 必须带通道列表（`arb_stop(None)` 默认 `(@1,2,3,4)`）；`ARB:CURR:PULS` 强制 `t0+t1+t2 == 1/freq`（50% 占空取 `t0=T/2, t1=0, t2=T/2`）。
- 型号差异：IT2705 时参全写 `:TIME`、**无 CDW 指令**、UDEF 为机内文件、SEQ 语法不同（UI 对 IT2705 禁用 cdwell/udef/seq）；`set_arb_repeat_count` 在 IT2705 下 `0=INF`（归 `set_arb_continuous`）；结束方式分别映射 `ARB:TERM:LAST`（N6705C）与 `ARB:TERM:MODE`（IT2705）。
