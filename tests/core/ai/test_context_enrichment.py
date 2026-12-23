from __future__ import annotations

import logging
from datetime import datetime
from types import SimpleNamespace

from core.ai import conversation_store, profiles, trace_store
from core.ai.actions.builder import build_registry
from core.ai.actions.handlers.deps import ActionDeps
from core.ai.actions.handlers.query import build_handlers as build_query_handlers
from core.ai.actions.handlers.ui import _PAGE_KEYS
from core.ai.ai_service import AIService
from core.ai.log_ring import LogRingHandler
from core.ai.prompt_manager import PromptManager
from core.ai.providers.runtime_provider import RuntimeStateProvider
from core.ai.session_attachment_store import (
    SessionAttachmentStore,
    parse_attachment_blocks,
)


def test_log_ring_recent_errors_filters_level_and_window():
    ring = LogRingHandler(capacity=50)
    logger = logging.getLogger("test.log_ring_recent_errors")
    logger.setLevel(logging.DEBUG)

    rec_old = logger.makeRecord(
        logger.name, logging.ERROR, "x.py", 1, "old error", (), None
    )
    rec_old.created = 1000.0
    ring.emit(rec_old)

    rec_warn = logger.makeRecord(
        logger.name, logging.WARNING, "x.py", 2, "recent warn", (), None
    )
    rec_warn.created = 1090.0
    ring.emit(rec_warn)

    rec_new = logger.makeRecord(
        logger.name, logging.ERROR, "x.py", 3, "VISA timeout", (), None
    )
    rec_new.created = 1095.0
    ring.emit(rec_new)

    errors = ring.recent_errors(within_seconds=60.0, limit=3, now=1100.0)
    assert len(errors) == 1
    assert "VISA timeout" in errors[0]
    assert len(ring.recent(10)) == 3


def test_session_attachment_store_and_query_handler():
    store = SessionAttachmentStore()
    extra = (
        "[Picked page content: label]\nsome picked\n\n"
        "[Attachment: dut_spec.pdf]\n"
        "Line 1: VIN 2.7V to 5.5V\n"
        "Line 2: VOUT 1.8V nominal\n"
        "Line 3: Dropout max 150mV at 300mA\n"
        "Line 4: Thermal shutdown 150C"
    )
    blocks = parse_attachment_blocks(extra)
    assert len(blocks) == 1 and blocks[0][0] == "dut_spec.pdf"

    recorded = store.record_from_extra_context("module_test_single_ldo", extra)
    assert recorded == ["dut_spec.pdf"]
    assert store.has_attachments("module_test_single_ldo")
    assert not store.has_attachments("other_session")

    handlers = build_query_handlers(
        ActionDeps(
            session_attachment_store=store,
            session_key_getter=lambda: "module_test_single_ldo",
        )
    )
    kw_res = handlers["read_session_attachment"]({"keyword": "Dropout"})
    assert kw_res["ok"] is True
    assert kw_res["matches"] == 1
    assert "150mV" in kw_res["content"]

    chunk_res = handlers["read_session_attachment"](
        {"name": "dut_spec", "offset": 0, "limit": 200}
    )
    assert chunk_res["ok"] is True
    assert "VIN 2.7V" in chunk_res["content"]

    store.clear("module_test_single_ldo")
    assert not store.has_attachments("module_test_single_ldo")


def test_runtime_state_provider_injects_into_user_not_system():
    provider = RuntimeStateProvider(
        instrument_snapshots_getter=lambda: [
            {
                "session_id": "n6705c:A",
                "instrument_type": "n6705c",
                "connected": True,
                "busy": False,
                "busy_owner": "",
            },
            {
                "session_id": "dsox4034a:default",
                "instrument_type": "dsox4034a",
                "connected": True,
                "busy": True,
                "busy_owner": "PMU",
            },
        ],
        serial_status_getter=lambda: {
            "port": "COM5",
            "baudrate": 115200,
            "connected": True,
            "rx_bytes": 512,
        },
        ui_actions_getter=lambda pk: [
            {"id": "power_analyser.auto_set", "label": "Auto Set", "enabled": True},
            {"id": "power_analyser.arb_run", "label": "Arb Run", "enabled": False},
        ],
        page_state_getter=lambda: {
            "chip_name": "BES2700",
            "test_item": "Efficiency Curve",
            "running": False,
            "has_result": True,
        },
        tasks_summary_getter=lambda: [
            {"task_id": "task_001", "kind": "scan_instruments", "title": "n6705c", "status": "pending"}
        ],
        attachments_summary_getter=lambda: [
            {"name": "old_spec.pdf", "chars": 4096, "lines": 80},
            {"name": "new_spec.pdf", "chars": 2048, "lines": 40},
        ],
        recent_errors_getter=lambda: ["[13:34:00] [visa] [ERROR] VI_ERROR_TMO"],
        now_getter=lambda: datetime(2026, 12, 23, 13, 35),
    )

    pm = PromptManager(enable_log_masking=False)
    pm.add_provider(provider)
    msgs = pm.build_messages(
        "power_analyser",
        [],
        "把 CH1 设到 3.3V",
        extra_context="[Attachment: new_spec.pdf]\nbody",
    )

    # system 前缀完全不含实时易变态，保障 Prefix Cache 稳定
    assert "[实时运行态]" not in msgs[0]["content"]
    user_msg = msgs[-1]["content"]
    assert "[实时运行态]" in user_msg
    assert "2026-12-23 13:35" in user_msg
    assert "n6705c:A(n6705c,idle)" in user_msg
    assert "dsox4034a:default(dsox4034a,busy=PMU)" in user_msg
    assert "COM5 115200 已连接" in user_msg
    assert "power_analyser.auto_set(可用)" in user_msg
    assert "power_analyser.arb_run(不可用)" in user_msg
    assert "芯片=BES2700" in user_msg
    assert "task_001(n6705c,pending)" in user_msg
    # 本轮已全文注入的 new_spec.pdf 不重复列索引，仅列历史 old_spec.pdf
    assert "old_spec.pdf" in user_msg
    assert "会话已有附件" in user_msg
    assert "VI_ERROR_TMO" in user_msg


def test_action_trail_persisted_and_replayed_without_polluting_content():
    raw = [
        {"role": "user", "content": "把 CH1 设到 3.3V"},
        {
            "role": "assistant",
            "content": "已将 CH1 设为 3.3V。",
            "action_trail": "- configure_power_channel(session_id=n6705c:A, channel=1, voltage=3.3) -> ok: 已设置",
        },
    ]
    cleaned = conversation_store._clean_messages(raw)
    assert cleaned[1]["content"] == "已将 CH1 设为 3.3V。"
    assert "configure_power_channel" in cleaned[1]["action_trail"]

    pm = PromptManager(enable_log_masking=False)
    msgs = pm.build_messages("power_analyser", cleaned, "改成 1.8V")
    replayed_assistant = next(m["content"] for m in msgs if m["role"] == "assistant")
    assert "[本轮已执行动作]" in replayed_assistant
    assert "configure_power_channel" in replayed_assistant

    outcome = SimpleNamespace(
        status="ok", ok=True, message="已设置", data={"voltage": 3.3}
    )
    entry = AIService._format_action_trail_entry(
        "configure_power_channel",
        {"session_id": "n6705c:A", "channel": 1, "voltage": 3.3},
        outcome,
    )
    assert "configure_power_channel" in entry
    assert "voltage=3.3" in entry


def test_trace_record_captures_tool_names_and_tools_tokens():
    rec = trace_store.build_trace(
        page_key="power_analyser",
        mode="agent",
        model="glm-5.1-fp8",
        temperature=0.2,
        max_tokens=131072,
        messages_in=[{"role": "system", "content": "sys"}],
        tool_names=["read_power_channel", "configure_power_channel"],
        tools_tokens=3200,
        raw_output="done",
        usage={"prompt_tokens": 4100, "completion_tokens": 120, "total_tokens": 4220},
        latency_ms=850,
    )
    data = rec.to_record()
    assert data["tool_names"] == ["read_power_channel", "configure_power_channel"]
    assert data["tools_tokens"] == 3200
    assert data["usage"]["prompt_tokens"] == 4100


def test_open_page_expanded_keys_and_capability_guide():
    for expected in ("module_test", "gpio", "i2c_control", "pmu_1811", "pmu_1860", "vmin_single_test"):
        assert expected in _PAGE_KEYS
    reg = build_registry()
    spec = reg.get("open_page")
    assert spec is not None
    assert "GPADC" in spec.description
    assert "module_test" in spec.description


def test_model_tier_hints_applied_by_model_family():
    fast_hint = profiles.get_model_tier_hint("deepseekv4flash")
    reasoning_hint = profiles.get_model_tier_hint("glm-5.1-fp8")
    unknown_hint = profiles.get_model_tier_hint("custom-model")
    assert "必填参数" in fast_hint
    assert "结论先行" in reasoning_hint
    assert unknown_hint == ""

    pm = PromptManager(enable_log_masking=False)
    m_fast = pm.build_messages("collection", [], "hi", model="deepseekv4flash")[0]["content"]
    m_reason = pm.build_messages("collection", [], "hi", model="glm-5.1-fp8")[0]["content"]
    assert fast_hint in m_fast
    assert reasoning_hint in m_reason
