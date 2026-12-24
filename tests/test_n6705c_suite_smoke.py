#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""N6705CSuiteWindow 冒烟：建窗 → 切换两页 → 自动关闭。"""

import sys
import os

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir)))

from PySide6.QtWidgets import QApplication, QLabel, QLineEdit
from PySide6.QtCore import QObject, QTimer, Signal

from ui.pages.power_analyzer.power_analyzer_suite_ui import (
    N6705CSuiteWindow, N6705CTop,
)


@pytest.mark.qt
@pytest.mark.parametrize(
    ("current", "expected_value", "expected_unit"),
    [
        (1.25, "1.2500", "A"),
        (1.0, "1.0000", "A"),
        (0.999, "999.0000", "mA"),
        (0.001, "1.0000", "mA"),
        (0.000999, "999.0000", "µA"),
        (0.000001, "1.0000", "µA"),
        (0.000000999, "999.0000", "nA"),
        (0.0, "0.0000", "nA"),
        (-0.002, "-2.0000", "mA"),
    ],
)
def test_analyser_measured_current_auto_unit(current, expected_value, expected_unit):
    from types import SimpleNamespace

    from ui.pages.power_analyzer.power_analyzer_analyser_ui import N6705CAnalyserUI

    QApplication.instance() or QApplication([])
    display = SimpleNamespace(
        current_device="A",
        current_channel=1,
        voltage_value=QLineEdit(),
        current_value=QLineEdit(),
        current_value_label=QLabel(),
        limit_current_value=QLineEdit(),
        _current_unit_label=QLabel("A"),
    )

    N6705CAnalyserUI.update_channel_values(display, "A", 1, 3.8, current, 0.25)

    assert display.voltage_value.text() == "3.8000"
    assert display.current_value.text() == expected_value
    assert display.current_value_label.text() == f"CURRENT ({expected_unit})"
    assert display.limit_current_value.text() == "0.2500"
    assert display._current_unit_label.text() == "A"


@pytest.mark.qt
def test_config_restore_does_not_block_channel_snapshot(monkeypatch):
    import ui.pages.power_analyzer.power_analyzer_analyser_ui as analyser_module

    class RestoringConfigMemory:
        def __init__(self, *args, **kwargs):
            self._bindings = []

        def bind(self, key, widget):
            self._bindings.append((key, widget))

        def restore(self):
            for key, widget in self._bindings:
                if key == "setting_voltage_set":
                    widget.setText("0.2")
                elif key == "setting_current_limit":
                    widget.setText("0.2")

    monkeypatch.setattr(analyser_module, "ConfigMemory", RestoringConfigMemory)
    app = QApplication.instance() or QApplication([])
    page = analyser_module.N6705CAnalyserUI()
    try:
        assert not page._dirty_voltage
        assert not page._dirty_current

        page._apply_channel_snapshot({
            "device": "A",
            "channel": 1,
            "channel_state": True,
            "mode": "PS2Q",
            "voltage": 7.25,
            "current": 0.125,
            "voltage_setpoint": 7.25,
            "current_setpoint": 0.0,
            "voltage_limit": 20.0,
            "limit_current": 0.75,
        })

        assert page.output_toggle.isChecked()
        assert page.voltage_value.text() == "7.2500"
        assert page.current_value.text() == "125.0000"
        assert page.voltage_set_input.text() == "7.2500"
        assert page.limit_current_value.text() == "0.7500"
    finally:
        page.close()
        page.deleteLater()
        app.processEvents()


@pytest.mark.qt
def test_channel_layout_single_dual_and_quad(monkeypatch):
    from instruments.mock.mock_instruments import MockN6705C
    from ui.pages.power_analyzer.power_analyzer_analyser_ui import (
        N6705CAnalyserUI, _CHANNEL_LAYOUT_ICONS,
    )
    from ui.widgets.instrument_state_poller import InstrumentStatePoller

    monkeypatch.setattr(InstrumentStatePoller, "refresh_once", lambda self: None)
    app = QApplication.instance() or QApplication([])
    instrument = MockN6705C()
    top = N6705CTop()
    top.connect_a("MOCK::N6705C", instrument)
    page = N6705CAnalyserUI(n6705c_top=top)
    try:
        assert set(page.channel_layout_buttons) == {"single", "quad"}
        assert set(_CHANNEL_LAYOUT_ICONS) == {"single", "dual", "quad"}
        assert "dual" not in page.channel_layout_buttons
        assert all(not btn.icon().isNull() for btn in page.channel_layout_buttons.values())
        assert page._visible_setting_keys == [("A", 1)]
        assert page._tab_bar._draw_bottom_border is True
        assert page._setting_grid.contentsMargins().top() == 0
        assert all(btn.isEnabled() for btn in page.channel_tab_buttons)
        assert page.channel_tab_buttons[0].isChecked()
        page.resize(1200, 800)
        page.show()
        app.processEvents()
        switcher_bottom = (
            page.channel_layout_switcher.mapTo(
                page._tab_bar, page.channel_layout_switcher.rect().bottomLeft()
            ).y()
            + 1
        )
        assert page._tab_bar.height() - switcher_bottom >= 4

        page._set_channel_layout_mode("quad")
        app.processEvents()
        expected_keys = [("A", channel) for channel in range(1, 5)]
        assert page._visible_setting_keys == expected_keys
        assert page._tab_bar._draw_bottom_border is False
        assert page._setting_grid.contentsMargins().top() > 0
        assert all(not btn.isEnabled() for btn in page.channel_tab_buttons)
        assert all(not btn.isChecked() for btn in page.channel_tab_buttons)
        page.channel_tab_buttons[1].click()
        assert page.current_channel == 1
        assert all(not page._setting_panels[key]["wrapper"].isHidden() for key in expected_keys)
        assert page._setting_grid.count() == 4
        positions = [page._setting_grid.getItemPosition(index)[:2] for index in range(4)]
        assert positions == [(0, 0), (0, 1), (1, 0), (1, 1)]
        page.channel_layout_buttons["quad"].click()
        assert page.channel_layout_buttons["quad"].isChecked()
        page._read_all_visible_once = True
        batch = page._read_channel_snapshot()
        assert [data["channel"] for data in batch["snapshots"]] == [1, 2, 3, 4]
        page._apply_channel_snapshot(batch)

        page._apply_channel_snapshot({
            "device": "A", "channel": 3, "channel_state": True, "mode": "PS2Q",
            "voltage": 6.5, "current": 0.25, "voltage_setpoint": 6.5,
            "current_setpoint": 0.0, "voltage_limit": 20.0, "limit_current": 0.5,
        })
        assert page._setting_panels[("A", 3)]["voltage_value"].text() == "6.5000"
        assert page.current_channel == 1
        assert page.voltage_value is page._setting_panels[("A", 1)]["voltage_value"]

        channel_2_toggle = page._setting_panels[("A", 2)]["output_toggle"]
        channel_2_toggle.setChecked(True)
        channel_2_toggle.clicked.emit(True)
        assert page.current_channel == 2
        assert instrument.get_channel_state(2)

        page._switch_channel("A", 3)
        page._set_channel_layout_mode("dual")
        assert page._visible_setting_keys == [("A", 3), ("A", 4)]
        assert page._tab_bar._draw_bottom_border is False
        assert page._setting_grid.count() == 2
        positions = [page._setting_grid.getItemPosition(index)[:2] for index in range(2)]
        assert positions == [(0, 0), (0, 1)]

        page._set_channel_layout_mode("single")
        assert page._visible_setting_keys == [("A", 3)]
        assert page._tab_bar._draw_bottom_border is True
        assert page._setting_grid.contentsMargins().top() == 0
        assert all(btn.isEnabled() for btn in page.channel_tab_buttons)
        assert page.channel_tab_buttons[2].isChecked()
        assert not page._setting_panels[("A", 3)]["wrapper"].isHidden()
        assert page._setting_panels[("A", 1)]["wrapper"].isHidden()
    finally:
        page.close()
        page.deleteLater()
        app.processEvents()


@pytest.mark.qt
def test_it2705_eight_channel_ui_and_model(monkeypatch):
    from instruments.mock.mock_instruments import MockIT2705
    from ui.pages.power_analyzer.datalog.datalog_ui import N6705CDatalogUI
    from ui.pages.power_analyzer.widgets import IT2705_CHANNEL_ACCENTS

    monkeypatch.setattr(
        N6705CDatalogUI, "_auto_connect_enabled_cards", lambda self: None
    )
    app = QApplication.instance() or QApplication([])
    top = N6705CTop()
    top.connect_a("MOCK::IT2705", MockIT2705("MOCK::IT2705"))
    window = N6705CSuiteWindow(n6705c_top=top)

    analyser = window.analyser_page
    assert "IT2705" in analyser.conn_widgets["A"]["status"].text()
    assert analyser._channels_for_device("A") == tuple(range(1, 9))
    assert len(analyser.channel_tab_buttons) == 8
    assert len(analyser.batch_voltage_inputs["A"]) == 8
    assert len(analyser.batch_current_inputs["A"]) == 8
    assert len(analyser.ct_channel_cards) == 8

    datalog = window.datalog_page
    assert datalog.slot_frames["A"].property("assigned_model") == "IT2705"
    assert len(datalog.ch_current_cbs_a) == 8
    assert len(datalog.ch_voltage_cbs_a) == 8
    assert len(datalog.ch_power_cbs_a) == 8

    for channel, accent in enumerate(IT2705_CHANNEL_ACCENTS, start=1):
        assert analyser._channel_theme("A", channel)["accent"] == accent
        value_label = analyser.ct_channel_cards[("A", channel)]["value_label"]
        assert accent in value_label.styleSheet()
        assert datalog.ch_current_cbs_a[channel - 1].property("ch_color") == accent
        assert datalog._color_for_data_label(f"A-I{channel}") == accent

    analyser._switch_channel("A", 6)
    analyser._set_channel_layout_mode("quad")
    assert analyser._visible_setting_keys == [("A", channel) for channel in range(5, 9)]

    window.close()
    window.deleteLater()
    app.processEvents()


@pytest.mark.qt
def test_module_whitelist_hides_channels_across_both_pages(monkeypatch):
    from instruments.mock.mock_instruments import MockIT2705, MockN6705C
    from ui.pages.power_analyzer.datalog.datalog_ui import N6705CDatalogUI
    from ui.pages.power_analyzer.datalog import view_recording

    monkeypatch.setattr(
        N6705CDatalogUI, "_auto_connect_enabled_cards", lambda self: None
    )
    app = QApplication.instance() or QApplication([])

    keysight = MockN6705C()
    keysight.channel_module_models = {
        1: "N6781A", 2: "N6784A", 3: "N6782A", 4: "",
    }
    itech = MockIT2705("MOCK::IT2705")
    itech.channel_module_models = {
        1: "IT27814", 2: "IT27814E", 3: "IT27812", 4: "",
        5: "NONE", 6: "IT27814E", 7: "IT27814", 8: "",
    }

    top = N6705CTop()
    top.connect_a("MOCK::N6705C", keysight)
    top.connect_b("MOCK::IT2705", itech)
    window = N6705CSuiteWindow(n6705c_top=top)
    analyser = window.analyser_page
    datalog = window.datalog_page

    assert analyser._channel_theme("A", 1)["accent"] == "#d4a514"
    assert analyser._channel_theme("B", 1)["accent"] == "#4079fa"
    assert datalog.ch_current_cbs_a[0].property("ch_color") == "#d4a514"
    assert datalog.ch_current_cbs_b[0].property("ch_color") == "#4079fa"
    assert datalog._color_for_data_label("A-I1") == "#d4a514"
    assert datalog._color_for_data_label("B-I1") == "#4079fa"

    assert analyser._supported_channels_for_device("A") == (1, 2)
    assert analyser._supported_channels_for_device("B") == (1, 2, 6, 7)
    expected_tabs = {"A": {1, 2}, "B": {1, 2, 6, 7}}
    for btn in analyser.channel_tab_buttons:
        label = btn.property("device_label")
        channel = btn.property("channel")
        assert btn.isEnabled() == (channel in expected_tabs[label])
        assert btn.isHidden() == (channel not in expected_tabs[label])
        assert btn.isChecked() == (label == "A" and channel == 1)
    assert not analyser.setting_frame.isHidden()

    analyser._set_channel_layout_mode("quad")
    visible_keys = [
        key for key in analyser._visible_setting_keys
        if not analyser._setting_panels[key]["wrapper"].isHidden()
    ]
    assert visible_keys == [("A", 1), ("A", 2)]
    analyser._switch_channel("B", 6)
    visible_keys = [
        key for key in analyser._visible_setting_keys
        if not analyser._setting_panels[key]["wrapper"].isHidden()
    ]
    assert visible_keys == [("B", 6), ("B", 7)]
    analyser._set_channel_layout_mode("single")
    analyser._switch_channel("A", 1)

    for label, channel, btn in analyser.batch_channel_buttons:
        supported = channel in expected_tabs[label]
        assert btn.isEnabled() == supported
        assert btn.isHidden() == (not supported)
        if not supported:
            assert not btn.isChecked()
    for label, inputs in (
        ("A", analyser.batch_voltage_inputs["A"]),
        ("A", analyser.batch_current_inputs["A"]),
        ("B", analyser.batch_voltage_inputs["B"]),
        ("B", analyser.batch_current_inputs["B"]),
    ):
        for channel, edit in enumerate(inputs, 1):
            assert edit.isHidden() == (channel not in expected_tabs[label])
    analyser.batch_channel_buttons[2][2].setChecked(True)
    assert 3 not in analyser._get_selected_batch_channels("A")

    for (label, channel), card in analyser.ct_channel_cards.items():
        supported = channel in expected_tabs[label]
        assert card["checkbox"].isEnabled() == supported
        assert card["card"].isHidden() == (not supported)
        if not supported:
            assert not card["checkbox"].isChecked()

    for label, groups in (
        ("A", (datalog.ch_current_cbs_a, datalog.ch_voltage_cbs_a, datalog.ch_power_cbs_a)),
        ("B", (datalog.ch_current_cbs_b, datalog.ch_voltage_cbs_b, datalog.ch_power_cbs_b)),
    ):
        for group in groups:
            for index, btn in enumerate(group, 1):
                supported = index in expected_tabs[label]
                assert btn.isEnabled() == supported
                assert btn.property("scale_edit").isEnabled() == supported
                assert btn.property("offset_edit").isEnabled() == supported
                channel_frame = btn.parentWidget().parentWidget()
                assert channel_frame.isHidden() == (not supported)

    captured = {}

    class FakeWorker(QObject):
        data_ready = Signal(dict)
        dlog_raw_ready = Signal(list)
        progress_update = Signal(int, str)
        finished = Signal()
        error = Signal(str)

        def __init__(self, units, channels, labels, record_type, period, monitor,
                     debug=False, voltage_channels_per_unit=None):
            super().__init__()
            captured.update(
                units=units,
                channels=channels,
                labels=labels,
                voltage_channels=voltage_channels_per_unit,
            )

        def moveToThread(self, thread):
            pass

        def run(self):
            pass

        def stop(self):
            pass

    class FakeThread(QObject):
        started = Signal()
        finished = Signal()

        def isRunning(self):
            return False

        def start(self):
            pass

        def quit(self):
            pass

        def wait(self, timeout=None):
            return True

    monkeypatch.setattr(view_recording, "_DatalogWorker", FakeWorker)
    monkeypatch.setattr(view_recording, "QThread", FakeThread)

    datalog.ch_current_cbs_a[0].setChecked(True)
    datalog.ch_voltage_cbs_a[1].setChecked(True)
    datalog.ch_current_cbs_b[0].setChecked(True)
    datalog.ch_voltage_cbs_b[1].setChecked(True)
    datalog.ch_power_cbs_b[5].setChecked(True)
    datalog.ch_current_cbs_a[2].setChecked(True)
    datalog.ch_voltage_cbs_b[2].setChecked(True)
    datalog._start_recording()

    assert captured["units"] == [keysight, itech]
    assert captured["labels"] == ["A", "B"]
    assert captured["channels"] == [[1], [1, 6]]
    assert captured["voltage_channels"] == [[2], [2, 6]]
    assert not datalog.ch_current_cbs_a[2].isChecked()
    assert not datalog.ch_voltage_cbs_b[2].isChecked()

    datalog._record_thread = None
    datalog._record_worker = None
    datalog._update_recording_button_state(False)
    keysight.channel_module_models = {channel: "" for channel in range(1, 5)}
    itech.channel_module_models = {channel: "NONE" for channel in range(1, 9)}
    analyser._rebuild_dynamic_sections()
    datalog._refresh_channel_config(force=True)

    assert not analyser._supported_channels_for_device("A")
    assert not analyser._supported_channels_for_device("B")
    assert all(not btn.isEnabled() for btn in analyser.channel_tab_buttons)
    assert all(btn.isHidden() for btn in analyser.channel_tab_buttons)
    assert all(not btn.isChecked() for btn in analyser.channel_tab_buttons)
    assert analyser.setting_frame.isHidden()
    assert all(button.isHidden() for _, _, button in analyser.batch_channel_buttons)
    assert all(card["card"].isHidden() for card in analyser.ct_channel_cards.values())
    assert all(
        not btn.isEnabled() and btn.parentWidget().parentWidget().isHidden()
        for group in (
            datalog.ch_current_cbs_a, datalog.ch_voltage_cbs_a, datalog.ch_power_cbs_a,
            datalog.ch_current_cbs_b, datalog.ch_voltage_cbs_b, datalog.ch_power_cbs_b,
        )
        for btn in group
    )
    datalog._restore_channel_toggle_states({
        key: True for key, _ in datalog._iter_channel_toggle_buttons()
    })
    assert all(
        not btn.isChecked() for _, btn in datalog._iter_channel_toggle_buttons()
    )

    window.close()
    window.deleteLater()
    app.processEvents()


@pytest.mark.qt
def test_datalog_waveform_extraction_preview(monkeypatch):
    import pyqtgraph as pg
    from PySide6.QtCore import QEventLoop

    from core.ai.schemas import WaveformDigest, WaveformStat
    from core.n6705c import datalog_resample
    from ui.pages.power_analyzer.datalog import view_import_export
    from ui.pages.power_analyzer.datalog.datalog_ui import N6705CDatalogUI

    monkeypatch.setattr(
        N6705CDatalogUI, "_auto_connect_enabled_cards", lambda self: None
    )

    def unexpected_stage_resample(*args, **kwargs):
        raise AssertionError("Waveform preview must use the AI digest")

    monkeypatch.setattr(
        view_import_export, "stage_resample_params", unexpected_stage_resample
    )
    monkeypatch.setattr(datalog_resample, "resample_stages", unexpected_stage_resample)
    monkeypatch.setattr(datalog_resample, "write_stage_files", unexpected_stage_resample)
    app = QApplication.instance() or QApplication([])
    page = N6705CDatalogUI()
    try:
        page.resize(1200, 800)
        page.show()
        app.processEvents()
        monkeypatch.setattr(page, "_show_stage_toast", lambda *args: None)
        monkeypatch.setattr(page, "_get_visible_keys", lambda: ["A-I1", "A-V1"])
        digest = WaveformDigest(stats=[
            WaveformStat(label="A-I1", unit="mA", segments=[
                {"start": 0.0, "end": 0.05, "mean": 10.0},
                {"start": 0.05, "end": 0.1, "mean": 30.0},
            ]),
            WaveformStat(label="A-V1", unit="V", segments=[
                {"start": 0.0, "end": 0.1, "mean": 3.3},
            ]),
            WaveformStat(label="B-I1", unit="mA", segments=[
                {"start": 0.0, "end": 0.1, "mean": 99.0},
            ]),
        ])
        provider_calls = []

        def fake_digest_provider():
            provider_calls.append(1)
            return digest

        monkeypatch.setattr(page, "build_waveform_digest", fake_digest_provider)

        bottom_layout = page.bottom_bar.layout()
        preview_index = bottom_layout.indexOf(page.bottom_preview_btn)
        assert preview_index >= 0
        assert bottom_layout.indexOf(page.bottom_settings_btn) == preview_index + 1
        assert page.waveform_preview_host.isHidden()

        page.bottom_preview_btn.click()
        assert not page.bottom_preview_btn.isEnabled()
        thread = page._stage_resample_thread
        assert thread is not None
        wait_loop = QEventLoop()
        poll = QTimer()
        poll.timeout.connect(
            lambda: wait_loop.quit() if page._stage_resample_thread is None else None
        )
        timeout = QTimer()
        timeout.setSingleShot(True)
        timeout.timeout.connect(wait_loop.quit)
        poll.start(10)
        timeout.start(5000)
        if page._stage_resample_thread is not None:
            wait_loop.exec()
        app.processEvents()

        assert len(provider_calls) == 1
        assert page._stage_resample_thread is None
        assert page.bottom_preview_btn.isEnabled()
        assert not page.waveform_preview_host.isHidden()
        assert page.waveform_preview_summary.text() == "2 channels / 3 stages"
        assert len(page._waveform_preview_label_items) == 2
        label_texts = [item.toPlainText() for item in page._waveform_preview_label_items]
        assert any("mA" in text for text in label_texts)
        assert any("V" in text for text in label_texts)
        curves = [
            item for item in page.waveform_preview_plot.getPlotItem().listDataItems()
            if isinstance(item, pg.PlotDataItem)
        ]
        assert len(curves) == 2
        multi_curve = next(curve for curve in curves if len(curve.getData()[0]) == 4)
        single_curve = next(curve for curve in curves if len(curve.getData()[0]) == 2)
        x_data, y_data = multi_curve.getData()
        assert x_data.tolist() == pytest.approx([0.0, 0.05, 0.05, 0.1])
        assert y_data[0] == pytest.approx(y_data[1])
        assert y_data[2] == pytest.approx(y_data[3])
        assert y_data[2] > y_data[0]
        single_x, single_y = single_curve.getData()
        assert single_x.tolist() == pytest.approx([0.0, 0.1])
        assert single_y[0] == pytest.approx(single_y[1])

        app.processEvents()
        main_vb = page.plot_widget.getPlotItem().getViewBox()
        preview_vb = page.waveform_preview_plot.getPlotItem().getViewBox()
        assert main_vb.viewRange()[0] == pytest.approx(preview_vb.viewRange()[0])
        assert main_vb.sceneBoundingRect().left() == pytest.approx(
            preview_vb.sceneBoundingRect().left(), abs=1.0
        )
        assert main_vb.sceneBoundingRect().right() == pytest.approx(
            preview_vb.sceneBoundingRect().right(), abs=1.0
        )
        assert main_vb.sceneBoundingRect().left() < 10
        assert preview_vb.sceneBoundingRect().left() < 10

        page.plot_widget.setXRange(0.02, 0.08, padding=0)
        app.processEvents()
        assert preview_vb.viewRange()[0] == pytest.approx([0.02, 0.08])
        assert page._waveform_preview_label_items[0].pos().x() == pytest.approx(0.02)

        assert not page.waveform_preview_close_btn.icon().isNull()
        page.waveform_preview_close_btn.click()
        app.processEvents()
        assert page.waveform_preview_host.isHidden()
        assert not page.plot_widget.isHidden()
        assert page.bottom_preview_btn.isEnabled()
    finally:
        page.close()
        page.deleteLater()
        app.processEvents()


def main():
    app = QApplication(sys.argv)

    from core.instruments import InstrumentManager
    manager = InstrumentManager()
    top = N6705CTop()
    top.set_instrument_manager(manager)

    w = N6705CSuiteWindow(n6705c_top=top, instrument_manager=manager)
    w.setWindowTitle("Power Control")
    w.resize(1440, 900)
    w.show()

    assert w.current_page_key() == "analyser", w.current_page_key()

    def _check():
        w.switch_page("datalog")
        assert w.current_page_key() == "datalog"
        w.switch_page("analyser")
        assert w.current_page_key() == "analyser"
        print("SMOKE_OK")

    QTimer.singleShot(1500, _check)
    QTimer.singleShot(3000, app.quit)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
