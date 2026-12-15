"""LDO 测试项实现集合（规划 §2.1）。

每个 item 为 ``run(ctx) -> ItemResult`` 纯逻辑函数：
  - n6705c 项：测量真实电压/电流；Mock 模式生成合理假数据。
  - scope 项：未接示波器时返回跳过结果（passed=None），不报错。
所有 item 禁阻塞 UI（由 runner 在 QThread 调用），禁裸 except。
"""
from __future__ import annotations

import math
import os

from core.module_test._common import (
    ItemContext, apply_load_current, linspace, load_reg_summary, measure_avg,
    measure_vout, mock_jitter, parse_channel, restore_vin, run_line_transient,
    run_load_capability_ripple, run_load_transient, run_vout_scan,
    set_load_current, settle, setup_load_channel,
    setup_source_channel, setup_vout_meter, teardown_load, teardown_vin,
    vbat_channel, vin_current_limit_a, write_csv,
)
from core.module_test.result_model import ItemResult
from core.module_test.param_spec import (
    ParamSpec, average_cnt, line_transient_groups, load_knee,
    load_sweep, quiescent_params, reg_scan_params, settle_time,
    transient_groups, vin_bias, vin_sweep, vout_tol,
)
from log_config import get_logger

logger = get_logger(__name__)

# Load Regulation Vout 跌落保护比例：Vout 低于 V0×(1-比例) 时终止本项（继续后续项）
_LOAD_REG_VOUT_DROP_RATIO = 0.30


def _skipped(item_key: str, name: str, reason: str) -> ItemResult:
    return ItemResult(item_key=item_key, name=name, passed=None, notes=reason)


def vout_scan(ctx: ItemContext) -> ItemResult:
    """各挡位输出电压扫描（寄存器驱动，逻辑见 _common.run_vout_scan）。"""
    return run_vout_scan(ctx, "single_ldo_vout_scan", "Output Voltage Scan")


def load_line_reg(ctx: ItemContext) -> ItemResult:
    """负载调整率（1~200mA 扫描）。"""
    item_key = "single_ldo_load_reg"
    cfg = ctx.config
    i_start = float(cfg.get("iload_start_ma", 1))
    i_end = float(cfg.get("iload_end_ma", 200))
    i_step = float(cfg.get("iload_step_ma", 20))
    vbat_ch = vbat_channel(cfg, 2)
    iload_ch = parse_channel(cfg.get("iload_channel", 3))
    nominal_mv = float(cfg.get("vout_nominal_mv", 1800))
    vin_v = float(cfg.get("vin_v", 3.8))
    settle_s = float(cfg.get("settle_time_s", 0.01))
    avg_cnt = int(cfg.get("average_cnt", 1))
    knee_ma = float(cfg.get("iload_knee_ma", 0) or 0)
    vout_guard_mv = nominal_mv * (1.0 - _LOAD_REG_VOUT_DROP_RATIO)

    points = linspace(i_start, i_end, i_step)
    rows: list[list[float]] = []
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
            v = nominal_mv - il * 0.02  # 轻微跌落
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
        ctx.log_fn(f"[{item_key}] Iload={il}mA -> Vout={v:.4f} mV")
    if not ctx.is_mock:
        teardown_load(ctx, iload_ch)

    csv_path = os.path.join(ctx.out_dir, f"{item_key}.csv")
    write_csv(csv_path, ["Iload (mA)", "Vout (mV)"], rows)
    valid_rows = [r for r in rows if isinstance(r[1], (int, float)) and math.isfinite(r[1])]
    s = load_reg_summary(valid_rows, knee_ma)
    drop_mv = s["vout_drop_mv"]
    span_a = abs(i_end - i_start) / 1000.0
    load_reg_mv_per_a = (round(drop_mv / span_a, 4)
                         if isinstance(drop_mv, (int, float)) and span_a > 1e-9 else "")
    measured = {"points": len(rows), "knee_ma": s["knee_ma"],
                "vout_drop_mv": drop_mv,
                "load_reg_mv_per_a": load_reg_mv_per_a,
                "load_reg_pct": s["load_reg_pct"],
                "vout_drop_linear_mv": s["vout_drop_linear_mv"],
                "load_reg_linear_pct": s["load_reg_linear_pct"]}
    return ItemResult(item_key=item_key, name="Load Regulation", unit="mV",
                      passed=False if guard_tripped else None,
                      notes=(f"Vout 跌落超过 V0 的 {_LOAD_REG_VOUT_DROP_RATIO:.0%}，"
                             f"提前终止扫描") if guard_tripped else None,
                      measured=measured, raw_csv_path=csv_path)


def line_reg(ctx: ItemContext) -> ItemResult:
    """线性调整率（Vin 3.2~4.2V 扫描）。"""
    item_key = "single_ldo_line_reg"
    cfg = ctx.config
    vin_start = float(cfg.get("vin_start_v", 3.2))
    vin_end = float(cfg.get("vin_end_v", 4.2))
    vin_step = float(cfg.get("vin_step_v", 0.2))
    vbat_ch = vbat_channel(cfg, 2)
    iload_ch = parse_channel(cfg.get("iload_channel", 3))
    nominal_mv = float(cfg.get("vout_nominal_mv", 1800))
    settle_s = float(cfg.get("settle_time_s", 0.01))
    avg_cnt = int(cfg.get("average_cnt", 1))

    points = linspace(vin_start, vin_end, vin_step)
    rows: list[list[float]] = []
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
            v = nominal_mv + (vin - 3.7) * 0.5  # 微弱跟随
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
        ctx.log_fn(f"[{item_key}] Vin={vin}V -> Vout={v:.4f} mV")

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
      2. 使能被测 LDO（写 ENABLE 双寄存器 on），记 Vin/Vout 两通道电流；
      3. 关断被测 LDO（写 ENABLE 双寄存器 off），再记 Vin/Vout 两通道电流；
      4. ΔI_vin、ΔI_vout 分列显示，并注明 Vin/Vout 电压值（设定值）。
    未配 ENABLE 寄存器时退化为直接测 Vin 电流。
    """
    from core.module_test.mode_manager import iq_diff_measure, parse_enable_regs

    item_key = "single_ldo_quiescent"
    cfg = ctx.config
    vbat_ch = vbat_channel(cfg, 1)
    # 外供源专用 force_channel（旧配置无此键回落 vout_channel）
    vout_src_ch = parse_channel(cfg.get("force_channel",
                                        cfg.get("vout_channel", 2)))
    vin_v = float(cfg.get("vin_v", 3.8))
    vout_nom = float(cfg.get("vout_nominal_mv", 1800)) / 1000.0
    vout_offset = float(cfg.get("iq_vout_offset_mv", 20.0)) / 1000.0
    settle_s = float(cfg.get("settle_time_s", 0.01))
    avg_cnt = int(cfg.get("average_cnt", 1))
    en_regs = parse_enable_regs(cfg)

    if not ctx.is_mock:
        setup_source_channel(ctx, vbat_ch, vin_v, current_limit=vin_current_limit_a(cfg))

    header = ["Vin (V)", "Vout (V)", "dIvin (uA)", "dIvout (uA)"]
    if en_regs is None:
        ctx.log_fn(f"[{item_key}] 未配置 ENABLE 寄存器，退化为直接测 Vin 电流")
        if ctx.is_mock:
            ivin = mock_jitter(80.0, 0.05)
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
                            mock_base_ua=80.0)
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
    return run_load_capability_ripple(ctx, "single_ldo_ripple", "Load Capability&Ripple",
                                      mock_vpp_base=2.5, mock_rms_base=0.4)


def psrr(ctx: ItemContext) -> ItemResult:
    """电源抑制比（依赖示波器）。"""
    item_key = "single_ldo_psrr"
    if ctx.scope is None:
        return _skipped(item_key, "PSRR", "未连接示波器，跳过")
    if not ctx.is_mock:
        return _skipped(item_key, "PSRR", "真机 PSRR 测量未实现，跳过")
    freqs = ctx.config.get("psrr_freqs", ["1kHz", "10kHz", "100kHz"])
    rows: list[list] = []
    for i, f in enumerate(freqs):
        if ctx.stop_flag_fn():
            break
        db = mock_jitter(60.0, 0.03)
        rows.append([f, round(db, 3)])
        ctx.progress_fn(int((i + 1) / len(freqs) * 100), f"PSRR {f}")
    csv_path = os.path.join(ctx.out_dir, f"{item_key}.csv")
    write_csv(csv_path, ["Freq", "PSRR (dB)"], rows)
    return ItemResult(item_key=item_key, name="PSRR", unit="dB",
                      passed=None, measured={"rows": rows}, raw_csv_path=csv_path)


def load_transient(ctx: ItemContext) -> ItemResult:
    """负载瞬态响应（依赖示波器，逻辑见 _common.run_load_transient）。"""
    return run_load_transient(ctx, "single_ldo_load_transient", "Load Transient Response",
                              mock_over_mv=30.0, mock_under_mv=25.0)


def _dropout_step_load(ctx: ItemContext, iload_ma: float) -> ItemResult:
    """方式一：逐步降压测试的单负载流程。"""
    item_key = "single_ldo_dropout"
    cfg = ctx.config
    nominal_mv = float(cfg.get("vout_nominal_mv", 1800))
    # Drop Vin 走 DUT Config 的独立 Vin 通道（非 Vbat 主供电通道）
    vin_ch = parse_channel(cfg.get("vin_channel", 2))
    iload_ch = parse_channel(cfg.get("iload_channel", 3))
    vin_hi = float(cfg.get("dropout_vin_hi_v", nominal_mv / 1000.0 + 1.0))
    vin_lo = float(cfg.get("dropout_vin_lo_v", nominal_mv / 1000.0))
    vin_step = float(cfg.get("dropout_vin_step_v", 0.02))
    auto_optimal = bool(cfg.get("dropout_auto_optimal", False))
    fine_step_v = 0.001
    tol = float(cfg.get("vout_tol", 0.02))
    settle_s = float(cfg.get("settle_time_s", 0.01))
    avg_cnt = int(cfg.get("average_cnt", 1))

    rows: list[list] = []
    trigger_vin_v: float | None = None
    trigger_vout_mv: float | None = None
    last_vin_v: float | None = None
    last_vout_mv: float | None = None
    scan_count = 0
    fine_scan_count = 0
    fine_mode = False
    fine_floor_v: float | None = None
    coarse_trigger: tuple[float, float, float] | None = None
    refined_result = False
    aborted = False
    ok_at_min_vin = False
    ctx.log_fn(
        f"[{item_key}] 步骤1/4 配置：Vin CH{vin_ch}=PS2Q，Iload CH{iload_ch}="
        f"{iload_ma:g}mA；Vin {vin_hi:.3f}→{vin_lo:.3f}V，步进 {vin_step:.3f}V；"
        f"Vout 容差 {tol:.2%}，稳定时间 {settle_s:.3f}s，平均次数 {avg_cnt}；"
        f"自动最优点 {'开启（回退一个 Vin 步进后按 1mV 精扫）' if auto_optimal else '关闭'}")
    if ctx.is_mock:
        v0_mv = mock_jitter(nominal_mv, 0.01)
        mock_dropout_mv = mock_jitter(180.0, 0.05)
    else:
        setup_source_channel(ctx, vin_ch, vin_hi, current_limit=vin_current_limit_a(cfg))
        setup_vout_meter(ctx)
        setup_load_channel(ctx, iload_ch, initial_current_a=iload_ma / 1000.0)
        settle(ctx, max(settle_s * 4, 0.2))
        # 在 Vin 上限、加载稳定后实测一次 Vout 作为基准 V0
        v0_mv = measure_vout(ctx, count=avg_cnt, settle_s=settle_s,
                             default=float("nan")) * 1000.0

    threshold_mv = v0_mv * (1.0 - tol)
    rows.append([
        "1. 配置", iload_ma, round(vin_hi, 6), "", "", "", "", "",
        f"方式1：逐步降压测试；Vin CH{vin_ch}=PS2Q；Iload CH{iload_ch}={iload_ma:g}mA；"
        f"Vin {vin_hi:.3f}→{vin_lo:.3f}V，步进 {vin_step:.3f}V；"
        f"容差 {tol:.2%}，稳定 {settle_s:.3f}s，平均 {avg_cnt} 次；"
        f"自动最优点 {'开启（1mV 精扫）' if auto_optimal else '关闭'}",
    ])
    rows.append([
        "2. 基准", iload_ma, round(vin_hi, 6), "", round(v0_mv, 3),
        round(threshold_mv, 3), round(vin_hi * 1000.0 - v0_mv, 3), "",
        f"V0={v0_mv:.3f}mV；Threshold=V0×(1-{tol:.2%})={threshold_mv:.3f}mV",
    ])
    ctx.log_fn(
        f"[{item_key}] 步骤2/4 基准：V0={v0_mv:.3f}mV @ Vin={vin_hi:.3f}V；"
        f"Threshold=V0×(1-{tol:.2%})={threshold_mv:.3f}mV")

    # dropout_mv: None=未触发或中止; >0=实测压差
    dropout_mv: float | None = None
    vin = vin_hi
    while vin >= vin_lo - 1e-9:
        if ctx.stop_flag_fn():
            aborted = True
            break
        scan_count += 1
        if fine_mode:
            fine_scan_count += 1
        phase = "精扫" if fine_mode else "扫描"
        phase_count = fine_scan_count if fine_mode else scan_count
        if not ctx.is_mock:
            try:
                ctx.n6705c.set_voltage(vin_ch, vin)
            except Exception:  # noqa: BLE001
                logger.error("set Vin failed", exc_info=True)
            settle(ctx, settle_s)
        if ctx.is_mock:
            v = mock_jitter(min(v0_mv, vin * 1000.0 - mock_dropout_mv), 0.0005)
        else:
            v = measure_vout(ctx, count=avg_cnt, settle_s=settle_s,
                             default=float("nan")) * 1000.0
        last_vin_v, last_vout_mv = vin, v
        diff_mv = vin * 1000.0 - v
        triggered = v < threshold_mv
        at_min = vin <= vin_lo + 1e-9
        decision = ("Vout<Threshold，触发 Dropout" if triggered else
                    "Vout≥Threshold，继续以 1mV 降低 Vin" if fine_mode else
                    "Vout≥Threshold，稳压正常（已达 Vin 下限）" if at_min else
                    "Vout≥Threshold，继续降低 Vin")
        rows.append([f"3. {phase} {phase_count}", iload_ma, round(vin, 6), "",
                     round(v, 3), round(threshold_mv, 3), round(diff_mv, 3),
                     "", decision])
        ctx.log_fn(
            f"[{item_key}] 步骤3/4 {phase}#{phase_count}：Vin={vin:.3f}V，"
            f"Vout={v:.3f}mV，Threshold={threshold_mv:.3f}mV，"
            f"Vin-Vout={diff_mv:.3f}mV；{decision}")
        if triggered:
            measured_dropout_mv = round(
                max(round(vin * 1000.0, 3) - round(v, 3), 0.0), 3)
            if auto_optimal and not fine_mode and vin_step > fine_step_v + 1e-9:
                coarse_trigger = (vin, round(v, 3), measured_dropout_mv)
                fine_floor_v = vin
                fine_start_v = round(min(vin_hi, vin + vin_step), 6)
                if fine_start_v > vin + 1e-9:
                    fine_mode = True
                    vin = fine_start_v
                    ctx.log_fn(
                        f"[{item_key}] 粗扫触发 Dropout，回退一个用户步进至 "
                        f"Vin={fine_start_v:.3f}V，开始按 1mV 精扫")
                    continue
            refined_result = fine_mode
            trigger_vin_v = vin
            trigger_vout_mv = round(v, 3)
            dropout_mv = measured_dropout_mv
            break
        if fine_mode and fine_floor_v is not None and vin <= fine_floor_v + 1e-9:
            if coarse_trigger is not None:
                trigger_vin_v, trigger_vout_mv, dropout_mv = coarse_trigger
            ctx.log_fn(f"[{item_key}] 精扫未复现阈值触发，保留粗扫触发结果")
            break
        if at_min and not fine_mode:
            ok_at_min_vin = True
        current_step_v = fine_step_v if fine_mode else vin_step
        next_vin_v = round(vin - current_step_v, 6)
        if fine_mode and fine_floor_v is not None:
            next_vin_v = max(fine_floor_v, next_vin_v)
        vin = next_vin_v

    if not ctx.is_mock:
        teardown_load(ctx, iload_ch)
        # 独立 Vin 通道仅服务本项输入扫描（非 DUT 主供电），收尾主动关断输出
        teardown_vin(ctx, vin_ch)

    if trigger_vin_v is not None and trigger_vout_mv is not None and dropout_mv is not None:
        trigger_vin_mv = round(trigger_vin_v * 1000.0, 3)
        calc_text = (f"Dropout=Vin-Vout={trigger_vin_mv:.3f}-{trigger_vout_mv:.3f}"
                     f"={dropout_mv:.3f}mV")
        rows.append(["4. 计算", iload_ma, round(trigger_vin_v, 6), "",
                     trigger_vout_mv, round(threshold_mv, 3), dropout_mv,
                     "", calc_text])
        note = (f"Dropout={dropout_mv:.3f}mV @ Iload={iload_ma:g}mA；{calc_text}；"
                f"触发条件：Vout={trigger_vout_mv:.3f}mV < "
                f"V0×(1-{tol:.2%})={threshold_mv:.3f}mV")
        if refined_result:
            note += "；自动最优点：粗扫后回退一个 Vin 步进，按 1mV 精扫确定"
    elif ok_at_min_vin:
        calc_text = (f"最低 Vin={vin_lo:.3f}V 时 Vout={last_vout_mv:.3f}mV ≥ "
                     f"Threshold={threshold_mv:.3f}mV，未触发，Dropout 不计算")
        rows.append(["4. 计算", iload_ma, round(vin_lo, 6), "",
                     round(last_vout_mv, 3), round(threshold_mv, 3), "",
                     "", calc_text])
        note = f"在最低 Vin={vin_lo:.3f}V 下仍正常输出（Iload={iload_ma:g}mA）；{calc_text}"
    else:
        calc_text = "扫描中止，未计算 Dropout" if aborted else "无有效扫描点，未计算 Dropout"
        rows.append(["4. 计算", iload_ma,
                     round(last_vin_v, 6) if last_vin_v is not None else "", "",
                     round(last_vout_mv, 3) if last_vout_mv is not None else "",
                     round(threshold_mv, 3), "", "", calc_text])
        note = "未判定（中止）" if aborted else "未判定（无有效扫描点）"

    dropout_value = round(dropout_mv, 3) if dropout_mv is not None else ""
    ctx.log_fn(f"[{item_key}] 步骤4/4 Iload={iload_ma:g}mA，V0={v0_mv:.3f}mV；{note}")
    return ItemResult(item_key=item_key, name="Dropout Voltage", unit="mV",
                      passed=None, measured={"dropout_mv": dropout_value,
                                             "ok_at_min_vin": ok_at_min_vin,
                                             "aborted": aborted,
                                             "vin_lo_v": vin_lo,
                                             "v0_mv": round(v0_mv, 3),
                                             "threshold_mv": round(threshold_mv, 3),
                                             "dropout_vin_v": (round(trigger_vin_v, 6)
                                                               if trigger_vin_v is not None else None),
                                             "dropout_vout_mv": trigger_vout_mv,
                                             "scan_points": scan_count,
                                             "iload_ma": iload_ma,
                                             "vout_nominal_mv": nominal_mv,
                                             "_rows": rows},
                      notes=note)


def _dropout_direct_load(ctx: ItemContext, iload_ma: float) -> ItemResult:
    """方式二：四线 Sense 下检测 Vout 跌出容差，直接以实测值计算压差。"""
    item_key = "single_ldo_dropout"
    cfg = ctx.config
    nominal_mv = float(cfg.get("vout_nominal_mv", 1800))
    vin_ch = parse_channel(cfg.get("vin_channel", 2))
    iload_ch = parse_channel(cfg.get("iload_channel", 3))
    vin_hi = float(cfg.get("dropout_vin_hi_v", nominal_mv / 1000.0 + 1.0))
    vin_lo = float(cfg.get("dropout_vin_lo_v", nominal_mv / 1000.0))
    vin_step = float(cfg.get("dropout_vin_step_v", 0.02))
    tol = float(cfg.get("vout_tol", 0.02))
    settle_s = float(cfg.get("settle_time_s", 0.01))
    avg_cnt = int(cfg.get("average_cnt", 1))
    rows: list[list] = []
    ctx.log_fn(
        f"[{item_key}] 方式二提醒：请在 Vin CH{vin_ch} 使用四线 Sense 接线；"
        "本项将通道设置为 4 Wire，并以实测 Vin/Vout/Iload 计算 Dropout")

    if ctx.is_mock:
        v0_mv = mock_jitter(nominal_mv, 0.01)
        mock_dropout_mv = mock_jitter(180.0, 0.05)
        base_vin_v = vin_hi
        base_iload_ma = iload_ma
    else:
        setup_source_channel(ctx, vin_ch, vin_hi, current_limit=vin_current_limit_a(cfg))
        try:
            ctx.n6705c.set_sense_mode(vin_ch, "4 Wire")
        except Exception:  # noqa: BLE001 - 四线是方式二成立前提，失败不得继续出数
            teardown_load(ctx, iload_ch)
            teardown_vin(ctx, vin_ch)
            logger.error("set Vin four-wire sense failed", exc_info=True)
            raise
        setup_vout_meter(ctx)
        setup_load_channel(ctx, iload_ch, initial_current_a=iload_ma / 1000.0)
        settle(ctx, max(settle_s * 4, 0.2))
        v0_mv = measure_vout(ctx, count=avg_cnt, settle_s=settle_s,
                             default=float("nan")) * 1000.0
        base_vin_v = measure_avg(ctx, "measure_voltage", vin_ch, count=avg_cnt,
                                 settle_s=settle_s, default=float("nan"))
        base_iload_ma = abs(measure_avg(
            ctx, "measure_current", iload_ch, count=avg_cnt,
            settle_s=settle_s, default=float("nan"))) * 1000.0

    threshold_mv = v0_mv * (1.0 - tol)
    tolerance_mv = v0_mv - threshold_mv
    rows.append([
        "1. 配置", iload_ma, round(vin_hi, 6), "", "", "", "", "",
        f"方式2：直接压差测试（需四线）；Vin CH{vin_ch}=PS2Q，Sense=4 Wire；"
        f"Iload CH{iload_ch}={iload_ma:g}mA；Vin {vin_hi:.3f}→{vin_lo:.3f}V，"
        f"步进 {vin_step:.3f}V；容差 {tol:.2%}（{tolerance_mv:.3f}mV），"
        f"稳定 {settle_s:.3f}s，平均 {avg_cnt} 次",
    ])
    rows.append([
        "2. 基准", iload_ma, round(vin_hi, 6), round(base_vin_v, 6),
        round(v0_mv, 3), round(threshold_mv, 3),
        round(base_vin_v * 1000.0 - v0_mv, 3), round(base_iload_ma, 3),
        f"V0={v0_mv:.3f}mV @ 实测 Vin={base_vin_v:.6f}V；"
        f"Threshold=V0×(1-{tol:.2%})={threshold_mv:.3f}mV；"
        "方式二仅在 Vout<Threshold 时记录实测值",
    ])
    ctx.log_fn(
        f"[{item_key}] 步骤2/4 基准：Iload={iload_ma:g}mA，V0={v0_mv:.3f}mV，"
        f"Threshold={threshold_mv:.3f}mV（容差 {tolerance_mv:.3f}mV），"
        f"实测 Vin={base_vin_v:.6f}V")

    dropout_mv: float | None = None
    trigger_vin_set_v: float | None = None
    trigger_vin_v: float | None = None
    trigger_vout_mv: float | None = None
    trigger_iload_ma: float | None = None
    last_vin_v: float | None = None
    last_vout_mv: float | None = None
    scan_count = 0
    aborted = False
    ok_at_min_vin = False
    vin = round(vin_hi - vin_step, 6)
    while vin >= vin_lo - 1e-9:
        if ctx.stop_flag_fn():
            aborted = True
            break
        scan_count += 1
        if not ctx.is_mock:
            try:
                ctx.n6705c.set_voltage(vin_ch, vin)
            except Exception:  # noqa: BLE001
                logger.error("set Vin failed", exc_info=True)
            settle(ctx, settle_s)
            measured_vin_v = measure_avg(ctx, "measure_voltage", vin_ch,
                                         count=avg_cnt, settle_s=settle_s, default=float("nan"))
        else:
            measured_vin_v = vin
        if ctx.is_mock:
            v = min(v0_mv, vin * 1000.0 - mock_dropout_mv)
            measured_iload_ma = iload_ma
        else:
            v = measure_vout(ctx, count=avg_cnt, settle_s=settle_s,
                             default=float("nan")) * 1000.0
            measured_iload_ma = abs(measure_avg(
                ctx, "measure_current", iload_ch, count=avg_cnt,
                settle_s=settle_s, default=float("nan"))) * 1000.0
        last_vin_v, last_vout_mv = measured_vin_v, v
        diff_mv = measured_vin_v * 1000.0 - v
        triggered = v < threshold_mv
        at_min = vin <= vin_lo + 1e-9
        decision = ("Vout<Threshold，输出跌出容差，记录实测 Vin/Vout/Iload" if triggered else
                    "Vout≥Threshold，仍在容差内（已达 Vin 下限）" if at_min else
                    "Vout≥Threshold，仍在容差内，继续降低 Vin")
        rows.append([
            f"3. 扫描 {scan_count}", iload_ma, round(vin, 6),
            round(measured_vin_v, 6), round(v, 3), round(threshold_mv, 3),
            round(diff_mv, 3), round(measured_iload_ma, 3), decision,
        ])
        ctx.log_fn(
            f"[{item_key}] 步骤3/4 扫描#{scan_count}：Vin Set={vin:.3f}V，"
            f"实测 Vin={measured_vin_v:.6f}V，Vout={v:.3f}mV，"
            f"Iload={measured_iload_ma:.3f}mA，Vin-Vout={diff_mv:.3f}mV；{decision}")
        if triggered:
            trigger_vin_set_v = vin
            trigger_vin_v = round(measured_vin_v, 6)
            trigger_vout_mv = round(v, 3)
            trigger_iload_ma = round(measured_iload_ma, 3)
            dropout_mv = round(max(
                round(measured_vin_v * 1000.0, 3) - round(v, 3), 0.0), 3)
            break
        if at_min:
            ok_at_min_vin = True
        vin = round(vin - vin_step, 6)

    if not ctx.is_mock:
        teardown_load(ctx, iload_ch)
        teardown_vin(ctx, vin_ch)

    if trigger_vin_v is not None and trigger_vout_mv is not None and dropout_mv is not None:
        trigger_vin_mv = round(trigger_vin_v * 1000.0, 3)
        calc_text = (f"Dropout=实测 Vin-Vout={trigger_vin_mv:.3f}-{trigger_vout_mv:.3f}"
                     f"={dropout_mv:.3f}mV")
        rows.append([
            "4. 计算", iload_ma, round(trigger_vin_set_v, 6), trigger_vin_v,
            trigger_vout_mv, round(threshold_mv, 3), dropout_mv,
            trigger_iload_ma, calc_text,
        ])
        note = (f"方式2 Dropout={dropout_mv:.3f}mV @ Iload={iload_ma:g}mA"
                f"（实测 {trigger_iload_ma:.3f}mA）；{calc_text}；"
                f"触发条件：Vout={trigger_vout_mv:.3f}mV < "
                f"Threshold={threshold_mv:.3f}mV（V0={v0_mv:.3f}mV，"
                f"容差={tolerance_mv:.3f}mV）；四线 Sense")
    elif ok_at_min_vin:
        calc_text = (f"最低 Vin={vin_lo:.3f}V 时 Vout={last_vout_mv:.3f}mV ≥ "
                     f"Threshold={threshold_mv:.3f}mV，仍在容差内，Dropout 不计算")
        rows.append(["4. 计算", iload_ma, round(vin_lo, 6),
                     round(last_vin_v, 6), round(last_vout_mv, 3),
                     round(threshold_mv, 3), "", "", calc_text])
        note = f"方式2 在最低 Vin={vin_lo:.3f}V 下仍未跌出容差（Iload={iload_ma:g}mA）"
    else:
        calc_text = "扫描中止，未计算 Dropout" if aborted else "无有效扫描点，未计算 Dropout"
        rows.append(["4. 计算", iload_ma, "",
                     round(last_vin_v, 6) if last_vin_v is not None else "",
                     round(last_vout_mv, 3) if last_vout_mv is not None else "",
                     "", "", "", calc_text])
        note = "未判定（中止）" if aborted else "未判定（无有效扫描点）"

    dropout_value = round(dropout_mv, 3) if dropout_mv is not None else ""
    ctx.log_fn(f"[{item_key}] 步骤4/4 Iload={iload_ma:g}mA，V0={v0_mv:.3f}mV；{note}")
    return ItemResult(item_key=item_key, name="Dropout Voltage", unit="mV",
                      passed=None, measured={"dropout_mv": dropout_value,
                                             "ok_at_min_vin": ok_at_min_vin,
                                             "aborted": aborted,
                                             "vin_lo_v": vin_lo,
                                             "v0_mv": round(v0_mv, 3),
                                             "threshold_mv": round(threshold_mv, 3),
                                             "dropout_vin_v": trigger_vin_v,
                                             "dropout_vout_mv": trigger_vout_mv,
                                             "iload_measured_ma": trigger_iload_ma,
                                             "sense_mode": "4 Wire",
                                             "scan_points": scan_count,
                                             "iload_ma": iload_ma,
                                             "vout_nominal_mv": nominal_mv,
                                             "_rows": rows},
                      notes=note)


def _dropout_load_list(raw) -> list[float]:
    values = raw if isinstance(raw, (list, tuple)) else str(raw).replace("，", ",").split(",")
    loads: list[float] = []
    for value in values:
        text = str(value).strip()
        if not text:
            continue
        current = float(text)
        if not 0.0 < current <= 100000.0:
            raise ValueError("压差负载必须在 0~100000mA 之间，且不能为 0mA")
        loads.append(current)
    if not loads:
        raise ValueError("请至少设置一个压差负载，多个负载用逗号分隔，如 100, 300, 500")
    return loads


def dropout(ctx: ItemContext) -> ItemResult:
    """按所选方式对负载列表逐一执行 Dropout 测试，并汇总 CSV 与结果。"""
    item_key = "single_ldo_dropout"
    cfg = ctx.config
    method = str(cfg.get("dropout_method", "step"))
    if method not in ("step", "direct"):
        raise ValueError(f"未知 Dropout 测试方式：{method}")
    loads = _dropout_load_list(cfg.get("dropout_iload_ma", "100"))
    nominal_mv = float(cfg.get("vout_nominal_mv", 1800))
    vin_hi = float(cfg.get("dropout_vin_hi_v", nominal_mv / 1000.0 + 1.0))
    vin_lo = float(cfg.get("dropout_vin_lo_v", nominal_mv / 1000.0))
    vin_step = float(cfg.get("dropout_vin_step_v", 0.02))
    if not all(math.isfinite(v) for v in (vin_hi, vin_lo, vin_step)):
        raise ValueError("Dropout Vin Start/End/Step 必须为有限数值")
    if vin_step <= 0:
        raise ValueError("Dropout Vin Step 必须大于 0")
    if vin_hi < vin_lo:
        raise ValueError("Dropout Vin Start 必须大于或等于 End")
    rows: list[list] = []
    load_results: list[dict] = []
    notes: list[str] = []
    method_name = "方式1：逐步降压测试" if method == "step" else "方式2：直接压差测试"
    ctx.log_fn(f"[{item_key}] {method_name}；负载列表："
               + ", ".join(f"{value:g}" for value in loads) + "mA")

    for index, iload_ma in enumerate(loads, 1):
        if load_results and ctx.stop_flag_fn():
            break
        ctx.log_fn(f"[{item_key}] 负载 {index}/{len(loads)}：{iload_ma:g}mA")
        result = (_dropout_step_load(ctx, iload_ma) if method == "step"
                  else _dropout_direct_load(ctx, iload_ma))
        measured = result.measured
        rows.extend(measured.pop("_rows"))
        load_results.append(measured)
        notes.append(result.notes)
        if measured.get("aborted"):
            break

    csv_path = os.path.join(ctx.out_dir, f"{item_key}.csv")
    write_csv(csv_path,
              ["Step", "Iload Set (mA)", "Vin Set (V)", "Vin Measured (V)",
               "Vout (mV)", "Threshold (mV)", "Vin-Vout (mV)",
               "Iload Measured (mA)", "Data / Calculation"], rows)
    summary: dict = {
        "dropout_method": method,
        "dropout_method_name": method_name,
        "load_results": load_results,
        "scan_points": sum(int(item.get("scan_points", 0)) for item in load_results),
        "vout_nominal_mv": float(cfg.get("vout_nominal_mv", 1800)),
    }
    if len(load_results) == 1:
        summary.update(load_results[0])
        summary["load_results"] = load_results
    else:
        summary["dropout_mv"] = [
            item["dropout_mv"] for item in load_results
            if item.get("dropout_mv") != "" and not item.get("aborted")
        ]
        summary["iload_ma"] = [item["iload_ma"] for item in load_results]
        summary["ok_at_min_vin"] = bool(load_results) and all(
            item.get("ok_at_min_vin") for item in load_results)
    note = "；".join(notes) if notes else "未判定（中止）"
    ctx.log_fn(f"[{item_key}] 多负载测试完成：{note}")
    return ItemResult(item_key=item_key, name="Dropout Voltage", unit="mV",
                      passed=None, measured=summary, raw_csv_path=csv_path,
                      notes=note)


def current_limit(ctx: ItemContext) -> ItemResult:
    """输出电流能力 / 限流点（最大负载电流）。

    流程：Vin=PS2Q 源、Vout 电压表、CCLoad 负载从起始电流递增拉载，
    当 Vout 首次跌出容差（低于 nominal*(1-tol)）时记录该电流为限流点，同时追踪峰值电流。
    """
    item_key = "single_ldo_current_limit"
    cfg = ctx.config
    nominal_mv = float(cfg.get("vout_nominal_mv", 1800))
    vbat_ch = vbat_channel(cfg, 2)
    iload_ch = parse_channel(cfg.get("iload_channel", 3))
    vin_v = float(cfg.get("vin_v", 3.8))
    ilim_start = float(cfg.get("ilim_start_ma", 50))
    ilim_end = float(cfg.get("ilim_end_ma", 500))
    ilim_step = float(cfg.get("ilim_step_ma", 20))
    tol = float(cfg.get("vout_tol", 0.02))
    settle_s = float(cfg.get("settle_time_s", 0.01))
    avg_cnt = int(cfg.get("average_cnt", 1))

    points = linspace(ilim_start, ilim_end, ilim_step)
    rows: list[list] = []
    if ctx.is_mock:
        ilim_ma = None
        threshold_mv = nominal_mv * (1.0 - tol)
        for iset in points:
            if ctx.stop_flag_fn():
                break
            # 模拟 300mA 触发限流，之后 Vout 跌落
            v = nominal_mv if iset < 300 else nominal_mv * (300.0 / iset)
            v = mock_jitter(v, 0.003)
            iout = mock_jitter(min(iset, 400.0), 0.02)
            rows.append([round(iset, 3), round(v, 4), round(iout, 4)])
            if v < threshold_mv:
                ilim_ma = iout
                break
        ipk_ma = round(max((r[2] for r in rows), default=0.0), 3) if rows else ""
    else:
        setup_source_channel(ctx, vbat_ch, vin_v, current_limit=1.0)
        setup_vout_meter(ctx)
        setup_load_channel(ctx, iload_ch, initial_current_a=ilim_start / 1000.0)
        threshold_mv = nominal_mv * (1.0 - tol)
        ilim_ma = None
        peak_samples: list[float] = []
        for iset in points:
            if ctx.stop_flag_fn():
                break
            set_load_current(ctx, iload_ch, iset / 1000.0)
            settle(ctx, settle_s)
            v = measure_vout(ctx, count=avg_cnt, settle_s=settle_s) * 1000.0
            iout = abs(measure_avg(ctx, "measure_current", iload_ch,
                                   count=avg_cnt, settle_s=settle_s)) * 1000.0
            if math.isfinite(iout):
                peak_samples.append(iout)
            rows.append([round(iset, 3),
                         round(v, 4) if math.isfinite(v) else "",
                         round(iout, 4) if math.isfinite(iout) else ""])
            ctx.log_fn(f"[{item_key}] Iset={iset:.1f}mA -> Vout={v:.3f}mV, Iout={iout:.3f}mA")
            if not math.isfinite(v) or not math.isfinite(iout):
                break
            if v < threshold_mv:
                ilim_ma = iout
                break
        ipk_ma = round(max(peak_samples), 3) if peak_samples else ""
        teardown_load(ctx, iload_ch)
    csv_path = os.path.join(ctx.out_dir, f"{item_key}.csv")
    write_csv(csv_path, ["Iset (mA)", "Vout (mV)", "Iout (mA)"], rows)
    ctx.log_fn(f"[{item_key}] Current limit={ilim_ma if ilim_ma is not None else 'N/A'} mA")
    return ItemResult(item_key=item_key, name="Current Limit", unit="mA",
                      passed=None, measured={"current_limit_ma": (round(ilim_ma, 3)
                                                                  if ilim_ma is not None else ""),
                                             "peak_current_ma": ipk_ma,
                                             "vout_nominal_mv": nominal_mv},
                      raw_csv_path=csv_path)


def output_noise(ctx: ItemContext) -> ItemResult:
    """输出噪声 FFT 频谱分析（LDO 自身噪声，依赖示波器 MATH FFT 通道）。

    Vin=PS2Q 源上电后，示波器 MATH1 配成对 Vout 输入通道的 FFT 幅度分析
    （中心频率 / 频率范围可在项参数设置），采集稳定后捕获整屏截图作为结果进报告。
    """
    item_key = "single_ldo_output_noise"
    if ctx.scope is None:
        return _skipped(item_key, "Output Noise", "未连接示波器，跳过")
    cfg = ctx.config
    scope_ch = int(cfg.get("scope_vout_channel", 1))
    center_hz = float(cfg.get("noise_center_freq_khz", 50.0)) * 1e3
    span_hz = float(cfg.get("noise_freq_span_khz", 100.0)) * 1e3
    vbat_ch = vbat_channel(cfg, 2)
    vin_v = float(cfg.get("vin_v", 3.8))

    png_path = None
    if ctx.is_mock:
        ctx.log_fn(f"[{item_key}] [MOCK] FFT center={center_hz / 1e3:g}kHz, "
                   f"span={span_hz / 1e3:g}kHz")
    else:
        setup_source_channel(ctx, vbat_ch, vin_v, current_limit=vin_current_limit_a(cfg))
        try:
            ctx.scope.set_channel_display(scope_ch, True)
            # 先做 Auto Ripple 通道配置（时基/档位/偏移），FFT 才有正确输入信号
            ctx.scope.set_AutoRipple_test(scope_ch)
            settle(ctx, 0.5)
            ctx.scope.setup_fft_display(scope_ch, center_hz, span_hz,
                                        offset_db=-80.0, scale_db=20.0)
        except Exception:  # noqa: BLE001 - FFT 配置失败降级为仅截图
            logger.error("scope setup_fft_display failed", exc_info=True)
            ctx.log_fn(f"[{item_key}] [WARN] FFT 通道配置失败，直接截取当前屏幕")
        # FFT 频谱需多次采集积累才能算完整，等待足够长再截图
        settle(ctx, 3.0)
        fft_was_stopped = False
        try:
            # 截图前 stop 定格频谱帧（run 态刷新中会截到过渡帧），截图后恢复采集
            try:
                fft_was_stopped = not ctx.scope.is_acquiring()
            except Exception:  # noqa: BLE001 - 状态查询失败按采集中处理
                fft_was_stopped = False
            if not fft_was_stopped:
                ctx.scope.stop()
                settle(ctx, 0.2)
            png = ctx.scope.capture_screen_png()
            if png:
                shot_dir = os.path.join(ctx.out_dir, "screenshots")
                os.makedirs(shot_dir, exist_ok=True)
                png_path = os.path.join(shot_dir, f"{item_key}_fft.png")
                with open(png_path, "wb") as f:
                    f.write(png)
        except Exception:  # noqa: BLE001 - 截图失败不阻断
            logger.error("scope fft capture failed", exc_info=True)
        finally:
            if not fft_was_stopped:
                try:
                    ctx.scope.run()
                except Exception:  # noqa: BLE001
                    logger.error("scope run after fft capture failed", exc_info=True)
        try:
            ctx.scope.close_fft_display()
        except Exception:  # noqa: BLE001 - 关显示失败不阻断
            logger.error("scope close_fft_display failed", exc_info=True)

    csv_path = os.path.join(ctx.out_dir, f"{item_key}.csv")
    write_csv(csv_path, ["Center (kHz)", "Span (kHz)"],
              [[round(center_hz / 1e3, 3), round(span_hz / 1e3, 3)]])
    ctx.progress_fn(100, "Output Noise")
    ctx.log_fn(f"[{item_key}] FFT center={center_hz / 1e3:g}kHz, span={span_hz / 1e3:g}kHz"
               + (f", screenshot={png_path}" if png_path else ""))
    measured = {"center_freq_khz": round(center_hz / 1e3, 3),
                "freq_span_khz": round(span_hz / 1e3, 3),
                "scope_channel": scope_ch}
    result = ItemResult(item_key=item_key, name="Output Noise", unit="",
                        passed=None, measured=measured, raw_csv_path=csv_path)
    if png_path:
        result.waveform_png = png_path
    return result


def line_transient(ctx: ItemContext) -> ItemResult:
    """输入瞬态响应（Vin 电压脉冲下的恢复能力，逻辑见 _common.run_line_transient）。"""
    return run_line_transient(ctx, "single_ldo_line_transient", "Line Transient Response",
                              mock_over_mv=20.0, mock_under_mv=18.0)


def protection(ctx: ItemContext) -> ItemResult:
    """保护功能（限流 / 短路 / 过温 / 反灌保护）。

    Mock 生成合理数据；真机保护触发与安全边界尚未实现，明确返回跳过。
    """
    item_key = "single_ldo_protection"
    if not ctx.is_mock:
        return _skipped(item_key, "Protection", "真机保护功能测试未实现，跳过")
    checks = ctx.config.get("protection_checks", ["OCP", "SCP", "OTP", "REVERSE"])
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


# 测试项注册表：item_key -> (name, run_fn, needs_scope, default_checked, params)
SINGLE_LDO_ITEMS: dict[str, tuple[str, object, bool, bool, tuple[ParamSpec, ...]]] = {
    "single_ldo_vout_scan": ("Output Voltage Scan", vout_scan, False, False, (
        *reg_scan_params(),
        vin_bias(), settle_time(), average_cnt(),
    )),
    "single_ldo_ripple": ("Load Capability&Ripple", ripple, True, False, (
        *load_sweep(0.0, 200.0, 20.0),
        settle_time(), average_cnt(),
    )),
    "single_ldo_load_reg": ("Load Regulation", load_line_reg, False, False, (
        *load_sweep(1.0, 200.0, 10.0),
        load_knee(), settle_time(), average_cnt(),
    )),
    "single_ldo_line_reg": ("Line Regulation", line_reg, False, False, (
        *vin_sweep(3.2, 4.2, 0.2),
        settle_time(), average_cnt(),
    )),
    "single_ldo_dropout": ("Dropout Voltage", dropout, False, False, (
        ParamSpec("dropout_method", "测试方式", "choice", "step", "", options=(
            ("step", "方式1：逐步降压测试"),
            ("direct", "方式2：直接压差测试（需四线）"),
        )),
        ParamSpec("dropout_iload_ma", "压差负载列表", "text", "100", "mA",
                  hint="多个负载用逗号分隔，如 100, 300, 500"),
        ParamSpec("dropout_vin_hi_v", "Vin 上限", "float", 3.0, "V", maximum=60.0),
        ParamSpec("dropout_vin_lo_v", "Vin 下限", "float", 1.8, "V", maximum=60.0),
        ParamSpec("dropout_vin_step_v", "Vin 步进", "float", 0.02, "V", minimum=0.001, maximum=60.0),
        ParamSpec("dropout_auto_optimal", "自动找到最优点（方式1）", "bool", False, ""),
        vout_tol(), settle_time(), average_cnt(),
    )),
    "single_ldo_current_limit": ("Current Limit", current_limit, False, False, (
        ParamSpec("ilim_start_ma", "限流起始", "float", 50.0, "mA", maximum=100000.0),
        ParamSpec("ilim_end_ma", "限流结束", "float", 500.0, "mA", maximum=100000.0),
        ParamSpec("ilim_step_ma", "限流步进", "float", 20.0, "mA", minimum=0.1, maximum=100000.0),
        vout_tol(), settle_time(), average_cnt(),
    )),
    "single_ldo_quiescent": ("Quiescent Current", quiescent, False, False, (
        average_cnt(1), settle_time(), *quiescent_params(),
    )),
    "single_ldo_psrr": ("PSRR", psrr, True, False, (
        ParamSpec("psrr_freqs", "PSRR 频点", "text", "1kHz, 10kHz, 100kHz", "",
                  hint="逗号分隔"),
    )),
    "single_ldo_output_noise": ("Output Noise", output_noise, True, False, (
        ParamSpec("noise_center_freq_khz", "中心频率", "float", 50.0, "kHz",
                  minimum=0.001, maximum=1e6, decimals=3),
        ParamSpec("noise_freq_span_khz", "频率范围", "float", 100.0, "kHz",
                  minimum=0.01, maximum=1e6, decimals=3),
    )),
    "single_ldo_load_transient": ("Load Transient Response", load_transient, True, False, (
        transient_groups(),
        settle_time(),
    )),
    "single_ldo_line_transient": ("Line Transient Response", line_transient, True, False, (
        line_transient_groups(),
        ParamSpec("transient_vspan_mv", "预期摆幅", "float", 200.0, "mV",
                  minimum=1.0, maximum=10000.0, decimals=1,
                  hint="示波器量程按此设置"),
        settle_time(),
    )),
    "single_ldo_protection": ("Protection", protection, False, False, (
        ParamSpec("protection_checks", "检查项", "text", "OCP, SCP, OTP, REVERSE", "",
                  hint="逗号分隔"),
    )),
}
