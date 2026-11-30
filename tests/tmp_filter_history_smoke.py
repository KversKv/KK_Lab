import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication

app = QApplication([])

from log_config import get_logger
from ui.modules.serialCom_module.serial_log_panel import SerialLogPanel

logger = get_logger(__name__)

p = SerialLogPanel()
p.filter_input.setText("alpha")
p.apply_filter()
p.filter_input.setText("beta")
p.apply_filter()
p.filter_input.setText("alpha")
p.apply_filter()
assert SerialLogPanel.filter_history == ["alpha", "beta"], SerialLogPanel.filter_history
assert p.filter_input.text() == "alpha"

p.filter_input.setText("draft")
p._filter_hist_nav_move(older=True)
assert p.filter_input.text() == "alpha"
p._filter_hist_nav_move(older=True)
assert p.filter_input.text() == "beta"
p._filter_hist_nav_move(older=False)
assert p.filter_input.text() == "alpha"
p._filter_hist_nav_move(older=False)
assert p.filter_input.text() == "draft"

p.filter_input.setText("typing")
p.filter_history_combo.showPopup()
assert p.filter_history_combo.count() == 2
assert p.filter_input.text() == "typing"
p.filter_history_combo.hidePopup()

p2 = SerialLogPanel(filter_mode="simple")
p2.filter_input.setText("gamma")
p2.apply_filter()
assert SerialLogPanel.filter_history[0] == "gamma"
p.filter_history_combo.showPopup()
assert p.filter_history_combo.count() == 3
p.filter_history_combo.hidePopup()

for i in range(60):
    p.filter_input.setText(f"k{i}")
    p.apply_filter()
assert len(SerialLogPanel.filter_history) == 50

p.set_filter_visible(True)
p.set_filter_visible(False)
assert p.filter_input.text() == ""
assert p._filter_hist_nav_idx == -1

logger.info("filter history smoke OK")
