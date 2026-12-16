"""P3 重构冒烟：ModuleTestUI 布局 / 契约 / 状态机 / precheck（offscreen）。

    python tests/test_p3_smoke.py
    pytest tests/test_p3_smoke.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from ui.pages.module_test.module_test_ui import ModuleTestUI
from ui.pages.module_test.ldo_test_ui import LDOTestUI
from ui.pages.module_test.dcdc_test_ui import DCDCTestUI
from ui.pages.module_test.single_ldo_test_ui import SingleLDOTestUI
from ui.pages.module_test.single_dcdc_test_ui import SingleDCDCTestUI
from ui.pages.module_test.dialogs.config_manager_dialog import ConfigManagerDialog
from ui.widgets.run_control_bar import RunState

_app = QApplication.instance() or QApplication(sys.argv)


@pytest.fixture(autouse=True)
def _isolate_user_data(tmp_path):
    user_data_dir = lambda *parts: os.path.join(str(tmp_path), *parts)
    with (patch("ui.widgets.config_memory.get_user_data_dir", side_effect=user_data_dir),
          patch("ui.pages.module_test._sections.config_store.get_user_data_dir",
                side_effect=user_data_dir)):
        yield


def _make() -> ModuleTestUI:
    return ModuleTestUI()


def test_top_level_contract_and_switching():
    ui = _make()
    expected = {"ldo": 0, "dcdc": 1, "single_ldo": 2, "single_dcdc": 3}
    titles = {"ldo": "BES LDO", "dcdc": "BES DCDC",
              "single_ldo": "Single LDO", "single_dcdc": "Single DCDC"}
    assert ui.TEST_TAB_MAP == expected
    assert ui.get_current_test() == "ldo"
    assert ui.dcdc_test_ui is None
    assert ui.single_ldo_test_ui is None
    assert ui.single_dcdc_test_ui is None
    for key, title in titles.items():
        ui.set_current_test(key)
        subpage = getattr(ui, ui._SUBPAGE_ATTRS[key])
        assert ui.get_current_test() == key
        assert ui.command_bar.current_module() == key
        assert ui.command_bar._title_label.text() == title
        assert ui.stack.currentWidget() is subpage
        ui.set_current_test(key)
        assert getattr(ui, ui._SUBPAGE_ATTRS[key]) is subpage


def test_subpage_public_api_present():
    sub = _make().ldo_test_ui
    for m in ("get_test_config", "update_test_result", "clear_results",
              "set_system_status", "prompt_config_manager_once",
              "sync_n6705c_from_top", "sync_oscilloscope_from_top",
              "ai_capabilities", "ai_get_config", "ai_apply_config",
              "ai_start_test", "ai_stop_test", "ai_get_result_summary"):
        assert hasattr(sub, m), m


def test_class_attr_differentiation():
    page_classes = (LDOTestUI, DCDCTestUI, SingleLDOTestUI, SingleDCDCTestUI)
    assert [cls.MODULE_TYPE for cls in page_classes] == [
        "ldo", "dcdc", "single_ldo", "single_dcdc"]
    assert [cls.DISPLAY_NAME for cls in page_classes] == [
        "BES LDO", "BES DCDC", "Single LDO", "Single DCDC"]
    assert [cls.PAGE_KEY for cls in page_classes] == [
        "module_test_ldo", "module_test_dcdc",
        "module_test_single_ldo", "module_test_single_dcdc"]
    assert LDOTestUI.STANDALONE_ITEMS == (
        "ldo_psrr", "ldo_protection", "ldo_dropout", "ldo_current_limit")
    assert SingleLDOTestUI.STANDALONE_ITEMS == (
        "single_ldo_psrr", "single_ldo_protection", "single_ldo_dropout",
        "single_ldo_current_limit")
    all_keys = []
    for cls in page_classes:
        assert cls.RUNNER_CLS is not None
        assert cls.ITEMS_REGISTRY
        assert all(key.startswith(cls.MODULE_TYPE + "_") for key in cls.ITEMS_REGISTRY)
        all_keys.extend(cls.ITEMS_REGISTRY)
    assert len(all_keys) == len(set(all_keys))
    assert SingleLDOTestUI.ITEMS_REGISTRY is not LDOTestUI.ITEMS_REGISTRY
    assert SingleDCDCTestUI.ITEMS_REGISTRY is not DCDCTestUI.ITEMS_REGISTRY
    assert SingleLDOTestUI.RUNNER_CLS is not LDOTestUI.RUNNER_CLS
    assert SingleDCDCTestUI.RUNNER_CLS is not DCDCTestUI.RUNNER_CLS
    for bes_cls, single_cls in ((LDOTestUI, SingleLDOTestUI),
                                (DCDCTestUI, SingleDCDCTestUI)):
        for bes_key, single_key in zip(bes_cls.ITEMS_REGISTRY, single_cls.ITEMS_REGISTRY):
            assert single_cls.ITEMS_REGISTRY[single_key][1] is not bes_cls.ITEMS_REGISTRY[bes_key][1]
    keys = list(LDOTestUI.ITEMS_REGISTRY)
    assert keys.index("ldo_ripple") == keys.index("ldo_load_reg") - 1
    single_keys = list(SingleLDOTestUI.ITEMS_REGISTRY)
    assert single_keys.index("single_ldo_ripple") == single_keys.index("single_ldo_load_reg") - 1


def test_get_test_config_keys_and_defaults():
    ui = _make()
    ui.ldo_test_ui._store.restore(
        {"chip_name": "BES1307", "chip_version": "", "vin_v": 4.2,
         "vout_nominal_mv": 1800, "judge_enabled": True})
    cfg = ui.ldo_test_ui.get_test_config()
    expected = {"selected_items", "chip_name", "chip_version", "module_name", "test_condition",
                "operator",
                "temp_test_enabled", "temperature", "temp_soak_s",
                "temp_tolerance_c", "temp_wait_s", "vbat_channel", "vin_channel",
                "vout_channel", "force_channel", "volt_method",
                "iload_channel", "vin_v", "vout_nominal_mv", "max_iload_ma",
                "device_addr", "width_flag",
                "scope_vout_channel", "item_overrides",
                "module_config_enabled", "module_config_yaml", "judge_enabled",
                "judge_criteria"}
    assert set(cfg.keys()) == expected
    assert cfg["chip_version"] == ""
    assert cfg["vin_v"] == 4.2
    assert cfg["vout_nominal_mv"] == 1800
    assert cfg["judge_enabled"] is True
    ui.ldo_test_ui.test_plan.set_judge_enabled(False)
    assert ui.ldo_test_ui.get_test_config()["judge_enabled"] is False
    ui.ldo_test_ui._store.restore({"judge_enabled": True})
    assert ui.ldo_test_ui.test_plan.judge_enabled() is True
    ui.set_current_test("dcdc")  # 懒加载：dcdc 子页首次选中才构建
    assert ui.dcdc_test_ui.get_test_config()["vout_nominal_mv"] == 1200
    assert "vin_v" not in ui.dcdc_test_ui.get_test_config()
    ui.set_current_test("single_ldo")
    single_ldo_cfg = ui.single_ldo_test_ui.get_test_config()
    assert single_ldo_cfg["vout_nominal_mv"] == 1800
    assert single_ldo_cfg["vin_v"] == 3.8
    # Single 页面无 IIC：配置不含 I2C / Module Config 键
    assert "device_addr" not in single_ldo_cfg
    assert "width_flag" not in single_ldo_cfg
    assert "module_config_enabled" not in single_ldo_cfg
    assert "module_config_yaml" not in single_ldo_cfg
    ui.set_current_test("single_dcdc")
    single_dcdc_cfg = ui.single_dcdc_test_ui.get_test_config()
    assert single_dcdc_cfg["vout_nominal_mv"] == 1200
    assert "vin_v" not in single_dcdc_cfg
    assert "device_addr" not in single_dcdc_cfg
    assert "module_config_enabled" not in single_dcdc_cfg


def test_single_ai_condition_is_compact_in_ui_and_full_in_config():
    sub = SingleDCDCTestUI()
    full_condition = (
        "VIN 3.7~4.3V; VOUT 1.0V; Imax 50mA; Ta 25C; SIMO SBB0; "
        "效率模块端子四线测量; 纹波 20MHz 带宽短地环跨 Cout 焊盘; "
        "Fsw 项需强制 PWM 或负载_=5mA; 判据来源_ Spec 仅给 VIN_VOUT_Imax, "
        "精度_纹波_瞬态_效率限值均 TBD")

    ok, message = sub.ai_apply_config({"test_condition": full_condition})

    assert ok, message
    displayed = sub.left_rail.dut_panel.test_condition_edit.text()
    assert len(displayed) <= 64
    assert displayed.endswith("…")
    assert "判据来源" not in displayed
    assert sub.get_test_config()["test_condition"] == full_condition

    sub.left_rail.dut_panel.test_condition_edit.setText("25C")
    sub.left_rail.dut_panel.test_condition_edit.textEdited.emit("25C")
    assert sub.get_test_config()["test_condition"] == "25C"


@pytest.mark.parametrize(("page_cls", "prefix"), [
    (SingleLDOTestUI, "single_ldo"),
    (SingleDCDCTestUI, "single_dcdc"),
])
def test_single_pages_ignore_legacy_iic_config(page_cls, prefix):
    sub = page_cls()
    removed_key = f"{prefix}_vout_scan"
    selected_key = f"{prefix}_quiescent"
    sub._store.restore({
        "selected_items": [removed_key, selected_key],
        "device_addr": "0x62",
        "width_flag": 1,
        "module_config_enabled": True,
        "module_config_yaml": "WRITE 0x00 0x01",
        "item_overrides": {removed_key: {"min_code": 0}},
        "judge_criteria": {removed_key: {"rules": [
            {"metric": "step_error_mv", "op": "<", "v1": 1.0},
        ]}},
    })
    cfg = sub.get_test_config()
    assert cfg["selected_items"] == [selected_key]
    assert cfg["item_overrides"] == {}
    assert cfg["judge_criteria"] == {}
    assert not {"device_addr", "width_flag",
                "module_config_enabled", "module_config_yaml"}.intersection(cfg)
    dut = sub.left_rail.dut_panel
    assert dut.device_addr_edit is None
    assert dut.width_flag_combo is None
    assert sub.left_rail.module_config_card is None
    assert sub.left_rail.module_config_panel is None
    assert dut._row_force.isHidden()
    if prefix == "single_dcdc":
        assert dut._row_vin.isHidden()


@pytest.mark.parametrize("page_cls", [SingleLDOTestUI, SingleDCDCTestUI])
def test_single_ai_spec_draft_roundtrip(page_cls):
    from core.ai.actions.handlers.deps import ActionDeps
    from core.ai.actions.handlers.test import build_handlers
    from core.ai.draft_registry import DraftRegistry
    from core.ai.profiles import get_profile
    from core.module_test.judge import evaluate_item

    page = page_cls()
    prefix = page.MODULE_TYPE
    load, line = f"{prefix}_load_reg", f"{prefix}_line_reg"
    active = page.PAGE_KEY
    actions = build_handlers(ActionDeps(
        test_config_getter=page.ai_get_config, page_key_getter=lambda: active,
        draft_registry=DraftRegistry(), config_apply_callback=lambda d: page.ai_apply_config(d.payload)))
    read = actions["get_current_test_config"]
    catalog = read({})["item_catalog"]
    assert set(catalog) == set(page.ITEMS_REGISTRY)
    assert "item_catalog" in get_profile(active)["system_prompt"]
    sweep = {"iload_start_ma": 30, "iload_end_ma": 300, "iload_step_ma": 30}
    changes = {"chip_name": "Demo", "vout_nominal_mv": 1800, "max_iload_ma": 300,
               "volt_method": "scope", "selected_items": [load, line], "judge_enabled": True,
               "item_overrides": {load: sweep, line: {"vin_start_v": 3, "vin_end_v": 4.2, "vin_step_v": 0.6}},
               "judge_criteria": {line: {"rules": [{"metric": "line_reg_pct", "op": "<=", "v1": 0.5}]}}}
    if prefix == "single_ldo":
        changes["vin_v"] = 3.6
    else:
        sweep["vin_v"] = 3.6
    before = page.get_test_config()
    draft = actions["generate_config_draft"]({"changes": changes})
    assert draft["ok"] and page.get_test_config() == before
    apply = actions["apply_test_config_draft"]
    active = "module_test_ldo"
    assert not apply({"draft_id": draft["draft_id"]})["ok"]
    active = page.PAGE_KEY
    result = apply({"draft_id": draft["draft_id"]})
    assert result["ok"], result
    assert page.ai_apply_config({"item_overrides": {line: {"vin_start_v": 3.1}}})[0]
    cfg = read({})
    assert cfg["selected_items"] == [load, line]
    assert cfg["volt_method"] == "scope"
    assert page.ai_apply_config({"volt_method": "n6705c"})[0]
    assert read({})["volt_method"] == "n6705c"
    cfg = read({})
    assert cfg["item_overrides"][load] == sweep
    assert cfg["max_iload_ma"] == 300 and cfg["vout_nominal_mv"] == 1800
    assert cfg.get("vin_v", sweep.get("vin_v")) == 3.6
    assert evaluate_item(line, cfg["judge_criteria"][line], {"line_reg_pct": 0.6})[0] is False
    for bad in ({"selected_items": ["ldo_load_reg"]}, {"vout_nominal_mv": 6001},
                {"volt_method": "power"},
                {"item_overrides": {load: {"iload_step_ma": 0}}},
                {"item_overrides": {load: {"iload_end_ma": 301}}},
                {"item_overrides": {line: {"iload_ma": 10}}},
                {"item_overrides": {f"{prefix}_load_transient": {"transient_groups": [{}]}}},
                {"judge_criteria": {line: {"rules": [{"metric": "fake", "op": "<", "v1": 1}]}}}):
        assert not page.ai_apply_config({"chip_name": "Invalid", **bad})[0]
        assert read({}) == cfg


def test_ldo_shared_vin_and_legacy_override_cleanup():
    shared_keys = ("ldo_ripple", "ldo_load_reg", "ldo_current_limit",
                   "ldo_quiescent", "ldo_output_noise")
    for key in shared_keys:
        assert all(p.key != "vin_v" for p in LDOTestUI.ITEMS_REGISTRY[key][4])
    assert any(p.key == "vin_v" for p in LDOTestUI.ITEMS_REGISTRY["ldo_vout_scan"][4])
    assert any(p.key == "vin_v" for p in DCDCTestUI.ITEMS_REGISTRY["dcdc_ripple"][4])

    sub = _make().ldo_test_ui
    sub._store.restore({
        "vin_v": 4.1,
        "item_overrides": {
            "ldo_ripple": {"vin_v": 5.0},
            "ldo_load_reg": {"vin_v": 4.9, "settle_time_s": 0.02},
            "ldo_vout_scan": {"vin_v": 4.8},
        },
    })
    cfg = sub.get_test_config()
    assert cfg["vin_v"] == 4.1
    assert "ldo_ripple" not in cfg["item_overrides"]
    assert cfg["item_overrides"]["ldo_load_reg"] == {"settle_time_s": 0.02}
    assert cfg["item_overrides"]["ldo_vout_scan"] == {"vin_v": 4.8}


def test_single_ldo_shared_vin_and_legacy_override_cleanup():
    shared_keys = ("single_ldo_ripple", "single_ldo_load_reg",
                   "single_ldo_current_limit", "single_ldo_quiescent",
                   "single_ldo_output_noise")
    for key in shared_keys:
        assert all(p.key != "vin_v" for p in SingleLDOTestUI.ITEMS_REGISTRY[key][4])

    sub = SingleLDOTestUI()
    sub._store.restore({
        "vin_v": 4.1,
        "item_overrides": {
            "single_ldo_ripple": {"vin_v": 5.0},
            "single_ldo_load_reg": {"vin_v": 4.9, "settle_time_s": 0.02},
        },
    })
    cfg = sub.get_test_config()
    assert cfg["vin_v"] == 4.1
    assert "single_ldo_ripple" not in cfg["item_overrides"]
    assert cfg["item_overrides"]["single_ldo_load_reg"] == {"settle_time_s": 0.02}


def test_four_pages_have_isolated_configs_and_result_dirs(tmp_path):
    ui = _make()
    page_classes = {
        "ldo": LDOTestUI, "dcdc": DCDCTestUI,
        "single_ldo": SingleLDOTestUI, "single_dcdc": SingleDCDCTestUI,
    }
    named_paths = {}
    for module_type, page_class in page_classes.items():
        ui.set_current_test(module_type)
        sub = getattr(ui, ui._SUBPAGE_ATTRS[module_type])
        item_key = next(iter(page_class.ITEMS_REGISTRY))
        sub._store.restore({
            "chip_name": "BES1307", "chip_version": "A版",
            "module_name": module_type,
            "item_overrides": {item_key: {"settle_time_s": 0.02}},
            "judge_criteria": {item_key: {"enabled": True, "rules": [
                {"metric": "max_vpp_mv", "op": "<", "v1": 10.0, "v2": None},
            ]}},
        })
        sub._config_memory.save_now()
        memory_path = os.path.join(
            str(tmp_path), "page_configs", "module_test", f"{module_type}.json")
        assert os.path.isfile(memory_path)
        with open(memory_path, encoding="utf-8") as f:
            memory_cfg = json.load(f)["config"]
        assert memory_cfg["module_name"] == module_type
        assert set(memory_cfg["item_overrides"]) == {item_key}
        assert set(memory_cfg["judge_criteria"]) == {item_key}

        named_path = os.path.join(
            sub._store.configs_root(), "BES1307", "A版", "Shared.json")
        assert sub._store.write_file(named_path, sub.get_test_config())
        named_paths[module_type] = named_path
        assert os.path.isfile(named_path)

        restored = page_class()
        assert restored.get_test_config()["module_name"] == module_type
        restored_named = restored._store.read_file(named_path)
        assert restored_named["module_name"] == module_type
        assert set(restored_named["item_overrides"]) == {item_key}
        assert set(restored_named["judge_criteria"]) == {item_key}

        runner = page_class.RUNNER_CLS(
            config={"chip_name": "BES1307", "module_name": "Shared"}, n6705c=None)
        path_parts = os.path.normpath(runner._out_dir).split(os.sep)
        assert path_parts[:3] == ["Results", "module_test", module_type]
        assert runner._items_registry is page_class.ITEMS_REGISTRY

    assert len({os.path.normcase(path) for path in named_paths.values()}) == 4


def test_all_four_registries_run_mock_items_and_build_reports(tmp_path):
    from core.module_test._common import ItemContext
    from core.module_test.report import build_report_data
    from core.module_test.result_model import ModuleTestResult
    from instruments.mock.mock_instruments import MockN6705C

    for page_class in (LDOTestUI, DCDCTestUI, SingleLDOTestUI, SingleDCDCTestUI):
        out_dir = tmp_path / page_class.MODULE_TYPE
        out_dir.mkdir()
        n6705c = MockN6705C()
        results = []
        for item_key, (name, run_fn, _needs_scope, _checked, _params) in page_class.ITEMS_REGISTRY.items():
            ctx = ItemContext(
                n6705c=n6705c, scope=None, chamber=None,
                config={"vout_nominal_mv": 1800 if "ldo" in page_class.MODULE_TYPE else 1200},
                out_dir=str(out_dir), is_mock=True, stop_flag_fn=lambda: False,
                log_fn=lambda _line: None, progress_fn=lambda _percent, _label: None,
            )
            result = run_fn(ctx)
            assert result.item_key == item_key
            assert result.name == name
            if result.raw_csv_path:
                assert os.path.isfile(result.raw_csv_path)
                assert os.path.commonpath([str(out_dir), result.raw_csv_path]) == str(out_dir)
            results.append(result)

        report = build_report_data(ModuleTestResult(
            module_type=page_class.MODULE_TYPE, items=results))
        assert [item["item_key"] for item in report["items"]] == list(page_class.ITEMS_REGISTRY)


def test_loading_config_hides_prompt_banner():
    sub = _make().ldo_test_ui
    with tempfile.TemporaryDirectory() as root:
        path = os.path.join(root, "LDO_01.json")
        payload = {"schema_version": 1, "module_type": "ldo",
                   "config": {"chip_name": "BES1307", "module_name": "LDO_01"}}
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)

        class FakeDialog:
            def selected_path(self):
                return path

            def selected_identity(self):
                return None

        sub._config_banner.show()
        assert not sub._config_banner.isHidden()
        sub._apply_selected_config(FakeDialog())
        assert sub._config_banner.isHidden()
        assert sub.config_display_name() == "LDO_01.json"


def test_legacy_1860_chip_version_restore():
    sub = _make().ldo_test_ui
    dut = sub.left_rail.dut_panel
    sub._store.restore({"chip_name": "BES1860verB"})
    assert dut.chip_name_edit.text() == "BES1860"
    assert dut.chip_version_edit.text() == "B版"
    sub._store.restore({"chip_name": "BES1860"})
    assert dut.chip_version_edit.text() == "A版"
    sub._store.restore({"chip_name": "BES1310"})
    assert dut.chip_version_edit.text() == ""


def test_config_manager_groups_1860_versions():
    with tempfile.TemporaryDirectory() as root:
        for directory, chip in (("BES1860", "BES1860"),
                                ("BES1860verB", "BES1860verB")):
            target_dir = os.path.join(root, directory)
            os.makedirs(target_dir)
            payload = {"schema_version": 1, "module_type": "ldo",
                       "config": {"chip_name": chip, "module_name": "LDO_01"}}
            with open(os.path.join(target_dir, "LDO_01.json"), "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False)
        dlg = ConfigManagerDialog(root, "ldo")
        chip_node = next(dlg.tree.topLevelItem(i) for i in range(dlg.tree.topLevelItemCount())
                         if dlg.tree.topLevelItem(i).text(0) == "BES1860")
        assert chip_node.childCount() == 2
        assert [chip_node.child(i).text(0) for i in range(2)] == ["A版", "B版"]
        assert not chip_node.isExpanded()
        assert not dlg.expand_btn.text()
        assert dlg.expand_btn.parentWidget() is dlg.tree.header()
        assert not dlg.expand_btn.icon().isNull()
        assert dlg.expand_btn.toolTip() == "全部展开"
        dlg.expand_btn.click()
        assert chip_node.isExpanded()
        assert all(chip_node.child(i).isExpanded() for i in range(2))
        assert dlg.expand_btn.toolTip() == "全部折叠"
        dlg._populate()
        chip_node = next(dlg.tree.topLevelItem(i) for i in range(dlg.tree.topLevelItemCount())
                         if dlg.tree.topLevelItem(i).text(0) == "BES1860")
        assert chip_node.isExpanded()
        dlg.expand_btn.click()
        assert not chip_node.isExpanded()
        for i, version in enumerate(("A版", "B版")):
            path = os.path.join(root, "BES1860", version, "LDO_01.json")
            assert os.path.isfile(path)
            with open(path, "r", encoding="utf-8") as f:
                cfg = json.load(f)["config"]
            assert cfg["chip_name"] == "BES1860"
            assert cfg["chip_version"] == version
        assert not os.path.exists(os.path.join(root, "BES1860verB"))
        dlg.close()


def test_ai_contract_behaviour():
    sub = _make().ldo_test_ui
    assert len(sub.ai_capabilities()) == 5
    ok, _msg = sub.ai_apply_config({"chip_name": "BES1307", "chip_version": "A版"})
    assert ok
    assert sub.left_rail.dut_panel.chip_name_edit.text() == "BES1307"
    assert sub.left_rail.dut_panel.chip_version_edit.text() == "A版"
    # LDO 注册表默认全不勾选 → 未勾选拦截
    sub.test_plan.set_checked_keys(set())
    ok2, msg2 = sub.ai_start_test()
    assert ok2 is False and "勾选" in msg2
    # 无结果时返回最小摘要（available=False），而非 None——让 AI 能区分"未跑过"
    summary = sub.ai_get_result_summary()
    assert summary is not None
    assert summary["available"] is False
    assert summary["module_type"] == "ldo"
    assert summary["running"] is False


def test_run_state_machine_toggle():
    sub = _make().ldo_test_ui
    assert sub._run_state is RunState.IDLE
    assert sub.run_bar.state() is RunState.IDLE
    sub._apply_run_state(RunState.RUNNING)
    assert sub.is_test_running
    assert not sub.left_rail.config_card.isEnabled()
    # offscreen 下父级未 show，isVisible() 恒 False；用 isHidden 断逻辑可见性
    assert not sub.left_rail._summary_bar.isHidden()
    sub._apply_run_state(RunState.IDLE)
    assert not sub.is_test_running
    assert sub.left_rail.config_card.isEnabled()


def test_judge_switch_run_lock():
    sub = _make().ldo_test_ui
    sub.test_plan.enter_run_state(["ldo_vout_scan"])
    assert not sub.test_plan.judge_enabled_check.isEnabled()
    sub.test_plan.exit_run_state()
    assert sub.test_plan.judge_enabled_check.isEnabled()


def test_precheck_rules():
    sub = _make().ldo_test_ui
    # 未勾选 → 拦截
    sub.test_plan.set_checked_keys(set())
    assert sub._precheck(sub.get_test_config()) is False
    # 勾选 + 必填缺失 → 拦截（行内校验）
    sub.test_plan.set_checked_keys({"ldo_vout_scan"})
    sub.left_rail.dut_panel.chip_name_edit.clear()
    assert sub._precheck(sub.get_test_config()) is False
    # 勾选 + 必填齐 + 缺仪器 → 拦截
    sub.left_rail.dut_panel.chip_name_edit.setText("BES1307")
    assert sub._precheck(sub.get_test_config()) is False


def test_top_level_proxy_apis():
    ui = _make()
    ui.update_test_result("ldo", None)
    ui.clear_all_results()
    ui.set_system_status("就绪")
    ui.command_bar.set_config_name("demo.json")
    assert ui.command_bar.config_name_label.text() == "demo.json"


def test_widgets_shim_compat():
    import warnings
    from ui.pages.module_test import widgets
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        box = widgets.CollapsibleGroupBox("旧接口", expanded=True)
        assert box.is_expanded()
        assert "QDialog" in widgets.DIALOG_QSS


def test_ldo_dropout_steps_logs_and_report():
    import csv
    from core.module_test._common import ItemContext
    from core.module_test.ldo.items import dropout
    from core.module_test.report import build_report_data
    from core.module_test.result_model import ModuleTestResult

    logs = []
    with tempfile.TemporaryDirectory() as out_dir:
        ctx = ItemContext(
            n6705c=None, scope=None, chamber=None,
            config={"vout_nominal_mv": 1800, "dropout_vin_hi_v": 2.0,
                    "dropout_vin_lo_v": 1.7, "dropout_vin_step_v": 0.05,
                    "dropout_iload_ma": 100, "vout_tol": 0.02},
            out_dir=out_dir, is_mock=True, stop_flag_fn=lambda: False,
            log_fn=logs.append, progress_fn=lambda _percent, _label: None,
        )
        result = dropout(ctx)
        with open(result.raw_csv_path, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))

        assert rows[0] == ["Step", "Iload Set (mA)", "Vin Set (V)",
                           "Vin Measured (V)", "Vout (mV)", "Threshold (mV)",
                           "Vin-Vout (mV)", "Iload Measured (mA)",
                           "Data / Calculation"]
        body = rows[1:]
        assert body[0][0] == "1. 配置"
        assert body[1][0] == "2. 基准"
        scan_rows = [row for row in body if row[0].startswith("3. 扫描")]
        assert len(scan_rows) == result.measured["scan_points"]
        assert body[-1][0] == "4. 计算"
        calc = body[-1]
        expected_mv = round(round(float(calc[2]) * 1000.0, 3) - float(calc[4]), 3)
        assert float(calc[6]) == expected_mv == result.measured["dropout_mv"]
        assert "Dropout=Vin-Vout=" in calc[8]
        assert calc[8] in result.notes

        log_text = "\n".join(logs)
        for step in ("步骤1/4", "步骤2/4", "步骤3/4", "步骤4/4"):
            assert step in log_text
        assert calc[8] in log_text

        report = build_report_data(ModuleTestResult(module_type="ldo", items=[result]))
        report_item = report["items"][0]
        assert report_item["note"] == result.notes
        assert report_item["table"]["rows"] == len(body)
        assert report_item["table"]["data"][-1][0] == "4. 计算"
        assert report_item["table"]["data"][-1][-1] == calc[8]
        metric_keys = {metric["key"] for metric in report_item["metrics"]}
        assert {"dropout", "v0", "dropout_vin", "dropout_vout",
                "threshold", "iload"} <= metric_keys


def test_ldo_dropout_auto_optimal_refines_at_1mv():
    import csv
    from unittest.mock import patch

    from core.module_test._common import ItemContext
    from core.module_test.ldo.items import dropout

    logs = []
    with patch("core.module_test.ldo.items.mock_jitter",
               side_effect=lambda base, ratio=0.02: base):
        with tempfile.TemporaryDirectory() as out_dir:
            ctx = ItemContext(
                n6705c=None, scope=None, chamber=None,
                config={"vout_nominal_mv": 1800, "dropout_vin_hi_v": 2.0,
                        "dropout_vin_lo_v": 1.7, "dropout_vin_step_v": 0.05,
                        "dropout_iload_ma": 100, "vout_tol": 0.02,
                        "dropout_auto_optimal": True},
                out_dir=out_dir, is_mock=True, stop_flag_fn=lambda: False,
                log_fn=logs.append, progress_fn=lambda _percent, _label: None,
            )
            result = dropout(ctx)
            with open(result.raw_csv_path, encoding="utf-8-sig", newline="") as f:
                rows = list(csv.reader(f))

    coarse_rows = [row for row in rows if row[0].startswith("3. 扫描")]
    fine_rows = [row for row in rows if row[0].startswith("3. 精扫")]
    assert coarse_rows and fine_rows
    coarse_trigger_vin = float(coarse_rows[-1][2])
    assert coarse_trigger_vin == 1.9
    assert float(fine_rows[0][2]) == coarse_trigger_vin + 0.05
    for previous, current in zip(fine_rows, fine_rows[1:]):
        assert round(float(previous[2]) - float(current[2]), 6) == 0.001
    assert float(fine_rows[-1][2]) == 1.943
    assert rows[-1][0] == "4. 计算"
    assert float(rows[-1][2]) == result.measured["dropout_vin_v"] == 1.943
    assert result.measured["dropout_mv"] == 180.0
    assert "1mV 精扫" in result.notes
    assert any("回退一个用户步进" in line for line in logs)


def test_ldo_dropout_step_supports_multiple_loads():
    import csv
    from core.module_test._common import ItemContext
    from core.module_test.ldo.items import dropout

    with tempfile.TemporaryDirectory() as out_dir:
        ctx = ItemContext(
            n6705c=None, scope=None, chamber=None,
            config={"vout_nominal_mv": 1800, "dropout_method": "step",
                    "dropout_vin_hi_v": 2.0, "dropout_vin_lo_v": 1.7,
                    "dropout_vin_step_v": 0.05,
                    "dropout_iload_ma": "100, 300, 500", "vout_tol": 0.02},
            out_dir=out_dir, is_mock=True, stop_flag_fn=lambda: False,
            log_fn=lambda _line: None, progress_fn=lambda _percent, _label: None,
        )
        result = dropout(ctx)
        with open(result.raw_csv_path, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))

    assert [load["iload_ma"] for load in result.measured["load_results"]] == [100, 300, 500]
    assert len(result.measured["dropout_mv"]) == 3
    config_rows = [row for row in rows if row[0] == "1. 配置"]
    assert [float(row[1]) for row in config_rows] == [100, 300, 500]
    assert len([row for row in rows if row[0] == "4. 计算"]) == 3


def test_ldo_dropout_direct_uses_four_wire_and_measured_values():
    import csv
    from core.module_test._common import ItemContext
    from core.module_test.judge import JUDGE_METRICS, extract_values
    from core.module_test.ldo.items import dropout
    from core.module_test.report import build_report_data
    from core.module_test.result_model import ModuleTestResult

    class FakeN6705C:
        def __init__(self):
            self.vin = 2.0
            self.iload_a = 0.1
            self.sense_calls = []
            self.load_settings = []

        def set_mode(self, _channel, _mode):
            pass

        def set_channel_range(self, _channel):
            pass

        def set_current_limit(self, _channel, _limit):
            pass

        def set_voltage(self, channel, voltage):
            if channel == 2:
                self.vin = voltage

        def set_current(self, _channel, current):
            self.iload_a = abs(current)
            self.load_settings.append(current)

        def set_sense_mode(self, channel, mode):
            self.sense_calls.append((channel, mode))

        def channel_on(self, _channel):
            pass

        def channel_off(self, _channel):
            pass

        def measure_voltage(self, channel):
            if channel == 2:
                return self.vin - 0.003
            return 1.8 if self.vin >= 1.98 else self.vin - 0.18

        def measure_current(self, _channel):
            return -(self.iload_a - 0.0002)

    logs = []
    fake = FakeN6705C()
    with tempfile.TemporaryDirectory() as out_dir:
        ctx = ItemContext(
            n6705c=fake, scope=None, chamber=None,
            config={"vout_nominal_mv": 1800, "dropout_method": "direct",
                    "dropout_vin_hi_v": 2.0, "dropout_vin_lo_v": 1.7,
                    "dropout_vin_step_v": 0.05,
                    "dropout_iload_ma": "100, 300", "vbat_channel": 1,
                    "vin_channel": 2, "vout_channel": 1, "iload_channel": 3,
                    "settle_time_s": 0.0, "average_cnt": 1},
            out_dir=out_dir, is_mock=False, stop_flag_fn=lambda: False,
            log_fn=logs.append, progress_fn=lambda _percent, _label: None,
        )
        result = dropout(ctx)
        with open(result.raw_csv_path, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))

    assert fake.sense_calls == [(2, "4 Wire"), (2, "4 Wire")]
    assert fake.load_settings == [-0.1, -0.3]
    assert result.measured["dropout_mv"] == [177.0, 177.0]
    assert [load["iload_measured_ma"] for load in result.measured["load_results"]] == [99.8, 299.8]
    scan_rows = [row for row in rows if row[0].startswith("3. 扫描")]
    assert len(scan_rows) == 4
    assert [float(row[4]) for row in scan_rows] == [1770.0, 1720.0, 1770.0, 1720.0]
    assert all(float(row[5]) == 1764.0 for row in scan_rows)
    assert "仍在容差内" in scan_rows[0][8]
    assert "跌出容差" in scan_rows[1][8]
    calc_rows = [row for row in rows if row[0] == "4. 计算"]
    assert len(calc_rows) == 2
    assert all(float(row[3]) == 1.897 for row in calc_rows)
    assert all(float(row[4]) == 1720.0 for row in calc_rows)
    assert all(float(row[6]) == 177.0 for row in calc_rows)
    assert any("四线 Sense" in line for line in logs)
    assert "Threshold=1764.000mV" in result.notes
    assert "容差=36.000mV" in result.notes
    metric = JUDGE_METRICS["ldo_dropout"][0]
    assert extract_values(result.measured, metric) == [177.0, 177.0]
    report = build_report_data(ModuleTestResult(module_type="ldo", items=[result]))
    metric_keys = {metric["key"] for metric in report["items"][0]["metrics"]}
    assert {"dropout_load_0", "dropout_load_1"} <= metric_keys


if __name__ == "__main__":
    failures = 0
    for name, fn in sorted({k: v for k, v in globals().items()
                            if k.startswith("test_")}.items()):
        try:
            fn()
            print(f"PASS {name}")
        except AssertionError as exc:
            failures += 1
            print(f"FAIL {name}: {exc}")
    sys.exit(1 if failures else 0)
