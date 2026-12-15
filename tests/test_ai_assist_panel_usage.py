# -*- coding: utf-8 -*-
from __future__ import annotations

import os
import sys

import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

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
        assert [item["name"] for item in panel._attachments] == [
            "notes.md",
            "log.txt",
        ]
        assert panel._attachments_area.isVisibleTo(panel)

        txt_key = os.path.normcase(os.path.abspath(str(txt_path)))
        panel._remove_attachment(txt_key)
        assert [item["name"] for item in panel._attachments] == ["notes.md"]

        panel._on_attach_clicked()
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
        assert "Attachments: notes.md, log.txt" in panel._chat._user_bubbles[-1].text()

        panel._input.setPlainText("Follow up")
        panel._on_send_clicked()
        assert sent[1] == ("Follow up", {"extra_context": ""})
    finally:
        panel._task_tray_timer.stop()
        panel.close()
        panel.deleteLater()
        service.deleteLater()
        _app.processEvents()


def test_panel_extracts_text_pdf_and_rejects_blank_pdf(
    isolated_store, monkeypatch, tmp_path
):
    from reportlab.pdfgen.canvas import Canvas

    pdf_path = tmp_path / "sample.pdf"
    canvas = Canvas(str(pdf_path))
    canvas.drawString(72, 720, "Hello PDF")
    canvas.drawString(72, 700, "Second line")
    canvas.showPage()
    canvas.drawString(72, 720, "Page two")
    canvas.save()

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
        assert panel._attachments == []
    finally:
        panel._task_tray_timer.stop()
        panel.close()
        panel.deleteLater()
        service.deleteLater()
        _app.processEvents()
