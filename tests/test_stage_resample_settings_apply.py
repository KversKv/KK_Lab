# -*- coding: utf-8 -*-
"""apply_stage_resample_params 设置落地 round-trip（隔离临时配置文件）。"""
from ui.pages.power_analyzer import power_analyzer_settings_dialog as m


def test_apply_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "_settings_path",
                        lambda: str(tmp_path / "datalog_settings.json"))
    res = m.apply_stage_resample_params({"min_size": 4, "abs_tol": 2.5, "bogus": 1})
    assert res["ok"]
    assert res["applied"]["min_size"] == 4
    assert res["applied"]["abs_tol"] == 2.5
    assert "bogus" not in res["applied"]
    # 持久化读回一致
    assert m.stage_resample_params()["min_size"] == 4


def test_apply_rejects_unknown_only_and_clamps(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "_settings_path",
                        lambda: str(tmp_path / "datalog_settings.json"))
    assert not m.apply_stage_resample_params({"nope": 1})["ok"]
    res = m.apply_stage_resample_params({"time_mode": "bad", "min_size": 1})
    assert res["ok"]
    assert res["applied"]["time_mode"] == "next_start"
    assert res["applied"]["min_size"] >= 2