# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import os
import sys

import pytest

_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from PySide6.QtWidgets import QApplication  # noqa: E402

from core.ai import conversation_store as store  # noqa: E402
from core.ai.ai_service import AIService  # noqa: E402
from core.ai.config import AISettings  # noqa: E402
from core.ai.newapi_client import ChatResult  # noqa: E402
from core.ai.schemas import SessionStats, TurnUsage  # noqa: E402

_app = QApplication.instance() or QApplication([])


@pytest.fixture
def isolated_store(monkeypatch, tmp_path):
    def fake_user_data_dir(*parts):
        path = tmp_path.joinpath(*parts)
        path.mkdir(parents=True, exist_ok=True)
        return str(path)

    monkeypatch.setattr(store, "get_user_data_dir", fake_user_data_dir)
    return store


def _settings() -> AISettings:
    return AISettings(telemetry_enabled=False, trace_enabled=False)


def _result(prompt: int, completion: int, elapsed_ms: int) -> ChatResult:
    return ChatResult(
        content="",
        usage={
            "prompt_tokens": prompt,
            "completion_tokens": completion,
            "total_tokens": prompt + completion,
        },
        elapsed_ms=elapsed_ms,
    )


def test_usage_roundtrip_preserves_history_and_summary(isolated_store):
    turn = TurnUsage(
        prompt_tokens=1200,
        completion_tokens=2500,
        total_tokens=3700,
        elapsed_ms=2000,
    )
    stats = SessionStats(
        requests=2,
        prompt_tokens_total=5000,
        completion_tokens_total=7000,
    )
    isolated_store.save_history(
        [{"role": "user", "content": "old"}], "page_a"
    )
    isolated_store.save_summary("old summary", "page_a")
    isolated_store.save_usage(turn, stats, "page_a")

    messages = [{"role": "assistant", "content": "new"}]
    isolated_store.save_history(messages, "page_a")
    isolated_store.save_summary("new summary", "page_a")

    loaded_turn, loaded_stats = isolated_store.load_usage("page_a")
    assert loaded_turn == turn
    assert loaded_turn.output_tps == 1250.0
    assert loaded_stats == stats
    assert isolated_store.load_history("page_a") == messages
    assert isolated_store.load_summary("page_a") == "new summary"


def test_load_usage_supports_legacy_and_invalid_values(isolated_store):
    isolated_store.save_history(
        [{"role": "user", "content": "legacy"}], "page_a"
    )
    turn, stats = isolated_store.load_usage("page_a")
    assert turn is None
    assert stats == SessionStats()

    data = isolated_store._read_session_raw("page_a")
    data["usage"] = {
        "last_turn": {
            "prompt_tokens": "bad",
            "completion_tokens": -5,
            "total_tokens": None,
            "elapsed_ms": -100,
        },
        "session": {
            "requests": "bad",
            "prompt_tokens_total": -1,
            "completion_tokens_total": None,
        },
    }
    with open(isolated_store._session_path("page_a"), "w", encoding="utf-8") as f:
        json.dump(data, f)

    turn, stats = isolated_store.load_usage("page_a")
    assert turn == TurnUsage()
    assert stats == SessionStats()


def test_service_restores_usage_after_restart_and_clear(isolated_store):
    service = AIService(_settings())
    service.set_page_context("page_a")
    service._record_usage(_result(100, 200, 2000))

    restored = AIService(_settings())
    restored.set_page_context("page_a")
    turn, stats = restored.usage_snapshot()
    assert turn == TurnUsage(100, 200, 300, 2000)
    assert turn.output_tps == 100.0
    assert stats == SessionStats(1, 100, 200)

    restored.clear_history()
    turn, stats = restored.usage_snapshot()
    assert turn is None
    assert stats == SessionStats()
    assert not os.path.exists(isolated_store._session_path("page_a"))

    cleared = AIService(_settings())
    cleared.set_page_context("page_a")
    assert cleared.usage_snapshot() == (None, SessionStats())


def test_inflight_usage_belongs_to_originating_session(isolated_store):
    service = AIService(_settings())
    service.set_page_context("page_a")
    service._record_usage(_result(100, 200, 2000))
    service.set_page_context("page_b")
    service._record_usage(_result(10, 20, 1000))

    service.set_page_context("page_a")
    service._active_usage_session_key = "page_a"
    service.set_page_context("page_b")
    emitted = []
    service.usage_updated.connect(lambda turn, stats: emitted.append((turn, stats)))

    service._record_usage(_result(30, 40, 1000))

    assert emitted == []
    current_turn, current_stats = service.usage_snapshot()
    assert current_turn == TurnUsage(10, 20, 30, 1000)
    assert current_stats == SessionStats(1, 10, 20)

    saved_turn, saved_stats = isolated_store.load_usage("page_a")
    assert saved_turn == TurnUsage(30, 40, 70, 1000)
    assert saved_stats == SessionStats(2, 130, 240)

    service.set_page_context("page_a")
    assert service.usage_snapshot() == (saved_turn, saved_stats)
    service._set_busy(False)
    assert service._active_usage_session_key is None
