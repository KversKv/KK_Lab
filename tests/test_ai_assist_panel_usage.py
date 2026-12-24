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

from PySide6.QtCore import QCoreApplication, QEvent  # noqa: E402
from PySide6.QtGui import QInputMethodEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QPlainTextEdit, QPushButton  # noqa: E402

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
from ui.ai.ai_assist_panel import AIAssistPanel, _InputEdit  # noqa: E402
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


def _wait_until(predicate, timeout_ms=2000):
    for _ in range(timeout_ms // 20):
        if predicate():
            return True
        QTest.qWait(20)
    return predicate()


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


def test_chat_stream_coalesces_updates_and_renders_markdown_incrementally(monkeypatch):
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
        assert calls == []
        chunks = [
            "## Test plan\n\n",
            "| Item | Value |\n",
            "|---|---|\n",
            "| Efficiency | 85% |\n",
        ]
        for _ in range(20):
            for chunk in chunks:
                chat.append_stream_delta(chunk)
        assert bubble._raw_text == ""
        QTest.qWait(150)
        assert calls == []
        expected = "".join(chunks * 20)
        assert bubble._raw_text == expected
        assert len(bubble._committed_blocks) >= 1
        committed_widget = bubble._committed_blocks[0].widget
        assert "Test plan" in committed_widget.toPlainText()
        assert bubble._stream_view is not None
        assert "<table" in bubble._stream_view.toHtml().lower()
        assert "▍" in bubble._stream_view.toPlainText()
        assert "| Efficiency |" not in bubble._stream_view.toPlainText()

        committed_id = id(committed_widget)
        chat.append_stream_delta("\nStreaming **tail")
        QTest.qWait(120)
        assert id(bubble._committed_blocks[0].widget) == committed_id
        assert "tail" in bubble._stream_view.toPlainText()
        assert "**tail" not in bubble._stream_view.toPlainText()
        assert "font-weight:" in bubble._stream_view.toHtml()

        final_text = chat._stream_text
        chat.end_stream_message(final_text)
        assert calls == []
        assert bubble._stream_view is None
        assert bubble._raw_text == final_text
        assert not chat._stream_flush_timer.isActive()
    finally:
        chat._stream_flush_timer.stop()
        chat.close()
        chat.deleteLater()
        _app.processEvents()


def test_chat_stream_freezes_closed_code_widget_and_avoids_final_rebuild(monkeypatch):
    chat = ChatView()
    rebuilds = []
    monkeypatch.setattr(
        _MarkdownBubble,
        "set_markdown",
        lambda self, text: rebuilds.append(text),
    )
    try:
        chat.resize(360, 500)
        chat.show()
        bubble = chat.begin_stream_message()
        chat.append_stream_delta("Before\n\n```python\nvalue = 1\n```\n")
        QTest.qWait(120)
        code_entry = next(entry for entry in bubble._committed_blocks if entry.kind == "code")
        code_id = id(code_entry.widget)

        chat.append_stream_delta("After\n\nAnother paragraph")
        QTest.qWait(120)
        assert id(code_entry.widget) == code_id
        assert code_entry.widget._editor.toPlainText() == "value = 1"
        final_text = chat._stream_text
        chat.end_stream_message(final_text)
        assert id(code_entry.widget) == code_id
        assert rebuilds == []
    finally:
        chat._stream_flush_timer.stop()
        chat.close()
        chat.deleteLater()
        _app.processEvents()


def test_chat_active_code_block_updates_in_place_before_freezing():
    chat = ChatView()
    try:
        chat.resize(360, 500)
        chat.show()
        bubble = chat.begin_stream_message()
        chat.append_stream_delta("```python\nvalue = 1\n")
        assert _wait_until(
            lambda: bubble._tail_entry is not None and bubble._tail_entry.kind == "code"
        )
        code_widget = bubble._tail_entry.widget
        code_id = id(code_widget)
        initial_height = code_widget._editor.height()

        chat.append_stream_delta("other = 2\n")
        assert _wait_until(lambda: "other = 2" in code_widget._editor.toPlainText())
        assert bubble._tail_entry.kind == "code"
        assert id(bubble._tail_entry.widget) == code_id
        assert code_widget._editor.toPlainText() == "value = 1\nother = 2"
        assert code_widget._editor.height() >= initial_height

        chat.append_stream_delta("```\nAfter code")
        assert _wait_until(
            lambda: bool(bubble._committed_blocks)
            and bubble._tail_entry is not None
            and bubble._tail_entry.kind == "md"
        )
        assert id(bubble._committed_blocks[-1].widget) == code_id
        assert bubble._tail_entry.kind == "md"
        assert code_widget._editor.toPlainText() == "value = 1\nother = 2"
    finally:
        chat._stream_flush_timer.stop()
        chat.close()
        chat.deleteLater()
        _app.processEvents()


def test_chat_finish_and_discard_flush_pending_delta_without_full_rebuild(monkeypatch):
    chat = ChatView()
    rebuilds = []
    original = _MarkdownBubble.set_markdown

    def counted_set_markdown(self, text):
        rebuilds.append(text)
        return original(self, text)

    monkeypatch.setattr(_MarkdownBubble, "set_markdown", counted_set_markdown)
    try:
        chat.resize(360, 500)
        chat.show()
        bubble = chat.begin_stream_message()
        chat.append_stream_delta("Final **pending** text")
        chat.end_stream_message("Final **pending** text")
        assert rebuilds == []
        assert bubble._raw_text == "Final **pending** text"
        assert "pending" in bubble._committed_blocks[-1].widget.toPlainText()
        assert "▍" not in bubble._committed_blocks[-1].widget.toPlainText()

        stopped = chat.begin_stream_message()
        chat.append_stream_delta("Stopped **pending** text")
        chat.discard_stream_message()
        assert rebuilds == []
        assert stopped._raw_text == "Stopped **pending** text"
        assert "pending" in stopped._committed_blocks[-1].widget.toPlainText()
        assert "▍" not in stopped._committed_blocks[-1].widget.toPlainText()
    finally:
        chat._stream_flush_timer.stop()
        chat.close()
        chat.deleteLater()
        _app.processEvents()


def test_chat_user_bubbles_fit_short_long_and_attachment_layouts():
    chat = ChatView()
    try:
        chat.resize(360, 500)
        chat.show()
        chat.add_user_message("Hi")
        short = chat._user_bubbles[-1]
        long_text = (
            "Review the complete regulation sequence with channel synchronization, "
            "measurement evidence, and a detailed explanation of every threshold. "
            "请检查所有通道在扫描过程中的输出与测量结果，确保最后一行完整显示。"
        )
        chat.add_user_message(long_text)
        plain_long_label = chat._user_bubbles[-1]
        chat.add_user_message(long_text, attachment_names=["evidence.pdf", "notes.md"])
        long_label = chat._user_bubbles[-1]
        _app.processEvents()

        assert short.width() < plain_long_label.width()
        assert plain_long_label.height() >= plain_long_label.heightForWidth(plain_long_label.width())
        assert short.width() < long_label.width()
        assert long_label.width() <= int(chat._available_width() * 0.86) + 1
        assert long_label.height() >= long_label.heightForWidth(long_label.width())
        assert long_label.height() < 300
        assert all(card.width() <= chat._available_width() for card in chat._user_attachment_cards)
        chat.resize(480, 500)
        _app.processEvents()
        assert long_label.height() >= long_label.heightForWidth(long_label.width())
    finally:
        chat.close()
        chat.deleteLater()
        _app.processEvents()


def test_chat_short_cjk_and_english_bubbles_remain_single_line_and_compact():
    chat = ChatView()
    try:
        chat.resize(360, 500)
        chat.show()
        chat.add_user_message("你好")
        cjk = chat._user_bubbles[-1]
        chat.add_user_message("Check CH1.")
        english = chat._user_bubbles[-1]
        _app.processEvents()

        for label, text in ((cjk, "你好"), (english, "Check CH1.")):
            chat._fit_user_bubble(label)
            unwrapped_height = label.heightForWidth(chat._available_width())
            assert label.height() <= unwrapped_height + 2
            assert label.width() <= label.fontMetrics().horizontalAdvance(text) + 44
            assert label.height() >= label.heightForWidth(label.width())
    finally:
        chat.close()
        chat.deleteLater()
        _app.processEvents()


def test_ai_footer_copy_feedback_locks_hover_icon_until_timeout():
    chat = ChatView()
    try:
        chat.resize(360, 500)
        chat.show()
        bubble = chat.add_ai_message("Copy **this** response")
        footer = bubble._content_layout.itemAt(1).widget()
        buttons = footer.findChildren(QPushButton)
        assert len(buttons) == 4
        assert all(button.objectName() == "aiFooterBtn" for button in buttons)
        copy = next(button for button in buttons if button.text() == "Copy")

        copy.click()
        copied_icon_key = copy.icon().cacheKey()
        assert copy.text() == "Copied"
        assert copy._icon_filter.locked
        QApplication.sendEvent(copy, QEvent(QEvent.Type.Leave))
        QApplication.sendEvent(copy, QEvent(QEvent.Type.Enter))
        assert copy.text() == "Copied"
        assert copy.icon().cacheKey() == copied_icon_key

        QTest.qWait(1600)
        assert copy.text() == "Copy"
        assert not copy._icon_filter.locked
        assert copy.icon().cacheKey() != copied_icon_key
    finally:
        chat.close()
        chat.deleteLater()
        _app.processEvents()


def test_chat_table_and_short_reply_height_are_bounded_without_overflow():
    chat = ChatView()
    try:
        chat.resize(360, 500)
        chat.show()
        bubble = chat.add_ai_message(
            "Short final line\n\n"
            "| Channel | Value | Description |\n|---|---|---|\n"
            "| CH1 | 1.802 V | F1-CH1 I (channel current) |\n"
            "| CH2 | 0.000 V | Standby current |"
        )
        _app.processEvents()
        table_view = next(
            entry.widget for entry in bubble._committed_blocks if entry.kind == "table"
        )
        assert table_view.height() < 240
        assert table_view.height() >= table_view.document().size().height()
        assert table_view.minimumSizeHint().width() == 0
        assert bubble.minimumSizeHint().width() <= chat.viewport().width()
        first_view = bubble._committed_blocks[0].widget
        assert first_view.height() >= first_view.document().size().height()
        assert first_view.verticalScrollBar().maximum() == 0
    finally:
        chat.close()
        chat.deleteLater()
        _app.processEvents()


def test_chat_clear_detaches_widgets_and_smart_scroll_yields_to_user():
    chat = ChatView()
    try:
        chat.resize(360, 260)
        chat.show()
        for index in range(10):
            chat.add_ai_message(f"Message {index}\n\n" + "Long content " * 20)
        QTest.qWait(100)
        bar = chat.verticalScrollBar()
        assert bar.maximum() > 0
        bubble = chat.begin_stream_message()
        chat._scroll_by_wheel(120)
        _app.processEvents()
        assert not chat._auto_scroll_enabled
        old_value = bar.value()
        chat.append_stream_delta("New streaming content")
        QTest.qWait(120)
        assert bar.value() == old_value
        assert bar.value() < bar.maximum()

        old_row = bubble._row
        chat.clear()
        assert not old_row.isVisible()
        assert old_row.parent() is None
        assert chat._user_bubbles == []
    finally:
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


@pytest.mark.qt
def test_input_edit_hides_placeholder_during_ime_preedit():
    placeholder = "Ask a question, Enter to send / Shift+Enter for new line"
    edit = _InputEdit()
    edit.setPlaceholderText(placeholder)
    try:
        edit.resize(360, 80)
        edit.show()
        _app.processEvents()
        assert edit.placeholderText() == placeholder
        assert QPlainTextEdit.placeholderText(edit) == placeholder

        QCoreApplication.sendEvent(edit, QInputMethodEvent("nihao", []))
        _app.processEvents()
        assert edit.document().isEmpty()
        assert edit.placeholderText() == placeholder
        assert QPlainTextEdit.placeholderText(edit) == ""

        # Canceling IME composition restores the native placeholder immediately.
        QCoreApplication.sendEvent(edit, QInputMethodEvent("", []))
        _app.processEvents()
        assert QPlainTextEdit.placeholderText(edit) == placeholder

        # Preedit followed by committing Chinese text restores placeholder for future clear().
        QCoreApplication.sendEvent(edit, QInputMethodEvent("ni", []))
        _app.processEvents()
        assert QPlainTextEdit.placeholderText(edit) == ""

        commit = QInputMethodEvent()
        commit.setCommitString("你好")
        QCoreApplication.sendEvent(edit, commit)
        _app.processEvents()
        assert edit.toPlainText() == "你好"
        assert QPlainTextEdit.placeholderText(edit) == placeholder

        edit.clear()
        _app.processEvents()
        assert QPlainTextEdit.placeholderText(edit) == placeholder
    finally:
        edit.close()
        edit.deleteLater()
        _app.processEvents()


@pytest.mark.qt
def test_user_bubble_height_is_stable_across_vertical_and_horizontal_resizes():
    chat = ChatView()
    try:
        chat.resize(380, 560)
        chat.show()
        _app.processEvents()

        chat.add_user_message("你好")
        chat.add_user_message(
            "这是一条较长的用户消息，用来验证拉高窗口与窄宽切换时气泡高度完全稳定且可回缩。"
        )
        ai_bubble = chat.add_ai_message("AI reply line to confirm vertical resize stability.")
        _app.processEvents()

        short_bubble, long_bubble = chat._user_bubbles
        initial_short = short_bubble.size()
        initial_long = long_bubble.size()
        initial_ai_h = ai_bubble._md_views[0].height()

        # Repeated vertical-only resizes must never grow bubble height.
        for step in range(1, 25):
            chat.resize(380, 560 + step * 15)
            _app.processEvents()

        assert short_bubble.size() == initial_short
        assert long_bubble.size() == initial_long
        assert ai_bubble._md_views[0].height() == initial_ai_h

        # Narrowing wraps taller; widening back restores exact original size.
        chat.resize(220, 920)
        _app.processEvents()
        narrow_long = long_bubble.size()
        assert narrow_long.width() < initial_long.width()
        assert narrow_long.height() > initial_long.height()

        chat.resize(380, 920)
        _app.processEvents()
        assert long_bubble.size() == initial_long
        assert short_bubble.size() == initial_short
    finally:
        chat._stream_flush_timer.stop()
        chat.close()
        chat.deleteLater()
        _app.processEvents()


@pytest.mark.qt
def test_main_window_restores_persisted_ai_panel_width_on_reopen(
    isolated_store, monkeypatch
):
    from PySide6.QtCore import QRect

    from core.instruments import InstrumentManager
    from ui.ai import panel_state
    from ui.main_window import MainWindow
    from ui.widgets.config_memory import ConfigMemory

    monkeypatch.setattr(panel_state, "get_user_data_dir", store.get_user_data_dir)
    monkeypatch.setattr(InstrumentManager, "connect_async", lambda self, *a, **kw: None)
    monkeypatch.setattr(ConfigMemory, "bind", lambda self, *a, **kw: None)
    monkeypatch.setattr(ConfigMemory, "watch", lambda self, *a, **kw: None)
    monkeypatch.setattr(ConfigMemory, "restore", lambda self: None)
    monkeypatch.setattr(ConfigMemory, "save_now", lambda self: None)
    monkeypatch.setattr(
        MainWindow,
        "_restore_window_geometry",
        lambda self: (
            setattr(self, "_restore_maximized", False),
            self.setGeometry(QRect(40, 40, 1600, 860)),
        ),
    )

    panel_state.save_panel_state(True, 567)

    window = MainWindow(with_ai=True)
    try:
        window.show()
        for _ in range(5):
            _app.processEvents()
        assert window.ai_panel is not None
        assert window.ai_panel.isVisible()
        assert window.ai_panel.width() == 567
        assert window._ai_panel_width == 567

        # Re-saving on close preserves the restored width.
        window._save_ai_panel_state()
        assert panel_state.load_panel_state() == (True, 567)
    finally:
        window.close()
        window.deleteLater()
        _app.processEvents()
