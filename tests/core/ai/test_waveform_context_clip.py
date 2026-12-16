# -*- coding: utf-8 -*-
"""波形摘要注入链路回归（2026-12-01「AI 读不到内容」事故）。

事故链：事件感知降采样在事件区保留全密度（244k 点 → 18917 形状点 ≈ 360KB 单行）
→ clip_context_block 遇超预算单行整体中止 → 模型只收到标题+省略标记。
覆盖：①裁剪器跳过超大行保住结构化摘要；②摘要文本形状点封顶；
③真实样本 Temp_Docs/test.dlog（缺则 test.csv）端到端（均缺失时跳过）。
"""
from pathlib import Path

import pytest

from core.ai import context_budget
from core.ai.algorithms import PeltParams, available
from core.ai.config import AISettings
from core.ai.prompt_manager import format_waveform_digest
from core.ai.providers.waveform_provider import (
    build_digest,
    detect_event_ranges,
    detect_event_result,
)


def test_clip_skips_oversized_line_keeps_summary():
    lines = [
        "[波形数据摘要]",
        "分析范围：全程",
        "- 通道 CH1 I（244141 点）：min=-4.5 mA，max=205.1 mA，avg=14.4 mA",
        "  · 尖峰事件（按时间聚簇计 20 处）：事件1[0.0029~0.0045]s 峰值=201.7 mA",
        "[降采样形状点（LTTB，仅供观察趋势，非原始精度）]",
        "- CH1 I: " + ", ".join(["(0.123456,7.89)"] * 30000),
    ]
    clipped = context_budget.clip_context_block("\n".join(lines), 2000)
    assert "[波形数据摘要]" in clipped
    assert "通道 CH1 I" in clipped
    assert "尖峰事件" in clipped
    assert "已省略中段" in clipped
    assert context_budget.estimate_tokens(clipped) <= 2000 + 60


def test_clip_small_text_unchanged():
    text = "[波形数据摘要]\n- 通道 CH1 I：avg=1 mA"
    assert context_budget.clip_context_block(text, 2000) == text


def test_pelt_is_default_event_algorithm():
    params = PeltParams()
    assert AISettings().waveform_event_algo == "pelt"
    assert "pelt" in available("event")
    assert params.lttb_threshold == 3000
    assert params.max_n == 4000
    assert params.max_report == 40


def test_pelt_lttb_events_cover_source_waveform():
    n = 1200
    times = [i * 1e-3 for i in range(n)]
    values = [
        5.0 if i < 300 or i >= 900 else 50.0 if i < 600 else 120.0
        for i in range(n)
    ]
    params = {"lttb_threshold": 300, "max_n": 400, "max_report": 40}
    result = detect_event_result(times, values, algo="pelt", algo_params=params)

    assert result.info["downsampled_points"] == 300
    assert len(result.events) >= 3
    assert result.events[0].i0 == 0
    assert result.events[-1].i1 == n - 1
    assert any(event.extra.get("baseline") for event in result.events)

    all_ranges = detect_event_ranges(times, values, algo="pelt", algo_params=params)
    active_ranges = detect_event_ranges(
        times, values, algo="pelt", algo_params=params, include_baseline=False
    )
    assert all_ranges == [(event.i0, event.i1) for event in result.events]
    assert 0 < len(active_ranges) < len(all_ranges)


def test_pelt_resolves_small_steps_and_isolated_peak_before_pulse_train():
    import numpy as np

    rng = np.random.default_rng(31)
    y = np.repeat([3., 8., 12., 17., 450., 1400., 30.], [12000, 600, 125, 250, 3000, 18000, 64000])
    y += rng.normal(0., 1.5, len(y))
    y[12975:12984] = 20000.
    y[-64000::41] = 600.
    times = (np.arange(len(y)) * 2e-5).tolist()
    ranges = detect_event_ranges(times, y.tolist())
    assert ranges == detect_event_ranges(times, (y * 1e-6).tolist())
    assert [start for start, _ in ranges] == pytest.approx(
        [0, 12000, 12600, 12725, 12975, 12984, 15975, 33975], abs=4,
    )
    assert max(y[ranges[3][0]:ranges[3][1] + 1]) < 30
    assert sum(b - a + 1 for a, b in ranges) == len(y)


@pytest.mark.parametrize("sign", [1, -1])
def test_pelt_preserves_short_gaps_in_pulse_burst(sign):
    values = [0.5] * 96000
    times = [i * 2e-5 for i in range(len(values))]
    for i in range(3):
        start = 40000 + 24 * i
        values[start:start + 16] = [0.5 + sign * (4.5 + i * .5)] * 16
    ranges = detect_event_ranges(times, values)
    assert [a for a, _ in ranges] == [0, 40000, 40016, 40024, 40040, 40048, 40064]
    assert [b - a + 1 for a, b in ranges[1:-1]] == [16, 8, 16, 8, 16]
    capped = detect_event_ranges(times, values, algo_params={"max_report": 5})
    assert capped == [(0, 39999), (40000, 40063), (40064, 95999)]


def test_pelt_digest_retains_end_when_capped():
    values = ([0.] * 200 + [1.] * 200) * 27
    times = [i * 1e-4 for i in range(len(values))]
    digest = build_digest(
        {"A-I1": {"values": values, "time": times}}, event_aware=True,
        algo_params={"max_report": 35}, include_downsampled=False,
    )
    segments = digest.stats[0].segments
    assert len(segments) == 35
    assert segments[-1]["end"] == pytest.approx(times[-1])
    assert sum(s["point_count"] for s in segments) == len(values)


def test_digest_shape_points_capped():
    n = 20000
    data = {"CH1 I": {"time": [i * 1e-3 for i in range(n)], "values": [1.0] * n}}
    digest = build_digest(data)
    # 模拟事件感知降采样产物：形状点远超 base_points
    digest.downsampled["CH1 I"] = {
        "time": data["CH1 I"]["time"], "values": data["CH1 I"]["values"],
    }
    text = format_waveform_digest(digest)
    shape = next(ln for ln in text.splitlines() if ln.startswith("- CH1 I:"))
    assert shape.count("(") <= 1500
    assert "已再压缩至每通道 ≤1500 点" in text
    # 未超限的通道不加压缩注记
    small = build_digest({"CH1 I": {"time": [0.0, 1.0], "values": [1.0, 2.0]}})
    assert "已再压缩" not in format_waveform_digest(small)


_TEMP_DOCS = Path(__file__).resolve().parents[3] / "Temp_Docs"
_DLOG_PATH = _TEMP_DOCS / "test.dlog"
_CSV_PATH = _TEMP_DOCS / "test.csv"


def _build_user_wave_text(wave_text: str, cap: int = 8192) -> str:
    """走真实注入路径：PromptManager.build_messages 的波形裁剪分支。"""
    from core.ai.prompt_manager import BudgetConfig, PromptManager

    pm = PromptManager(enable_log_masking=False)
    messages = pm.build_messages(
        page_key="datalog", history=[], user_text="解读数据",
        budget=BudgetConfig(max_context_block_tokens=cap, waveform_block_tokens=cap),
        waveform_context=wave_text,
    )
    return messages[-1]["content"]


def test_marker_section_survives_shape_budget():
    # Marker 段在形状点之后，裁剪不得把它随形状点一起丢弃
    lines = [
        "[波形数据摘要]",
        "- 通道 CH1 I（100 点）：avg=1 mA",
        "[降采样形状点（LTTB，仅供观察趋势，非原始精度）]",
        "- CH1 I: " + ", ".join(["(0.123456,7.89)"] * 30000),
        "[Marker A→B 区间] A=0.1s, B=0.2s, 时长=0.1s",
        "- 通道 CH1 I（50 点）：avg=2 mA",
    ]
    text = _build_user_wave_text("\n".join(lines), cap=2000)
    assert "通道 CH1 I" in text
    assert "[Marker A→B 区间]" in text
    assert "avg=2 mA" in text


@pytest.mark.skipif(not _DLOG_PATH.is_file() and not _CSV_PATH.is_file(),
                    reason="Temp_Docs/test.dlog|test.csv 为 gitignore 的本机校验样本，缺失时跳过")
def test_real_sample_digest_survives_wave_budget():
    """端到端：真实样本事件感知摘要经 8192-token 波形预算裁剪后，
    通道统计/尖峰事件/事件段落必须仍在（模型可分析的最小字段集）。"""
    from instruments.power.keysight.n6705c_datalog_process import (
        import_csv_file,
        import_dlog_file,
    )

    if _DLOG_PATH.is_file():
        data, _raw = import_dlog_file(str(_DLOG_PATH))
    else:
        data, _cl, _rn, _meta = import_csv_file(str(_CSV_PATH))
    assert data
    label = next(iter(data))
    digest = build_digest(data, event_aware=True)
    text = _build_user_wave_text(format_waveform_digest(digest))
    assert f"通道 {label}" in text
    assert "尖峰事件" in text
    assert "事件感知段落" in text
