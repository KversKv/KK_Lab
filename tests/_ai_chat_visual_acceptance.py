from __future__ import annotations

import os
import sys
import tempfile
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import resource_path
from core.instruments import InstrumentManager
from log_config import get_logger

_TEMP = tempfile.TemporaryDirectory(prefix="kk_lab_ai_visual_")


def _isolated_user_data(*parts):
    path = os.path.join(_TEMP.name, *parts)
    os.makedirs(path, exist_ok=True)
    return path


resource_path.get_user_data_dir = _isolated_user_data
InstrumentManager.connect_async = lambda self, *args, **kwargs: None

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from core.ai.ai_service import AIService
from core.ai.config import AISettings
from ui.ai.ai_assist_panel import AIAssistPanel
from ui.main_window import MainWindow
from ui.widgets.config_memory import ConfigMemory

ConfigMemory.bind = lambda self, *args, **kwargs: None
ConfigMemory.watch = lambda self, *args, **kwargs: None
ConfigMemory.restore = lambda self: None
ConfigMemory.save_now = lambda self: None

logger = get_logger(__name__)
app = QApplication.instance() or QApplication([])
window = MainWindow(with_ai=False)
service = AIService(AISettings(telemetry_enabled=False, trace_enabled=False))
panel = AIAssistPanel(service, parent=window)
panel.setWindowFlags(Qt.Window)
output_dir = os.path.join(resource_path.get_resource_base(), "Temp_Docs", "ai_chat_visual")
os.makedirs(output_dir, exist_ok=True)


def capture(width: int, scenario: str) -> None:
    panel.resize(width, 1100)
    panel.show()
    QTest.qWait(100)
    path = os.path.join(output_dir, f"{scenario}_{width}.png")
    if not panel.grab().save(path):
        raise RuntimeError(f"Failed to save {path}")
    logger.info("AI visual capture: %s", path)


def reset() -> None:
    panel._chat.clear()
    panel._transcript.clear()


for panel_width in (360, 480):
    reset()
    panel._chat.add_user_message("Check CH1.")
    panel._chat.add_user_message(
        "Review the complete regulation sequence with channel synchronization, "
        "measurement evidence, threshold decisions, and a detailed explanation "
        "of the final result without truncating the last line.",
        attachment_names=["CH1_regulation_evidence.pdf", "measurement_notes.md"],
    )
    capture(panel_width, "user")

    reset()
    panel._chat.begin_stream_message()
    panel._chat.append_stream_delta(
        "## Live regulation analysis\n\n"
        "The committed heading and paragraph are already rendered with **rich text**.\n\n"
        "```python\nfor channel in channels:\n"
        "    configure_power_channel(channel, voltage=3.3)\n"
        "    result = read_power_channel(channel)\n```\n\n"
        "Streaming continues with `MEAS:VOLT?`, **inline markup**, and a live cursor"
    )
    QTest.qWait(140)
    capture(panel_width, "streaming")
    panel._chat.discard_stream_message()

    reset()
    panel._chat.add_ai_message(
        "## Regulation summary\n\n"
        "The measured range is **0.2~2.5 mA**, settling in ~0.409 s. "
        "Use `SOUR:VOLT 3.3` and keep the original single tilde characters.\n\n"
        "> Evidence was captured after the output stabilized.\n\n"
        "| Channel | Reading | Description |\n"
        "|---|---|---|\n"
        "| CH1 | 1.802 V | F1-CH1 I (channel current) |\n"
        "| CH2 | -0.5 mA | Active load reading |\n"
        "| CH3 | 0.000 V | Zero reading |\n"
        "| Efficiency | 85% | Valid linear region |\n\n"
        "```scpi\n:SOURce:VOLTage 3.3\n:OUTPut ON\n"
        ":MEASure:CURRent? # Read channel current\n```\n\n"
        "Final checks:\n\n- No clipped text\n- No oversized table rows\n"
        "1. Copy the response\n2. Archive the evidence\n\n---"
    )
    capture(panel_width, "complete")

    reset()
    panel._chat.add_action_confirm(
        "configure_power_channel",
        "Set CH1 to 3.3 V with a 0.2 A current limit, then enable the output.",
        "high",
        {"channel": 1, "voltage": 3.3, "current": 0.2, "enabled": True},
    )
    panel._chat.add_analysis_message(
        SimpleNamespace(
            severity="medium",
            confidence=0.87,
            summary="The output reached the target after a short settling interval.",
            evidence=["CH1 settled at 1.802 V", "Peak load remained below 2.5 mA"],
            possible_causes=["Load capacitance increased the settling time"],
            suggested_actions=["Keep the current limit", "Repeat the measurement with a longer settle window"],
        )
    )
    panel._chat.add_task_card("task-42", "done", "Background regulation test completed.", auto_resume=True)
    panel._chat.add_system_message("Test config draft applied.")
    capture(panel_width, "cards")

panel._task_tray_timer.stop()
panel.close()
window.close()
service.deleteLater()
app.processEvents()
logger.info("AI visual acceptance captures completed: %s", output_dir)
