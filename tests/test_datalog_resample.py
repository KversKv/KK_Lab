# -*- coding: utf-8 -*-
"""core/n6705c/datalog_resample 按阶段重采样单元测试（无 Qt）。

算法规格见 docs/plans/datalog_algorithm.md。验收数据文件
datalog_test_1s_20us.txt 不在工作区，无法逐点对照文档第 4 节期望表，
此处用已知构成的合成波形近似验证：均值按检测段索引范围在"无噪声 planting
信号"上取真实均值对比（过渡点计入，与规格一致），边界误差 ≤1 采样。
"""
import numpy as np
import pytest

from core.n6705c.datalog_resample import (
    ResampleConfig,
    config_from_dict,
    read_stage_log,
    resample_stages,
    write_stage_files,
)

pytestmark = pytest.mark.unit

DT = 20.48e-6


def _planted_waveform():
    """已知构成的合成电流波形（A）：基线 + 平台 + 9 点大脉冲 + 短尖峰 + 过渡点。"""
    n = 4000
    y0 = np.full(n, 5.0)
    y0[470:479] = 199.0     # 9 点大脉冲
    y0[479] = 8.5           # 过渡点
    y0[480:490] = 25.6      # 平台
    y0[494:498] = 87.0      # 4 点尖峰
    y0[502:510] = 31.3      # 平台
    y0[2000:2009] = 200.0   # 9 点大脉冲
    y0[2009:3000] = 6.0
    y0[3000:3004] = 120.0   # 4 点尖峰
    y0[3004:] = 5.5
    t = np.arange(n) * DT
    rng = np.random.default_rng(7)
    y = y0 + rng.normal(0, 0.3, n)
    return t, y, y0


def _stage_index_range(stat):
    s = int(round(stat["t_start"] / DT))
    return s, s + stat["n"]


def test_segments_match_planted_levels():
    t, y, y0 = _planted_waveform()
    rows, stats, met = resample_stages(t, y)
    assert met["n_stages"] == len(stats)
    assert rows[0][0] == pytest.approx(t[0])
    covered = 0
    for stat in stats:
        s, e = _stage_index_range(stat)
        assert 0 <= s < e <= len(y0)
        covered += stat["n"]
        # 均值 = 段内全部点（含过渡点）的真实均值，噪声引起的偏差应 < 0.5 A
        assert abs(stat["mean"] - y0[s:e].mean()) < 0.5
        assert stat["min"] <= stat["mean"] <= stat["max"]
    assert covered == len(y0)  # 全程覆盖、无重叠
    # 短尖峰与大脉冲不能丢：存在 9 点 ~199/200 A 与 4 点 ~87/120 A 的段
    big = [s for s in stats if s["n"] <= 10 and s["mean"] > 150]
    spikes = [s for s in stats if s["n"] <= 6 and 60 < s["mean"] < 150]
    assert len(big) >= 2
    assert len(spikes) >= 2
    # 边界时间误差 ≤ 1 采样：大脉冲起点应在 470*dt 附近
    pulse = next(s for s in stats if s["n"] <= 10 and abs(s["mean"] - 199) < 2)
    assert abs(pulse["t_start"] - 470 * DT) <= DT
    assert abs(pulse["t_end"] - 479 * DT) <= 2 * DT


def test_charge_and_rms_metrics():
    t, y, _ = _planted_waveform()
    _, _, met = resample_stages(t, y)
    assert met["charge_error_pct"] is not None
    assert abs(met["charge_error_pct"]) < 0.1
    assert met["rms_error"] < 1.0
    assert met["compression"] > 10
    assert met["dt"] == pytest.approx(DT, rel=1e-3)


def test_stage_log_priority_and_arbitrary_split():
    t, y, y0 = _planted_waveform()
    log = [470 * DT, 479 * DT, 480 * DT, 490 * DT]
    _, stats, _ = resample_stages(t, y, stage_log=log)
    assert [s["n"] for s in stats[:4]] == [470, 9, 1, 10]
    assert abs(stats[1]["mean"] - y0[470:479].mean()) < 0.5
    # 日志可复现波形推不出的划分：尖峰前多含 1 个平台点（规格阶段 4/6 场景）
    _, stats2, _ = resample_stages(t, y, stage_log=[493 * DT, 498 * DT])
    spike = next(s for s in stats2 if abs(s["t_start"] - 493 * DT) < DT / 2)
    assert spike["n"] == 5


def test_pull_pre_spike():
    n = 200
    t = np.arange(n) * DT
    y0 = np.full(n, 30.0)
    y0[100:104] = 120.0
    rng = np.random.default_rng(3)
    y = y0 + rng.normal(0, 0.3, n)
    _, stats_off, _ = resample_stages(t, y)
    spike_off = next(s for s in stats_off if s["mean"] > 60)
    assert spike_off["n"] == 4
    _, stats_on, _ = resample_stages(t, y, pull_pre_spike=True)
    spike_on = next(s for s in stats_on if s["mean"] > 60)
    assert spike_on["n"] == 5
    s, _e = _stage_index_range(spike_on)
    assert s == 99  # 前拉了前段最后 1 个点


def test_step_format_and_time_mode():
    t, y, _ = _planted_waveform()
    rows, stats, _ = resample_stages(t, y, step_format=True)
    assert len(rows) == 2 * len(stats)
    assert rows[0][0] == pytest.approx(t[0])
    _, stats_last, _ = resample_stages(t, y, time_mode="last")
    for st in stats_last:
        s, e = _stage_index_range(st)
        assert st["t_end"] == pytest.approx(t[e - 1])
    _, stats_mid, _ = resample_stages(t, y, time_mode="midpoint")
    for st in stats_mid:
        s, e = _stage_index_range(st)
        nxt = t[e] if e < len(t) else t[-1] + DT
        assert st["t_end"] == pytest.approx((t[e - 1] + nxt) / 2)


def test_baseline_drift_merge_tolerance():
    n = 2000
    t = np.arange(n) * DT
    y = np.linspace(4.0, 7.0, n) + np.random.default_rng(5).normal(0, 0.3, n)
    _, _, met = resample_stages(t, y)
    assert met["n_stages"] == 1  # 默认 abs_tol=3 吸收漂移碎段
    _, _, met2 = resample_stages(t, y, abs_tol=0.05, rel_tol=0.0, beta=2.0)
    assert met2["n_stages"] > 1  # 收紧容差后漂移被切开（参数接口生效）


def test_write_stage_files(tmp_path):
    t, y, _ = _planted_waveform()
    cfg = ResampleConfig()
    rows, stats, _ = resample_stages(t, y, cfg)
    out = str(tmp_path / "stages.txt")
    p1, p2 = write_stage_files(out, rows, stats, "Time_A-I1(s)", "A-I1", cfg)
    assert p1.endswith("stages.txt") and p2.endswith("stages_stats.txt")
    lines = open(p1, encoding="utf-8").read().splitlines()
    assert lines[0] == "Time_A-I1(s)\tA-I1"
    assert len(lines) == len(rows) + 1
    assert len(lines[1].split("\t")) == 2
    slines = open(p2, encoding="utf-8").read().splitlines()
    assert slines[0] == "t_start\tt_end\tn\tmean\tmax\tmin\tstd"
    assert len(slines) == len(stats) + 1


def test_read_stage_log(tmp_path):
    p = tmp_path / "log.txt"
    p.write_text("Time(s)\n# comment\n0.009625\n0.009792,extra\n\n0.010014\n",
                 encoding="utf-8")
    assert read_stage_log(str(p)) == [0.009625, 0.009792, 0.010014]


def test_config_from_dict_ignores_unknown_keys():
    cfg = config_from_dict({"min_size": 4, "diff_k": 6.0, "bogus": 1})
    assert cfg.min_size == 4
    assert cfg.beta == 10.0


def test_empty_and_short_input():
    rows, stats, met = resample_stages([], [])
    assert rows == [] and stats == [] and met["n_stages"] == 0
    t = np.arange(4) * DT
    rows, stats, _ = resample_stages(t, np.array([1.0, 2.0, 3.0, 4.0]))
    assert len(stats) == 1 and stats[0]["n"] == 4  # N < 2*min_size 退化单段