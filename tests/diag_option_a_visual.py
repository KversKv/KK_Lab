import os
import sys
import tempfile

os.environ.pop("QT_QPA_PLATFORM", None)
os.environ["QT_SCALE_FACTOR"] = "1"
os.environ["KK_LAB_WITH_AI"] = "1"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import resource_path
from core.instruments import InstrumentManager

_VISUAL_USER_DATA = tempfile.TemporaryDirectory(prefix="kk_lab_option_a_visual_")


def _isolated_user_data_dir(*parts):
    path = os.path.join(_VISUAL_USER_DATA.name, *parts)
    os.makedirs(path, exist_ok=True)
    return path


resource_path.get_user_data_dir = _isolated_user_data_dir
InstrumentManager.connect_async = lambda self, *args, **kwargs: None

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from log_config import get_logger
from ui.main_window import MainWindow

logger = get_logger(__name__)
_OUTPUT_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "Temp_Docs", "ui_option_a")
os.makedirs(_OUTPUT_DIR, exist_ok=True)


def _wait(milliseconds=250):
    QTest.qWait(milliseconds)
    QApplication.processEvents()


def _save_pixmap(pixmap, filename):
    path = os.path.join(_OUTPUT_DIR, filename)
    if pixmap.isNull() or not pixmap.save(path):
        raise RuntimeError(f"Failed to save screenshot: {path}")
    logger.info("Saved visual artifact: %s", path)


def _save_window(win, filename):
    _save_pixmap(win.grab(), filename)


def _check_connection_rows(analyser, size_label):
    tag_positions = []
    for slot, widgets in analyser.conn_widgets.items():
        tag = widgets["tag"]
        if tag.width() != 20 or not (tag.alignment() & Qt.AlignLeft):
            raise RuntimeError(f"{size_label} slot {slot}: tag width/alignment regressed")
        tag_positions.append(tag.x())
        names = ["tag", "status", "combo", "search_btn", "connect_btn"]
        ordered = [widgets[name] for name in names]
        for index, (left, right) in enumerate(zip(ordered, ordered[1:])):
            gap = right.x() - (left.x() + left.width())
            if gap != 8:
                geometry = ", ".join(
                    f"{name}=({widget.x()},{widget.width()})"
                    for name, widget in zip(names, ordered)
                )
                raise RuntimeError(
                    f"{size_label} slot {slot}: {names[index]}->{names[index + 1]} "
                    f"gap {gap}; {geometry}; parent={tag.parentWidget().width()}"
                )
        if not 260 <= widgets["combo"].width() <= 560:
            raise RuntimeError(
                f"{size_label} slot {slot}: combo width {widgets['combo'].width()} out of range"
            )
        if widgets["search_btn"].width() != 40 or widgets["connect_btn"].width() != 110:
            raise RuntimeError(f"{size_label} slot {slot}: action buttons were compressed")
    if len(set(tag_positions)) != 1:
        raise RuntimeError(f"{size_label}: A/B tags are not left aligned")


def _write_collage(items):
    scaled = []
    for label, pixmap in items:
        image = pixmap.toImage()
        image = image.scaled(
            image.width() * 4,
            image.height() * 4,
            Qt.IgnoreAspectRatio,
            Qt.FastTransformation,
        )
        scaled.append((label, image))
    width = max(image.width() for _label, image in scaled) + 24
    height = sum(image.height() + 34 for _label, image in scaled) + 12
    canvas = QImage(width, height, QImage.Format_ARGB32)
    canvas.fill(QColor("#090b0e"))
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.Antialiasing, False)
    painter.setFont(QFont("Segoe UI", 10))
    y = 6
    for label, image in scaled:
        painter.setPen(QColor("#d7dde8"))
        painter.drawText(QRectF(12, y, width - 24, 22), Qt.AlignVCenter, label)
        painter.drawImage(12, y + 24, image)
        y += image.height() + 34
    painter.end()
    path = os.path.join(_OUTPUT_DIR, "06_border_4x_collage.png")
    if not canvas.save(path):
        raise RuntimeError(f"Failed to save screenshot: {path}")
    logger.info("Saved visual artifact: %s", path)


def main():
    app = QApplication(sys.argv)
    win = MainWindow(with_ai=True)
    win.setAttribute(Qt.WA_DontShowOnScreen, True)
    win.show()
    win.top_bar.ai_panel_button.setChecked(True)
    _wait(400)
    win.resize(1600, 900)
    _wait(300)

    analyser = win.n6705c_analyser_ui
    if analyser.empty_state_host.isHidden() or analyser.channel_tabs.isVisible():
        raise RuntimeError("Disconnected empty-state visibility contract failed")
    _check_connection_rows(analyser, "1600x900")
    _save_window(win, "01_analyser_ai_1600x900.png")

    analyser.channel_tabs.setVisible(True)
    analyser.channel_layout_switcher.setVisible(True)
    _wait(100)
    layout_switcher_pixmap = analyser.channel_layout_switcher.grab()
    analyser.channel_tabs.setVisible(False)
    _wait(100)

    border_items = [
        ("Selected navigation", win.nav.n6705c_power_analyzer_btn.grab()),
        ("Active AI top-bar button", win.top_bar.ai_panel_button.grab()),
        (
            "Active Analyser suite tab",
            win.n6705c_suite_ui._title_bar._tab_buttons["analyser"].grab(),
        ),
        ("Connect button", analyser.conn_widgets["A"]["connect_btn"].grab()),
        ("Single / Quad layout switcher", layout_switcher_pixmap),
    ]

    win.nav._animate_sidebar(True)
    _wait(300)
    _save_window(win, "02_sidebar_expanded.png")
    win.nav._animate_sidebar(False)
    _wait(300)

    win.n6705c_suite_ui.switch_page("datalog")
    _wait(400)
    _save_window(win, "03_datalog_1600x900.png")
    border_items.append(
        ("Active Datalog rail button", win.n6705c_datalog_ui.rail_instrument_btn.grab())
    )

    win.n6705c_suite_ui.switch_page("analyser")
    win.resize(1280, 760)
    _wait(400)
    _check_connection_rows(analyser, "1280x760")
    _save_window(win, "04_analyser_ai_1280x760.png")

    win.resize(966, 640)
    _wait(400)
    _check_connection_rows(analyser, "966x640")
    win.resize(1280, 760)
    _wait(300)

    win.top_bar.compact_view_button.setChecked(True)
    _wait(400)
    if not analyser.empty_state_host.isHidden():
        raise RuntimeError("Empty-state card must be hidden in compact view")
    _save_window(win, "05_compact_disconnected.png")
    win.top_bar.pin_button.setChecked(True)
    _wait()
    border_items.extend([
        ("Active Compact View button", win.top_bar.compact_view_button.grab()),
        ("Active Always on Top button", win.top_bar.pin_button.grab()),
    ])
    _write_collage(border_items)

    win.close()
    app.processEvents()
    os._exit(0)


if __name__ == "__main__":
    main()
