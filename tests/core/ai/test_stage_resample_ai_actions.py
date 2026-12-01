# -*- coding: utf-8 -*-
"""Stage Resample AI 动作单测（handler 级，fake deps，无 Qt）。

覆盖 resample_waveform_stages 试算（SI 换算/参数覆盖/stage_log/时间窗/点数保护）
与 apply_stage_resample_params 受控落地（回调委托/降级）。
"""
import numpy as np

from core.ai.actions.handlers.deps import ActionDeps
from core.ai.actions.handlers.query import build_handlers as build_query_handlers
from core.ai.actions.handlers.ui import build_handlers as build_ui_handlers

DT = 20.48e-6


def _fake_data(n=2000):
    y = np.full(n, 5000.0)  # mA
    y[470:479] = 199000.0
    y[1000:1004] = 87000.0
    y += np.random.default_rng(7).normal(0, 300, n)
    return {"CH1 I": {"time": list(np.arange(n) * DT), "values": list(y)},
            "CH1 V": {"time": list(np.arange(n) * DT), "values": [3300.0] * n}}


def _query_handlers(data=None):
    deps = ActionDeps(waveform_full_data_getter=lambda: data if data is not None else _fake_data())
    return build_query_handlers(deps)


def test_default_channel_and_si_unit():
    h = _query_handlers()
    res = h["resample_waveform_stages"]({})
    assert res["ok"] and res["label"] == "CH1 I" and res["unit"] == "A"
    pulse = [s for s in res["stages"] if s["mean"] > 150]
    assert pulse and abs(pulse[0]["mean"] - 199) < 1.0
    assert res["metrics"]["charge_error_pct"] is not None
    assert abs(res["metrics"]["charge_error_pct"]) < 0.1
    assert res["params_used"]["beta"] == 10.0


def test_params_override_changes_segmentation():
    # 小幅台阶（5A→6A）：默认 beta 切开，大 beta 惩罚超过台阶收益则合并
    n = 2000
    y = np.full(n, 5000.0)
    y[1000:] = 6000.0
    y += np.random.default_rng(3).normal(0, 300, n)
    data = {"CH1 I": {"time": list(np.arange(n) * DT), "values": list(y)}}
    h = _query_handlers(data=data)
    base = h["resample_waveform_stages"]({"params": {"abs_tol": 0.5}})
    coarse = h["resample_waveform_stages"](
        {"params": {"abs_tol": 0.5, "beta": 1000.0}})
    assert base["ok"] and coarse["ok"]
    assert base["stage_count"] == 2
    assert coarse["stage_count"] == 1
    assert coarse["params_used"]["beta"] == 1000.0


def test_stage_log_priority():
    h = _query_handlers()
    res = h["resample_waveform_stages"](
        {"stage_log": [470 * DT, 479 * DT], "max_stages_report": 3})
    assert res["ok"] and res["stage_count"] == 3
    assert res["stages"][0]["n"] == 470
    assert res["stages"][1]["n"] == 9


def test_time_window_slice():
    h = _query_handlers()
    res = h["resample_waveform_stages"]({"t0": 0.0, "t1": 600 * DT})
    assert res["ok"] and res["n_points"] == 601


def test_unknown_label_and_no_data():
    h = _query_handlers()
    res = h["resample_waveform_stages"]({"label": "CH9 I"})
    assert not res["ok"] and "CH1 I" in res["available_labels"]
    empty = _query_handlers(data={})
    assert not empty["resample_waveform_stages"]({})["ok"]


def test_point_cap_guard():
    n = 60001
    data = {"CH1 I": {"time": [i * DT for i in range(n)], "values": [5000.0] * n}}
    h = _query_handlers(data=data)
    res = h["resample_waveform_stages"]({})
    assert not res["ok"] and "点数过多" in res["_message"]


def test_apply_params_callback_delegation():
    seen = {}

    def fake_apply(params):
        seen.update(params)
        return {"ok": True, "applied": params, "_message": "done"}

    deps = ActionDeps(stage_resample_apply_callback=fake_apply)
    h = build_ui_handlers(deps)
    res = h["apply_stage_resample_params"]({"params": {"min_size": 4}})
    assert res["ok"] and seen == {"min_size": 4}
    assert not h["apply_stage_resample_params"]({"params": {}})["ok"]
    no_cb = build_ui_handlers(ActionDeps())
    assert not no_cb["apply_stage_resample_params"]({"params": {"beta": 5}})["ok"]


def test_actions_registered_with_risk_levels():
    from core.ai.actions.builder import build_action_system

    registry, _dispatcher = build_action_system(ActionDeps())
    assert registry.has("resample_waveform_stages")
    assert registry.has("apply_stage_resample_params")