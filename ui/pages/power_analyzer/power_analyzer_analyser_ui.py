#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import sys
import os
from contextlib import contextmanager
from resource_path import get_resource_base

sys.path.append(get_resource_base())

from ui.widgets.button import update_connect_button_state
from ui.widgets.config_memory import ConfigMemory
from ui.widgets.instrument_state_poller import InstrumentStatePoller
from ui.modules.n6705c_module_frame import build_n6705c_inline_row
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QLineEdit,
    QFrame, QApplication, QMessageBox, QSpacerItem,
    QScrollArea, QGridLayout, QSizePolicy,
)
from PySide6.QtCore import Qt, QTimer, Signal, QObject, QThread, QSize
from PySide6.QtGui import QFont, QPainter, QColor, QPixmap, QIcon
from PySide6.QtSvg import QSvgRenderer

from debug_config import DEBUG_MOCK
from core.ai.ui_action_registry import UIActionSpec
from log_config import get_logger
from ui.theme import FONT_MONO
from ui.utils.icon_utils import tinted_svg_icon
from core.instruments.address_presets import get_address_preset
from ui.pages.power_analyzer.widgets import (
    ChannelTabBar, SlideToggle, RoundedFrame, _ZAP_ICON_PATH,
    channel_theme_for_instrument,
    CONTENT_BG, ROOT_BG, PANEL_BG, PANEL_BORDER, CARD_BG, CARD_BORDER,
    INPUT_BG, INPUT_BORDER,
    DISABLED_BG, DISABLED_BORDER, DISABLED_TEXT,
    DISABLED_BTN_BG, DISABLED_BTN_BORDER,
    INACTIVE_TAB_BG, INACTIVE_TAB_HOVER_BG,
    VALUE_OFF_COLOR, MODE_INACTIVE_TEXT,
    WIDGET_RADIUS, CONTAINER_RADIUS, CHANNEL_CARD_RADIUS,
)
from ui.pages.power_analyzer.analyser_view_setting import SettingViewMixin
from ui.pages.power_analyzer.analyser_view_batch import BatchViewMixin
from ui.pages.power_analyzer.analyser_view_consumption import ConsumptionViewMixin
from ui.pages.power_analyzer.analyser_view_arb import ArbViewMixin

logger = get_logger(__name__)

# 页面内容最小可用宽度：低于该宽度出横向滚动条而非压碎控件
_PAGE_MIN_CONTENT_WIDTH = 640

# 响应式断点（页面逻辑尺寸）
_RESP_H_STANDARD = 900   # >= 标准模式
_RESP_H_COMPACT = 700    # >= 紧凑模式，否则小屏
_RESP_W_ARB_STACK = 800  # < Arb Set 上下布局

_SETTING_PANEL_ATTRS = (
    "setting_frame", "channel_title_label", "cv_btn", "cc_btn", "cr_btn", "cp_btn",
    "mode_buttons", "output_toggle", "voltage_value", "voltage_input_container",
    "voltage_set_label", "voltage_set_input", "_voltage_unit_label",
    "current_value_label", "current_value", "current_input_container",
    "current_set_label", "limit_current_value", "_current_unit_label",
    "measure_btn", "set_btn",
)
_CHANNEL_LAYOUTS = {
    "single": (1, 1),
    "dual": (2, 2),
    "quad": (4, 2),
}
_CHANNEL_LAYOUT_ICONS = {
    mode: os.path.join(
        get_resource_base(), "resources", "pages", "n6705c_power_analyzer_SVGs",
        f"layout-{mode}.svg",
    )
    for mode in _CHANNEL_LAYOUTS
}
_CHANNEL_LAYOUT_BUTTON_MODES = ("single", "quad")


class _ConnectWorker(QObject):
    success = Signal(object, str, str)
    error = Signal(str)
    finished = Signal()

    def __init__(self, resource):
        super().__init__()
        self._resource = resource

    def run(self):
        from instruments.factory import create_power_analyzer, get_power_analyzer_idn

        instance = None
        try:
            instance = create_power_analyzer(self._resource, analyzer_type="auto")
            idn = get_power_analyzer_idn(instance)
            self.success.emit(instance, idn, self._resource)
        except Exception as exc:
            if instance is not None:
                try:
                    instance.disconnect()
                except Exception:
                    logger.debug("Analyser connect cleanup failed", exc_info=True)
            self.error.emit(str(exc))
        finally:
            self.finished.emit()


class N6705CAnalyserUI(QWidget, SettingViewMixin, BatchViewMixin, ConsumptionViewMixin, ArbViewMixin):
    connection_status_changed = Signal(bool)

    def __init__(self, n6705c_top=None, instrument_manager=None, ui_action_registry=None):
        super().__init__()

        self._top = n6705c_top
        self._instrument_manager = instrument_manager
        self._ui_action_registry = ui_action_registry
        self.devices = {
            "A": {"rm": None, "n6705c": None, "is_connected": False},
            "B": {"rm": None, "n6705c": None, "is_connected": False},
        }

        self.current_device = "A"
        self.current_channel = 1
        self.is_testing = False
        self._test_threads = {}
        self._test_workers = {}
        self._sync_thread = None
        self._sync_worker = None
        self._dirty_voltage = False
        self._dirty_current = False
        self.channels = []
        self._prev_dual_mode = None
        self._channel_layout_mode = "single"
        self._setting_panels = {}
        self._bound_panel_key = None
        self._visible_setting_keys = []
        self._poll_channel_keys = []
        self._poll_channel_index = 0
        self._read_all_visible_once = False
        self._polling_enabled = False
        self._compact_view_active = False
        self._connect_threads = {}
        self._connect_workers = {}

        self._state_poller = InstrumentStatePoller(
            read_state_fn=self._read_channel_snapshot,
            apply_state_fn=self._apply_channel_snapshot,
            interval_s=1.0,
            busy_check_fn=self._is_active_session_busy,
            io_lock_provider=self._active_session_io_lock,
            parent=self,
        )

        self._setup_style()
        self._create_layout()

        self._search_threads = {}

        # _rebuild_dynamic_sections 末尾已包含 _apply_channel_theme 与
        # _update_ui_connection_state，无需在前后重复触发
        self._rebuild_dynamic_sections()

        if self._top:
            self._sync_from_top()
            if hasattr(self._top, 'connection_changed'):
                self._top.connection_changed.connect(self._sync_from_top)

        if self._instrument_manager:
            self._instrument_manager.sessions_changed.connect(self._on_manager_sessions_changed)
            self._instrument_manager.connection_failed.connect(self._on_manager_connection_failed)

        # §5b：登记本页无专用接口的按钮为具名 UI 动作（白名单制，handler 复用原槽）
        self._register_ai_ui_actions()

        # 上次配置自动记忆（仅回填控件值，不触发仪器连接）；
        # Batch 矩阵 / Consumption 通道卡随单双机模式动态重建，
        # 其绑定键登记在 _dynamic_cfg_keys，重建后由 _rebind_dynamic_config_memory 重绑回填。
        self._config_memory = ConfigMemory("n6705c/analyser", self)
        self._dynamic_cfg_keys = []
        self._bind_config_memory()
        self._config_memory.restore()
        self._refresh_current_channel_once()

    def _bind_config_memory(self):
        """绑定静态区（Setting 视图、Consumption 参数）并首次绑定动态区。"""
        cm = self._config_memory
        cm.bind("setting_voltage_set", self.voltage_set_input)
        cm.bind("setting_current_limit", self.limit_current_value)
        cm.bind("consumption_test_time_s", self.ct_test_time_input)
        cm.bind("consumption_sample_period_us", self.ct_sample_period_input)
        self._bind_dynamic_config_memory()

    def _bind_dynamic_config_memory(self):
        """绑定 Batch 电压/电流矩阵与 Consumption 通道勾选（控件由重建产生）。"""
        for dev_label, inputs in self.batch_voltage_inputs.items():
            for idx, inp in enumerate(inputs, start=1):
                self._bind_dynamic(f"batch_{dev_label.lower()}_ch{idx}_voltage", inp)
        for dev_label, inputs in self.batch_current_inputs.items():
            for idx, inp in enumerate(inputs, start=1):
                self._bind_dynamic(f"batch_{dev_label.lower()}_ch{idx}_current", inp)
        for (dev_label, ch), card in self.ct_channel_cards.items():
            self._bind_dynamic(f"consumption_{dev_label.lower()}_ch{ch}_enable", card["checkbox"])

    def _bind_dynamic(self, key, widget):
        self._config_memory.bind(key, widget)
        self._dynamic_cfg_keys.append(key)

    def _rebind_dynamic_config_memory(self):
        """动态控件重建后调用：剔除指向旧控件的绑定，重新 bind 并回填上次值。"""
        cm = getattr(self, "_config_memory", None)
        if cm is None:
            return
        stale = set(self._dynamic_cfg_keys)
        cm._bindings = [b for b in cm._bindings if b[0] not in stale]
        self._dynamic_cfg_keys = []
        self._bind_dynamic_config_memory()
        cm.restore()

    def _register_ai_ui_actions(self):
        """§5b.5：登记本页无专用接口的按钮（Auto Set 系列）为 AI 可触发的具名 UI 动作。

        handler 直接复用按钮原 clicked.connect 的槽（_on_batch_auto_set 等），
        行为与人点按钮完全一致；enabled_when 校验至少一台电源已连接，
        不满足时 list_ui_actions 不返回、ui_invoke 明示不可用（不盲点）。
        """
        registry = self._ui_action_registry
        if registry is None:
            return

        def _any_connected() -> bool:
            return any(
                self._supported_channels_for_device(label)
                for label in self._connected_device_labels()
            )

        def _wrap(label, fn):
            def _run() -> tuple[bool, str]:
                try:
                    fn()
                    return True, f"{label} 已执行（按所选通道/设备生效）。"
                except Exception as exc:  # noqa: BLE001
                    logger.error("%s 执行失败", label, exc_info=True)
                    return False, f"{label} 执行失败：{exc}"
            return _run

        def _arb_channel_ready() -> bool:
            dev = getattr(self, "_arb_current_device", "A")
            ch = getattr(self, "_arb_current_channel", 1)
            return self._is_channel_supported(dev, ch)

        registry.register_many([
            UIActionSpec(
                id="power_analyser.auto_set",
                label="Auto Set",
                page_key="power_analyser",
                handler=_wrap("Auto Set", self._on_batch_auto_set),
                risk="high",
                confirm=True,
                enabled_when=_any_connected,
                description=(
                    "批量自动设置：测当前电压并对齐到 50mV 网格（含特殊电压），"
                    "设电流限值并打开通道输出。需至少一台电源已连接并选中通道。"
                ),
            ),
            UIActionSpec(
                id="power_analyser.auto_set_20mv",
                label="Auto Set (+20mV)",
                page_key="power_analyser",
                handler=_wrap("Auto Set (+20mV)", self._on_batch_auto_20mv),
                risk="high",
                confirm=True,
                enabled_when=_any_connected,
                description=(
                    "批量自动设置（+20mV 偏移）：测当前电压后 +20mV 设为目标，"
                    "设电流限值并打开通道输出。需至少一台电源已连接并选中通道。"
                ),
            ),
            UIActionSpec(
                id="power_analyser.arb_run",
                label="Arb RUN/STOP",
                page_key="power_analyser",
                handler=_wrap("Arb RUN/STOP", self._arb_on_run_stop_clicked),
                risk="high",
                confirm=True,
                enabled_when=_arb_channel_ready,
                description=(
                    "按 Arb Set 当前编辑通道下发或停止 Arb 序列（合并按钮，"
                    "自动切换 RUN/STOP）。Arb 配置先经 generate_config_draft / "
                    "apply_test_config_draft 落地到编辑器后再触发本动作。"
                ),
            ),
        ])

    def _on_manager_connection_failed(self, session_id: str, error: str):
        if not session_id.startswith("n6705c:"):
            return
        label = session_id.split(":")[1].upper() if ":" in session_id else None
        if label is None or label not in self.conn_widgets:
            return
        w = self.conn_widgets[label]
        w["status"].setText("Connection failed")
        w["status"].setStyleSheet("color: #e53935; font-weight:bold;")
        w["connect_btn"].setEnabled(True)
        logger.error("[%s] Manager connection failed: %s", label, error)

    def _on_manager_sessions_changed(self):
        if not self._instrument_manager:
            return
        sessions = self._instrument_manager.sessions(instrument_type="n6705c")
        for snap in sessions:
            label = snap.slot.upper() if snap.slot in ("A", "B", "a", "b") else None
            if label is None:
                continue
            w = self.conn_widgets.get(label)
            if w is None:
                continue
            if snap.connected:
                instance = self._instrument_manager.get_instance(snap.session_id)
                self.devices[label]["n6705c"] = instance
                self.devices[label]["is_connected"] = True
                w["status"].setText(
                    f"\u25cf Connected: {snap.model or 'Power Supply'}"
                )
                w["status"].setStyleSheet("color: #00a859; font-weight:bold;")
                if snap.resource:
                    w["combo"].clear()
                    w["combo"].addItem(snap.resource)
                update_connect_button_state(w["connect_btn"], connected=True)
                w["connect_btn"].setEnabled(True)
                self._update_ui_connection_state(label, True)
            else:
                if self.devices[label]["is_connected"]:
                    self.devices[label]["n6705c"] = None
                    self.devices[label]["is_connected"] = False
                    w["status"].setText("\u25cf Disconnected")
                    w["status"].setStyleSheet("color: #8ea6cf; font-weight:bold;")
                    update_connect_button_state(w["connect_btn"], connected=False)
                    w["connect_btn"].setEnabled(True)
                    self._update_ui_connection_state(label, False)
        self._rebuild_dynamic_sections()
        if self.devices[self.current_device]["is_connected"]:
            self._start_channel_sync()
            self._refresh_current_channel_once()
        else:
            self._state_poller.pause()
        self._update_polling_switch_state()

    def _connected_device_labels(self):
        return [label for label, dev in self.devices.items() if dev["is_connected"]]

    def _is_dual_mode(self):
        return len(self._connected_device_labels()) >= 2

    def _channels_for_device(self, label):
        instance = self.devices.get(label, {}).get("n6705c")
        channels = getattr(instance, "VALID_CHANNELS", (1, 2, 3, 4))
        return tuple(int(ch) for ch in channels)

    def _channel_module_model(self, label, channel):
        instance = self.devices.get(label, {}).get("n6705c")
        models = getattr(instance, "channel_module_models", {})
        return str(models.get(int(channel), "") or "").strip().upper()

    def _channel_theme(self, label, channel):
        instance = self.devices.get(label, {}).get("n6705c")
        return channel_theme_for_instrument(instance, channel)

    def _current_channel_theme(self):
        return self._channel_theme(self.current_device, self.current_channel)

    def _is_channel_supported(self, label, channel):
        device = self.devices.get(label, {})
        instance = device.get("n6705c")
        if not device.get("is_connected") or instance is None:
            return False
        checker = getattr(instance, "is_channel_supported", None)
        return bool(callable(checker) and checker(int(channel)))

    def _supported_channels_for_device(self, label):
        return tuple(
            ch for ch in self._channels_for_device(label)
            if self._is_channel_supported(label, ch)
        )

    def _channel_module_tooltip(self, label, channel):
        model = self._channel_module_model(label, channel)
        if self._is_channel_supported(label, channel):
            return f"Supported module: {model}"
        return f"Unsupported module: {model or 'EMPTY'}"

    def _dynamic_layout_signature(self):
        return (
            self._is_dual_mode(),
            tuple(
                (
                    label,
                    self._channels_for_device(label),
                    self._channel_theme(label, 1)["accent"],
                    tuple(
                        self._channel_module_model(label, ch)
                        for ch in self._channels_for_device(label)
                    ),
                )
                for label in ("A", "B")
            ),
        )

    def _rebuild_dynamic_sections(self):
        signature = self._dynamic_layout_signature()
        if signature == self._prev_dual_mode:
            self._apply_dynamic_channel_constraints()
            self._update_ui_connection_state(
                self.current_device,
                self.devices[self.current_device]["is_connected"],
            )
            return
        self._prev_dual_mode = signature

        connected = self._connected_device_labels()
        if connected and (
            self.current_device not in connected
            or not self._is_channel_supported(self.current_device, self.current_channel)
        ):
            selected = next(
                (
                    (label, ch)
                    for label in connected
                    for ch in self._supported_channels_for_device(label)
                ),
                None,
            )
            if selected is not None:
                self.current_device, self.current_channel = selected
            elif self.current_device not in connected:
                self.current_device = connected[0]
        channels = self._channels_for_device(self.current_device)
        if channels and self.current_channel not in channels:
            self.current_channel = channels[0]

        self._build_channel_tab_buttons()
        self._refresh_setting_layout()
        self._build_batch_columns()
        self._build_ct_cards()
        self._build_arb_tab_buttons()
        # Batch/Consumption 控件已重建，配置记忆需重绑新控件并回填
        self._rebind_dynamic_config_memory()
        self._apply_dynamic_channel_constraints()
        self._apply_channel_theme(self.current_device, self.current_channel)
        self._update_ui_connection_state(
            self.current_device,
            self.devices[self.current_device]["is_connected"],
        )

    def _apply_dynamic_channel_constraints(self):
        for dev_label, ch, button in getattr(self, "batch_channel_buttons", []):
            supported = self._is_channel_supported(dev_label, ch)
            button.setEnabled(supported)
            button.setVisible(supported)
            button.setToolTip(self._channel_module_tooltip(dev_label, ch))
            channels = self._channels_for_device(dev_label)
            grid = button.parentWidget().layout()
            if grid is not None and ch in channels:
                grid.setColumnStretch(channels.index(ch) + 1, int(supported))
            if not supported:
                button.setChecked(False)
        for input_group in ("batch_voltage_inputs", "batch_current_inputs"):
            for dev_label, inputs in getattr(self, input_group, {}).items():
                channels = self._channels_for_device(dev_label)
                for idx, edit in enumerate(inputs):
                    if idx < len(channels):
                        supported = self._is_channel_supported(dev_label, channels[idx])
                        edit.setEnabled(supported)
                        edit.setVisible(supported)
                        edit.setToolTip(self._channel_module_tooltip(dev_label, channels[idx]))
        for (dev_label, ch), card_data in getattr(self, "ct_channel_cards", {}).items():
            supported = self._is_channel_supported(dev_label, ch)
            card_data["card"].setEnabled(supported)
            card_data["card"].setVisible(supported)
            checkbox = card_data["checkbox"]
            checkbox.setEnabled(supported)
            checkbox.setToolTip(self._channel_module_tooltip(dev_label, ch))
            if not supported:
                checkbox.setChecked(False)
        for btn in getattr(self, "arb_tab_buttons", []):
            dev_label = btn.property("device_label")
            ch = btn.property("channel")
            if not dev_label or ch is None:
                continue
            supported = self._is_channel_supported(dev_label, int(ch))
            btn.setEnabled(supported)
            btn.setVisible(supported)
            btn.setToolTip(self._channel_module_tooltip(dev_label, int(ch)))
        if hasattr(self, "arb_toggle_btn"):
            self._arb_refresh_action_state()
        # 同步组覆盖态（从通道输入禁用 + 高亮）须最后施加，避免被上面的 supported 复位
        self._apply_batch_sync_ui()

    def _sync_from_top(self):
        if not self._top:
            return
        state_changed = False
        for label, attr_suffix in [("A", "a"), ("B", "b")]:
            n6705c = getattr(self._top, f"n6705c_{attr_suffix}", None)
            is_conn = getattr(self._top, f"is_connected_{attr_suffix}", False)
            visa_res = getattr(self._top, f"visa_resource_{attr_suffix}", "")
            model = getattr(self._top, f"model_{attr_suffix}", "") or "Power Supply"
            w = self.conn_widgets[label]
            if is_conn and n6705c:
                state_changed = True
                self.devices[label]["n6705c"] = n6705c
                self.devices[label]["is_connected"] = True
                w["status"].setText(f"\u25cf Connected: {model}")
                w["status"].setStyleSheet("color: #00a859; font-weight:bold;")
                if visa_res:
                    w["combo"].clear()
                    w["combo"].addItem(visa_res)
                update_connect_button_state(w["connect_btn"], connected=True)
                self._update_ui_connection_state(label, True)
            else:
                if self.devices[label]["is_connected"]:
                    state_changed = True
                    self.devices[label]["n6705c"] = None
                    self.devices[label]["is_connected"] = False
                    w["status"].setText("\u25cf Disconnected")
                    w["status"].setStyleSheet("color: #8ea6cf; font-weight:bold;")
                    update_connect_button_state(w["connect_btn"], connected=False)
                    self._update_ui_connection_state(label, False)
        if state_changed or self._prev_dual_mode is None:
            self._rebuild_dynamic_sections()
        if self.devices[self.current_device]["is_connected"]:
            self._start_channel_sync()
            self._refresh_current_channel_once()
        else:
            self._state_poller.pause()
        self._update_polling_switch_state()

    def _is_active_session_busy(self):
        if not self._instrument_manager:
            return False
        session = self._instrument_manager.get_session(f"n6705c:{self.current_device}")
        if session and session.connected:
            return bool(session.busy)
        return False

    def _active_session_io_lock(self):
        """返回当前设备会话的共享 IO 锁，与 AI 读/写动作串行化同一会话的总线访问。

        无 manager（页面独立运行）时返回 None，poller 回退到自带的本地锁。
        """
        if not self._instrument_manager:
            return None
        getter = getattr(self._instrument_manager, "io_lock", None)
        if not callable(getter):
            return None
        return getter(f"n6705c:{self.current_device}")

    def _refresh_current_channel_once(self):
        if self._poll_channel_keys:
            self._read_all_visible_once = self._channel_layout_mode != "single"
            self._state_poller.refresh_once()

    def _start_channel_sync(self):
        dev = self.devices[self.current_device]
        if (
            not dev["is_connected"]
            or not dev["n6705c"]
            or not self._is_channel_supported(self.current_device, self.current_channel)
            or not self._polling_enabled
        ):
            self._state_poller.pause()
            self._update_polling_switch_state()
            return
        if self.isVisible():
            self._state_poller.resume()
        self._update_polling_switch_state()

    def _set_polling_enabled(self, enabled):
        self._polling_enabled = enabled
        if enabled:
            self._start_channel_sync()
        else:
            self._state_poller.pause()
        self._update_polling_switch_state()

    def _on_polling_toggle_clicked(self, checked):
        self._set_polling_enabled(checked)
        logger.info("Power supply 状态轮询%s", "已启用" if checked else "已暂停")

    def _update_polling_switch_state(self):
        if not hasattr(self, "polling_switch"):
            return
        has_connected = self._is_channel_supported(
            self.current_device, self.current_channel
        )
        switch_checked = self._polling_enabled and has_connected
        if self.polling_switch.isChecked() != switch_checked:
            self.polling_switch.blockSignals(True)
            self.polling_switch.setChecked(switch_checked)
            self.polling_switch.blockSignals(False)
        self.polling_switch.setEnabled(has_connected)

    def _read_channel_snapshot(self):
        keys = list(self._poll_channel_keys)
        if not keys:
            return None
        if self._read_all_visible_once:
            self._read_all_visible_once = False
            snapshots = [
                self._read_one_channel_snapshot(*key) for key in keys
            ]
            return {"snapshots": [data for data in snapshots if data is not None]}
        key_index = self._poll_channel_index % len(keys)
        self._poll_channel_index = (key_index + 1) % len(keys)
        return self._read_one_channel_snapshot(*keys[key_index])

    def _read_one_channel_snapshot(self, device_label, channel_num):
        dev = self.devices.get(device_label)
        if (
            not dev
            or not dev["is_connected"]
            or not dev["n6705c"]
            or not self._is_channel_supported(device_label, channel_num)
        ):
            return None
        n6705c = dev["n6705c"]
        data = {"device": device_label, "channel": channel_num}
        try:
            data["channel_state"] = n6705c.get_channel_state(channel_num)
        except Exception:
            data["channel_state"] = None
        try:
            data["mode"] = n6705c.get_mode(channel_num)
        except Exception:
            data["mode"] = None
        try:
            data["voltage"] = float(n6705c.measure_voltage(channel_num))
        except Exception:
            data["voltage"] = None
        try:
            data["current"] = float(n6705c.measure_current(channel_num))
        except Exception:
            data["current"] = None
        try:
            data["voltage_setpoint"] = float(n6705c.get_voltage_setpoint(channel_num))
        except Exception:
            data["voltage_setpoint"] = None
        try:
            data["current_setpoint"] = float(n6705c.get_current_setpoint(channel_num))
        except Exception:
            data["current_setpoint"] = None
        try:
            data["voltage_limit"] = float(n6705c.get_voltage_limit(channel_num))
        except Exception:
            data["voltage_limit"] = None
        try:
            data["limit_current"] = float(n6705c.get_current_limit(channel_num))
        except Exception:
            data["limit_current"] = None
        return data

    def _apply_channel_snapshot(self, data):
        if "snapshots" in data:
            for snapshot in data["snapshots"]:
                self._apply_channel_snapshot(snapshot)
            return
        key = (data.get("device"), data.get("channel"))
        current_key = (self.current_device, self.current_channel)
        if key != current_key and key not in self._poll_channel_keys:
            return
        if key not in self._setting_panels:
            return
        with self._temporarily_bound_setting_panel(key):
            self._apply_bound_channel_snapshot(data)

    def _apply_bound_channel_snapshot(self, data):
        if data.get("channel_state") is not None:
            self.output_toggle.blockSignals(True)
            self.output_toggle.setChecked(data["channel_state"])
            self.output_toggle.blockSignals(False)
        self._update_output_visual_state()

        ui_mode = self._get_current_mode_text()
        mode_raw = data.get("mode")
        if mode_raw is not None:
            ui_mode = self._map_instrument_mode_to_ui_mode(mode_raw)
            for btn in self.mode_buttons:
                btn.setChecked(btn.text() == ui_mode)
            self._apply_mode_button_styles()
            self._update_labels_for_mode(ui_mode)

        if self._dirty_voltage or self._dirty_current:
            return

        voltage = data.get("voltage")
        current = data.get("current")
        if voltage is not None and current is not None:
            self.update_channel_values(self.current_device, self.current_channel, voltage, current)

        if ui_mode == "CC":
            voltage_setting = data.get("voltage_limit")
            current_setting = data.get("current_setpoint")
        else:
            voltage_setting = data.get("voltage_setpoint")
            current_setting = data.get("limit_current")

        self.voltage_set_input.blockSignals(True)
        self.limit_current_value.blockSignals(True)
        if voltage_setting is not None:
            self.voltage_set_input.setText(f"{voltage_setting:.4f}")
        if current_setting is not None:
            self.limit_current_value.setText(f"{current_setting:.4f}")
        self.voltage_set_input.blockSignals(False)
        self.limit_current_value.blockSignals(False)

        self._dirty_voltage = False
        self._dirty_current = False
        self._update_set_button_dirty_state()

    def showEvent(self, event):
        super().showEvent(event)
        if self.devices[self.current_device]["is_connected"]:
            self._start_channel_sync()
            self._refresh_current_channel_once()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._state_poller.pause()

    def closeEvent(self, event):
        self._state_poller.stop()
        for thread in list(self._connect_threads.values()):
            if thread.isRunning():
                thread.quit()
                thread.wait()
        super().closeEvent(event)

    def _setup_style(self):
        self.setFont(QFont("Segoe UI", 9))
        self.setObjectName("RootWidget")
        self.setStyleSheet(f"""
        QWidget#RootWidget {{ background-color: {ROOT_BG}; }}
        QWidget {{ background-color: {ROOT_BG}; color: #d7dde8; }}
        QLabel {{ color: #d7dde8; background: transparent; border: none; }}
        QLineEdit, QSpinBox, QDoubleSpinBox {{
            background-color: {INPUT_BG}; border: 1px solid {INPUT_BORDER};
            border-radius: {WIDGET_RADIUS}; padding: 4px 6px; color: #d7dde8;
        }}
        QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
            border: 1px solid #14b8a6;
        }}
        QSpinBox::up-button, QSpinBox::down-button,
        QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
            width: 0px; height: 0px; border: none;
        }}
        QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
            background-color: #11141a; border: 1px solid #202631; color: {DISABLED_TEXT};
        }}
        QPushButton {{
            background-color: #171c25; border: 1px solid #2f3747;
            border-radius: {WIDGET_RADIUS}; padding: 6px 14px; color: #d7dde8;
        }}
        QPushButton:hover {{ background-color: #252c3a; }}
        QPushButton:disabled {{
            background-color: #11141a; color: {DISABLED_TEXT}; border: 1px solid {DISABLED_BTN_BORDER};
        }}
        QCheckBox:disabled {{ color: {DISABLED_TEXT}; }}
        """)

    def _create_layout(self):
        # 根布局仅承载 QScrollArea：内容自然排布，超出可视区域出滚动条（滚动优先于压缩）
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self._scroll_area = QScrollArea()
        self._scroll_area.setObjectName("analyserRootScrollArea")
        self._scroll_area.setWidgetResizable(True)
        self._scroll_area.setFrameShape(QScrollArea.NoFrame)
        self._scroll_area.setStyleSheet("""
            QScrollArea#analyserRootScrollArea {
                border: none;
                border-radius: 0px;
            }
        """)
        self._scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._scroll_area.viewport().setAutoFillBackground(False)

        self._content_widget = QWidget()
        self._content_widget.setMinimumWidth(_PAGE_MIN_CONTENT_WIDTH)

        self._main_layout = QVBoxLayout(self._content_widget)
        main_layout = self._main_layout
        main_layout.setSpacing(0)
        main_layout.setContentsMargins(12, 12, 12, 12)
        # 区块间固定间距保留引用，紧凑模式下归零以压到 ~600x200
        self._block_spacers = []

        self.top_bar = self._create_top_bar()
        main_layout.addWidget(self.top_bar)
        self._block_spacers.append(QSpacerItem(0, 8))
        main_layout.addItem(self._block_spacers[-1])

        self.channel_interaction_frame = QFrame()
        self.channel_interaction_frame.setStyleSheet("""
            QFrame#ChannelInteractionFrame {
                background-color: transparent;
                border: none;
            }
        """)
        self.channel_interaction_frame.setObjectName("ChannelInteractionFrame")
        ci_layout = QVBoxLayout(self.channel_interaction_frame)
        ci_layout.setContentsMargins(0, 0, 0, 0)
        ci_layout.setSpacing(0)

        self.channel_tabs = self._create_channel_tabs()
        ci_layout.addWidget(self.channel_tabs)

        self.setting_widget = QWidget()
        self._setting_grid = QGridLayout(self.setting_widget)
        self._setting_grid.setContentsMargins(0, 0, 0, 0)
        self._setting_grid.setSpacing(0)
        ci_layout.addWidget(self.setting_widget)
        self._refresh_setting_layout()

        main_layout.addWidget(self.channel_interaction_frame)
        self._block_spacers.append(QSpacerItem(0, 8))
        main_layout.addItem(self._block_spacers[-1])

        self.batch_tools_panel = self._create_batch_tools_panel()
        main_layout.addWidget(self.batch_tools_panel)
        self._compact_empty_label = QLabel(
            "No power supply connected. Exit compact view to connect.",
            self._content_widget,
        )
        self._compact_empty_label.setObjectName("compactEmptyState")
        self._compact_empty_label.setAlignment(Qt.AlignCenter)
        self._compact_empty_label.setWordWrap(True)
        self._compact_empty_label.setMinimumHeight(52)
        self._compact_empty_label.setStyleSheet("color: #8ea6cf;")
        main_layout.addWidget(self._compact_empty_label)
        self._compact_empty_label.hide()
        self._block_spacers.append(QSpacerItem(0, 8))
        main_layout.addItem(self._block_spacers[-1])

        self.consumption_test_panel = self._create_consumption_test_panel()
        main_layout.addWidget(self.consumption_test_panel)
        self._block_spacers.append(QSpacerItem(0, 8))
        main_layout.addItem(self._block_spacers[-1])

        self.arb_panel = self._create_arb_panel()
        main_layout.addWidget(self.arb_panel)

        self.empty_state_host = QWidget(self._content_widget)
        empty_host_layout = QVBoxLayout(self.empty_state_host)
        empty_host_layout.setContentsMargins(0, 0, 0, 0)
        empty_host_layout.addStretch(1)
        empty_row = QHBoxLayout()
        empty_row.addStretch(1)
        self.empty_state_card = RoundedFrame(CARD_BG, CARD_BORDER, 8, self.empty_state_host)
        self.empty_state_card.setMinimumHeight(160)
        self.empty_state_card.setMaximumSize(560, 180)
        empty_card_layout = QVBoxLayout(self.empty_state_card)
        empty_card_layout.setContentsMargins(24, 20, 24, 20)
        empty_card_layout.setSpacing(8)
        empty_icon = QLabel()
        empty_icon.setAlignment(Qt.AlignCenter)
        empty_icon.setPixmap(
            tinted_svg_icon(_ZAP_ICON_PATH, "#14b8a6", 28).pixmap(28, 28)
        )
        empty_card_layout.addWidget(empty_icon)
        empty_title = QLabel("No Power Supply Connected")
        empty_title.setAlignment(Qt.AlignCenter)
        empty_title.setStyleSheet("color: #f3f6fc; font-size: 16px; font-weight: 700;")
        empty_card_layout.addWidget(empty_title)
        empty_body = QLabel(
            "Select a VISA resource above and click Connect to view live channel controls."
        )
        empty_body.setAlignment(Qt.AlignCenter)
        empty_body.setWordWrap(True)
        empty_body.setStyleSheet("color: #8d96a6; font-size: 12px;")
        empty_card_layout.addWidget(empty_body)
        empty_row.addWidget(self.empty_state_card, 1)
        empty_row.addStretch(1)
        empty_host_layout.addLayout(empty_row)
        empty_host_layout.addStretch(1)
        main_layout.addWidget(self.empty_state_host, 1)

        main_layout.addStretch()

        self._scroll_area.setWidget(self._content_widget)
        root_layout.addWidget(self._scroll_area)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply_responsive_layout()

    def minimumSizeHint(self):
        # main_window._fit_compact_size 依本 hint 收缩最小视图窗口；
        # 根布局套 QScrollArea(widgetResizable) 后宿主 hint 恒为 ~68x68，
        # 紧凑态须直接取内容布局最小尺寸。
        if getattr(self, "_compact_view_active", False):
            return self._content_widget.minimumSizeHint()
        return super().minimumSizeHint()

    def _apply_responsive_layout(self):
        """响应式布局：按页面实际高度调边距/区块间距（滚动优先于压缩），
        并联动 Arb Set 的左右/上下布局切换。紧凑（最小）视图激活时不介入。"""
        if getattr(self, "_compact_view_active", False):
            return
        height = self.height()
        if height >= _RESP_H_STANDARD:
            margins, gap = 12, 8
        elif height >= _RESP_H_COMPACT:
            margins, gap = 8, 6
        else:
            margins, gap = 6, 4
        self._main_layout.setContentsMargins(margins, margins, margins, margins)
        for spacer in getattr(self, "_block_spacers", []):
            spacer.changeSize(0, gap)
        self._arb_apply_responsive_layout(self.width())

    def _sync_compact_empty_state(self):
        self._compact_empty_label.setVisible(
            self._compact_view_active and self.batch_collapsed
        )

    def _sync_connection_empty_state(self, any_connected=None):
        if any_connected is None:
            any_connected = any(
                self._supported_channels_for_device(device_label)
                for device_label in self._connected_device_labels()
            )
        if hasattr(self, "empty_state_host"):
            self.empty_state_host.setVisible(
                not self._compact_view_active and not any_connected
            )
        if hasattr(self, "channel_tabs"):
            self.channel_tabs.setVisible(any_connected)

    def set_compact_mode(self, compact: bool):
        """紧凑（最小）视图：仅显示 Quick Setup 面板，隐藏其余区块。

        由主窗口顶栏按钮触发；进入时若 Quick Setup 处于收起状态且有可用连接则自动展开。
        紧凑态额外隐藏折叠头并归零区块间距 / 收窄页边距，配合主窗口
        压到 ~600x200。
        """
        self._compact_view_active = compact
        for widget in (
            self.top_bar,
            self.channel_interaction_frame,
            self.consumption_test_panel,
            self.arb_panel,
        ):
            if widget is not None:
                widget.setVisible(not compact)
        if compact and self.batch_collapsed:
            self._toggle_batch_panel()
        # 紧凑态下面板是唯一内容，折叠无意义，隐藏折叠头省一行高度
        self.batch_toggle_btn.setVisible(not compact)
        self._sync_compact_empty_state()
        self._sync_connection_empty_state()
        if compact:
            # 最小视图窗口宽 600，解除内容最小宽约束，避免横向滚动条
            self._content_widget.setMinimumWidth(0)
            for spacer in self._block_spacers:
                spacer.changeSize(0, 0)
            self._main_layout.setContentsMargins(6, 6, 6, 6)
        else:
            self._content_widget.setMinimumWidth(_PAGE_MIN_CONTENT_WIDTH)
            self._apply_responsive_layout()
        self._main_layout.invalidate()

    def _create_top_bar(self):
        top_frame = QFrame()
        top_frame.setStyleSheet(f"""
            QFrame {{ background-color: {ROOT_BG}; border: 1px solid {PANEL_BORDER}; border-radius: {CONTAINER_RADIUS}; }}
        """)
        outer_layout = QVBoxLayout(top_frame)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        header_widget = QWidget()
        header_widget.setStyleSheet(f"""
            QWidget {{
                background-color: {ROOT_BG}; border: none;
                border-top-left-radius: {CONTAINER_RADIUS};
                border-top-right-radius: {CONTAINER_RADIUS};
            }}
        """)
        header_widget.setFixedHeight(54)
        header_layout = QHBoxLayout(header_widget)
        header_layout.setContentsMargins(16, 0, 16, 0)
        header_layout.setSpacing(10)

        icon_label = QLabel()
        icon_label.setFixedSize(24, 24)
        if os.path.isfile(_ZAP_ICON_PATH):
            renderer = QSvgRenderer(_ZAP_ICON_PATH)
            pixmap = QPixmap(24, 24)
            pixmap.fill(Qt.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            renderer.render(painter)
            painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
            painter.fillRect(pixmap.rect(), QColor("#14b8a6"))
            painter.end()
            icon_label.setPixmap(pixmap)
        icon_label.setStyleSheet("QLabel { background: transparent; border: none; }")
        header_layout.addWidget(icon_label)

        title_label = QLabel("Power Control")
        title_label.setStyleSheet("QLabel { color: #ffffff; font-size: 18px; font-weight: 800; }")
        header_layout.addWidget(title_label)
        header_layout.addStretch()

        polling_label = QLabel("Polling")
        polling_label.setStyleSheet("QLabel { color: #8d96a6; font-size: 12px; font-weight: 700; background: transparent; border: none; }")
        header_layout.addWidget(polling_label)

        self.polling_switch = SlideToggle(self)
        self.polling_switch.setFixedSize(52, 22)
        self.polling_switch.setAccentColor("#14b8a6")
        self.polling_switch.setChecked(False)
        self.polling_switch.setToolTip("Poll the active power supply channel; disable to avoid state-read races during page switches")
        self.polling_switch.clicked.connect(self._on_polling_toggle_clicked)
        header_layout.addWidget(self.polling_switch)
        self._update_polling_switch_state()
        outer_layout.addWidget(header_widget)

        header_sep = QFrame()
        header_sep.setFixedHeight(1)
        header_sep.setStyleSheet(f"background-color: {PANEL_BORDER}; border: none;")
        outer_layout.addWidget(header_sep)

        content_widget = QWidget()
        content_widget.setStyleSheet(f"""
            QWidget {{
                background-color: {ROOT_BG}; border: none;
                border-bottom-left-radius: {CONTAINER_RADIUS};
                border-bottom-right-radius: {CONTAINER_RADIUS};
            }}
        """)
        content_layout = QVBoxLayout(content_widget)
        content_layout.setContentsMargins(16, 4, 16, 10)
        content_layout.setSpacing(2)

        # 实验室预填地址（resources/instrument_addresses.json，缺失为空串）
        default_addresses = {
            "A": get_address_preset("n6705c", "A"),
            "B": get_address_preset("n6705c", "B"),
        }

        self.conn_widgets = {}
        for label in ["A", "B"]:
            row_layout, widgets = build_n6705c_inline_row(
                label, parent=self, default_resource=default_addresses[label]
            )
            widgets["combo"].setEditable(True)
            widgets["combo"].setMaximumWidth(560)
            widgets["combo"].lineEdit().setPlaceholderText("Select or enter a VISA address")
            widgets["connect_btn"].clicked.connect(
                lambda _checked=False, lb=label: self._on_toggle_connection(lb)
            )
            widgets["search_btn"].clicked.connect(
                lambda _checked=False, lb=label: self._on_search(lb)
            )
            content_layout.addLayout(row_layout)
            self.conn_widgets[label] = widgets

        outer_layout.addWidget(content_widget)
        return top_frame

    def _desired_setting_keys(self):
        channels = list(self._channels_for_device(self.current_device))
        if not channels:
            return []
        current_index = (
            channels.index(self.current_channel)
            if self.current_channel in channels else 0
        )
        bank_size, _ = _CHANNEL_LAYOUTS[self._channel_layout_mode]
        bank_start = (current_index // bank_size) * bank_size
        return [
            (self.current_device, ch)
            for ch in channels[bank_start:bank_start + bank_size]
        ]

    def _get_or_create_setting_panel(self, key):
        key = (str(key[0]), int(key[1]))
        record = self._setting_panels.get(key)
        if record is not None:
            return record

        wrapper = self._create_setting_widget(
            device_label=key[0], channel_num=key[1]
        )
        channel_data = self.channels.pop()
        record = {
            "wrapper": wrapper,
            "channel_data": channel_data,
            "dirty_voltage": False,
            "dirty_current": False,
        }
        for attr in _SETTING_PANEL_ATTRS:
            record[attr] = getattr(self, attr)
        self._setting_panels[key] = record
        return record

    def _bind_setting_panel(self, key):
        record = self._setting_panels.get(key)
        if record is None:
            return
        changed = self._bound_panel_key != key
        previous = self._setting_panels.get(self._bound_panel_key)
        if changed and previous is not None:
            previous["dirty_voltage"] = self._dirty_voltage
            previous["dirty_current"] = self._dirty_current
        for attr in _SETTING_PANEL_ATTRS:
            setattr(self, attr, record[attr])
        self.channels[:] = [record["channel_data"]]
        if changed:
            self._dirty_voltage = record["dirty_voltage"]
            self._dirty_current = record["dirty_current"]
        self._bound_panel_key = key
        self.current_device, self.current_channel = key

    @contextmanager
    def _temporarily_bound_setting_panel(self, key):
        previous_key = self._bound_panel_key
        previous_channel = (self.current_device, self.current_channel)
        self._bind_setting_panel(key)
        try:
            yield self._setting_panels[key]
        finally:
            if previous_key in self._setting_panels:
                self._bind_setting_panel(previous_key)
            else:
                self._bound_panel_key = None
                self.current_device, self.current_channel = previous_channel

    def _sync_setting_poll_targets(self):
        keys = [
            key for key in self._visible_setting_keys
            if self._is_channel_supported(*key)
        ]
        if keys != self._poll_channel_keys:
            self._poll_channel_index = 0
        self._poll_channel_keys = keys

    def _is_multi_card_layout(self):
        return self._channel_layout_mode != "single"

    def _is_channel_tabs_disabled_for_layout(self):
        return self._channel_layout_mode == "quad"

    def _refresh_setting_layout(self):
        if not hasattr(self, "_setting_grid"):
            return
        for record in self._setting_panels.values():
            self._setting_grid.removeWidget(record["wrapper"])
            record["wrapper"].hide()

        keys = self._desired_setting_keys()
        _, columns = _CHANNEL_LAYOUTS[self._channel_layout_mode]
        multi_card = columns > 1
        self._setting_grid.setContentsMargins(0, 8 if multi_card else 0, 0, 0)
        self._setting_grid.setSpacing(8 if multi_card else 0)
        self._setting_grid.setColumnStretch(0, 1)
        self._setting_grid.setColumnStretch(1, int(multi_card))
        for index, key in enumerate(keys):
            record = self._get_or_create_setting_panel(key)
            row, column = divmod(index, columns)
            self._setting_grid.addWidget(record["wrapper"], row, column)
            record["wrapper"].show()
            record["setting_frame"].show()

        self._visible_setting_keys = keys
        current_key = (self.current_device, self.current_channel)
        if current_key not in self._setting_panels and keys:
            current_key = keys[0]
        if current_key in self._setting_panels:
            self._bind_setting_panel(current_key)
        self._sync_setting_poll_targets()

    def _activate_setting_action(self, device_label, channel_num):
        if device_label is None or channel_num is None:
            return
        key = (device_label, int(channel_num))
        if key not in self._setting_panels:
            return
        changed = self._bound_panel_key != key
        self._bind_setting_panel(key)
        if changed:
            self._apply_channel_theme(*key)
            self._start_channel_sync()

    def _set_channel_layout_mode(self, mode):
        if mode not in _CHANNEL_LAYOUT_ICONS:
            return
        if mode == self._channel_layout_mode:
            self._refresh_channel_layout_button_styles()
            return
        self._channel_layout_mode = mode
        self._refresh_setting_layout()
        self._refresh_channel_layout_button_styles()
        self._apply_channel_theme(self.current_device, self.current_channel)
        self._update_ui_connection_state(
            self.current_device, self.devices[self.current_device]["is_connected"]
        )
        self._start_channel_sync()
        self._refresh_current_channel_once()
        logger.info("Channel layout changed: %s", mode)

    def _refresh_channel_layout_button_styles(self):
        for mode, btn in getattr(self, "channel_layout_buttons", {}).items():
            selected = mode == self._channel_layout_mode
            icon = QIcon()
            normal_color = "#2dd4bf" if selected else "#8d96a6"
            active_color = "#5eead4" if selected else "#d7dde8"
            icon.addPixmap(
                tinted_svg_icon(_CHANNEL_LAYOUT_ICONS[mode], normal_color, 16).pixmap(16, 16),
                QIcon.Normal,
            )
            icon.addPixmap(
                tinted_svg_icon(_CHANNEL_LAYOUT_ICONS[mode], active_color, 16).pixmap(16, 16),
                QIcon.Active,
            )
            btn.setIcon(icon)
            btn.setChecked(selected)
            background = "rgba(20, 184, 166, 36)" if selected else "transparent"
            hover_background = "#252c3a"
            btn.setStyleSheet(f"""
                QPushButton#channelLayoutButton {{
                    background-color: {background};
                    border: none;
                    border-radius: 6px;
                    padding: 0px;
                    min-width: 26px; max-width: 26px;
                    min-height: 26px; max-height: 26px;
                }}
                QPushButton#channelLayoutButton:hover {{
                    background-color: {hover_background};
                }}
            """)

    def _create_channel_tabs(self):
        self._tab_bar = ChannelTabBar()

        self._channel_tabs_layout = self._tab_bar.layout()

        self.channel_tab_buttons = []
        self._channel_tab_separator = None
        self._build_channel_tab_buttons()

        return self._tab_bar

    def _build_channel_tab_buttons(self):
        for btn in self.channel_tab_buttons:
            self._channel_tabs_layout.removeWidget(btn)
            btn.hide()
            btn.setParent(None)
            btn.deleteLater()
        self.channel_tab_buttons.clear()

        if self._channel_tab_separator is not None:
            self._channel_tabs_layout.removeWidget(self._channel_tab_separator)
            self._channel_tab_separator.hide()
            self._channel_tab_separator.setParent(None)
            self._channel_tab_separator.deleteLater()
            self._channel_tab_separator = None

        while self._channel_tabs_layout.count():
            item = self._channel_tabs_layout.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        self._channel_tabs_layout.setContentsMargins(0, 4, 0, 0)
        self._channel_tabs_layout.setSpacing(2)

        dual = self._is_dual_mode()
        if dual:
            for dev_label in ["A", "B"]:
                for ch in self._channels_for_device(dev_label):
                    btn = QPushButton(f"\u25cf {dev_label}-CH{ch}")
                    btn.setCheckable(True)
                    btn.setProperty("device_label", dev_label)
                    btn.setProperty("channel", ch)
                    btn.setMinimumSize(90, 36)
                    btn.setCursor(Qt.PointingHandCursor)
                    btn.clicked.connect(
                        lambda checked=False, d=dev_label, c=ch: self._switch_channel(d, c)
                    )
                    self.channel_tab_buttons.append(btn)
                    self._channel_tabs_layout.addWidget(btn, 0, Qt.AlignBottom)
                if dev_label == "A":
                    sep = QFrame()
                    sep.setFixedWidth(2)
                    sep.setFixedHeight(24)
                    sep.setStyleSheet(f"QFrame {{ background: {PANEL_BORDER}; border: none; }}")
                    self._channel_tab_separator = sep
                    self._channel_tabs_layout.addWidget(sep, 0, Qt.AlignVCenter)
        else:
            single_label = self._get_single_device_label()
            for ch in self._channels_for_device(single_label):
                btn = QPushButton(f"\u25cf CH{ch}")
                btn.setCheckable(True)
                btn.setProperty("device_label", single_label)
                btn.setProperty("channel", ch)
                btn.setMinimumSize(90, 36)
                btn.setCursor(Qt.PointingHandCursor)
                btn.clicked.connect(
                    lambda checked=False, d=single_label, c=ch: self._switch_channel(d, c)
                )
                self.channel_tab_buttons.append(btn)
                self._channel_tabs_layout.addWidget(btn, 0, Qt.AlignBottom)

        self._channel_tabs_layout.addStretch()

        self.channel_layout_switcher = RoundedFrame("#11141a", "#2a3140", 8)
        self.channel_layout_switcher.setObjectName("channelLayoutSwitcher")
        self.channel_layout_switcher.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        switcher_layout = QHBoxLayout(self.channel_layout_switcher)
        switcher_layout.setContentsMargins(4, 4, 4, 4)
        switcher_layout.setSpacing(2)

        self.channel_layout_buttons = {}
        tooltips = {
            "single": "Single-card layout",
            "dual": "Two-card layout",
            "quad": "Four-card grid layout",
        }
        for mode in _CHANNEL_LAYOUT_BUTTON_MODES:
            btn = QPushButton()
            btn.setObjectName("channelLayoutButton")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setIconSize(QSize(16, 16))
            btn.setToolTip(tooltips[mode])
            btn.clicked.connect(
                lambda checked=False, layout_mode=mode:
                self._set_channel_layout_mode(layout_mode)
            )
            self.channel_layout_buttons[mode] = btn
            switcher_layout.addWidget(btn)

        switcher_holder = QWidget()
        switcher_holder.setObjectName("channelLayoutSwitcherHolder")
        switcher_holder.setStyleSheet(
            "QWidget#channelLayoutSwitcherHolder { background: transparent; border: none; }"
        )
        holder_layout = QVBoxLayout(switcher_holder)
        holder_layout.setContentsMargins(0, 0, 0, 6)
        holder_layout.setSpacing(0)
        holder_layout.addWidget(self.channel_layout_switcher, 0, Qt.AlignBottom)
        self._channel_tabs_layout.addWidget(switcher_holder, 0, Qt.AlignBottom)
        self._refresh_channel_layout_button_styles()

        self._sync_channel_tab_button_states(update_visibility=False)
        self._refresh_channel_tab_styles()

    def _sync_channel_tab_button_states(self, update_visibility=True):
        tabs_disabled = self._is_channel_tabs_disabled_for_layout()
        for btn in self.channel_tab_buttons:
            dev_label = btn.property("device_label")
            ch = btn.property("channel")
            supported = bool(
                dev_label and ch is not None
                and self._is_channel_supported(dev_label, int(ch))
            )
            enabled = supported and not tabs_disabled
            btn.setEnabled(enabled)
            if update_visibility:
                btn.setVisible(supported)
            btn.setCursor(Qt.PointingHandCursor if enabled else Qt.ArrowCursor)
            if dev_label and ch is not None:
                if supported and tabs_disabled:
                    btn.setToolTip("Channel switching is disabled in four-channel view")
                else:
                    btn.setToolTip(self._channel_module_tooltip(dev_label, int(ch)))

    def _get_single_device_label(self):
        connected = self._connected_device_labels()
        if connected:
            return connected[0]
        return "A"

    def _channel_action_button_style(self, accent, accent_hover):
        return f"""
        QPushButton {{
            background-color: #0c1a38; color: {accent};
            border: 1px solid {accent}; border-radius: {WIDGET_RADIUS};
            padding: 4px 18px; font-size: 12px; min-width: 88px;
            min-height: 27px; max-height: 27px; font-weight: 700;
        }}
        QPushButton:hover {{ background-color: #12213f; color: {accent_hover}; border: 1px solid {accent_hover}; }}
        QPushButton:disabled {{ background-color: {DISABLED_BTN_BG}; color: {DISABLED_TEXT}; border: 1px solid {DISABLED_BTN_BORDER}; }}
        """

    def _dirty_set_button_style(self, accent):
        theme = self._current_channel_theme()
        hover = theme['accent_hover']
        return f"""
        QPushButton {{
            background-color: {accent}; color: #111111; border: 1px solid {accent};
            border-radius: {WIDGET_RADIUS}; padding: 4px 18px; font-size: 12px;
            min-width: 88px; min-height: 27px; max-height: 27px; font-weight: 700;
        }}
        QPushButton:hover {{ background-color: {hover}; }}
        QPushButton:disabled {{ background-color: {DISABLED_BTN_BG}; color: {DISABLED_TEXT}; border: 1px solid {DISABLED_BTN_BORDER}; }}
        """

    def _build_channel_tab_style(
        self, dev_label, ch, checked=False, bar_border_color=None, detached=False
    ):
        theme = self._channel_theme(dev_label, ch)
        border_color = theme['accent_border'] if checked else PANEL_BORDER
        if bar_border_color is None:
            bar_border_color = self._get_current_border_color()
        dual = self._is_dual_mode()
        font_size = "11px" if dual else "12px"
        tab_pad = "9px 12px" if dual else "10px 18px"
        corner = WIDGET_RADIUS

        if detached:
            radius_str = f"border-radius: {corner};"
            active_bottom_border = border_color
            inactive_bottom_border = PANEL_BORDER
            hover_bottom_border = theme['accent_border']
        else:
            top_radius = f"border-top-left-radius: {corner}; border-top-right-radius: {corner};"
            bottom_radius = "border-bottom-left-radius: 0px; border-bottom-right-radius: 0px;"
            radius_str = f"{top_radius} {bottom_radius}"
            active_bottom_border = CONTENT_BG
            inactive_bottom_border = bar_border_color
            hover_bottom_border = bar_border_color

        disabled_part = f"""
            QPushButton:disabled {{
                background-color: {DISABLED_BG}; color: {DISABLED_TEXT};
                border: 1px solid {DISABLED_BORDER};
                border-bottom: 1px solid {DISABLED_BORDER};
                {radius_str}
                padding: {tab_pad}; font-size: {font_size}; font-weight: 700;
            }}
        """
        if checked:
            return f"""
            QPushButton {{
                background-color: {CONTENT_BG}; color: {theme['accent']};
                border: 1px solid {border_color};
                border-bottom: 1px solid {active_bottom_border};
                {radius_str}
                padding: {tab_pad}; font-size: {font_size}; font-weight: 700;
                margin-bottom: 0px;
            }}
            {disabled_part}
            """
        else:
            return f"""
            QPushButton {{
                background-color: {INACTIVE_TAB_BG}; color: {theme['text_dim']};
                border: 1px solid {PANEL_BORDER};
                border-bottom: 1px solid {inactive_bottom_border};
                {radius_str}
                padding: {tab_pad}; font-size: {font_size}; font-weight: 700;
            }}
            QPushButton:hover {{
                background-color: {INACTIVE_TAB_HOVER_BG}; color: #ffffff;
                border: 1px solid {theme['accent_border']};
                border-bottom: 1px solid {hover_bottom_border};
            }}
            {disabled_part}
            """

    def _get_current_border_color(self):
        theme = self._current_channel_theme()
        return theme['accent_border']

    def _build_mode_button_style(self, active=False):
        theme = self._current_channel_theme()
        disabled_part = f"""
            QPushButton:disabled {{
                background-color: transparent; color: #3a4a6a;
                border: none; padding: 6px 14px; font-size: 12px; border-radius: {WIDGET_RADIUS};
            }}
        """
        if active:
            return f"""
            QPushButton {{
                background-color: {theme['accent']}; color: #111111;
                border: none; padding: 6px 14px; font-size: 12px;
                font-weight: 700; border-radius: {WIDGET_RADIUS};
            }}
            {disabled_part}
            """
        else:
            return f"""
            QPushButton {{
                background-color: transparent; color: {MODE_INACTIVE_TEXT};
                border: none; padding: 6px 14px; font-size: 12px; border-radius: {WIDGET_RADIUS};
            }}
            QPushButton:hover {{ background-color: #0f1d35; color: #dbe6ff; }}
            {disabled_part}
            """

    def _apply_mode_button_styles(self):
        for btn in self.mode_buttons:
            btn.setStyleSheet(self._build_mode_button_style(btn.isChecked()))

    def _refresh_channel_tab_styles(self):
        dual = self._is_dual_mode()
        detached = self._is_multi_card_layout()
        tabs_disabled = self._is_channel_tabs_disabled_for_layout()
        total = len(self.channel_tab_buttons)
        idx = 0
        active_btn = None
        if dual:
            for dev_label in ["A", "B"]:
                for ch in self._channels_for_device(dev_label):
                    if idx < total:
                        is_active = (
                            not tabs_disabled
                            and dev_label == self.current_device
                            and ch == self.current_channel
                            and self._is_channel_supported(dev_label, ch)
                        )
                        self.channel_tab_buttons[idx].setStyleSheet(
                            self._build_channel_tab_style(
                                dev_label, ch, is_active, detached=detached
                            )
                        )
                        self.channel_tab_buttons[idx].setChecked(is_active)
                        if is_active:
                            active_btn = self.channel_tab_buttons[idx]
                        idx += 1
        else:
            single_label = self._get_single_device_label()
            for ch in self._channels_for_device(single_label):
                if idx < total:
                    is_active = (
                        not tabs_disabled
                        and ch == self.current_channel
                        and self._is_channel_supported(single_label, ch)
                    )
                    self.channel_tab_buttons[idx].setStyleSheet(
                        self._build_channel_tab_style(
                            single_label, ch, is_active, detached=detached
                        )
                    )
                    self.channel_tab_buttons[idx].setChecked(is_active)
                    if is_active:
                        active_btn = self.channel_tab_buttons[idx]
                    idx += 1

        if hasattr(self, "_tab_bar"):
            self._tab_bar.set_draw_bottom_border(not detached)
        QTimer.singleShot(
            0, lambda: self._update_tab_bar_active_rect(None if detached else active_btn)
        )

    def _update_tab_bar_active_rect(self, active_btn):
        if active_btn and hasattr(self, '_tab_bar'):
            rect = active_btn.geometry()
            self._tab_bar.set_active_tab_rect(rect)
        elif hasattr(self, '_tab_bar'):
            self._tab_bar.set_active_tab_rect(None)

    def _apply_setting_frame_style(self, border_color, background=CONTENT_BG):
        multi_card = self._is_multi_card_layout()
        top_radius = CHANNEL_CARD_RADIUS if multi_card else 0
        self.setting_frame.set_rounded_style(
            background,
            border_color,
            (top_radius, top_radius, CHANNEL_CARD_RADIUS, CHANNEL_CARD_RADIUS),
            draw_top_border=multi_card,
        )

    def _apply_bound_panel_theme(self, dev_label, channel_num):
        theme = self._channel_theme(dev_label, channel_num)
        if self._is_dual_mode():
            title = f"{dev_label} - Channel {channel_num}"
        else:
            title = f"Channel {channel_num}"
        self.channel_title_label.setText(title)
        self._apply_setting_frame_style(theme["accent_border"])
        self.output_toggle.setAccentColor(theme["accent"])
        btn_style = self._channel_action_button_style(
            theme["accent"], theme["accent_hover"]
        )
        self.measure_btn.setStyleSheet(btn_style)
        self.set_btn.setStyleSheet(btn_style)
        self._apply_mode_button_styles()
        self._update_output_visual_state()
        self._update_set_button_dirty_state()

    def _apply_channel_theme(self, dev_label, channel_num):
        current_key = (dev_label, channel_num)
        panel_keys = list(dict.fromkeys([
            *self._visible_setting_keys,
            current_key,
        ]))
        for key in panel_keys:
            if key not in self._setting_panels:
                continue
            with self._temporarily_bound_setting_panel(key):
                self._apply_bound_panel_theme(*key)

        border_color = self._channel_theme(dev_label, channel_num)["accent_border"]
        self.channel_interaction_frame.setStyleSheet(f"""
            QFrame#ChannelInteractionFrame {{
                background-color: transparent;
                border: none;
            }}
        """)
        if hasattr(self, "_tab_bar"):
            self._tab_bar.set_border_color(border_color)
            self._tab_bar.set_draw_bottom_border(not self._is_multi_card_layout())
        self._refresh_channel_tab_styles()
        self._refresh_channel_layout_button_styles()

    def _on_voltage_text_changed(self, text, device_label=None, channel_num=None):
        self._activate_setting_action(device_label, channel_num)
        self._dirty_voltage = True
        self._update_set_button_dirty_state()

    def _on_current_text_changed(self, text, device_label=None, channel_num=None):
        self._activate_setting_action(device_label, channel_num)
        self._dirty_current = True
        self._update_set_button_dirty_state()

    def _update_set_button_dirty_state(self):
        if (self._dirty_voltage or self._dirty_current) and self.set_btn.isEnabled():
            theme = self._current_channel_theme()
            self.set_btn.setStyleSheet(self._dirty_set_button_style(theme['accent']))
        else:
            theme = self._current_channel_theme()
            self.set_btn.setStyleSheet(self._channel_action_button_style(theme['accent'], theme['accent_hover']))

    def _update_output_visual_state(self):
        is_on = self.output_toggle.isChecked()
        theme = self._current_channel_theme()
        accent = theme['accent']

        value_color = accent if is_on else VALUE_OFF_COLOR

        self.voltage_value.setStyleSheet(f"""
            QLineEdit {{ font-family: {FONT_MONO}; font-size: 26px; font-weight: bold; color: {value_color}; background: transparent; border: none; letter-spacing: 1px; }}
        """)
        self.current_value.setStyleSheet(f"""
            QLineEdit {{ font-family: {FONT_MONO}; font-size: 26px; font-weight: bold; color: {value_color}; background-color: transparent; border: none; letter-spacing: 1px; }}
        """)

    def _switch_channel(self, dev_label, ch):
        if not self._is_channel_supported(dev_label, ch):
            return
        logger.debug("Switch channel: dev=%s, CH%s", dev_label, ch)
        self.current_device = dev_label
        self.current_channel = ch
        self._dirty_voltage = False
        self._dirty_current = False
        self._refresh_setting_layout()
        self._dirty_voltage = False
        self._dirty_current = False
        panel = self._setting_panels.get((dev_label, ch))
        if panel is not None:
            panel["dirty_voltage"] = False
            panel["dirty_current"] = False
        self._apply_channel_theme(dev_label, ch)
        self._update_ui_connection_state(dev_label, True)
        self._start_channel_sync()
        self._refresh_current_channel_once()

    def _map_instrument_mode_to_ui_mode(self, inst_mode):
        mapping = {
            "PS2Q": "PS2Q", "CCL": "CC", "CCLOAD": "CC", "CCLoad": "CC",
            "VMET": "VMETer", "VMETER": "VMETer", "VMETer": "VMETer",
            "AMET": "AMETer", "AMETER": "AMETer", "AMETer": "AMETer",
        }
        return mapping.get(inst_mode, inst_mode)

    def _map_ui_mode_to_instrument_mode(self, ui_mode):
        return {"PS2Q": "PS2Q", "CC": "CCLoad", "VMETer": "VMETer", "AMETer": "AMETer"}.get(ui_mode, "PS2Q")

    def _get_current_mode_text(self):
        if self.cv_btn.isChecked():
            return "PS2Q"
        if self.cc_btn.isChecked():
            return "CC"
        if self.cr_btn.isChecked():
            return "VMETer"
        if self.cp_btn.isChecked():
            return "AMETer"
        return "PS2Q"

    def _update_labels_for_mode(self, ui_mode):
        if ui_mode == "PS2Q":
            self.voltage_set_label.setText("Set")
            self.current_set_label.setText("Lim")
            self.voltage_set_input.setEnabled(True)
            self.limit_current_value.setEnabled(True)
            self.voltage_input_container.set_rounded_style(
                INPUT_BG, INPUT_BORDER, WIDGET_RADIUS
            )
            self.current_input_container.set_rounded_style(
                INPUT_BG, INPUT_BORDER, WIDGET_RADIUS
            )
        elif ui_mode == "CC":
            self.voltage_set_label.setText("Lim")
            self.current_set_label.setText("Set")
            self.voltage_set_input.setEnabled(True)
            self.limit_current_value.setEnabled(True)
            self.voltage_input_container.set_rounded_style(
                INPUT_BG, INPUT_BORDER, WIDGET_RADIUS
            )
            self.current_input_container.set_rounded_style(
                INPUT_BG, INPUT_BORDER, WIDGET_RADIUS
            )
        else:
            self.voltage_set_label.setText("---")
            self.current_set_label.setText("---")
            self.voltage_set_input.setEnabled(False)
            self.limit_current_value.setEnabled(False)
            self.voltage_input_container.set_rounded_style(
                "#070F28", "#131D3A", WIDGET_RADIUS
            )
            self.current_input_container.set_rounded_style(
                "#070F28", "#131D3A", WIDGET_RADIUS
            )

    def _on_mode_button_clicked(self, clicked_button, device_label=None, channel_num=None):
        self._activate_setting_action(device_label, channel_num)
        for btn in self.mode_buttons:
            btn.setChecked(btn is clicked_button)
        self._apply_mode_button_styles()

        ui_mode = self._get_current_mode_text()
        self._update_labels_for_mode(ui_mode)

        dev = self.devices[self.current_device]
        if dev["is_connected"] and dev["n6705c"]:
            try:
                inst_mode = self._map_ui_mode_to_instrument_mode(ui_mode)
                with self._state_poller.writing():
                    dev["n6705c"].set_mode(self.current_channel, inst_mode)
                logger.info("[%s] Channel %d mode set to: %s", self.current_device, self.current_channel, inst_mode)
                self._start_channel_sync()
            except Exception as e:
                logger.error("Failed to set mode: %s", e)

    def _on_output_toggle_clicked(self, checked, device_label=None, channel_num=None):
        self._activate_setting_action(device_label, channel_num)
        dev = self.devices[self.current_device]
        if dev["is_connected"] and dev["n6705c"]:
            try:
                with self._state_poller.writing():
                    if checked:
                        dev["n6705c"].channel_on(self.current_channel)
                    else:
                        dev["n6705c"].channel_off(self.current_channel)
            except Exception as e:
                logger.error("Toggle failed: %s", e)
        self._update_output_visual_state()

    def _on_voltage_input_enter(self, device_label=None, channel_num=None):
        self._activate_setting_action(device_label, channel_num)
        dev = self.devices[self.current_device]
        if not dev["is_connected"] or not dev["n6705c"]:
            return
        try:
            value = float(self.voltage_set_input.text())
            ui_mode = self._get_current_mode_text()
            with self._state_poller.writing():
                if ui_mode == "PS2Q":
                    dev["n6705c"].set_voltage(self.current_channel, value)
                elif ui_mode == "CC":
                    dev["n6705c"].set_voltage_limit(self.current_channel, value)
        except Exception as e:
            logger.error("Voltage set failed: %s", e)
        self.voltage_set_input.selectAll()

    def _on_current_input_enter(self, device_label=None, channel_num=None):
        self._activate_setting_action(device_label, channel_num)
        dev = self.devices[self.current_device]
        if not dev["is_connected"] or not dev["n6705c"]:
            return
        try:
            value = float(self.limit_current_value.text())
            ui_mode = self._get_current_mode_text()
            with self._state_poller.writing():
                if ui_mode == "PS2Q":
                    dev["n6705c"].set_current_limit(self.current_channel, value)
                elif ui_mode == "CC":
                    value = -abs(value)
                    self.limit_current_value.setText(f"{value:.4f}")
                    dev["n6705c"].set_current(self.current_channel, value)
        except Exception as e:
            logger.error("Current set failed: %s", e)
        self.limit_current_value.selectAll()

    def _on_measure_clicked(self, device_label=None, channel_num=None):
        self._activate_setting_action(device_label, channel_num)
        self._start_channel_sync()

    def _on_set_clicked(self, device_label=None, channel_num=None):
        self._activate_setting_action(device_label, channel_num)
        dev = self.devices[self.current_device]
        if not dev["is_connected"] or not dev["n6705c"]:
            return
        try:
            n6705c = dev["n6705c"]
            ch = self.current_channel
            ui_mode = self._get_current_mode_text()
            inst_mode = self._map_ui_mode_to_instrument_mode(ui_mode)
            with self._state_poller.writing():
                n6705c.set_mode(ch, inst_mode)

                if ui_mode == "PS2Q":
                    n6705c.set_voltage(ch, float(self.voltage_set_input.text()))
                    n6705c.set_current_limit(ch, float(self.limit_current_value.text()))
                elif ui_mode == "CC":
                    n6705c.set_voltage_limit(ch, float(self.voltage_set_input.text()))
                    cur = -abs(float(self.limit_current_value.text()))
                    self.limit_current_value.setText(f"{cur:.4f}")
                    n6705c.set_current(ch, cur)

            self._dirty_voltage = False
            self._dirty_current = False
            self._update_set_button_dirty_state()
            logger.info("[%s] Channel %d settings applied", self.current_device, ch)
        except Exception as e:
            logger.error("Set failed: %s", e)

    def update_channel_values(self, dev_label, channel_num, voltage, current, limit_current=None):
        key = (dev_label, int(channel_num))
        panels = getattr(self, "_setting_panels", {})
        if panels:
            current_key = (self.current_device, self.current_channel)
            if key != current_key and key not in self._visible_setting_keys:
                return
            if key not in panels:
                return
            if self._bound_panel_key == key:
                self._update_bound_channel_values(voltage, current, limit_current)
            else:
                with self._temporarily_bound_setting_panel(key):
                    self._update_bound_channel_values(voltage, current, limit_current)
        elif key == (self.current_device, self.current_channel):
            N6705CAnalyserUI._update_bound_channel_values(
                self, voltage, current, limit_current
            )

    def _update_bound_channel_values(self, voltage, current, limit_current=None):
        self.voltage_value.setText(f"{voltage:.4f}")
        abs_current = abs(current)
        if abs_current < 1e-6:
            current_scale, current_unit = 1e9, "nA"
        elif abs_current < 1e-3:
            current_scale, current_unit = 1e6, "µA"
        elif abs_current < 1:
            current_scale, current_unit = 1e3, "mA"
        else:
            current_scale, current_unit = 1, "A"
        self.current_value.setText(f"{current * current_scale:.4f}")
        self.current_value_label.setText(f"CURRENT ({current_unit})")
        if limit_current is not None:
            self.limit_current_value.setText(f"{limit_current:.4f}")

    def get_channel_settings(self, channel_num):
        if 1 <= channel_num <= 4 and self.channels:
            channel = self.channels[0]
            return {
                'enabled': channel['toggle'].isChecked(),
                'voltage_set': float(channel['voltage_set_input'].text()),
                'current_set': float(channel['current_value'].text()),
                'current_limit': float(channel['limit_current_value'].text())
            }
        return None

    def get_channel_toggle(self, channel_num):
        if 1 <= channel_num <= 4 and self.channels:
            return self.channels[0]['toggle']
        return None

    def set_all_channels_enabled(self, enabled):
        for channel in self.channels:
            channel['toggle'].setChecked(enabled)

    def _on_search(self, label):
        if label in self._search_threads and self._search_threads[label].isRunning():
            return
        logger.debug("N6705C search started: label=%s", label)
        w = self.conn_widgets[label]
        w["status"].setText("Searching...")
        w["status"].setStyleSheet("color: #ff9800; font-weight:bold;")
        w["search_btn"].setEnabled(False)
        w["search_btn"].start_spinning()

        if DEBUG_MOCK:
            QTimer.singleShot(600, lambda: self._on_search_finished(label, ["MOCK::N6705C"]))
            return

        from core.n6705c import SearchThread as _SearchThread

        thread = _SearchThread(label, self)
        thread.search_result.connect(self._on_search_finished)
        thread.finished.connect(lambda: self._search_threads.pop(label, None))
        self._search_threads[label] = thread
        thread.start()

    def _on_search_finished(self, label, found):
        logger.debug("N6705C search finished: label=%s, found=%s", label, found)
        w = self.conn_widgets[label]
        w["combo"].clear()
        if found:
            for d in found:
                w["combo"].addItem(d)
            w["status"].setText(f"Found {len(found)} instrument(s)")
            w["status"].setStyleSheet("color: #00a859; font-weight:bold;")
        else:
            w["combo"].addItem("No power supply found")
            w["status"].setText("No power supply found")
            w["status"].setStyleSheet("color: #e53935; font-weight:bold;")
        w["search_btn"].stop_spinning()
        w["search_btn"].setEnabled(True)
        if not DEBUG_MOCK:
            self._maybe_show_scope_hint()

    def _maybe_show_scope_hint(self):
        """搜索完成后提示搜索作用域（每次运行仅弹一次，未配置跨网段时才弹）。"""
        if getattr(self, "_scope_hint_shown", False):
            return
        from core.n6705c.search_worker import discovery_scope_hint
        hint = discovery_scope_hint()
        if not hint:
            return
        self._scope_hint_shown = True
        QMessageBox.information(self, "Search Scope", hint)

    def _on_toggle_connection(self, label):
        if self.devices[label]["is_connected"]:
            self._disconnect(label)
        else:
            self._connect(label)

    def _connect(self, label):
        logger.debug("N6705C connecting: label=%s", label)
        w = self.conn_widgets[label]
        w["status"].setText("Connecting...")
        w["status"].setStyleSheet("color: #ff9800; font-weight:bold;")
        w["connect_btn"].setEnabled(False)

        if self._instrument_manager:
            from core.instruments import InstrumentSpec
            address = w["combo"].currentText()
            self._instrument_manager.connect_async(InstrumentSpec(
                instrument_type="n6705c",
                role="power_analyzer",
                connection_kind="visa",
                slot=label,
                resource=address,
            ))
            return

        address = w["combo"].currentText()
        thread = QThread(self)
        worker = _ConnectWorker(address)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.success.connect(
            lambda instance, idn, resource, lb=label: self._on_local_connect_success(
                lb, instance, idn, resource
            )
        )
        worker.error.connect(
            lambda message, lb=label: self._on_local_connect_error(lb, message)
        )
        worker.finished.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(lambda lb=label: self._on_local_connect_finished(lb))
        self._connect_threads[label] = thread
        self._connect_workers[label] = worker
        thread.start()

    def _on_local_connect_success(self, label, n6705c, idn, address):
        w = self.conn_widgets[label]
        idn_parts = idn.split(",")
        serial = idn_parts[2].strip() if len(idn_parts) >= 3 else ""
        model = idn_parts[1].strip() if len(idn_parts) >= 2 else "Power Supply"

        self.devices[label]["n6705c"] = n6705c
        self.devices[label]["is_connected"] = True

        if self._top:
            connect_fn = getattr(self._top, f"connect_{label.lower()}", None)
            if connect_fn:
                connect_fn(address, n6705c_instance=n6705c, serial=serial)

        w["status"].setText(f"\u25cf Connected: {model}")
        w["status"].setStyleSheet("color: #00a859; font-weight:bold;")
        update_connect_button_state(w["connect_btn"], connected=True)
        w["connect_btn"].setEnabled(True)
        self._update_ui_connection_state(label, True)
        self._rebuild_dynamic_sections()
        self.connection_status_changed.emit(True)

        if label == self.current_device:
            self._start_channel_sync()
            self._refresh_current_channel_once()
        else:
            self._update_polling_switch_state()

    def _on_local_connect_error(self, label, message):
        w = self.conn_widgets[label]
        w["status"].setText("Connection failed")
        w["status"].setStyleSheet("color: #e53935; font-weight:bold;")
        w["connect_btn"].setEnabled(True)
        logger.error("[%s] Connect error: %s", label, message)

    def _on_local_connect_finished(self, label):
        self._connect_workers.pop(label, None)
        self._connect_threads.pop(label, None)

    def _disconnect(self, label):
        logger.debug("N6705C disconnecting: label=%s", label)
        w = self.conn_widgets[label]
        try:
            if self._instrument_manager:
                session_id = f"n6705c:{label}"
                self._instrument_manager.disconnect_async(session_id)
                return
            elif self._top:
                disconnect_fn = getattr(self._top, f"disconnect_{label.lower()}", None)
                if disconnect_fn:
                    disconnect_fn()
            else:
                n6705c = self.devices[label]["n6705c"]
                if n6705c:
                    n6705c.disconnect()

            self.devices[label]["n6705c"] = None
            self.devices[label]["is_connected"] = False

            w["status"].setText("\u25cf Disconnected")
            w["status"].setStyleSheet("color: #8ea6cf; font-weight:bold;")
            update_connect_button_state(w["connect_btn"], connected=False)
            self._update_ui_connection_state(label, False)
            self._rebuild_dynamic_sections()
            self._update_polling_switch_state()
            self.connection_status_changed.emit(False)
        except Exception as e:
            w["status"].setText("Disconnect failed")
            w["status"].setStyleSheet("color: #e53935; font-weight:bold;")
            logger.error("[%s] Disconnect error: %s", label, e)

    def _update_ui_connection_state(self, label, connected):
        any_connected = any(
            self._supported_channels_for_device(device_label)
            for device_label in self._connected_device_labels()
        )
        self._sync_connection_empty_state(any_connected)
        if hasattr(self, "channel_layout_switcher"):
            self.channel_layout_switcher.setVisible(any_connected)

        self._sync_channel_tab_button_states(update_visibility=True)

        if self._channel_tab_separator is not None:
            self._channel_tab_separator.setVisible(all(
                any(self._is_channel_supported(label, ch)
                    for ch in self._channels_for_device(label))
                for label in ("A", "B")
            ))

        for key, record in self._setting_panels.items():
            supported = self._is_channel_supported(*key)
            panel_visible = supported and key in self._visible_setting_keys
            record["wrapper"].setVisible(panel_visible)
            record["setting_frame"].setVisible(panel_visible)
            with self._temporarily_bound_setting_panel(key):
                self.setting_frame.setEnabled(supported)
                if supported:
                    border_color = self._current_channel_theme()["accent_border"]
                    background = CONTENT_BG
                else:
                    border_color = DISABLED_BORDER
                    background = DISABLED_BG
                self._apply_setting_frame_style(border_color, background)
                for btn in self.mode_buttons:
                    btn.setEnabled(supported)
                self.output_toggle.setEnabled(supported)
                self.measure_btn.setEnabled(supported)
                self.set_btn.setEnabled(supported)
                self.voltage_set_input.setEnabled(supported)
                self.limit_current_value.setEnabled(supported)
                self.voltage_value.setEnabled(supported)
                self.current_value.setEnabled(supported)
                self._update_set_button_dirty_state()

        active_channel_enabled = self._is_channel_supported(
            self.current_device, self.current_channel
        )
        border_color = (
            self._current_channel_theme()["accent_border"]
            if active_channel_enabled else DISABLED_BORDER
        )
        self.channel_interaction_frame.setStyleSheet("""
            QFrame#ChannelInteractionFrame {
                background-color: transparent;
                border: none;
            }
        """)
        if hasattr(self, "_tab_bar"):
            self._tab_bar.set_border_color(border_color)
            self._tab_bar.set_draw_bottom_border(not self._is_multi_card_layout())
        self._refresh_channel_tab_styles()
        self._sync_setting_poll_targets()

        if hasattr(self, 'batch_tools_panel'):
            self.batch_content.setEnabled(any_connected)
            self.batch_toggle_btn.setEnabled(any_connected)
            if not any_connected and not self.batch_collapsed:
                self._toggle_batch_panel()
            if self._compact_view_active and any_connected and self.batch_collapsed:
                self._toggle_batch_panel()
            self._sync_compact_empty_state()
            if any_connected:
                self.batch_content.setStyleSheet(f"""
                    QFrame {{
                        background-color: {PANEL_BG};
                        border: 1px solid {PANEL_BORDER};
                        border-top: none;
                        border-bottom-left-radius: {CONTAINER_RADIUS};
                        border-bottom-right-radius: {CONTAINER_RADIUS};
                    }}
                """)
            else:
                self.batch_content.setStyleSheet(f"""
                    QFrame {{
                        background-color: {DISABLED_BG};
                        border: 1px solid {DISABLED_BORDER};
                        border-top: none;
                        border-bottom-left-radius: {CONTAINER_RADIUS};
                        border-bottom-right-radius: {CONTAINER_RADIUS};
                    }}
                """)

        if hasattr(self, 'consumption_test_panel'):
            self.ct_content.setEnabled(any_connected)
            self.ct_toggle_btn.setEnabled(any_connected)
            self.ct_start_btn.setEnabled(any_connected and not self.is_testing)
            if any_connected:
                self.ct_content.setStyleSheet(f"""
                    QFrame {{
                        background-color: {PANEL_BG};
                        border: 1px solid {PANEL_BORDER};
                        border-top: none;
                        border-bottom-left-radius: {CONTAINER_RADIUS};
                        border-bottom-right-radius: {CONTAINER_RADIUS};
                    }}
                """)
            else:
                self.ct_content.setStyleSheet(f"""
                    QFrame {{
                        background-color: {DISABLED_BG};
                        border: 1px solid {DISABLED_BORDER};
                        border-top: none;
                        border-bottom-left-radius: {CONTAINER_RADIUS};
                        border-bottom-right-radius: {CONTAINER_RADIUS};
                    }}
                """)
        if hasattr(self, 'arb_toggle_btn'):
            self.arb_content.setEnabled(any_connected)
            self.arb_toggle_btn.setEnabled(any_connected)
            self._arb_refresh_action_state()
            if any_connected:
                self.arb_content.setStyleSheet(f"""
                    QFrame {{
                        background-color: {PANEL_BG};
                        border: 1px solid {PANEL_BORDER};
                        border-top: none;
                        border-bottom-left-radius: {CONTAINER_RADIUS};
                        border-bottom-right-radius: {CONTAINER_RADIUS};
                    }}
                """)
            else:
                self.arb_content.setStyleSheet(f"""
                    QFrame {{
                        background-color: {DISABLED_BG};
                        border: 1px solid {DISABLED_BORDER};
                        border-top: none;
                        border-bottom-left-radius: {CONTAINER_RADIUS};
                        border-bottom-right-radius: {CONTAINER_RADIUS};
                    }}
                """)

if __name__ == "__main__":
    from ui.standalone import apply_window_icon, resize_and_center_window

    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    win = N6705CAnalyserUI()
    win.setWindowTitle("Power Control")
    apply_window_icon(win, "n6705c_analyser")
    resize_and_center_window(win)
    win.show()

    sys.exit(app.exec())
