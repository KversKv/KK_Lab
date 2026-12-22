from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from core.ai import conversation_store
from core.ai.actions.audit import AuditLog
from core.ai.actions.builder import build_registry
from core.ai.actions.dispatcher import ActionDispatcher, PreparedAction
from core.ai.actions.permission import PermissionChecker
from core.ai.actions.policy import PolicyStore
from core.ai.actions.registry import (
    CATEGORY_CHAMBER,
    CATEGORY_I2C,
    CATEGORY_INSTRUMENT,
    CATEGORY_SCOPE,
    ActionRegistry,
    ActionSpec,
)
from core.ai.ai_service import AIService
from core.ai.config import AISettings

_app = QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _isolated_user_data(monkeypatch, tmp_path):
    def get_user_data_dir(*parts):
        path = tmp_path.joinpath(*parts)
        path.mkdir(parents=True, exist_ok=True)
        return str(path)

    monkeypatch.setattr(conversation_store, "get_user_data_dir", get_user_data_dir)


def _make_dispatcher(
    registry: ActionRegistry, audit_path: Path, handlers: dict | None = None
) -> ActionDispatcher:
    dispatcher = ActionDispatcher(
        registry,
        PermissionChecker(),
        audit=AuditLog(str(audit_path)),
        policy=PolicyStore(),
    )
    dispatcher.register_handlers(handlers or {})
    return dispatcher


def _read_audit(path: Path) -> list[dict]:
    entries = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    for entry in entries:
        entry.pop("ts", None)
    return entries


def _tool_call(name: str, call_id: str) -> dict:
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": "{}"},
    }


def _wait_until(predicate, timeout: float = 3.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        QApplication.processEvents()
        if predicate():
            return
        time.sleep(0.005)
    QApplication.processEvents()
    assert predicate()


def _make_service(registry: ActionRegistry, dispatcher: ActionDispatcher) -> AIService:
    service = AIService(
        AISettings(
            stream=False,
            telemetry_enabled=False,
            trace_enabled=False,
            enable_history_summary=False,
        )
    )
    service.set_action_system(registry, dispatcher)
    service._pending_mode = "agent"
    service._agent_messages = []
    service._agent_rounds = 0
    service._agent_max_rounds = 1
    service._set_busy(True)
    return service


def test_prepare_execute_matches_dispatch_and_audit(tmp_path):
    spec = ActionSpec(
        name="echo",
        description="test",
        parameters_schema={
            "type": "object",
            "properties": {"value": {"type": "integer"}},
            "required": ["value"],
        },
        category=CATEGORY_INSTRUMENT,
        run_in_background=True,
    )

    def echo(args):
        return {"ok": True, "echo": args["value"], "_message": "done"}

    direct_registry = ActionRegistry()
    direct_registry.register(spec)
    direct = _make_dispatcher(
        direct_registry, tmp_path / "direct.jsonl", {"echo": echo}
    )
    split_registry = ActionRegistry()
    split_registry.register(spec)
    split = _make_dispatcher(
        split_registry, tmp_path / "split.jsonl", {"echo": echo}
    )

    expected = direct.dispatch("echo", {"value": 7})
    prepared = split.prepare("echo", {"value": 7})
    assert isinstance(prepared, PreparedAction)
    actual = split.execute_prepared(prepared)

    assert actual == expected
    assert _read_audit(tmp_path / "split.jsonl") == _read_audit(
        tmp_path / "direct.jsonl"
    )


def test_prepare_terminal_failure_matches_dispatch_and_audits_once(tmp_path):
    spec = ActionSpec(
        name="checked",
        description="test",
        parameters_schema={
            "type": "object",
            "properties": {"value": {"type": "integer"}},
            "required": ["value"],
        },
    )
    direct_registry = ActionRegistry()
    direct_registry.register(spec)
    direct = _make_dispatcher(direct_registry, tmp_path / "direct.jsonl")
    split_registry = ActionRegistry()
    split_registry.register(spec)
    split = _make_dispatcher(split_registry, tmp_path / "split.jsonl")

    expected = direct.dispatch("checked", {})
    actual = split.prepare("checked", {})

    assert not isinstance(actual, PreparedAction)
    assert actual == expected
    assert _read_audit(tmp_path / "split.jsonl") == _read_audit(
        tmp_path / "direct.jsonl"
    )


def test_hardware_actions_declare_background_execution():
    registry = build_registry()
    hardware_categories = {
        CATEGORY_INSTRUMENT,
        CATEGORY_SCOPE,
        CATEGORY_CHAMBER,
        CATEGORY_I2C,
    }
    main_thread_instrument_actions = {
        "connect_instrument",
        "disconnect_instrument",
        "disconnect_all_instruments",
        "scan_instruments",
        "find_instrument_sessions",
        "get_instrument_capabilities",
    }
    for spec in registry.all_specs():
        if spec.category in hardware_categories:
            stays_on_main_thread = (
                spec.name in main_thread_instrument_actions
                or spec.name == "chamber_wait_stable"
            )
            assert spec.run_in_background is (not stays_on_main_thread)

    for name in main_thread_instrument_actions:
        assert registry.get(name).run_in_background is False

    for name in (
        "get_instrument_errors",
        "run_instrument_selftest",
        "ping_instrument",
        "save_scope_screenshot",
    ):
        assert registry.get(name).run_in_background is True


@pytest.mark.qt
def test_mixed_tool_calls_run_serially_with_real_background_threads(tmp_path):
    registry = ActionRegistry()
    registry.register_many(
        [
            ActionSpec(name="slow", description="test", run_in_background=True),
            ActionSpec(name="foreground", description="test"),
            ActionSpec(name="after", description="test", run_in_background=True),
        ]
    )
    main_thread = threading.get_ident()
    executions = []

    def slow(_args):
        executions.append(("slow", threading.get_ident()))
        time.sleep(0.2)
        return {"ok": True}

    def foreground(_args):
        executions.append(("foreground", threading.get_ident()))
        return {"ok": True}

    def after(_args):
        executions.append(("after", threading.get_ident()))
        return {"ok": True}

    dispatcher = _make_dispatcher(
        registry,
        tmp_path / "mixed.jsonl",
        {"slow": slow, "foreground": foreground, "after": after},
    )
    service = _make_service(registry, dispatcher)
    try:
        service._run_tool_calls(
            "",
            [
                _tool_call("slow", "call-slow"),
                _tool_call("foreground", "call-foreground"),
                _tool_call("after", "call-after"),
            ],
        )
        _wait_until(lambda: not service.is_busy)

        assert [name for name, _thread_id in executions] == [
            "slow",
            "foreground",
            "after",
        ]
        assert executions[0][1] != main_thread
        assert executions[1][1] == main_thread
        assert executions[2][1] != main_thread
        assert [message["name"] for message in service._agent_messages] == [
            "slow",
            "foreground",
            "after",
        ]
        assert [message["tool_call_id"] for message in service._agent_messages] == [
            "call-slow",
            "call-foreground",
            "call-after",
        ]
    finally:
        service.shutdown()


@pytest.mark.qt
def test_cancel_stops_remaining_tool_calls_and_resets_busy(tmp_path):
    registry = ActionRegistry()
    registry.register_many(
        [
            ActionSpec(name="slow", description="test", run_in_background=True),
            ActionSpec(name="later", description="test"),
        ]
    )
    started = threading.Event()
    executions = []

    def slow(_args):
        executions.append("slow")
        started.set()
        time.sleep(0.2)
        return {"ok": True}

    def later(_args):
        executions.append("later")
        return {"ok": True}

    dispatcher = _make_dispatcher(
        registry, tmp_path / "cancel.jsonl", {"slow": slow, "later": later}
    )
    service = _make_service(registry, dispatcher)
    cancelled = []
    service.generation_cancelled.connect(lambda: cancelled.append(True))
    try:
        service._run_tool_calls(
            "", [_tool_call("slow", "call-slow"), _tool_call("later", "call-later")]
        )
        assert started.wait(1.0)
        service.cancel()

        assert not service.is_busy
        assert cancelled == [True]
        _wait_until(lambda: not service._orphans, timeout=2.0)
        assert executions == ["slow"]
        assert service._agent_messages == []
    finally:
        service.shutdown()
