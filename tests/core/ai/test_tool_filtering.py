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
