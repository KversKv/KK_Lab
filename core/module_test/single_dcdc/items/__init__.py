"""DCDC 测试项实现集合（规划 §2.2）。

复用策略说明：DCDC 效率规划要求可复用 core/pmu_test/dcdc/single_dcdc_worker.py，
但该 worker 是与 PMU UI 强耦合的 QThread（信号直连控件）。为保持 Module Test
独立可跑且不破坏分层，此处按相同测量原理（Vin/Vout/Iout 同步采样 + η 计算）
重新实现轻量纯函数版，行为一致、无 Qt 依赖。
"""
from __future__ import annotations

import math
import os

from core.module_test._common import (
    ItemContext, apply_load_current, linspace, load_reg_summary, measure_avg,
    measure_vout, mock_jitter, parse_channel, restore_vin, run_line_transient,
    run_load_capability_ripple, run_load_transient, run_vout_scan,
    set_load_current, settle, setup_load_channel,
    setup_scope_timebase, setup_source_channel, setup_vout_meter, teardown_load,
    vbat_channel, vin_current_limit_a, write_csv,
)
from core.module_test.result_model import ItemResult
from core.module_test.param_spec import (
    ParamSpec, average_cnt, line_transient_groups, load_knee, load_sweep,
    quiescent_params, reg_scan_params, settle_time, transient_groups,
    vin_bias, vin_sweep, vout_tol,
)
from log_config import get_logger

logger = get_logger(__name__)

# Load Regulation Vout 跌落保护比例：Vout 低于 V0×(1-比例) 时终止本项（继续后续项）
_LOAD_REG_VOUT_DROP_RATIO = 0.30


def _skipped(item_key: str, name: str, reason: str) -> ItemResult:
    return ItemResult(item_key=item_key, name=name, passed=None, notes=reason)


def vout_scan(ctx: ItemContext) -> ItemResult:
    """各挡位输出电压扫描（寄存器驱动，逻辑见 _common.run_vout_scan）。"""
    return run_vout_scan(ctx, "single_dcdc_vout_scan", "Output Voltage Scan")


def efficiency(ctx: ItemContext) -> ItemResult:
    """效率（1~200mA ramp）。

    流程参考 PMU core/pmu_test/dcdc/single_dcdc_worker.py：
      1. Vin=PS2Q 源、Vout=VMETer、Iload=CCLoad；
      2. 空载测 baseline（去极值均值 Iin_base）；
      3. 逐点拉载（CCLoad 负电流）+ settle + 多次采样均值；
      4. η = Vout·Iout / (Vin·(Iin−Iin_base))；
      5. 收尾负载归零关断。
    """
    item_key = "single_dcdc_efficiency"
    cfg = ctx.config
    i_start = float(cfg.get("iload_start_ma", 1))
    i_end = float(cfg.get("iload_end_ma", 200))
    i_step = float(cfg.get("iload_step_ma", 20))
    vbat_ch = vbat_channel(cfg)
    iload_ch = parse_channel(cfg.get("iload_channel", 3))
    vin_v = float(cfg.get("vin_v", 3.8))
    vout_v_nom = float(cfg.get("vout_nominal_mv", 1200)) / 1000.0
    avg_cnt = int(cfg.get("average_cnt", 1))
    settle_s = float(cfg.get("settle_time_s", 0.01))

    points = linspace(i_start, i_end, i_step)
    rows: list[list] = []

    # 空载 baseline（扣除源侧自身电流），参考 PMU baseline 逻辑
    # 注意：在负载通道开启前测，硬红线禁止 CCLoad 开启下设 0mA
    if not ctx.is_mock:
        setup_source_channel(ctx, vbat_ch, vin_v, current_limit=vin_current_limit_a(cfg))
        setup_vout_meter(ctx)
        settle(ctx, max(settle_s * 4, 0.2))
        iin_base = measure_avg(ctx, "measure_current", vbat_ch, count=5, settle_s=settle_s)
        setup_load_channel(ctx, iload_ch, initial_current_a=i_start / 1000.0)
    else:
        iin_base = 0.0
    ctx.log_fn(f"[{item_key}] baseline Iin={iin_base * 1e6:.3f} uA")

    for i, il in enumerate(points):
        if ctx.stop_flag_fn():
            break
        if ctx.is_mock:
            iin = il / 1000.0 * vout_v_nom / vin_v / 0.9  # 假设 90% 效率
            vout = vout_v_nom - il * 0.0005
            eff = (vout * il / 1000.0) / (vin_v * iin) * 100 if iin > 0 else 0
            eff = mock_jitter(min(eff, 95.0), 0.01)
        else:
            set_load_current(ctx, iload_ch, il / 1000.0)
            settle(ctx, settle_s)
            vout = measure_vout(ctx, count=avg_cnt, settle_s=settle_s,
                                default=float("nan"))
            iout = abs(measure_avg(ctx, "measure_current", iload_ch, count=avg_cnt, settle_s=settle_s))
            iin = measure_avg(ctx, "measure_current", vbat_ch, count=avg_cnt, settle_s=settle_s)
            vin_meas = measure_avg(ctx, "measure_voltage", vbat_ch, count=avg_cnt, settle_s=settle_s,
                                   default=float("nan"))
            denom = vin_meas * (iin - iin_base)
            if all(math.isfinite(v) for v in (vout, iout, iin, vin_meas)) and denom > 0:
                eff = max(min((vout * iout) / denom * 100, 120.0), 0.0)
            else:
                eff = float("nan")
                ctx.measurement_failed = True
        rows.append([il,
                     round(vout * 1000.0, 4) if math.isfinite(vout) else "",
                     round(eff, 3) if math.isfinite(eff) else ""])
        ctx.progress_fn(int((i + 1) / len(points) * 100), f"Eff {il}mA")
        ctx.log_fn(f"[{item_key}] Iload={il}mA -> η={eff:.3f} %")

    if not ctx.is_mock:
        teardown_load(ctx, iload_ch)

    csv_path = os.path.join(ctx.out_dir, f"{item_key}.csv")
    write_csv(csv_path, ["Iload (mA)", "Vout (mV)", "Efficiency (%)"], rows)
    effs = [r[2] for r in rows if isinstance(r[2], (int, float)) and math.isfinite(r[2])]
    measured = {"points": len(rows), "max_eff": round(max(effs), 3) if effs else "",
                "avg_eff": round(sum(effs) / len(effs), 3) if effs else ""}
    return ItemResult(item_key=item_key, name="Efficiency", unit="%",
                      passed=None, measured=measured, raw_csv_path=csv_path)


def load_line_reg(ctx: ItemContext) -> ItemResult:
    """负载调整率。"""
    item_key = "single_dcdc_load_reg"
    cfg = ctx.config
    i_start = float(cfg.get("iload_start_ma", 1))
    i_end = float(cfg.get("iload_end_ma", 200))
    i_step = float(cfg.get("iload_step_ma", 20))
    iload_ch = parse_channel(cfg.get("iload_channel", 3))
    nominal_mv = float(cfg.get("vout_nominal_mv", 1200))

    points = linspace(i_start, i_end, i_step)
    rows: list[list] = []
    vbat_ch = vbat_channel(cfg)
    vin_v = float(cfg.get("vin_v", 3.8))
    avg_cnt = int(cfg.get("average_cnt", 1))
    settle_s = float(cfg.get("settle_time_s", 0.01))
    knee_ma = float(cfg.get("iload_knee_ma", 0) or 0)
    vout_guard_mv = nominal_mv * (1.0 - _LOAD_REG_VOUT_DROP_RATIO)
    guard_tripped = False

    if not ctx.is_mock:
        setup_source_channel(ctx, vbat_ch, vin_v, current_limit=vin_current_limit_a(cfg))
        setup_vout_meter(ctx)
        setup_load_channel(ctx, iload_ch, initial_current_a=max(i_start, 0.001) / 1000.0)
    # 0mA 点走关断而非设 0mA（硬红线 12）；复用 ripple 参数时起始可能为 0
    load_state = {"on": not ctx.is_mock}
    for i, il in enumerate(points):
        if ctx.stop_flag_fn():
            break
        if ctx.is_mock:
            v = nominal_mv - il * 0.01
            v = mock_jitter(v, 0.002)
        else:
            apply_load_current(ctx, iload_ch, il / 1000.0, load_state)
            settle(ctx, settle_s)
            v = measure_vout(ctx, count=avg_cnt, settle_s=settle_s,
                             default=float("nan")) * 1000.0
            if math.isfinite(v) and v < vout_guard_mv:
                rows.append([il, round(v, 4)])
                ctx.log_fn(f"[ERROR] [{item_key}] Iload={il}mA 时 Vout={v:.4f} mV，"
                           f"跌落超过 V0 的 {_LOAD_REG_VOUT_DROP_RATIO:.0%}"
                           f"（阈值 {vout_guard_mv:.1f} mV），终止本项测试，继续后续测试项。")
                guard_tripped = True
                break
        rows.append([il, round(v, 4) if math.isfinite(v) else ""])
        ctx.progress_fn(int((i + 1) / len(points) * 100), f"Load reg {il}mA")
    if not ctx.is_mock:
        teardown_load(ctx, iload_ch)

    csv_path = os.path.join(ctx.out_dir, f"{item_key}.csv")
    write_csv(csv_path, ["Iload (mA)", "Vout (mV)"], rows)
    valid_rows = [r for r in rows if isinstance(r[1], (int, float)) and math.isfinite(r[1])]
    s = load_reg_summary(valid_rows, knee_ma)
    measured = {"points": len(rows), "knee_ma": s["knee_ma"],
                "vout_drop_mv": s["vout_drop_mv"],
                "load_reg_pct": s["load_reg_pct"],
                "vout_drop_linear_mv": s["vout_drop_linear_mv"],
                "load_reg_linear_pct": s["load_reg_linear_pct"]}
    return ItemResult(item_key=item_key, name="Load Regulation", unit="mV",
                      passed=False if guard_tripped else None,
                      notes=(f"Vout 跌落超过 V0 的 {_LOAD_REG_VOUT_DROP_RATIO:.0%}，"
                             f"提前终止扫描") if guard_tripped else None,
                      measured=measured, raw_csv_path=csv_path)


def line_reg(ctx: ItemContext) -> ItemResult:
    """线性调整率。"""
    item_key = "single_dcdc_line_reg"
    cfg = ctx.config
    vin_start = float(cfg.get("vin_start_v", 3.2))
    vin_end = float(cfg.get("vin_end_v", 4.2))
    vin_step = float(cfg.get("vin_step_v", 0.2))
    vbat_ch = vbat_channel(cfg)
    iload_ch = parse_channel(cfg.get("iload_channel", 3))
    nominal_mv = float(cfg.get("vout_nominal_mv", 1200))
    settle_s = float(cfg.get("settle_time_s", 0.01))
    avg_cnt = int(cfg.get("average_cnt", 1))

    points = linspace(vin_start, vin_end, vin_step)
    rows: list[list] = []

    if not ctx.is_mock:
        setup_source_channel(ctx, vbat_ch, vin_start, current_limit=vin_current_limit_a(cfg))
        setup_vout_meter(ctx)
        # 本项全程挂 1mA 轻载（先写电流再开通道，结束后关断）
        setup_load_channel(ctx, iload_ch, initial_current_a=0.001)
        # 轻载开启后等待建立稳态，再开始扫描
        settle(ctx, 0.2)
    for i, vin in enumerate(points):
        if ctx.stop_flag_fn():
            break
        if ctx.is_mock:
            v = nominal_mv + (vin - 3.7) * 0.3
            v = mock_jitter(v, 0.001)
        else:
            try:
                ctx.n6705c.set_voltage(vbat_ch, vin)
            except Exception:  # noqa: BLE001
                logger.error("set Vin failed", exc_info=True)
            settle(ctx, settle_s)
            v = measure_vout(ctx, count=avg_cnt, settle_s=settle_s,
                             default=float("nan")) * 1000.0
        rows.append([vin, round(v, 4) if math.isfinite(v) else ""])
        ctx.progress_fn(int((i + 1) / len(points) * 100), f"Line reg {vin}V")
    if not ctx.is_mock:
        teardown_load(ctx, iload_ch)
        restore_vin(ctx, vbat_ch, float(cfg.get("vin_v", 3.8)))
    csv_path = os.path.join(ctx.out_dir, f"{item_key}.csv")
    write_csv(csv_path, ["Vin (V)", "Vout (mV)"], rows)
    valid_values = [r[1] for r in rows
                    if isinstance(r[1], (int, float)) and math.isfinite(r[1])]
    delta = (max(valid_values) - min(valid_values)) if len(valid_values) >= 2 else None
    mean_v = sum(valid_values) / len(valid_values) if valid_values else None
    line_reg_pct = (delta / mean_v * 100.0
                    if delta is not None and mean_v is not None and abs(mean_v) > 1e-9 else None)
    measured = {"points": len(rows),
                "vout_span_mv": round(delta, 4) if delta is not None else "",
                "line_reg_pct": round(line_reg_pct, 4) if line_reg_pct is not None else ""}
    return ItemResult(item_key=item_key, name="Line Regulation", unit="mV",
                      passed=None, measured=measured, raw_csv_path=csv_path)


def quiescent(ctx: ItemContext) -> ItemResult:
    """静态电流（Iq），差分测法（默认工作态单次测量）。

    SOC 场景下不能把 Vin 电流直接当静态电流。测法：
      1. 外供 Vout 源通道 = 首项前实测基准 V0 + 偏置（默认 +20mV，
         V0 读取失败时回落标称电压）；
      2. 使能被测 DCDC（写 ENABLE 双寄存器 on），记 Vin/Vout 两通道电流；
      3. 关断被测 DCDC（写 ENABLE 双寄存器 off），再记 Vin/Vout 两通道电流；
      4. ΔI_vin、ΔI_vout 分列显示，并注明 Vin/Vout 电压值（设定值）。
    未配 ENABLE 寄存器时退化为直接测 Vin 电流。
    """
    from core.module_test.mode_manager import iq_diff_measure, parse_enable_regs

    item_key = "single_dcdc_quiescent"
    cfg = ctx.config
    vbat_ch = vbat_channel(cfg)
    # 外供源专用 force_channel（旧配置无此键回落 vout_channel）
    vout_src_ch = parse_channel(cfg.get("force_channel",
                                        cfg.get("vout_channel", 2)))
    iload_ch = parse_channel(cfg.get("iload_channel", 3))
    vin_v = float(cfg.get("vin_v", 3.8))
    vout_nom = float(cfg.get("vout_nominal_mv", 1200)) / 1000.0
    vout_offset = float(cfg.get("iq_vout_offset_mv", 20.0)) / 1000.0
    en_regs = parse_enable_regs(cfg)
    avg_cnt = int(cfg.get("average_cnt", 1))
    settle_s = float(cfg.get("settle_time_s", 0.01))

    if not ctx.is_mock:
        setup_source_channel(ctx, vbat_ch, vin_v, current_limit=vin_current_limit_a(cfg))

    header = ["Vin (V)", "Vout (V)", "dIvin (uA)", "dIvout (uA)"]
    if en_regs is None:
        ctx.log_fn(f"[{item_key}] 未配置 ENABLE 寄存器，退化为直接测 Vin 电流")
        if ctx.is_mock:
            ivin = mock_jitter(60.0, 0.05)
        else:
            settle(ctx, max(settle_s * 4, 0.2))
            ivin = measure_avg(ctx, "measure_current", vbat_ch,
                               count=avg_cnt, settle_s=settle_s) * 1e6
        row = [vin_v, "", round(ivin, 3), ""]
        ctx.log_fn(f"[{item_key}] (fallback) Ivin={ivin:.3f} uA")
    else:
        # 外供 Vout = 首项前实测基准 V0 + 偏置；V0 读取失败时回落标称电压
        vout_supply = (ctx.vout_baseline_v if ctx.vout_baseline_v is not None
                       else vout_nom) + vout_offset
        d = iq_diff_measure(ctx, item_key, vbat_ch, vout_src_ch,
                            vout_supply, en_regs, settle_s, avg_cnt,
                            mock_base_ua=60.0)
        row = [vin_v, round(vout_supply, 4), d[0], d[1]]
        ctx.log_fn(f"[{item_key}] Vin={vin_v}V Vout={vout_supply:.4f}V "
                   f"dIvin={d[0]} dIvout={d[1]} uA")
        # 关断外供前先把 ENABLE 寄存器还原回测量前状态
        from core.module_test.mode_manager import restore_dut_enable
        restore_dut_enable(ctx, en_regs, d[2])

    if not ctx.is_mock:
        try:
            ctx.n6705c.channel_off(vout_src_ch)  # 关断外供，设 0V 会把 DUT VOUT 拉低
        except Exception:  # noqa: BLE001
            logger.error("channel off vout_src ch%d failed", vout_src_ch, exc_info=True)
    csv_path = os.path.join(ctx.out_dir, f"{item_key}.csv")
    write_csv(csv_path, header, [row])
    measured = dict(zip(header, row))
    return ItemResult(item_key=item_key, name="Quiescent Current", unit="uA",
                      passed=None, measured=measured, raw_csv_path=csv_path)


def ripple(ctx: ItemContext) -> ItemResult:
    """Load Capability & Ripple（依赖示波器，逻辑见 _common.run_load_capability_ripple）。

    从起始负载按步进扫到结束负载，逐点测输出电压与纹波并捕获示波器截图。
    """
    return run_load_capability_ripple(ctx, "single_dcdc_ripple", "Load Capability&Ripple",
                                      mock_vpp_base=15.0, mock_rms_base=3.0)


def psrr(ctx: ItemContext) -> ItemResult:
    """DCDC PSRR（依赖示波器）。"""
    item_key = "single_dcdc_psrr"
    if ctx.scope is None:
        return _skipped(item_key, "PSRR", "未连接示波器，跳过")
    if not ctx.is_mock:
        return _skipped(item_key, "PSRR", "真机 PSRR 测量未实现，跳过")
    freqs = ctx.config.get("psrr_freqs", ["1kHz", "10kHz", "100kHz"])
    rows: list[list] = []
    for i, f in enumerate(freqs):
        if ctx.stop_flag_fn():
            break
        db = mock_jitter(45.0, 0.05)
        rows.append([f, round(db, 3)])
        ctx.progress_fn(int((i + 1) / len(freqs) * 100), f"PSRR {f}")
    csv_path = os.path.join(ctx.out_dir, f"{item_key}.csv")
    write_csv(csv_path, ["Freq", "PSRR (dB)"], rows)
    return ItemResult(item_key=item_key, name="PSRR", unit="dB",
                      passed=None, measured={"rows": rows}, raw_csv_path=csv_path)


def load_transient(ctx: ItemContext) -> ItemResult:
    """负载瞬态响应（依赖示波器，逻辑见 _common.run_load_transient）。"""
    return run_load_transient(ctx, "single_dcdc_load_transient", "Load Transient Response",
                              mock_over_mv=45.0, mock_under_mv=40.0)


def line_transient(ctx: ItemContext) -> ItemResult:
    """输入瞬态响应（Vin 电压脉冲下的恢复能力，逻辑见 _common.run_line_transient）。"""
    return run_line_transient(ctx, "single_dcdc_line_transient", "Line Transient Response",
                              mock_over_mv=30.0, mock_under_mv=28.0)


def inductor_current(ctx: ItemContext) -> ItemResult:
    """不同负载下电感电流（依赖示波器）。"""
    item_key = "single_dcdc_inductor_current"
    if ctx.scope is None:
        return _skipped(item_key, "Inductor Current", "未连接示波器，跳过")
    if not ctx.is_mock:
        return _skipped(item_key, "Inductor Current", "真机电感电流测量未实现，跳过")
    i_start = float(ctx.config.get("iload_start_ma", 10))
    i_end = float(ctx.config.get("iload_end_ma", 200))
    i_step = float(ctx.config.get("iload_step_ma", 50))
    points = linspace(i_start, i_end, i_step)
    rows: list[list] = []
    for i, il in enumerate(points):
        if ctx.stop_flag_fn():
            break
        ipk = mock_jitter(il + 30, 0.05)
        ivly = mock_jitter(max(il - 30, 0), 0.05)
        rows.append([il, round(ipk, 3), round(ivly, 3)])
        ctx.progress_fn(int((i + 1) / len(points) * 100), f"IL {il}mA")
    csv_path = os.path.join(ctx.out_dir, f"{item_key}.csv")
    write_csv(csv_path, ["Iload (mA)", "Ipeak (mA)", "Ivalley (mA)"], rows)
    return ItemResult(item_key=item_key, name="Inductor Current", unit="mA",
                      passed=None, measured={"rows": rows}, raw_csv_path=csv_path)


def switching_freq(ctx: ItemContext) -> ItemResult:
    """开关频率（扫负载，AC 耦合测输出纹波频率，依赖示波器）。

    流程：Vin=PS2Q 源上电，CCLoad 从起始负载按步进扫到结束负载；
    示波器通道切 AC 耦合（隔直后纹波频率即开关频率），每个负载点
    set_AutoRipple_test 自动优化档位后按平均次数多次测频取均值。
    收尾恢复 DC 耦合，避免污染后续 transient 等 DC 测量项。
    """
    item_key = "single_dcdc_switching_freq"
    if ctx.scope is None:
        return _skipped(item_key, "Switching Frequency", "未连接示波器，跳过")
    cfg = ctx.config
    scope_ch = int(cfg.get("scope_vout_channel", 1))
    vbat_ch = vbat_channel(cfg)
    iload_ch = parse_channel(cfg.get("iload_channel", 3))
    vin_v = float(cfg.get("vin_v", 3.8))
    i_start = float(cfg.get("iload_start_ma", 1))
    i_end = float(cfg.get("iload_end_ma", 200))
    i_step = float(cfg.get("iload_step_ma", 20))
    avg_cnt = max(1, int(cfg.get("average_cnt", 1)))
    settle_s = float(cfg.get("settle_time_s", 0.01))

    points = linspace(i_start, i_end, i_step)
    rows: list[list] = []
    measured_rows: list[dict] = []

    if not ctx.is_mock:
        setup_source_channel(ctx, vbat_ch, vin_v, current_limit=vin_current_limit_a(cfg))
        setup_load_channel(ctx, iload_ch, initial_current_a=i_start / 1000.0)
        # 上一项可能调过 close_all_channels()（transient 流程），须显式开显示
        ctx.scope.set_channel_display(scope_ch, True)
        # 示波器项开局统一时基 5ms/div（2026-09 用户规则）
        setup_scope_timebase(ctx)
        # AC 耦合：隔直后测纹波频率
        if hasattr(ctx.scope, "set_channel_coupling"):
            ctx.scope.set_channel_coupling(scope_ch, "AC")

    for i, il in enumerate(points):
        if ctx.stop_flag_fn():
            break
        if ctx.is_mock:
            fsw_khz = mock_jitter(1200.0 - il * 0.2, 0.02)
        else:
            set_load_current(ctx, iload_ch, il / 1000.0)
            settle(ctx, max(settle_s * 8, 0.4))
            try:
                ctx.scope.set_AutoRipple_test(scope_ch)
                settle(ctx, max(settle_s * 4, 0.3))
                samples: list[float] = []
                for j in range(avg_cnt):
                    samples.append(float(ctx.scope.get_channel_frequency(scope_ch)))
                    if j < avg_cnt - 1:
                        settle(ctx, settle_s)
                if not samples or not all(math.isfinite(v) for v in samples):
                    raise ValueError("invalid switching frequency sample")
                fsw_khz = sum(samples) / len(samples) / 1000.0  # Hz->kHz
            except Exception:  # noqa: BLE001 - 单点测频失败降级，继续扫描
                logger.error("scope Fsw read failed @%gmA", il, exc_info=True)
                ctx.measurement_failed = True
                fsw_khz = float("nan")
        fsw_value = round(fsw_khz, 3) if math.isfinite(fsw_khz) else ""
        rows.append([il, fsw_value])
        measured_rows.append({"Iload (mA)": il, "Fsw (kHz)": fsw_value})
        ctx.progress_fn(int((i + 1) / len(points) * 100), f"Fsw {il:g}mA")
        ctx.log_fn(f"[{item_key}] Iload={il:g}mA -> Fsw="
                   f"{fsw_value if fsw_value != '' else 'N/A'} kHz")

    if not ctx.is_mock:
        teardown_load(ctx, iload_ch)
        # 恢复 DC 耦合，避免后续 transient 等 DC 测量项测不到直流分量
        if hasattr(ctx.scope, "set_channel_coupling"):
            try:
                ctx.scope.set_channel_coupling(scope_ch, "DC")
            except Exception:  # noqa: BLE001
                logger.error("restore DC coupling ch%d failed", scope_ch, exc_info=True)

    csv_path = os.path.join(ctx.out_dir, f"{item_key}.csv")
    write_csv(csv_path, ["Iload (mA)", "Fsw (kHz)"], rows)
    return ItemResult(item_key=item_key, name="Switching Frequency", unit="kHz",
                      passed=None, measured=measured_rows, raw_csv_path=csv_path)


def current_limit(ctx: ItemContext) -> ItemResult:
    """限流能力（峰值电流 / 过流保护触发点）。

    流程：Vin=PS2Q 源、Vout=VMETer、Iload=CCLoad，负载电流从额定逐步递增，
    每点 settle + 均值测 Vout；当 Vout 首次跌破标称的 (1−tol) 时记为限流点，
    记录该点实测负载电流与到目前为止的峰值输出电流。
    """
    item_key = "single_dcdc_current_limit"
    cfg = ctx.config
    nominal_mv = float(cfg.get("vout_nominal_mv", 1200))
    nominal_v = nominal_mv / 1000.0
    tol = float(cfg.get("vout_tol_ratio", 0.05))
    i_start = float(cfg.get("ilim_start_ma", 100))
    i_end = float(cfg.get("ilim_end_ma", 800))
    i_step = float(cfg.get("ilim_step_ma", 20))
    vbat_ch = vbat_channel(cfg)
    iload_ch = parse_channel(cfg.get("iload_channel", 3))
    vin_v = float(cfg.get("vin_v", 3.8))
    avg_cnt = int(cfg.get("average_cnt", 1))
    settle_s = float(cfg.get("settle_time_s", 0.01))

    points = linspace(i_start, i_end, i_step)
    rows: list[list] = []
    if not ctx.is_mock:
        setup_source_channel(ctx, vbat_ch, vin_v, current_limit=1.5)
        setup_vout_meter(ctx)
        setup_load_channel(ctx, iload_ch, initial_current_a=i_start / 1000.0)

    ilim_ma = None
    peak_samples: list[float] = []
    threshold = nominal_v * (1.0 - tol)
    for i, il in enumerate(points):
        if ctx.stop_flag_fn():
            break
        if ctx.is_mock:
            # 假设 500mA 触发限流，之后 Vout 跌落
            v = nominal_v if il < 500 else nominal_v * (500.0 / il)
            v = mock_jitter(v, 0.003)
            iout = mock_jitter(min(il, 650.0), 0.02)
        else:
            set_load_current(ctx, iload_ch, il / 1000.0)
            settle(ctx, settle_s)
            v = measure_vout(ctx, count=avg_cnt, settle_s=settle_s)
            iout = abs(measure_avg(ctx, "measure_current", iload_ch, count=avg_cnt,
                                   settle_s=settle_s)) * 1000.0
        if math.isfinite(iout):
            peak_samples.append(iout)
        rows.append([round(il, 3),
                     round(v * 1000.0, 4) if math.isfinite(v) else "",
                     round(iout, 4) if math.isfinite(iout) else ""])
        ctx.progress_fn(int((i + 1) / len(points) * 100), f"Ilim {il}mA")
        ctx.log_fn(f"[{item_key}] Iset={il}mA Vout={v * 1000:.3f}mV Iout={iout:.3f}mA")
        if not math.isfinite(v) or not math.isfinite(iout):
            break
        if v < threshold:
            ilim_ma = iout
            ctx.log_fn(f"[{item_key}] current limit hit @ Iout={iout:.3f}mA")
            break

    if not ctx.is_mock:
        teardown_load(ctx, iload_ch)
    ipk_ma = round(max(peak_samples), 3) if peak_samples else ""
    csv_path = os.path.join(ctx.out_dir, f"{item_key}.csv")
    write_csv(csv_path, ["Iset (mA)", "Vout (mV)", "Iout (mA)"], rows)
    ctx.log_fn(f"[{item_key}] Ilimit={ilim_ma if ilim_ma is not None else 'N/A'} mA, "
               f"Ipeak={ipk_ma if ipk_ma != '' else 'N/A'} mA")
    return ItemResult(item_key=item_key, name="Current Limit", unit="mA",
                      passed=None, measured={"current_limit_ma": (round(ilim_ma, 3)
                                                                  if ilim_ma is not None else ""),
                                             "peak_current_ma": ipk_ma,
                                             "vout_nominal_mv": nominal_mv},
                      raw_csv_path=csv_path)


def startup(ctx: ItemContext) -> ItemResult:
    """启动特性（软启动 / 启动时间 / 浪涌电流，依赖示波器）。

    Mock 生成合理数据；真机测量尚未实现，明确返回跳过，避免占位值冒充实测。
    """
    item_key = "single_dcdc_startup"
    if ctx.scope is None:
        return _skipped(item_key, "Startup Behavior", "未连接示波器，跳过")
    if not ctx.is_mock:
        return _skipped(item_key, "Startup Behavior", "真机启动特性测量未实现，跳过")
    soft_start_ms = mock_jitter(1.5, 0.1)
    rise_time_ms = mock_jitter(1.2, 0.1)
    inrush_ma = mock_jitter(400.0, 0.1)
    csv_path = os.path.join(ctx.out_dir, f"{item_key}.csv")
    write_csv(csv_path, ["Soft start (ms)", "Rise time (ms)", "Inrush (mA)"],
              [[round(soft_start_ms, 4), round(rise_time_ms, 4), round(inrush_ma, 3)]])
    ctx.log_fn(f"[{item_key}] soft_start={soft_start_ms:.4f}ms rise={rise_time_ms:.4f}ms "
               f"inrush={inrush_ma:.3f}mA")
    return ItemResult(item_key=item_key, name="Startup Behavior", unit="ms",
                      passed=None, measured={"soft_start_ms": round(soft_start_ms, 4),
                                             "rise_time_ms": round(rise_time_ms, 4),
                                             "inrush_ma": round(inrush_ma, 3)},
                      raw_csv_path=csv_path)


def protection(ctx: ItemContext) -> ItemResult:
    """保护功能（过流 / 短路 / 过压 / 欠压 / 过温）。

    Mock 生成合理数据；真机保护触发与安全边界尚未实现，明确返回跳过。
    """
    item_key = "single_dcdc_protection"
    if not ctx.is_mock:
        return _skipped(item_key, "Protection", "真机保护功能测试未实现，跳过")
    checks = ctx.config.get("protection_checks", ["OCP", "SCP", "OVP", "UVP", "OTP"])
    rows: list[list] = []
    for i, c in enumerate(checks):
        if ctx.stop_flag_fn():
            break
        triggered = "YES"
        rows.append([c, triggered])
        ctx.progress_fn(int((i + 1) / len(checks) * 100), f"Protection {c}")
        ctx.log_fn(f"[{item_key}] {c} -> {triggered}")
    csv_path = os.path.join(ctx.out_dir, f"{item_key}.csv")
    write_csv(csv_path, ["Protection", "Triggered"], rows)
    return ItemResult(item_key=item_key, name="Protection", unit="",
                      passed=None, measured={"rows": rows}, raw_csv_path=csv_path)


def topology(ctx: ItemContext) -> ItemResult:
    """拓扑类型（Buck / Boost / Buck-Boost / 隔离-非隔离）。

    流程：拓扑主要为配置项（隔离性、外部拓扑无法纯电测判定），从 config 读取；
    同时实测 Vin/Vout 比值做一次辅助辨识（Vout<Vin→Buck，Vout>Vin→Boost，
    近似相等→Buck-Boost），结果与配置一并记录供报告核对。
    """
    item_key = "single_dcdc_topology"
    cfg = ctx.config
    topo = str(cfg.get("topology", "Buck"))
    isolated = bool(cfg.get("isolated", False))
    vbat_ch = vbat_channel(cfg)
    vin_v = float(cfg.get("vin_v", 3.8))
    nominal_v = float(cfg.get("vout_nominal_mv", 1200)) / 1000.0
    settle_s = float(cfg.get("settle_time_s", 0.01))

    if ctx.is_mock:
        vin_meas = mock_jitter(vin_v, 0.005)
        vout_meas = mock_jitter(nominal_v, 0.005)
    else:
        setup_source_channel(ctx, vbat_ch, vin_v, current_limit=vin_current_limit_a(cfg))
        setup_vout_meter(ctx)
        settle(ctx, max(settle_s * 4, 0.2))
        vin_meas = measure_avg(ctx, "measure_voltage", vbat_ch, count=3, settle_s=settle_s,
                               default=float("nan"))
        vout_meas = measure_vout(ctx, count=3, settle_s=settle_s,
                                 default=float("nan"))
    ratio = (vout_meas / vin_meas
             if math.isfinite(vout_meas) and math.isfinite(vin_meas) and vin_meas > 1e-6
             else float("nan"))
    notes = ""
    if not math.isfinite(ratio):
        detected = "N/A"
        notes = "输入/输出电压测量无效，无法判定拓扑"
        ctx.measurement_failed = True
    elif ratio < 0.9:
        detected = "Buck"
    elif ratio > 1.1:
        detected = "Boost"
    else:
        detected = "Buck-Boost"

    measured_ratio = round(ratio, 4) if math.isfinite(ratio) else ""
    csv_path = os.path.join(ctx.out_dir, f"{item_key}.csv")
    write_csv(csv_path, ["Topology(cfg)", "Isolated", "Detected", "Vout/Vin"],
              [[topo, "YES" if isolated else "NO", detected, measured_ratio]])
    ctx.log_fn(f"[{item_key}] cfg={topo} isolated={isolated} detected={detected} "
               f"(Vout/Vin={measured_ratio if measured_ratio != '' else 'N/A'})")
    return ItemResult(item_key=item_key, name="Topology", unit="",
                      passed=None, measured={"topology": topo, "isolated": isolated,
                                             "detected": detected, "vout_vin_ratio": measured_ratio},
                      raw_csv_path=csv_path, notes=notes)


# 测试项注册表：item_key -> (name, run_fn, needs_scope, default_checked, params)
SINGLE_DCDC_ITEMS: dict[str, tuple[str, object, bool, bool, tuple[ParamSpec, ...]]] = {
    "single_dcdc_vout_scan": ("Output Voltage Scan", vout_scan, False, True, (
        *reg_scan_params(),
        vin_bias(), settle_time(), average_cnt(),
    )),
    "single_dcdc_efficiency": ("Efficiency", efficiency, False, True, (
        *load_sweep(1.0, 200.0, 20.0),
        vin_bias(), average_cnt(), settle_time(),
    )),
    "single_dcdc_load_reg": ("Load Regulation", load_line_reg, False, True, (
        *load_sweep(1.0, 200.0, 20.0),
        load_knee(),
        vin_bias(), average_cnt(), settle_time(),
    )),
    "single_dcdc_line_reg": ("Line Regulation", line_reg, False, True, (
        *vin_sweep(3.2, 4.2, 0.2),
        average_cnt(), settle_time(),
    )),
    "single_dcdc_quiescent": ("Quiescent Current", quiescent, False, True, (
        vin_bias(), average_cnt(1), settle_time(), *quiescent_params(),
    )),
    "single_dcdc_ripple": ("Load Capability&Ripple", ripple, True, True, (
        vin_bias(),
        *load_sweep(0.0, 200.0, 20.0),
        settle_time(), average_cnt(),
    )),
    "single_dcdc_psrr": ("PSRR", psrr, True, True, (
        ParamSpec("psrr_freqs", "PSRR 频点", "text", "1kHz, 10kHz, 100kHz", "",
                  hint="逗号分隔"),
    )),
    "single_dcdc_switching_freq": ("Switching Frequency", switching_freq, True, True, (
        vin_bias(),
        *load_sweep(1.0, 200.0, 20.0),
        average_cnt(), settle_time(),
    )),
    "single_dcdc_load_transient": ("Load Transient Response", load_transient, True, True, (
        transient_groups(),
        settle_time(),
    )),
    "single_dcdc_line_transient": ("Line Transient Response", line_transient, True, False, (
        line_transient_groups(),
        ParamSpec("transient_vspan_mv", "预期摆幅", "float", 200.0, "mV",
                  minimum=1.0, maximum=10000.0, decimals=1,
                  hint="示波器量程按此设置"),
        settle_time(),
    )),
    "single_dcdc_inductor_current": ("Inductor Current", inductor_current, True, True, (
        *load_sweep(10.0, 200.0, 50.0),
    )),
    "single_dcdc_current_limit": ("Current Limit", current_limit, False, True, (
        vout_tol("vout_tol_ratio", 0.05),
        ParamSpec("ilim_start_ma", "限流起始", "float", 100.0, "mA", maximum=100000.0),
        ParamSpec("ilim_end_ma", "限流结束", "float", 800.0, "mA", maximum=100000.0),
        ParamSpec("ilim_step_ma", "限流步进", "float", 20.0, "mA", minimum=0.1, maximum=100000.0),
        vin_bias(), average_cnt(), settle_time(),
    )),
    "single_dcdc_startup": ("Startup Behavior", startup, True, True, ()),
    "single_dcdc_protection": ("Protection", protection, False, True, (
        ParamSpec("protection_checks", "检查项", "text", "OCP, SCP, OVP, UVP, OTP", "",
                  hint="逗号分隔"),
    )),
    "single_dcdc_topology": ("Topology", topology, False, True, (
        ParamSpec("topology", "拓扑", "text", "Buck", "", hint="如 Buck / Boost / Buck-Boost"),
        vin_bias(), settle_time(),
    )),
}
