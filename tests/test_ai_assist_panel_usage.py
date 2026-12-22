# -*- coding: utf-8 -*-
from __future__ import annotations

import os
import sys
import threading
from types import SimpleNamespace

import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

from core.ai import conversation_store as store  # noqa: E402
from core.ai.ai_service import AIService  # noqa: E402
from core.ai.config import AISettings  # noqa: E402
from core.ai.schemas import (  # noqa: E402
    CONFIG_DRAFT,
    SCRIPT_DRAFT,
    ConfigDraft,
    ScriptDraft,
    SessionStats,
    TurnUsage,
    WaveformDigest,
    WaveformStat,
)
from core.orchestrator.nodes.logic_nodes import Delay  # noqa: E402
from ui.ai.ai_assist_panel import AIAssistPanel  # noqa: E402
from ui.ai.chat_view import ChatView, _MarkdownBubble  # noqa: E402
from ui.pages.orchestrator.sequence_canvas import SequenceCanvas  # noqa: E402

_app = QApplication.instance() or QApplication([])


def _wait_for_attachments(panel):
    for _ in range(500):
        if panel._attachment_thread is None:
            _app.processEvents()
            return
        QTest.qWait(10)
    raise AssertionError("Attachment worker did not finish within 5 seconds")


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


def test_panel_adds_removes_and_sends_text_attachments(
    isolated_store, monkeypatch, tmp_path
):
    md_path = tmp_path / "notes.md"
    md_path.write_text("# Notes\nalpha", encoding="utf-8")
    txt_path = tmp_path / "log.txt"
    txt_path.write_text("第一行\nbeta", encoding="gb18030")

    service = AIService(_settings())
    panel = AIAssistPanel(service)
    try:
        panel.show()
        _app.processEvents()
        assert not panel._attach_btn.icon().isNull()
        assert panel._attach_btn.geometry().x() < panel._select_btn.geometry().x()
        selected_paths = [str(md_path), str(txt_path)]
        monkeypatch.setattr(
            "ui.ai.ai_assist_panel.QFileDialog.getOpenFileNames",
            lambda *args: (selected_paths, "Text and Markdown (*.txt *.md)"),
        )

        panel._on_attach_clicked()
        _wait_for_attachments(panel)
        assert [item["name"] for item in panel._attachments] == [
            "notes.md",
            "log.txt",
        ]
        assert panel._attachments_area.isVisibleTo(panel)

        txt_key = os.path.normcase(os.path.abspath(str(txt_path)))
        panel._remove_attachment(txt_key)
        assert [item["name"] for item in panel._attachments] == ["notes.md"]

        panel._on_attach_clicked()
        _wait_for_attachments(panel)
        assert len(panel._attachments) == 2
        assert {item["name"] for item in panel._attachments} == {
            "notes.md",
            "log.txt",
        }

        sent = []
        monkeypatch.setattr(
            service,
            "send",
            lambda user_text, **kwargs: sent.append((user_text, kwargs)),
        )
        panel._on_send_clicked()

        assert len(sent) == 1
        user_text, kwargs = sent[0]
        assert user_text == "Please analyze the attached file(s)."
        context = kwargs["extra_context"]
        assert "[Attachment: notes.md]\n# Notes\nalpha" in context
        assert "[Attachment: log.txt]\n第一行\nbeta" in context
        assert panel._attachments == []
        assert panel._attachments_layout.count() == 0
        assert not panel._attachments_area.isVisibleTo(panel)
        bubble = panel._chat._user_bubbles[-1]
        assert bubble.text() == "Please analyze the attached file(s)."
        cards = panel._chat._user_attachment_cards
        assert [card.toolTip() for card in cards] == ["notes.md", "log.txt"]
        assert [
            card.findChild(QLabel, "aiUserAttachmentMeta").text() for card in cards
        ] == ["MD", "TXT"]
        _app.processEvents()
        assert cards[0].y() < cards[1].y() < bubble.y()

        panel._input.setPlainText("Follow up")
        panel._on_send_clicked()
        assert sent[1] == ("Follow up", {"extra_context": ""})
        assert panel._chat._user_bubbles[-1].text() == "Follow up"
        assert len(panel._chat._user_attachment_cards) == 2
    finally:
        panel._task_tray_timer.stop()
        panel.close()
        panel.deleteLater()
        service.deleteLater()
        _app.processEvents()


@pytest.mark.parametrize("with_digest", [False, True])
def test_panel_waveform_send_displays_attachment_card(
    isolated_store, monkeypatch, with_digest
):
    service = AIService(_settings())
    panel = AIAssistPanel(service)
    try:
        panel._attachments = [
            {"key": "wave", "name": "wave.txt", "content": "alpha"}
        ]
        panel._pending_waveform_text = "Check waveform"
        panel._pending_waveform_via_button = with_digest
        digest = (
            WaveformDigest(stats=[WaveformStat(label="CH1", point_count=1)])
            if with_digest
            else None
        )
        sent = []
        monkeypatch.setattr(
            service,
            "send",
            lambda user_text, **kwargs: sent.append(("send", user_text, kwargs)),
        )
        monkeypatch.setattr(
            service,
            "send_with_waveform",
            lambda user_text, _digest, **kwargs: sent.append(
                ("waveform", user_text, kwargs)
            ),
        )

        panel._on_digest_ready(digest)

        assert len(sent) == 1
        assert sent[0][0] == ("waveform" if with_digest else "send")
        assert sent[0][1] == "Check waveform"
        assert sent[0][2]["extra_context"] == "[Attachment: wave.txt]\nalpha"
        expected_text = "[Send Waveform] Check waveform" if with_digest else "Check waveform"
        assert panel._chat._user_bubbles[-1].text() == expected_text
        assert [card.toolTip() for card in panel._chat._user_attachment_cards] == [
            "wave.txt"
        ]
        assert panel._attachments == []
    finally:
        panel._task_tray_timer.stop()
        panel.close()
        panel.deleteLater()
        service.deleteLater()
        _app.processEvents()


def test_panel_attachment_file_size_limit_is_10_mib(
    isolated_store, monkeypatch, tmp_path
):
    accepted_path = tmp_path / "accepted.txt"
    rejected_path = tmp_path / "rejected.txt"
    accepted_path.write_text("accepted", encoding="utf-8")
    rejected_path.write_text("rejected", encoding="utf-8")
    sizes = {
        str(accepted_path): 2 * 1024 * 1024,
        str(rejected_path): 10 * 1024 * 1024 + 1,
    }
    real_getsize = os.path.getsize

    def fake_getsize(path):
        return sizes.get(os.fspath(path), real_getsize(path))

    monkeypatch.setattr("ui.ai.ai_assist_panel.os.path.getsize", fake_getsize)
    monkeypatch.setattr(
        "ui.ai.ai_assist_panel.QFileDialog.getOpenFileNames",
        lambda *args: ([str(accepted_path), str(rejected_path)], "Text (*.txt)"),
    )
    service = AIService(_settings())
    panel = AIAssistPanel(service)
    messages = []
    monkeypatch.setattr(panel._chat, "add_system_message", messages.append)
    try:
        panel._on_attach_clicked()
        _wait_for_attachments(panel)

        assert [item["name"] for item in panel._attachments] == ["accepted.txt"]
        assert any(
            "rejected.txt exceeds the 10 MiB limit." in message
            for message in messages
        )
    finally:
        panel._task_tray_timer.stop()
        panel.close()
        panel.deleteLater()
        service.deleteLater()
        _app.processEvents()


def test_panel_rejects_pdf_extracted_text_over_500_kib(
    isolated_store, monkeypatch, tmp_path
):
    pdf_path = tmp_path / "oversized.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n%%EOF")
    monkeypatch.setattr(
        "ui.ai.ai_assist_panel.QFileDialog.getOpenFileNames",
        lambda *args: ([str(pdf_path)], "PDF (*.pdf)"),
    )
    monkeypatch.setattr(
        AIAssistPanel,
        "_extract_pdf_text",
        staticmethod(lambda _path: "x" * (500 * 1024 + 1)),
    )
    service = AIService(_settings())
    panel = AIAssistPanel(service)
    messages = []
    monkeypatch.setattr(panel._chat, "add_system_message", messages.append)
    try:
        panel._on_attach_clicked()
        _wait_for_attachments(panel)

        assert panel._attachments == []
        assert messages == [
            "Reading 1 attachment(s) in the background…",
            "Attachment skipped: oversized.pdf; "
            "extracted text exceeds the 500 KiB limit.",
        ]
    finally:
        panel._task_tray_timer.stop()
        panel.close()
        panel.deleteLater()
        service.deleteLater()
        _app.processEvents()


def test_panel_extracts_text_pdf_and_rejects_blank_pdf(
    isolated_store, monkeypatch, tmp_path
):
    from pypdf import PdfReader
    from reportlab.pdfgen.canvas import Canvas

    pdf_path = tmp_path / "sample.pdf"
    canvas = Canvas(str(pdf_path))
    canvas.drawString(72, 720, "Hello PDF")
    canvas.drawString(72, 700, "Second line")
    canvas.showPage()
    canvas.drawString(72, 720, "Page two")
    canvas.save()
    PdfReader(str(pdf_path))

    blank_pdf_path = tmp_path / "blank.pdf"
    canvas = Canvas(str(blank_pdf_path))
    canvas.showPage()
    canvas.save()

    service = AIService(_settings())
    panel = AIAssistPanel(service)
    try:
        selected_paths = [str(pdf_path)]
        monkeypatch.setattr(
            "ui.ai.ai_assist_panel.QFileDialog.getOpenFileNames",
            lambda *args: (selected_paths, "PDF (*.pdf)"),
        )
        panel._on_attach_clicked()
        _wait_for_attachments(panel)

        assert len(panel._attachments) == 1
        chip = panel._attachments[0]["chip"]
        panel.show()
        _app.processEvents()
        name_label = chip.findChild(QLabel, "aiAttachmentName")
        assert name_label.text() == "sample.pdf"
        assert chip.findChild(QLabel, "aiAttachmentMeta").text() == (
            f"PDF · {panel._format_attachment_size(pdf_path.stat().st_size)}"
        )
        assert chip.findChild(QLabel, "aiAttachmentIconWrap").property("kind") == "pdf"
        assert chip.width() == 200
        assert chip.height() == 48
        assert not chip.grab().isNull()

        content = panel._attachments[0]["content"]
        assert "[Page 1]" in content
        assert "Hello PDF" in content
        assert "Second line" in content
        assert "[Page 2]" in content
        assert "Page two" in content

        sent = []
        monkeypatch.setattr(
            service,
            "send",
            lambda user_text, **kwargs: sent.append((user_text, kwargs)),
        )
        panel._input.setPlainText("Summarize this PDF")
        panel._on_send_clicked()
        assert sent[0][0] == "Summarize this PDF"
        assert "[Attachment: sample.pdf]" in sent[0][1]["extra_context"]
        assert "Hello PDF" in sent[0][1]["extra_context"]
        assert panel._attachments == []

        selected_paths[:] = [str(blank_pdf_path)]
        panel._on_attach_clicked()
        _wait_for_attachments(panel)
        assert panel._attachments == []
    finally:
        panel._task_tray_timer.stop()
        panel.close()
        panel.deleteLater()
        service.deleteLater()
        _app.processEvents()


def test_panel_pdf_extraction_runs_off_ui_thread(
    isolated_store, monkeypatch, tmp_path
):
    pdf_path = tmp_path / "blocked.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n%%EOF")
    started = threading.Event()
    release = threading.Event()

    def blocked_extract(_path):
        started.set()
        if not release.wait(2):
            raise RuntimeError("Timed out waiting to release PDF extraction")
        return "[Page 1]\nPDF text"

    monkeypatch.setattr(
        AIAssistPanel, "_extract_pdf_text", staticmethod(blocked_extract)
    )
    monkeypatch.setattr(
        "ui.ai.ai_assist_panel.QFileDialog.getOpenFileNames",
        lambda *args: ([str(pdf_path)], "PDF (*.pdf)"),
    )
    service = AIService(_settings())
    panel = AIAssistPanel(service)
    try:
        panel._on_attach_clicked()
        assert started.wait(1)
        assert panel._attachment_thread is not None
        assert panel._attachments == []
        release.set()
        _wait_for_attachments(panel)
        assert panel._attachments[0]["content"] == "[Page 1]\nPDF text"
    finally:
        release.set()
        if panel._attachment_thread is not None:
            _wait_for_attachments(panel)
        panel._task_tray_timer.stop()
        panel.close()
        panel.deleteLater()
        service.deleteLater()
        _app.processEvents()


def test_chat_stream_coalesces_updates_and_renders_markdown_once(monkeypatch):
    chat = ChatView()
    calls = []
    original = _MarkdownBubble.set_markdown

    def counted_set_markdown(self, text):
        calls.append(text)
        return original(self, text)

    monkeypatch.setattr(_MarkdownBubble, "set_markdown", counted_set_markdown)
    try:
        chat.resize(360, 500)
        chat.show()
        bubble = chat.begin_stream_message()
        assert len(calls) == 1
        chunks = [
            "## Test plan\n\n",
            "| Item | Value |\n",
            "|---|---|\n",
            "| Efficiency | 85% |\n",
        ]
        for _ in range(20):
            for chunk in chunks:
                chat.append_stream_delta(chunk)
        assert len(calls) == 1
        QTest.qWait(150)
        assert len(calls) == 1
        expected = "".join(chunks * 20)
        assert bubble._stream_view is not None
        assert bubble._stream_view.toPlainText() == expected + " ▍"

        chat.end_stream_message(expected)
        assert calls == ["▍", expected]
        assert bubble._stream_view is None
        assert bubble._raw_text == expected
        assert not chat._stream_flush_timer.isActive()
    finally:
        chat._stream_flush_timer.stop()
        chat.close()
        chat.deleteLater()
        _app.processEvents()


@pytest.mark.qt
def test_script_draft_preview_uses_diff_and_empty_canvas_tree(isolated_store):
    service = AIService(_settings())
    panel = AIAssistPanel(service)
    old_nodes = [{"node_type": "Delay", "uid": "delay", "params": {"seconds": 1}}]
    new_nodes = [{"node_type": "Delay", "uid": "delay", "params": {"seconds": 2}}]
    draft_id = service.draft_registry.register(
        SimpleNamespace(
            ok=True,
            kind=SCRIPT_DRAFT,
            payload=ScriptDraft(title="Timing update", sequence=new_nodes),
        )
    )
    try:
        panel.set_draft_preview_getters(
            sequence_data_getter=lambda: {"sequence": old_nodes},
        )
        preview = panel._draft_preview_text(draft_id)
        assert "Draft: Timing update" in preview
        assert "~ [MOD] Delay @ 1 (uid=delay) | seconds: 1 -> 2" in preview
        assert "Unchanged: 0 nodes" in preview

        panel.set_draft_preview_getters(sequence_data_getter=lambda: {"sequence": []})
        empty_preview = panel._draft_preview_text(draft_id)
        assert "New sequence: current canvas is empty." in empty_preview
        assert "- Delay (seconds=2)" in empty_preview
    finally:
        panel._task_tray_timer.stop()
        panel.close()
        panel.deleteLater()
        service.deleteLater()
        _app.processEvents()


@pytest.mark.qt
def test_config_draft_preview_only_lists_changed_fields(isolated_store):
    service = AIService(_settings())
    panel = AIAssistPanel(service)
    draft_id = service.draft_registry.register(
        SimpleNamespace(
            ok=True,
            kind=CONFIG_DRAFT,
            payload=ConfigDraft(
                target_page="power",
                title="Power update",
                payload={"voltage": 3.3, "current": 0.1},
            ),
        )
    )
    try:
        panel.set_draft_preview_getters(
            test_config_getter=lambda: {"voltage": 3.0, "current": 0.1},
        )
        preview = panel._draft_preview_text(draft_id)
        assert "voltage: 3.0 -> 3.3" in preview
        assert "current:" not in preview
        assert "changed fields only" in preview
    finally:
        panel._task_tray_timer.stop()
        panel.close()
        panel.deleteLater()
        service.deleteLater()
        _app.processEvents()


@pytest.mark.qt
def test_canvas_ai_apply_load_failure_discards_new_snapshot(monkeypatch):
    canvas = SequenceCanvas()
    canvas.load_from_nodes([Delay(uid="original", seconds=1.0)])
    canvas.apply_ai_sequence([Delay(uid="first", seconds=2.0)])
    snapshots_before_failure = list(canvas._ai_apply_snapshots)

    def fail_load(_nodes):
        raise RuntimeError("load failed")

    monkeypatch.setattr(canvas, "load_from_nodes", fail_load)
    try:
        with pytest.raises(RuntimeError, match="load failed"):
            canvas.apply_ai_sequence([Delay(uid="second", seconds=3.0)])
        assert canvas._ai_apply_snapshots == snapshots_before_failure
        assert canvas.can_undo_ai_apply() is True
        assert canvas.undo_ai_btn.isEnabled() is True
    finally:
        canvas.close()
        canvas.deleteLater()
        _app.processEvents()


@pytest.mark.qt
def test_canvas_ai_apply_snapshot_undo_and_running_guard():
    canvas = SequenceCanvas()
    original = Delay(uid="original", seconds=1.0)
    canvas.load_from_nodes([original])
    try:
        canvas.apply_ai_sequence([Delay(uid="first", seconds=2.0)])
        canvas.apply_ai_sequence([Delay(uid="second", seconds=3.0)])
        assert canvas.can_undo_ai_apply() is True
        assert canvas.undo_ai_btn.isEnabled() is True

        canvas.set_running_state(True)
        assert canvas.can_undo_ai_apply() is False
        assert canvas.undo_ai_btn.isEnabled() is False
        assert canvas.undo_last_ai_apply()[0] is False
        canvas.set_running_state(False)

        assert canvas.undo_last_ai_apply()[0] is True
        assert [node.uid for node in canvas.get_sequence()] == ["first"]
        assert canvas.undo_last_ai_apply()[0] is True
        restored = canvas.get_sequence()
        assert [node.uid for node in restored] == ["original"]
        assert restored[0] is not original
        assert restored[0].params["seconds"] == 1.0
        assert canvas.can_undo_ai_apply() is False

        for index in range(12):
            canvas.apply_ai_sequence([Delay(uid=f"step-{index}", seconds=1.0)])
        assert len(canvas._ai_apply_snapshots) == 10
    finally:
        canvas.close()
        canvas.deleteLater()
        _app.processEvents()
