from __future__ import annotations

import pytest

from core.ai.actions.builder import build_registry
from core.ai.actions.registry import (
    CATEGORY_CHAMBER,
    CATEGORY_I2C,
    CATEGORY_SCOPE,
    CATEGORY_SERIAL,
    ToolFilterContext,
)


def _tool_names(registry, capabilities=None, context=None):
    return {
        tool["function"]["name"]
        for tool in registry.to_tools(capabilities, filter_context=context)
    }


def _category_names(registry, category):
    return {spec.name for spec in registry.all_specs() if spec.category == category}


def test_to_tools_without_context_is_backward_compatible():
    registry = build_registry()

    assert registry.to_tools() == registry.to_tools(None, filter_context=None)
    assert len(registry.to_tools()) == len(registry.all_specs())


def test_empty_context_hides_hardware_specific_categories_but_keeps_discovery():
    registry = build_registry()
    names = _tool_names(
        registry,
        capabilities=set(),
        context=ToolFilterContext(page_key="datalog"),
    )
    hidden_categories = {CATEGORY_SCOPE, CATEGORY_CHAMBER, CATEGORY_SERIAL, CATEGORY_I2C}
    hidden = {
        spec.name
        for spec in registry.all_specs()
        if spec.category in hidden_categories
    }

    assert names.isdisjoint(hidden)
    assert {
        "get_instrument_status",
        "find_instrument_sessions",
        "scan_instruments",
        "connect_instrument",
        "open_page",
    } <= names
    assert len(names) < len(registry.all_specs())


@pytest.mark.parametrize(
    ("context", "visible_category", "hidden_category"),
    [
        (
            ToolFilterContext(
                connected_instrument_types={"dsox4034a"}, page_key="power_analyser"
            ),
            CATEGORY_SCOPE,
            CATEGORY_CHAMBER,
        ),
        (
            ToolFilterContext(page_key="oscilloscope"),
            CATEGORY_SCOPE,
            CATEGORY_CHAMBER,
        ),
        (
            ToolFilterContext(
                connected_instrument_types={"vt6002"}, page_key="power_analyser"
            ),
            CATEGORY_CHAMBER,
            CATEGORY_SCOPE,
        ),
        (
            ToolFilterContext(page_key="thermal_chamber"),
            CATEGORY_CHAMBER,
            CATEGORY_SCOPE,
        ),
    ],
)
def test_scope_and_chamber_follow_connection_or_page(
    context, visible_category, hidden_category
):
    registry = build_registry()
    names = _tool_names(registry, context=context)

    assert _category_names(registry, visible_category) <= names
    assert names.isdisjoint(_category_names(registry, hidden_category))


@pytest.mark.parametrize(
    ("context", "expected_visible"),
    [
        (
            ToolFilterContext(
                page_key="kk_serials", serial_manager_available=True
            ),
            True,
        ),
        (
            ToolFilterContext(
                page_key="power_analyser",
                serial_manager_available=True,
                has_connected_serial_session=True,
            ),
            True,
        ),
        (
            ToolFilterContext(
                page_key="kk_serials", serial_manager_available=False
            ),
            False,
        ),
        (
            ToolFilterContext(
                page_key="power_analyser", serial_manager_available=True
            ),
            False,
        ),
    ],
)
def test_serial_requires_manager_and_connected_session_or_serial_page(
    context, expected_visible
):
    registry = build_registry()
    names = _tool_names(registry, context=context)
    serial_names = _category_names(registry, CATEGORY_SERIAL)

    if expected_visible:
        assert serial_names <= names
    else:
        assert names.isdisjoint(serial_names)


@pytest.mark.parametrize(
    ("page_key", "expected_visible"),
    [
        ("i2c_control", True),
        ("gpio", True),
        ("orchestrator", True),
        ("collection", True),
        ("pmu_dcdc_efficiency", True),
        ("module_test_ldo", True),
        ("module_test_single_ldo", False),
        ("module_test_single_dcdc", False),
        ("datalog", False),
        ("power_analyser", False),
    ],
)
def test_i2c_uses_hardware_debug_page_whitelist(page_key, expected_visible):
    registry = build_registry()
    names = _tool_names(
        registry, context=ToolFilterContext(page_key=page_key)
    )
    i2c_names = _category_names(registry, CATEGORY_I2C)

    assert "bes_chip_check" in i2c_names
    if expected_visible:
        assert i2c_names <= names
    else:
        assert names.isdisjoint(i2c_names)


def test_datalog_only_tools_do_not_leak_to_other_pages():
    registry = build_registry()
    datalog_tools = {
        "get_waveform_window",
        "get_waveform_segments",
        "resample_waveform_stages",
        "apply_stage_resample_params",
        "export_datalog_csv",
        "export_waveform_csv",
    }
    on_datalog = _tool_names(registry, context=ToolFilterContext(page_key="datalog"))
    on_power = _tool_names(
        registry,
        context=ToolFilterContext(
            page_key="power_analyser", connected_instrument_types={"n6705c"}
        ),
    )
    assert datalog_tools <= on_datalog
    assert on_power.isdisjoint(datalog_tools)


def test_power_and_session_tools_require_connected_instrument_and_dedup_atomic_reads():
    registry = build_registry()
    no_inst = _tool_names(
        registry, context=ToolFilterContext(page_key="power_analyser")
    )
    assert "read_power_channel" not in no_inst
    assert "configure_power_channel" not in no_inst
    assert "query_instrument" not in no_inst
    assert {"get_instrument_status", "scan_instruments", "connect_instrument"} <= no_inst

    with_power = _tool_names(
        registry,
        context=ToolFilterContext(
            page_key="power_analyser", connected_instrument_types={"n6705c"}
        ),
    )
    assert {"read_power_channel", "configure_power_channel", "query_instrument"} <= with_power
    # 已被 read_power_channel 覆盖的 4 个原子读工具在带过滤上下文时隐藏
    assert with_power.isdisjoint(
        {"measure_voltage", "measure_current", "get_channel_output_state", "get_channel_limits"}
    )


def test_memory_admin_schedule_and_diagnostic_tools_follow_intent_or_state():
    registry = build_registry()
    admin_tools = {
        "index_kk_lab_memory",
        "generate_quick_action_from_test_item",
        "export_test_case_to_eval_draft",
        "delete_kk_lab_memory",
        "promote_local_kk_lab_memory",
    }
    base = _tool_names(
        registry,
        context=ToolFilterContext(page_key="collection", has_page_ui_actions=False),
    )
    assert base.isdisjoint(admin_tools)
    assert "schedule_action" not in base
    assert "get_recent_audit_log" not in base
    assert "list_ui_actions" not in base
    assert "get_current_page" not in base
    assert "save_scope_screenshot" not in base
    assert "get_serial_status" not in base
    assert "get_test_sequence_status" not in base
    assert "read_session_attachment" not in base

    with_attachment = _tool_names(
        registry,
        context=ToolFilterContext(
            page_key="collection",
            has_session_attachments=True,
        ),
    )
    assert "read_session_attachment" in with_attachment

    with_admin_intent = _tool_names(
        registry,
        context=ToolFilterContext(
            page_key="collection",
            user_intent_text="帮我删除记忆条目并查看定时任务和错误日志",
            has_page_ui_actions=True,
        ),
    )
    assert admin_tools <= with_admin_intent
    assert "schedule_action" in with_admin_intent
    assert "get_recent_audit_log" in with_admin_intent
    assert "list_ui_actions" in with_admin_intent
