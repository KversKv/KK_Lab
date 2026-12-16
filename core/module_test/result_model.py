"""Module Test 统一结果数据结构（规划 §7.1）。

纯数据 dataclass，禁依赖 Qt；供 runner 产出、report 渲染、UI 展示与 AI 摘要共用。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


def compact_test_condition(text: str, max_length: int = 64) -> str:
    """测试条件摘要：优先按分号分句截断，原始条件仍由 result 完整保存。"""
    normalized = " ".join(str(text).split())
    if len(normalized) <= max_length:
        return normalized
    keep_length = max_length - 1
    compact = ""
    for segment in re.split(r"[;；]+", normalized):
        segment = segment.strip()
        if not segment:
            continue
        candidate = f"{compact}; {segment}" if compact else segment
        if len(candidate) > keep_length:
            break
        compact = candidate
    if not compact:
        compact = normalized[:keep_length].rstrip(" ;；")
    return compact + "…"


@dataclass
class ItemResult:
    """单测试项结果。

    Attributes:
        item_key: 测试项标识（如 ldo_vout_scan / dcdc_efficiency）。
        name: 可读名称。
        unit: 主测量值单位（如 mV / % / dB / mA）。
        passed: 判定结果；True=PASS，False=FAIL，None=仅记录不判定。
        measured: 关键测量值（dict 或 list[dict]，用于报告表格）。
        raw_csv_path: 原始数据 CSV 路径（None 表示未落盘）。
        waveform_png: 波形截图 PNG 路径（None 表示无波形）。
        notes: 备注/异常说明。
        ts: 完成时间戳（ISO 字符串）。
        duration_s: 单项执行耗时（秒，time.monotonic 计时）；
            仅 debug_config.REPORT_ITEM_TIMING 开启时由 runner 填写，其余为 None。
    """

    item_key: str
    name: str
    unit: str = ""
    passed: bool | None = None
    measured: Any = None
    raw_csv_path: str | None = None
    waveform_png: str | None = None
    notes: str = ""
    ts: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    duration_s: float | None = None

    def to_summary(self) -> dict[str, Any]:
        verdict = "N/A" if self.passed is None else ("PASS" if self.passed else "FAIL")
        return {
            "item_key": self.item_key,
            "name": self.name,
            "unit": self.unit,
            "passed": verdict,
            "notes": self.notes,
            "raw_csv_path": self.raw_csv_path,
            "waveform_png": self.waveform_png,
        }


@dataclass
class ModuleTestResult:
    """一次 Module Test 执行的汇总结果。"""

    module_type: str  # "ldo" | "dcdc" | "single_ldo" | "single_dcdc"
    chip_name: str = ""
    module_name: str = ""  # DUT 配置的模块描述（如 LDO1 / DCDC_CORE），供导出用
    test_condition: str = ""  # DUT 配置的测试条件，供报告元信息展示
    operator: str = ""
    temperature: str = ""
    started_at: str = ""
    finished_at: str = ""
    instruments: list[dict[str, Any]] = field(default_factory=list)  # [{name, model, sn}]
    items: list[ItemResult] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)

    def build_summary(self) -> dict[str, Any]:
        passed = sum(1 for it in self.items if it.passed is True)
        failed = sum(1 for it in self.items if it.passed is False)
        norec = sum(1 for it in self.items if it.passed is None)
        overall = "PASS" if failed == 0 and passed > 0 else ("FAIL" if failed > 0 else "N/A")
        self.summary.update({
            "total": len(self.items),
            "pass": passed,
            "fail": failed,
            "norec": norec,
            "overall": overall,
        })
        return self.summary
