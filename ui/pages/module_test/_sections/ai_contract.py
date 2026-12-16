"""ModuleTestAIContract — Module Test 子页 AI 契约（mixin，从 _base_subpage 拆出）。

宿主（``ModuleTestSubPageBase``）须具备：``PAGE_KEY / MODULE_TYPE /
is_test_running / get_test_config / _missing_instruments / _on_start_test /
_on_stop_test / _on_open_report / _on_clear_results / _on_select_all_items /
_last_result / _last_report_path / left_rail.dut_panel /
detail_dock.log_panel / _ui_action_registry``。

为什么这样拆：AI 契约方法（§8.1/§8.2）是稳定的对外接口，与页面装配/
run flow 变化频率不同；独立 mixin 后基类只剩装配与 run flow（<500 行）。
"""
from __future__ import annotations

import math
from typing import Any

from core.ai.page_contract import (
    CAP_APPLY_CONFIG, CAP_GET_CONFIG, CAP_GET_RESULT, CAP_START_TEST, CAP_STOP_TEST,
)
from core.ai.ui_action_registry import UIActionSpec
from core.module_test._common import (
    VOLT_METHOD_N6705C, VOLT_METHOD_SCOPE, validate_selected_items,
)
from core.module_test.judge import JUDGE_METRICS, JUDGE_OPS
from core.module_test.param_spec import ParamSpec
from log_config import get_logger
from ui.widgets.toast import Toast

_logger = get_logger(__name__)


_SINGLE = ("single_ldo", "single_dcdc")


def _params(key, entry):
    specs = {p.key: p for p in entry[4]}
    if key.endswith("_load_reg"):
        specs["use_ripple_sweep"] = ParamSpec("use_ripple_sweep", "", "bool", False)
    return specs


def _metrics(key):
    return {m.key: m.unit for m in JUDGE_METRICS.get(key, ()) if m.key != "dIvout (uA)"}


def _number(value):
    return type(value) in (float, int) and math.isfinite(value)


def _check_param(spec, value, imax, *, allow_off=False):
    if spec.ptype == "groups":
        if not isinstance(value, list) or not value:
            raise ValueError(f"{spec.key} 需要非空分组列表")
        for row in value:
            if not isinstance(row, dict) or set(row) != {p.key for p in spec.columns}:
                raise ValueError(f"{spec.key} 分组字段不完整或未知")
            for column in spec.columns:
                _check_param(column, row[column.key], imax)
        return
    if spec.ptype in ("float", "int"):
        valid = (_number(value) and spec.minimum <= value <= spec.maximum
                 and (type(value) is int if spec.ptype == "int" else round(value, spec.decimals) == value))
        if valid and spec.key in ("i0_ma", "i1_ma", "iload_start_ma", "iload_end_ma"):
            valid = value <= imax and (value > 0 or allow_off)
    elif spec.ptype == "bool":
        valid = isinstance(value, bool)
    elif spec.ptype == "choice":
        valid = value in dict(spec.options)
    else:
        valid = isinstance(value, str) and bool(value.strip())
        if valid and spec.key == "dropout_iload_ma":
            valid = all(0 < float(v) <= imax for v in value.split(","))
    if not valid:
        raise ValueError(f"{spec.key} 类型、精度或范围无效：{value}")


def _check_criteria(key, criteria):
    if (not isinstance(criteria, dict) or set(criteria) - {"enabled", "rules"}
            or not isinstance(criteria.get("enabled", True), bool)
            or not isinstance(criteria.get("rules"), list)):
        raise ValueError(f"{key} 判据格式错误")
    available = _metrics(key)
    for rule in criteria["rules"]:
        if (not isinstance(rule, dict) or set(rule) - {"metric", "op", "v1", "v2"}
                or rule.get("metric") not in available or rule.get("op") not in dict(JUDGE_OPS)
                or not _number(rule.get("v1"))
                or (rule.get("v2") is not None and not _number(rule["v2"]))
                or (rule["op"] == "range" and (rule.get("v2") is None or rule["v2"] < rule["v1"]))):
            raise ValueError(f"{key} 判据无效或指标重复：{rule}")
        available.pop(rule["metric"])


class ModuleTestAIContract:
    """AI 契约方法集（capabilities / get / apply / start / stop / result + UIActionSpec）。"""

    def ai_capabilities(self) -> set[str]:
        return {CAP_GET_CONFIG, CAP_APPLY_CONFIG, CAP_START_TEST, CAP_STOP_TEST, CAP_GET_RESULT}

    def ai_get_config(self) -> dict[str, Any] | None:
        try:
            cfg = self.get_test_config()
            if self.MODULE_TYPE in _SINGLE:
                cfg["item_catalog"] = {
                    key: {"name": entry[0], "scope": entry[2], "standalone": key in self.STANDALONE_ITEMS,
                          "params": {k: p.default for k, p in _params(key, entry).items()},
                          "metrics": _metrics(key)}
                    for key, entry in self.ITEMS_REGISTRY.items()
                }
            cfg["sweep_dimensions"] = ["load_current"]
            # 仅暴露当前勾选项会遍历的维度
            sel = set(cfg.get("selected_items", []))
            if any(k.endswith("_line_reg") for k in sel):
                cfg["sweep_dimensions"].append("vin")
            return cfg
        except Exception:  # noqa: BLE001
            _logger.error("AI 读取 %s 配置失败", self.PAGE_KEY, exc_info=True)
            return None

    def ai_apply_config(self, payload: Any) -> tuple[bool, str]:
        if self.is_test_running:
            return False, "测试运行中，无法修改配置，请先停止测试。"
        if not isinstance(payload, dict):
            return False, "配置草案格式无效（期望 dict）。"
        if self.MODULE_TYPE in _SINGLE:
            return self._apply_single_config(payload)
        dut = self.left_rail.dut_panel
        changed: list[str] = []
        try:
            if "chip_name" in payload:
                dut.chip_name_edit.setText(str(payload["chip_name"]))
                changed.append("chip_name")
            if "chip_version" in payload:
                dut.chip_version_edit.setText(str(payload["chip_version"]))
                changed.append("chip_version")
            if "module_name" in payload:
                dut.module_name_edit.setText(str(payload["module_name"]))
                changed.append("module_name")
            if "operator" in payload:
                dut.operator_edit.setText(str(payload["operator"]))
                changed.append("operator")
            if "vout_nominal_mv" in payload:
                dut.vout_nominal_spin.setValue(int(payload["vout_nominal_mv"]))
                changed.append("vout_nominal_mv")
        except Exception:  # noqa: BLE001
            _logger.error("apply_config 落地失败", exc_info=True)
            return False, "配置落地异常，见日志。"
        Toast.popup(self, f"已应用配置：{', '.join(changed) if changed else '无变更'}",
                    severity="info")
        return True, f"已应用配置：{', '.join(changed) if changed else '无变更'}"

    def _apply_single_config(self, payload: dict) -> tuple[bool, str]:
        dut = self.left_rail.dut_panel
        text_keys = {"chip_name", "chip_version", "module_name", "operator", "test_condition"}
        numeric = {"vout_nominal_mv": dut.vout_nominal_spin, "max_iload_ma": dut.max_iload_spin}
        if self.MODULE_TYPE == "single_ldo":
            numeric["vin_v"] = dut.vin_bias_spin
        unknown = payload.keys() - text_keys - numeric.keys() - {
            "volt_method", "selected_items", "item_overrides", "judge_criteria", "judge_enabled"}
        if unknown or not payload:
            return False, f"空草案或不可写字段：{sorted(unknown)}"
        before = self.get_test_config()
        patch = dict(payload)
        try:
            for key in text_keys & patch.keys():
                if not isinstance(patch[key], str):
                    raise ValueError(f"{key} 必须是文本")
            if "chip_name" in patch:
                patch.setdefault("chip_version", before["chip_version"])
            if ("volt_method" in patch and patch["volt_method"]
                    not in (VOLT_METHOD_N6705C, VOLT_METHOD_SCOPE)):
                raise ValueError("volt_method 仅支持 n6705c 或 scope")
            for key in numeric.keys() & patch.keys():
                value = patch[key]
                if (not _number(value) or not 0 < value <= numeric[key].maximum()
                        or (round(value, numeric[key].decimals()) != value if key == "vin_v"
                            else int(value) != value)):
                    raise ValueError(f"{key} 超出控件范围或精度")
            if not isinstance(patch.get("judge_enabled", True), bool):
                raise ValueError("judge_enabled 必须为布尔值")
            registry = self.ITEMS_REGISTRY
            selected = patch.get("selected_items", before["selected_items"])
            if (not isinstance(selected, list) or any(k not in registry for k in selected)
                    or len(selected) != len(set(selected))):
                raise ValueError("selected_items 必须是本页不重复的测试项列表")
            imax = patch.get("max_iload_ma", before["max_iload_ma"])
            for field in ("item_overrides", "judge_criteria"):
                if field not in patch:
                    continue
                updates = patch[field]
                if not isinstance(updates, dict) or updates.keys() - registry.keys():
                    raise ValueError(f"{field} 必须按本页完整测试项键填写")
                for key, values in updates.items():
                    if field == "judge_criteria":
                        _check_criteria(key, values)
                        continue
                    specs = _params(key, registry[key])
                    if not isinstance(values, dict) or values.keys() - specs.keys():
                        raise ValueError(f"{key} 可用参数：{', '.join(specs)}")
                    for name, value in values.items():
                        _check_param(specs[name], value, imax, allow_off=key.endswith(("_ripple", "_load_reg")))
                patch[field] = {**before[field], **updates}
            candidate = {**before, **patch}
            validate_selected_items(candidate, registry)
            if patch.keys() & {"max_iload_ma", "selected_items", "item_overrides"}:
                for key in selected:
                    values = candidate["item_overrides"].get(key, {})
                    for spec in registry[key][4]:
                        if spec.key in ("iload_start_ma", "iload_end_ma", "transient_groups", "dropout_iload_ma"):
                            _check_param(spec, values.get(spec.key, spec.default), imax,
                                         allow_off=key.endswith(("_ripple", "_load_reg")))
        except (ValueError, TypeError, OverflowError) as exc:
            return False, f"配置未应用：{exc}"
        try:
            self._store.restore(patch)
        except Exception:
            _logger.error("Single 配置回填失败", exc_info=True)
            self._store.restore({k: before[k] for k in patch})
            return False, "配置回填失败，已恢复原配置。"
        return True, f"已应用配置：{', '.join(patch)}"

    def ai_start_test(self) -> tuple[bool, str]:
        if self.is_test_running:
            return False, "测试已在运行中。"
        cfg = self.get_test_config()
        if not cfg.get("selected_items"):
            return False, "未勾选任何测试项，请先勾选。"
        missing = self._missing_instruments(cfg)
        if missing:
            detail = "；".join(missing)
            self.detail_dock.log_panel.append_log(f"[AI] 启动被拒绝：仪器未连接：{detail}")
            return False, f"仪器未连接，无法启动测试：{detail}。"
        self.detail_dock.log_panel.append_log(
            f"[AI] 请求启动 {self.MODULE_TYPE.upper()} 测试，勾选 {len(cfg['selected_items'])} 项。"
        )
        try:
            self._on_start_test()
        except Exception:  # noqa: BLE001
            _logger.error("AI 启动 %s 测试失败", self.PAGE_KEY, exc_info=True)
            return False, "启动测试异常，请查看日志。"
        return (True, "已请求启动测试。") if self.is_test_running else (False, "启动未成功，请查看执行日志。")

    def ai_stop_test(self) -> tuple[bool, str]:
        if not self.is_test_running:
            return False, "当前未在运行测试。"
        self.detail_dock.log_panel.append_log("[AI] 请求停止测试。")
        try:
            self._on_stop_test()
        except Exception:  # noqa: BLE001
            _logger.error("AI 停止 %s 测试失败", self.PAGE_KEY, exc_info=True)
            return False, "停止测试异常，请查看日志。"
        return True, "已发送停止请求。"

    def ai_get_result_summary(self) -> dict[str, Any] | None:
        # 无结果时返回最小摘要（available=False），让 AI 能区分"未跑过"与
        # "不支持"，避免枢纽拿到 None 后无法给用户可读反馈。
        if self._last_result is None:
            return {
                "available": False,
                "running": self.is_test_running,
                "module_type": self.MODULE_TYPE,
            }
        r = self._last_result
        s = dict(r.summary)
        s["available"] = True
        s["running"] = self.is_test_running
        s["module_type"] = r.module_type
        # 元数据：让 AI 给出带上下文的结果解读（芯片 / 操作员 / 温度 / 起止时间）
        s["chip_name"] = r.chip_name
        s["operator"] = r.operator
        s["temperature"] = r.temperature
        s["started_at"] = r.started_at
        s["finished_at"] = r.finished_at
        # 逐项结果：仅凭汇总计数（pass/fail/norec）AI 无法定位失败项与原因，
        # 补 item_key / name / unit / verdict / notes，使结果摘要可被准确解读。
        s["items"] = [
            {
                "item_key": it.item_key,
                "name": it.name,
                "unit": it.unit,
                "passed": "N/A" if it.passed is None else ("PASS" if it.passed else "FAIL"),
                "notes": it.notes,
            }
            for it in r.items
        ]
        return s

    # ------------------------------------------------------------------ UIActionSpec
    def _register_ai_ui_actions(self) -> None:
        if self._ui_action_registry is None:
            return
        self._ui_action_registry.register_many([
            UIActionSpec(
                id=f"{self.PAGE_KEY}.open_report", label="打开报告",
                page_key=self.PAGE_KEY, handler=self._ai_open_report,
                risk="low", confirm=False,
                enabled_when=lambda: self._last_report_path is not None,
                description="打开最近一次 Module Test 的 HTML 报告。",
            ),
            UIActionSpec(
                id=f"{self.PAGE_KEY}.clear_results", label="清空结果",
                page_key=self.PAGE_KEY, handler=self._ai_clear_results,
                risk="low", confirm=False,
            ),
            UIActionSpec(
                id=f"{self.PAGE_KEY}.select_all_items", label="全选测试项",
                page_key=self.PAGE_KEY, handler=self._on_select_all_items,
                risk="low", confirm=False,
            ),
        ])

    def _ai_open_report(self) -> tuple[bool, str]:
        if not self._last_report_path:
            return False, "暂无报告，请先执行测试。"
        self._on_open_report()
        return True, "已打开报告。"

    def _ai_clear_results(self) -> tuple[bool, str]:
        self._on_clear_results()
        return True, "已清空结果。"
