from __future__ import annotations

from types import SimpleNamespace

import pytest

from core.ai.actions.builder import build_registry
from core.ai.actions.dispatcher import ActionDispatcher
from core.ai.actions.handlers.deps import ActionDeps
from core.ai.actions.handlers.instrument import _is_query, build_handlers
from core.ai.actions.policy import PolicyStore


class _FakeLock:
    def __init__(self):
        self.enters = 0

    def __enter__(self):
        self.enters += 1
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False


class _FakeManager:
    def __init__(self, instance, instrument_type="fake_power"):
        self.instance = instance
        self.session = SimpleNamespace(
            connected=True,
            busy=False,
            busy_owner="",
            instrument_type=instrument_type,
        )
        self.lock = _FakeLock()
        self.busy_calls = []
        self.io_lock_calls = 0

    def get_session(self, session_id):
        return self.session if session_id == "power:default" else None

    def get_instance(self, session_id):
        return self.instance if session_id == "power:default" else None

    def try_set_busy(self, session_id, busy, owner):
        self.busy_calls.append((busy, owner))
        self.session.busy = busy
        self.session.busy_owner = owner if busy else ""
        return True

    def io_lock(self, session_id):
        assert session_id == "power:default"
        self.io_lock_calls += 1
        return self.lock


class _FakePower:
    def __init__(self, fail_on=""):
        self.calls = []
        self.fail_on = fail_on
        self.mode = "PS2Q"
        self.output_state = False

    def _record(self, name, *args):
        if name == self.fail_on:
            raise ValueError(f"{name} failed")
        self.calls.append((name, *args))

    def measure_voltage(self, channel):
        self._record("measure_voltage", channel)
        return 3.3

    def measure_current(self, channel):
        self._record("measure_current", channel)
        return 0.2

    def get_channel_state(self, channel):
        self._record("get_channel_state", channel)
        return self.output_state

    def get_current_limit(self, channel):
        self._record("get_current_limit", channel)
        return "0.5"

    def get_voltage_limit(self, channel):
        self._record("get_voltage_limit", channel)
        return "5.0"

    def get_mode(self, channel):
        self._record("get_mode", channel)
        return self.mode

    def set_current_limit(self, channel, value):
        self._record("set_current_limit", channel, value)

    def set_voltage(self, channel, value):
        self._record("set_voltage", channel, value)

    def set_current(self, channel, value):
        self._record("set_current", channel, value)

    def channel_on(self, channel):
        self._record("channel_on", channel)
        self.output_state = True

    def channel_off(self, channel):
        self._record("channel_off", channel)
        self.output_state = False


def _handlers(instance, instrument_type="fake_power"):
    manager = _FakeManager(instance, instrument_type=instrument_type)
    handlers = build_handlers(ActionDeps(instrument_manager=manager))
    return handlers, manager


@pytest.mark.parametrize(
    "command",
    ["*IDN?", "MEAS:CURR? (@1)", ":SYST:ERR?", "OUTP? (@2)"],
)
def test_is_query_accepts_single_scpi_query(command):
    assert _is_query(command)


@pytest.mark.parametrize(
    "command",
    [
        "VOLT 5.0; *IDN?",
        "*IDN?\nOUTP ON",
        "MEAS:CURR? (@1)\r",
        "OUTP ON",
        "VOLT 5?",
        "*IDN??",
        "VOLT? 5; *IDN?",
    ],
)
def test_is_query_rejects_writes_compound_and_multiline_commands(command):
    assert not _is_query(command)


def test_query_handler_does_not_send_rejected_command():
    instance = _FakePower()
    instance.query = lambda command: instance._record("query", command)
    handlers, _manager = _handlers(instance)

    result = handlers["query_instrument"](
        {"session_id": "power:default", "command": "VOLT 5; *IDN?"}
    )

    assert not result["ok"]
    assert instance.calls == []


def test_read_power_channel_returns_all_fields_under_one_lock():
    instance = _FakePower()
    instance.output_state = True
    handlers, manager = _handlers(instance)

    result = handlers["read_power_channel"](
        {"session_id": "power:default", "channel": 1}
    )

    assert result["ok"]
    assert result["voltage"] == 3.3
    assert result["current"] == 0.2
    assert result["output_state"] is True
    assert result["limits"] == {"current_limit": 0.5, "voltage_limit": 5.0}
    assert manager.io_lock_calls == 1
    assert manager.lock.enters == 1


def test_read_power_channel_supports_field_subset_and_rejects_unknown_fields():
    instance = _FakePower()
    handlers, _manager = _handlers(instance)

    result = handlers["read_power_channel"](
        {"session_id": "power:default", "channel": 2, "fields": ["voltage"]}
    )
    invalid = handlers["read_power_channel"](
        {"session_id": "power:default", "channel": 2, "fields": ["unknown"]}
    )

    assert result["ok"] and result["voltage"] == 3.3
    assert "current" not in result and "limits" not in result
    assert instance.calls == [("measure_voltage", 2)]
    assert not invalid["ok"]


@pytest.mark.parametrize(
    ("enabled", "expected_names"),
    [
        (
            True,
            ["set_current_limit", "set_voltage", "set_current", "channel_on"],
        ),
        (
            False,
            ["channel_off", "set_current_limit", "set_voltage", "set_current"],
        ),
        (None, ["set_current_limit", "set_voltage", "set_current"]),
    ],
)
def test_configure_power_channel_strict_order_and_single_lease(
    enabled, expected_names
):
    instance = _FakePower()
    handlers, manager = _handlers(instance)
    args = {
        "session_id": "power:default",
        "channel": 1,
        "current_limit": 0.5,
        "voltage": 3.3,
        "current": 0.2,
    }
    if enabled is not None:
        args["enabled"] = enabled

    result = handlers["configure_power_channel"](args)

    assert result["ok"]
    assert [call[0] for call in instance.calls] == expected_names
    assert result["applied_steps"] == [
        {
            "set_current_limit": "current_limit",
            "set_voltage": "voltage",
            "set_current": "current",
            "channel_on": "output_on",
            "channel_off": "output_off",
        }[name]
        for name in expected_names
    ]
    assert manager.io_lock_calls == 1
    assert manager.lock.enters == 1
    assert manager.busy_calls == [(True, "AIAssist"), (False, "AIAssist")]


def test_configure_power_channel_reports_partial_application_without_rollback():
    instance = _FakePower(fail_on="set_voltage")
    handlers, manager = _handlers(instance)

    result = handlers["configure_power_channel"](
        {
            "session_id": "power:default",
            "channel": 1,
            "current_limit": 0.5,
            "voltage": 3.3,
            "enabled": True,
        }
    )

    assert not result["ok"]
    assert result["applied_steps"] == ["current_limit"]
    assert result["rollback"] == "not_attempted"
    assert "未自动回滚" in result["_message"]
    assert "channel_on" not in [call[0] for call in instance.calls]
    assert manager.busy_calls == [(True, "AIAssist"), (False, "AIAssist")]


def test_configure_power_channel_requires_at_least_one_setting():
    instance = _FakePower()
    handlers, manager = _handlers(instance)

    result = handlers["configure_power_channel"](
        {"session_id": "power:default", "channel": 1}
    )

    assert not result["ok"]
    assert instance.calls == []
    assert manager.busy_calls == []


@pytest.mark.parametrize("mode", ["CCL", "CCLO", "CCLoad"])
def test_configure_power_channel_blocks_zero_current_on_active_n6705c_ccload(mode):
    instance = _FakePower()
    instance.mode = mode
    instance.output_state = True
    handlers, _manager = _handlers(instance, instrument_type="n6705c")

    result = handlers["configure_power_channel"](
        {
            "session_id": "power:default",
            "channel": 1,
            "current_limit": 0.5,
            "current": 0.0,
        }
    )

    assert not result["ok"] and "禁止设置 0 A" in result["_message"]
    assert [call[0] for call in instance.calls] == ["get_mode", "get_channel_state"]


def test_configure_power_channel_blocks_zero_current_when_enabling_n6705c_ccload():
    instance = _FakePower()
    instance.mode = "CCL"
    instance.output_state = False
    handlers, _manager = _handlers(instance, instrument_type="n6705c")

    result = handlers["configure_power_channel"](
        {
            "session_id": "power:default",
            "channel": 1,
            "current": 0.0,
            "enabled": True,
        }
    )

    assert not result["ok"] and "使用 0 A 开启输出" in result["_message"]
    assert [call[0] for call in instance.calls] == ["get_mode"]


@pytest.mark.parametrize("output_state", [True, False])
def test_set_instrument_current_guards_zero_current_on_n6705c_ccload(output_state):
    instance = _FakePower()
    instance.mode = "CCLO"
    instance.output_state = output_state
    handlers, _manager = _handlers(instance, instrument_type="n6705c")

    result = handlers["set_instrument_current"](
        {"session_id": "power:default", "channel": 1, "current": 0.0}
    )

    assert result["ok"] is (not output_state)
    expected_calls = ["get_mode", "get_channel_state"]
    if not output_state:
        expected_calls.append("set_current")
    assert [call[0] for call in instance.calls] == expected_calls
    if output_state:
        assert "禁止设置 0 A" in result["_message"]


def test_configure_power_channel_allows_zero_current_after_output_off():
    instance = _FakePower()
    instance.mode = "CCLoad"
    instance.output_state = True
    handlers, _manager = _handlers(instance, instrument_type="n6705c")

    result = handlers["configure_power_channel"](
        {
            "session_id": "power:default",
            "channel": 1,
            "current": 0.0,
            "enabled": False,
        }
    )

    assert result["ok"]
    assert [call[0] for call in instance.calls] == ["channel_off", "set_current"]


def test_configure_power_channel_generates_and_enforces_numeric_guardrails():
    registry = build_registry()
    spec = registry.get("configure_power_channel")
    args = {
        "session_id": "power:default",
        "channel": 1,
        "voltage": 3.3,
        "current": 0.2,
        "current_limit": 0.5,
        "enabled": True,
    }

    guardrail = ActionDispatcher._guardrail_from_args(spec, args)
    policy = PolicyStore()
    policy.grant_session(spec.name, guardrail)

    assert spec.risk_level == "high" and spec.require_confirmation
    assert guardrail["voltage_max"] == 3.3
    assert guardrail["current_max"] == 0.2
    assert guardrail["current_limit_max"] == 0.5
    assert policy.evaluate(spec.name, args).auto_approve
    assert not policy.evaluate(spec.name, dict(args, voltage=3.4)).auto_approve
    assert not policy.evaluate(spec.name, dict(args, current_limit=0.6)).auto_approve
    assert not policy.evaluate(
        spec.name, {"session_id": "power:default", "channel": 1, "enabled": True}
    ).auto_approve
