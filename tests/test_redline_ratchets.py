"""红线存量棘轮：`print()` / `setFixedHeight()` / 写死 `'@py'` / Emoji 数量只减不增。

范围：`core/` · `ui/` · `instruments/` · `lib/`（不含 `lib/i2c/config/` 厂商 eFuse 脚本）+ 根目录入口模块。
基线为 2026-12-26 实测值；收敛后请同步下调基线（新文件基线视为 0）。
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCOPE_DIRS = ("core", "ui", "instruments", "lib")
SCOPE_FILES = ("main.py", "version.py", "log_config.py", "debug_config.py", "resource_path.py")
SCOPE_EXCLUDE = ("lib/i2c/config",)
SKIP_DIRS = {"__pycache__"}

PRINT_RE = re.compile(r"(?<![\w.])print\s*\(")
FIXED_HEIGHT_RE = re.compile(r"\.setFixedHeight\s*\(")
AT_PY_RE = re.compile(r"['\"]@py['\"]")
EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF]")

PRINT_BASELINE = {
    "core/ai/eval_runner.py": 2,
    "core/ai/replay.py": 17,
    "instruments/MCU_IO/YD_RP2040.py": 3,
    "instruments/audioPrecision/apx500_demo.py": 23,
    "instruments/audioPrecision/apx500_driver.py": 12,
    "instruments/chambers/vt6002_chamber.py": 11,
    "instruments/scopes/keysight/dsox4034a.py": 1,
    "instruments/wirelessConnectivityTester/rohde_schwarz/_probe_scpi.py": 8,
    "instruments/wirelessConnectivityTester/rohde_schwarz/cmw270/__init__.py": 1,
    "instruments/wirelessConnectivityTester/rohde_schwarz/cmw500/__init__.py": 1,
    "lib/i2c/i2c_demo_x64.py": 13,
    "ui/modules/keysight_53230a_module_frame.py": 2,
    "ui/modules/n6705c_module_frame.py": 1,
    "ui/modules/oscilloscope_module_frame.py": 2,
    "ui/pages/module_test/_sections/test_plan_panel.py": 1,
    "ui/widgets/banner.py": 1,
    "ui/widgets/empty_state.py": 1,
    "ui/widgets/groups_editor.py": 1,
    "ui/widgets/result_table.py": 1,
    "ui/widgets/run_control_bar.py": 1,
}

SET_FIXED_HEIGHT_BASELINE = {
    "ui/ai/ai_assist_panel.py": 3,
    "ui/ai/ai_settings_dialog.py": 1,
    "ui/ai/chat_view.py": 4,
    "ui/ai/curate_dialog.py": 2,
    "ui/ai/kk_lab_memory_dialog.py": 1,
    "ui/app_top_bar.py": 1,
    "ui/instrument_status.py": 1,
    "ui/main_window.py": 1,
    "ui/modules/IIC_Module/i2c_mixin.py": 24,
    "ui/modules/IIC_Module/i2c_module_frame.py": 1,
    "ui/modules/IIC_Module/i2c_widgets.py": 3,
    "ui/modules/ch9114f_gpio_module_frame.py": 6,
    "ui/modules/mcu_io_module_frame.py": 15,
    "ui/modules/n6705c_module_frame.py": 4,
    "ui/modules/oscilloscope_module_frame.py": 2,
    "ui/modules/serialCom_module/controls/send_area.py": 1,
    "ui/modules/serialCom_module/dialogs/panel_dialogs.py": 13,
    "ui/modules/serialCom_module/dialogs/settings_dialog.py": 20,
    "ui/modules/serialCom_module/independent_window.py": 1,
    "ui/modules/serialCom_module/mixins/connection_mixin.py": 1,
    "ui/modules/serialCom_module/mixins/send_mixin.py": 1,
    "ui/modules/serialCom_module/mixins/toolbar_mixin.py": 9,
    "ui/modules/serialCom_module/serial_chart_dialog.py": 3,
    "ui/modules/serialCom_module/serial_log_panel.py": 6,
    "ui/modules/serialCom_module/widgets.py": 1,
    "ui/nav_controller.py": 2,
    "ui/pages/chamber/chamber_control_ui.py": 9,
    "ui/pages/charger_test/iterm_test.py": 1,
    "ui/pages/consumption_test/view_config.py": 9,
    "ui/pages/consumption_test/view_panels.py": 9,
    "ui/pages/consumption_test/widgets.py": 4,
    "ui/pages/module_test/_sections/command_bar.py": 1,
    "ui/pages/module_test/_sections/detail_dock.py": 1,
    "ui/pages/module_test/_sections/left_rail.py": 1,
    "ui/pages/orchestrator/instrument_connection_panel.py": 4,
    "ui/pages/orchestrator/node_palette.py": 1,
    "ui/pages/orchestrator/property_panel.py": 2,
    "ui/pages/oscilloscope/oscilloscope_base_ui.py": 5,
    "ui/pages/oscilloscope/widgets.py": 3,
    "ui/pages/pmu/pmu_1811/page.py": 2,
    "ui/pages/pmu/pmu_1811/widgets/context_menu.py": 1,
    "ui/pages/pmu_test/ft_calib_ov_dmm_card.py": 3,
    "ui/pages/pmu_test/pmu_isGain_ui.py": 6,
    "ui/pages/power_analyzer/analyser_view_arb.py": 1,
    "ui/pages/power_analyzer/analyser_view_batch.py": 1,
    "ui/pages/power_analyzer/analyser_view_setting.py": 3,
    "ui/pages/power_analyzer/datalog/standalone.py": 1,
    "ui/pages/power_analyzer/datalog/view_connection.py": 2,
    "ui/pages/power_analyzer/datalog/view_layout.py": 7,
    "ui/pages/power_analyzer/datalog/widgets.py": 1,
    "ui/pages/power_analyzer/power_analyzer_analyser_ui.py": 3,
    "ui/pages/power_analyzer/power_analyzer_datalog_help.py": 1,
    "ui/pages/power_analyzer/power_analyzer_suite_ui.py": 2,
    "ui/widgets/card.py": 1,
    "ui/widgets/dark_combobox.py": 1,
    "ui/widgets/sidebar_nav_button.py": 1,
    "ui/widgets/toast_notification.py": 1,
}

AT_PY_BASELINE = {
    "instruments/digitMultimeter/keysight/keysight_34461A.py": 2,
    "instruments/frequencyCounter/keysight_53230A.py": 2,
    "instruments/power/itech/it2705.py": 1,
    "instruments/power/keysight/n6705c.py": 2,
    "instruments/scopes/tektronix/mso64b.py": 2,
    "instruments/wirelessConnectivityTester/rohde_schwarz/base.py": 2,
}

EMOJI_BASELINE = {
    "core/ai/ai_service.py": 6,
    "core/ai/trace_store.py": 2,
    "core/module_test/report/template.py": 1,
    "ui/ai/ai_assist_panel.py": 2,
    "ui/ai/transcript_exporter.py": 7,
    "ui/pages/consumption_test/high_low_temp_test_ui.py": 1,
    "ui/pages/pmu_test/clk_test_ui.py": 1,
}


def _iter_scope() -> list[Path]:
    files: list[Path] = []
    for name in SCOPE_FILES:
        p = ROOT / name
        if p.is_file():
            files.append(p)
    for d in SCOPE_DIRS:
        base = ROOT / d
        if not base.is_dir():
            continue
        for p in base.rglob("*.py"):
            rel = p.relative_to(ROOT).as_posix()
            if any(rel.startswith(ex) for ex in SCOPE_EXCLUDE):
                continue
            if any(part in SKIP_DIRS for part in p.relative_to(ROOT).parts):
                continue
            files.append(p)
    return sorted(set(files))


def _counts(pattern: re.Pattern[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for p in _iter_scope():
        n = len(pattern.findall(p.read_text(encoding="utf-8", errors="replace")))
        if n:
            out[p.relative_to(ROOT).as_posix()] = n
    return out


def _assert_ratchet(name: str, pattern: re.Pattern[str], baseline: dict[str, int]) -> None:
    problems = [
        f"{rel}: {n} > 基线 {baseline.get(rel, 0)}"
        for rel, n in sorted(_counts(pattern).items())
        if n > baseline.get(rel, 0)
    ]
    assert not problems, f"{name} 存量增加（只减不增）：\n" + "\n".join(problems)


def test_print_not_increased() -> None:
    _assert_ratchet("print()", PRINT_RE, PRINT_BASELINE)


def test_set_fixed_height_not_increased() -> None:
    _assert_ratchet("setFixedHeight()", FIXED_HEIGHT_RE, SET_FIXED_HEIGHT_BASELINE)


def test_hardcoded_at_py_not_increased() -> None:
    _assert_ratchet("写死 '@py'", AT_PY_RE, AT_PY_BASELINE)


def test_emoji_not_increased() -> None:
    _assert_ratchet("Emoji", EMOJI_RE, EMOJI_BASELINE)
