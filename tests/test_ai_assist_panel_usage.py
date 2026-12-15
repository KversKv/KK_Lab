# -*- coding: utf-8 -*-
from __future__ import annotations

import os
import sys

import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from PySide6.QtWidgets import QApplication  # noqa: E402

from core.ai import conversation_store as store  # noqa: E402
from core.ai.ai_service import AIService  # noqa: E402
from core.ai.config import AISettings  # noqa: E402
from core.ai.schemas import SessionStats, TurnUsage  # noqa: E402
from ui.ai.ai_assist_panel import AIAssistPanel  # noqa: E402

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


def test_panel_restores_switches_and_clears_usage(isolated_store):
    isolated_store.save_usage(
        TurnUsage(1200, 2000, 3200, 2000),
        SessionStats(3, 5000, 8000),
        "page_a",
    )
    isolated_store.save_usage(
        TurnUsage(30, 40, 70, 4000),
        SessionStats(1, 60, 80),
        "page_b",
    )
    service = AIService(_settings())
    service.set_page_context("page_a")
    panel = AIAssistPanel(service)
    try:
        assert panel._usage_label.text() == (
            "This turn ↑1.2k ↓2k tokens @ 1000.0 token/s | "
            "Session ↑5k ↓8k tokens (3 requests)"
        )
        assert not [item for item in panel._transcript if item.get("kind") == "usage"]

        service.set_page_context("page_b")
        panel._busy = True
        panel.on_page_changed()
        assert panel._usage_label.text() == (
            "This turn ↑30 ↓40 tokens @ 10.0 token/s | "
            "Session ↑60 ↓80 tokens (1 requests)"
        )
        assert not [item for item in panel._transcript if item.get("kind") == "usage"]

        panel._on_clear_clicked()
        assert panel._usage_label.text() == "Usage (tokens): None"

        restarted = AIService(_settings())
        restarted.set_page_context("page_b")
        assert restarted.usage_snapshot() == (None, SessionStats())
    finally:
        panel._task_tray_timer.stop()
        panel.close()
        panel.deleteLater()
        service.deleteLater()
        _app.processEvents()
