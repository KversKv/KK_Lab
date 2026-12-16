# -*- coding: utf-8 -*-
"""N6705C Datalog 设置对话框（底部控制栏齿轮入口）。

七个标签页：
1. Instruments      —— 默认仪器管理（新增/修改/删除 + 自动连接，与仪器连接面板联动）
2. Network Scan     —— 跨网段主动扫描 CIDR 配置（discovery.json extra_subnets）
3. DLog Save        —— 录制完成后自动保存 .dlog（开关/目录/命名模板/序号递增）
4. Waveform Summary —— 波形摘要事件算法与分段参数（AISettings + 本模块设置）
5. Stage Resample   —— 按阶段重采样导出参数（datalog_settings.json stage_resample）
6. Update Log       —— 按日期分组的改动要点（EN/中文切换，只读可复制）
7. About            —— 版本信息 / 配置目录 / RESET JSON 还原默认配置

本模块不 import 主页面模块（power_analyzer_datalog_ui），仅持有其引用调用公共方法，
避免循环依赖；设置存取为模块级函数，供主页面热路径（波形摘要渲染 /
录制收尾自动保存）直接读取。
"""

import dataclasses
import ipaddress
import json
import os
import platform
import re
from datetime import datetime

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QHeaderView,
    QVBoxLayout,
    QWidget,
)

from core.ai.config import AISettings
from log_config import get_logger
from resource_path import get_user_data_dir, is_frozen
from ui.pages.power_analyzer import datalog_style as dss

logger = get_logger(__name__)


# Update Log 数据源: (日期, 英文要点列表, 中文要点列表), 两列表一一对应, 新条目追加在最前
_UPDATE_LOG_ENTRIES = [
    ("2026-12-16", [
        "Added Extraction Preview: use the configured Stage Resample algorithm to preview extracted stage waveforms below the Datalog Viewer without writing files.",
        "Aligned the preview and main plot areas with linked horizontal axes and in-plot preview labels, preserving the original left edge.",
        "Added an × SVG button to the Extraction Preview title bar for hiding the preview without affecting the main plot.",
    ], [
        "新增 Extraction Preview：按 Stage Resample 设置提取可见通道，并在 Datalog Viewer 下方预览阶段波形，全程不写入文件。",
        "预览标签移至绘图区内部，两张图保留原始左边界，横轴刻度、平移和缩放保持同步。",
        "Extraction Preview 标题栏新增 × SVG 关闭按钮，可随时隐藏预览并保留主图数据。",
    ]),
    ("2026-12-14", [
        "Add Instrument Manually now includes Auto Connect, keeping the device card and saved default instrument settings in sync.",
        "Instrument cards now provide Edit in the right-click menu, updating both the card and its saved default configuration.",
    ], [
        "Add Instrument Manually 新增 Auto Connect 勾选项，同步更新设备卡片与默认仪器配置。",
        "仪器卡片右键菜单新增 Edit，可直接修改仪器信息并同步更新默认配置。",
    ]),
    ("2026-12-01", [
        "AI Assistant Stage Resample now follows a three-step loop: without markers it first asks you to describe the first five stages (or any five consecutive stages), calibrates parameters inside that small time window, then extracts the whole waveform in one pass with the converged parameters and saves them for your next export (with confirmation).",
        "AI Assistant can now run more tool rounds per request on the Datalog page, so parameter calibration no longer stops halfway with a tool-limit message; large waveforms are extracted with a coarser evaluation grid instead of being rejected.",
        "Fixed AI Assistant reporting no waveform data on long recordings: the injected summary is now trimmed with statistics, spike events and stage segments kept intact, instead of being cut down to a title by an oversized trend-point block.",
        "New Stage Resample export: compress waveforms into stage boundary times + stage means (stages.txt + per-stage stats), with a dedicated settings tab for detection/merge/output parameters and an optional external stage log that takes priority over automatic detection.",
        "AI Assistant now analyzes imported waveforms on the same aligned time axis as the chart: zoomed-window summaries and Marker A/B statistics correctly cover file-imported channels with time offsets.",
        "Fixed combined CSV re-import applying time offsets twice: reopened files now keep the exact timeline of the original session.",
    ], [
        "AI 助手 Stage Resample 改为三步闭环：未打 Marker 时先请你描述前 5 段（或其它任意连续 5 段）波形，在该小时间窗内标定参数，收敛后一次性提取全波形并经确认保存参数供下次导出使用。",
        "AI 助手在本页单次请求可执行更多轮工具调用，参数标定不再中途因「达到工具调用上限」停止；大点数波形改用更粗评估网格提取，不再被直接拒绝。",
        "修复长录制波形下 AI 助手报「无波形数据」：注入摘要裁剪改为优先保全统计/尖峰事件/阶段段落，不再被超大趋势点块裁成只剩标题。",
        "新增 Stage Resample 导出：把波形压缩为阶段边界时间 + 阶段均值（stages.txt + 每段统计），设置新增专用参数页，支持外部阶段日志优先切分。",
        "AI 助手现按与图表一致的对齐时间轴分析导入波形：缩放窗口摘要与 Marker A/B 区间统计正确覆盖带时差的导入通道。",
        "修复合并 CSV 重新导入时时差被双重应用：重开文件的时间轴与原会话完全一致。",
    ]),
    ("2026-11-26", [
        "MEASUREMENT table height now adapts to window height: extra height fills the table until all rows fit, then goes to the Datalog Viewer.",
        "Added an invisible drag handle in the gap between the chart and MEASUREMENT: hover to reveal the grip, drag to resize the table manually.",
    ], [
        "MEASUREMENT 表格高度随窗口自适应：新增高度先补表格直至全部行显示，之后只留给 Datalog Viewer。",
        "波形与 MEASUREMENT 之间的间距新增透明拖拽条：悬停显示握把，拖动可手动调整表格高度。",
    ]),
    ("2026-11-18", [
        "New Update Log tab in Settings: changes grouped by date with EN/中文 toggle.",
        "Update Log supports multi-line selection, Select All (Ctrl+A) and copy.",
    ], [
        "设置新增 Update Log 标签页：按日期分组改动要点，支持中英切换。",
        "Update Log 支持跨行选中、全选（Ctrl+A）与复制。",
    ]),
    ("2026-11-12", [
        "Fixed waveform selection not working in the Datalog chart.",
    ], [
        "修复 Datalog 图表波形无法选中的问题。",
    ]),
    ("2026-11-11", [
        "IT2705 Datalog now uses the ELOG recorder for real 20 us sampling.",
        "Faster IT2705 ELOG fetching and waveform rendering.",
        "Fixed missing slot-B waveforms and Start crash with mixed A+B connections.",
        "Fixed IT2705 connection failure caused by double-wrapped default instrument addresses.",
    ], [
        "IT2705 Datalog 改走 ELOG 记录仪，实现 20 us 真实采样率。",
        "IT2705 ELOG 取数与波形绘图性能优化。",
        "修复 B 槽波形缺失与 A+B 混合连接时 Start 崩溃。",
        "修复 IT2705 默认仪器地址双重包裹导致连接失败。",
    ]),
    ("2026-11-10", [
        "Fixed duplicated chart right-click menus.",
        "Channel colors now follow the connected instrument model.",
    ], [
        "修复图表右键菜单重复弹出。",
        "通道配色按所连仪器型号区分。",
    ]),
    ("2026-11-09", [
        "IT2705 power analyzer supported (connection, channel gating and Datalog).",
        "Fixed IT2705 Socket auto-connect.",
    ], [
        "支持 IT2705 电源分析仪（连接、通道门禁与 Datalog）。",
        "修复 IT2705 Socket 自动连接。",
    ]),
    ("2026-10-29", [
        "Right-click in empty chart area can move markers again.",
    ], [
        "恢复图表空白区右键移动 Marker。",
    ]),
    ("2026-10-23", [
        "New in-page help manual dialog and one-click guided tour.",
        "New Settings dialog (gear button): instruments, network scan, auto save, waveform summary, about.",
        "Export waveform summary image (stage diagram + summary table) to clipboard.",
        "One-click capture fixed on high-DPI screens and now includes Channel Config.",
        "Layout rework: left icon rail with exclusive panels, bottom control bar, Custom Labels toggle in title bars.",
        "Chart grid changed to 8 equal divisions; fixed crosshair preview line residue.",
    ], [
        "新增页内帮助手册对话框与一键引导。",
        "新增设置对话框（齿轮按钮）：仪器、网段扫描、自动保存、波形摘要、关于。",
        "新增导出波形摘要图到剪贴板（阶段示意 + 汇总表）。",
        "一键截图修复高分屏空白并纳入 Channel Config 区域。",
        "布局重构：左侧图标 rail 互斥面板、底部控制栏、标题栏 Custom Labels 开关。",
        "纵轴网格改 8 格均分；修复十字预览线残留。",
    ]),
    ("2026-10-22", [
        "New suite window with title-bar tabs to switch Analyser / Datalog.",
        "One-click screenshot added; standalone window goes frameless.",
        "Fixed device cards stuck at 'Connecting...'.",
    ], [
        "新增套件窗口，标题栏 tab 快速切换 Analyser / Datalog。",
        "接入一键截图；独立运行窗口无边框化。",
        "修复设备卡片卡在 Connecting... 的问题。",
    ]),
    ("2026-10-19", [
        "Device card right-click menu: remove device and toggle auto-connect.",
    ], [
        "设备卡片右键支持删除与自动连接开关。",
    ]),
    ("2026-09-20", [
        "Pair-marker annotation boxes support drag move and right-click font size.",
        "Instrument connection management reworked; fixed concurrency races and state sync.",
    ], [
        "成对 Marker 注释框支持拖拽移动与右键字号调整。",
        "重构仪器连接管理，修复并发竞态与状态同步。",
    ]),
    ("2026-09-08", [
        "Marker right-click menu adds Move To (Abs/Delta) positioning.",
    ], [
        "Marker 右键菜单新增 Move To (Abs/Δ) 定位。",
    ]),
    ("2026-08-27", [
        "Value inputs: double-click selects all, mouse wheel adjusts values.",
    ], [
        "数值输入框支持双击全选与滚轮调值。",
    ]),
]


# ---------------------------------------------------------------------------
# Datalog 应用设置（user_data/n6705c/datalog_settings.json）
# ---------------------------------------------------------------------------

_SETTINGS_FILENAME = "datalog_settings.json"

_DEFAULT_SETTINGS = {
    "auto_connect_enabled": True,
    "dlog_save": {
        "auto_save": False,
        "save_dir": "",
        "name_template": "dlog_{datetime}",
        "auto_increment": False,
        "next_seq": 1,
    },
    "waveform_summary": {
        "max_stages": 40,
        "lttb_threshold": 3000,
        "pelt_max_n": 4000,
    },
    "stage_resample": {
        "min_size": 3,
        "beta": 10.0,
        "jump": 1,
        "L_short": 3,
        "abs_tol": 3.0,
        "rel_tol": 0.08,
        "pull_pre_spike": False,
        "pull_max_len": 5,
        "spike_ratio": 2.0,
        "time_mode": "next_start",
        "step_format": False,
        "round_t": 6,
        "round_y": 4,
    },
}


def _settings_path() -> str:
    return os.path.join(get_user_data_dir("n6705c"), _SETTINGS_FILENAME)


def load_datalog_app_settings() -> dict:
    """读取 Datalog 应用设置；文件缺失/损坏时回退默认值。"""
    cfg = json.loads(json.dumps(_DEFAULT_SETTINGS))  # 深拷贝默认
    path = _settings_path()
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                raw = json.load(f) or {}
            for key, val in raw.items():
                if isinstance(val, dict) and isinstance(cfg.get(key), dict):
                    cfg[key].update(val)
                elif key in cfg:
                    cfg[key] = val
        except (OSError, json.JSONDecodeError):
            logger.error("读取 datalog_settings.json 失败: %s", path, exc_info=True)
    return cfg


def save_datalog_app_settings(cfg: dict) -> bool:
    path = _settings_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        return True
    except OSError:
        logger.error("写入 datalog_settings.json 失败: %s", path, exc_info=True)
        return False


def waveform_summary_params() -> dict:
    """波形摘要渲染参数（_build_summary_stages 用）：max_stages/lttb_threshold/pelt_max_n。"""
    cfg = load_datalog_app_settings().get("waveform_summary", {})
    try:
        max_stages = max(1, int(cfg.get("max_stages", 40)))
    except (TypeError, ValueError):
        max_stages = 40
    try:
        lttb = max(100, int(cfg.get("lttb_threshold", 3000)))
    except (TypeError, ValueError):
        lttb = 3000
    try:
        pelt_max_n = max(100, int(cfg.get("pelt_max_n", 4000)))
    except (TypeError, ValueError):
        pelt_max_n = 4000
    return {
        "max_stages": max_stages,
        "lttb_threshold": lttb,
        "pelt_max_n": pelt_max_n,
    }


def stage_resample_params() -> dict:
    """阶段重采样参数（Stage Resample 导出用）：逐字段钳位，未知键忽略。"""
    cfg = load_datalog_app_settings().get("stage_resample", {})
    defaults = _DEFAULT_SETTINGS["stage_resample"]
    out: dict = {}
    for key in ("min_size", "jump", "L_short", "pull_max_len", "round_t", "round_y"):
        try:
            out[key] = int(cfg.get(key, defaults[key]))
        except (TypeError, ValueError):
            out[key] = defaults[key]
    out["min_size"] = max(2, out["min_size"])
    out["jump"] = max(1, out["jump"])
    out["L_short"] = max(0, out["L_short"])
    out["pull_max_len"] = max(1, out["pull_max_len"])
    out["round_t"] = min(9, max(0, out["round_t"]))
    out["round_y"] = min(9, max(0, out["round_y"]))
    for key in ("beta", "abs_tol", "rel_tol", "spike_ratio"):
        try:
            out[key] = float(cfg.get(key, defaults[key]))
        except (TypeError, ValueError):
            out[key] = defaults[key]
    out["beta"] = max(0.1, out["beta"])
    out["abs_tol"] = max(0.0, out["abs_tol"])
    out["rel_tol"] = min(1.0, max(0.0, out["rel_tol"]))
    out["spike_ratio"] = max(1.0, out["spike_ratio"])
    out["pull_pre_spike"] = bool(cfg.get("pull_pre_spike", defaults["pull_pre_spike"]))
    out["step_format"] = bool(cfg.get("step_format", defaults["step_format"]))
    mode = cfg.get("time_mode", defaults["time_mode"])
    out["time_mode"] = mode if mode in ("next_start", "midpoint", "last") else "next_start"
    return out


def apply_stage_resample_params(params: dict) -> dict:
    """AI 受控写入：已知字段合并进 stage_resample 并持久化，返回钳位后的读回值。"""
    from core.n6705c.datalog_resample import ResampleConfig

    known = {f.name for f in dataclasses.fields(ResampleConfig)} - {"stage_log"}
    updates = {k: v for k, v in params.items() if k in known}
    if not updates:
        return {"ok": False, "_message": "无可写入的参数字段（未知键被忽略）。"}
    cfg = load_datalog_app_settings()
    cfg.setdefault("stage_resample", {}).update(updates)
    if not save_datalog_app_settings(cfg):
        return {"ok": False, "_message": "写入 datalog_settings.json 失败，请查看日志。"}
    applied = stage_resample_params()
    logger.info("AI 写入 Stage Resample 参数: %s", updates)
    return {
        "ok": True,
        "applied": applied,
        "_message": (
            f"已写入 {len(updates)} 个 Stage Resample 参数，下次导出即生效；"
            "若设置对话框正打开，请关闭重开以看到新值。"
        ),
    }


def default_dlog_save_dir() -> str:
    """自动保存默认目录：开发态 <项目根>/Results/datalog；打包后用户数据目录。"""
    if is_frozen():
        return get_user_data_dir("n6705c", "datalog")
    project_root = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.dirname(os.path.abspath(__file__))
    )))
    return os.path.join(project_root, "Results", "datalog")


def _dedupe_dlog_base(base: str) -> str:
    """未开序号递增时避免覆盖：base.dlog 已存在则追加 _2/_3..."""
    candidate = base
    idx = 2
    while os.path.exists(f"{candidate}.dlog"):
        candidate = f"{base}_{idx}"
        idx += 1
    return candidate


def build_auto_save_paths(cfg: dict, unit_count: int) -> tuple[list[str], int | None]:
    """按 DLog Save 设置生成自动保存路径。

    模板占位符：{date}=YYYYMMDD、{time}=HHMMSS、{datetime}=YYYYMMDD_HHMMSS、{seq}=NNN。
    auto_increment 开启：模板含 {seq} 则替换为当前序号，否则文件名追加 _NNN；
    返回的 next_seq 由调用方落盘。未开启时文件已存在则追加 _2/_3 防覆盖。

    返回 (paths, next_seq)；next_seq 为 None 表示本次未消耗序号。
    """
    save_cfg = cfg.get("dlog_save", {}) if isinstance(cfg, dict) else {}
    template = str(save_cfg.get("name_template") or "dlog_{datetime}").strip() \
        or "dlog_{datetime}"
    save_dir = str(save_cfg.get("save_dir") or "").strip() or default_dlog_save_dir()

    now = datetime.now()
    name = template.replace("{datetime}", now.strftime("%Y%m%d_%H%M%S"))
    name = name.replace("{date}", now.strftime("%Y%m%d"))
    name = name.replace("{time}", now.strftime("%H%M%S"))

    auto_inc = bool(save_cfg.get("auto_increment"))
    next_seq = None
    if auto_inc:
        try:
            seq = max(1, int(save_cfg.get("next_seq", 1)))
        except (TypeError, ValueError):
            seq = 1
        next_seq = seq + 1
        if "{seq}" in name:
            name = name.replace("{seq}", f"{seq:03d}")
        else:
            name = f"{name}_{seq:03d}"
    else:
        name = name.replace("{seq}", "")
        # 占位符置空后折叠残留的分隔符（run__20261023 → run_20261023）
        name = re.sub(r"[_\-]{2,}", "_", name).strip("_-")

    name = re.sub(r'[<>:"/\\|?*]', "_", name).strip(" ._-") or "dlog"
    base = os.path.join(save_dir, name)
    if not auto_inc:
        base = _dedupe_dlog_base(base)

    unit_count = max(1, int(unit_count))
    paths = [f"{base}.dlog"]
    paths.extend(f"{base}_unit{idx}.dlog" for idx in range(1, unit_count))
    return paths, next_seq


# ---------------------------------------------------------------------------
# 默认仪器列表（user_data/n6705c/default_devices.json）读写
# ---------------------------------------------------------------------------

def _default_devices_path() -> str:
    return os.path.join(get_user_data_dir("n6705c"), "default_devices.json")


def load_default_devices() -> list[dict]:
    path = _default_devices_path()
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        devices = data.get("devices", []) if isinstance(data, dict) else []
        return [d for d in devices if isinstance(d, dict) and d.get("visa_resource")]
    except (OSError, json.JSONDecodeError):
        logger.debug("Load default_devices.json failed", exc_info=True)
        return []


def save_default_devices(devices: list[dict]) -> bool:
    path = _default_devices_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"devices": devices}, f, ensure_ascii=False, indent=2)
        return True
    except OSError:
        logger.warning("Write default_devices.json failed", exc_info=True)
        return False


# ---------------------------------------------------------------------------
# 对话框 QSS（叠加在 dss.dlg_style 之上）
# ---------------------------------------------------------------------------

_SETTINGS_QSS = """
    QTabWidget::pane {
        border: 1px solid #1e3460;
        border-radius: 3px;
        background-color: #0a1628;
        top: -1px;
    }
    QTabBar::tab {
        background-color: #0c1a35;
        color: #8eb0e3;
        padding: 6px 12px;
        border: 1px solid #1e3460;
        border-bottom: none;
        border-top-left-radius: 3px;
        border-top-right-radius: 3px;
        margin-right: 2px;
        font-size: 12px;
    }
    QTabBar::tab:selected {
        background-color: #162d55;
        color: #eaf2ff;
    }
    QTabBar::tab:hover:!selected {
        background-color: #122448;
    }
    QCheckBox {
        color: #c8daf5;
        font-size: 12px;
        spacing: 6px;
    }
    QCheckBox::indicator {
        width: 14px;
        height: 14px;
    }
    QCheckBox:disabled {
        color: #3a5070;
    }
    QSpinBox, QDoubleSpinBox {
        background-color: #0c1a35;
        border: 1px solid #1e3460;
        border-radius: 3px;
        color: #eaf2ff;
        padding: 4px 8px;
        font-size: 12px;
    }
    QSpinBox:focus, QDoubleSpinBox:focus {
        border-color: #3a6fd4;
    }
    QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {
        background-color: #0a1428;
        color: #3a5070;
        border-color: #142542;
    }
    QTableWidget#settingsTable {
        background-color: transparent;
        border: 1px solid #152040;
        color: #c8daf5;
        font-size: 12px;
        gridline-color: #152040;
    }
    QTableWidget#settingsTable::item {
        padding: 2px 8px;
    }
    QTableWidget#settingsTable::item:selected {
        background-color: #1e3460;
    }
    QTableWidget#settingsTable QHeaderView::section {
        background-color: #0b1528;
        color: #5a7fad;
        font-weight: 600;
        font-size: 11px;
        padding: 4px 8px;
        border: none;
        border-bottom: 2px solid #1a2b52;
        border-right: 1px solid #12203a;
    }
    QTableWidget#settingsTable QHeaderView::section:last {
        border-right: none;
    }
    QListWidget#settingsList {
        background-color: #0c1a35;
        border: 1px solid #1e3460;
        border-radius: 3px;
        color: #eaf2ff;
        font-size: 12px;
    }
    QListWidget#settingsList::item {
        padding: 4px 8px;
    }
    QListWidget#settingsList::item:selected {
        background-color: #1e3460;
    }
    QTextEdit#updateLogView {
        background: transparent;
        border: none;
    }
    QTextEdit#updateLogView QScrollBar:vertical {
        background: #0a1628;
        width: 10px;
        margin: 0;
    }
    QTextEdit#updateLogView QScrollBar::handle:vertical {
        background: #1e3460;
        border-radius: 4px;
        min-height: 30px;
    }
    QTextEdit#updateLogView QScrollBar::handle:vertical:hover {
        background: #2a4a80;
    }
    QTextEdit#updateLogView QScrollBar::add-line:vertical,
    QTextEdit#updateLogView QScrollBar::sub-line:vertical {
        height: 0;
    }
    QTextEdit#updateLogView QScrollBar::add-page:vertical,
    QTextEdit#updateLogView QScrollBar::sub-page:vertical {
        background: none;
    }
"""

_RESET_BTN_STYLE = """
    QPushButton {
        background-color: #4a1626;
        border: 1px solid #d14b72;
        border-radius: 3px;
        color: #ffd7e2;
        padding: 6px 18px;
        font-size: 12px;
        font-weight: bold;
    }
    QPushButton:hover {
        background-color: #6b1f35;
    }
"""


# ---------------------------------------------------------------------------
# 单台仪器 新增/修改 子对话框
# ---------------------------------------------------------------------------

class _InstrumentEditDialog(QDialog):
    """新增/修改一台默认仪器；返回 {serial, model, display_ip, visa_resource, auto_connect}。"""

    def __init__(self, parent=None, device=None, lock_address=False):
        super().__init__(parent)
        self._result = None
        self.setWindowTitle("Edit Instrument" if device else "Add Instrument")
        self.setFixedWidth(420)
        self.setStyleSheet(dss.dlg_style(combo=True))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        title = QLabel("Edit Instrument" if device else "Add Instrument")
        title.setStyleSheet(dss.DIALOG_TITLE_STYLE)
        layout.addWidget(title)

        device = device or {}
        visa_resource = device.get("visa_resource", "")
        is_usb = visa_resource.upper().startswith("USB")
        # Socket 连接（如 IT2705 的 30000 端口原始套接字，无 HiSLIP 服务）
        socket_m = re.match(
            r"^TCPIP\d*::([^:]+)::(\d+)::SOCKET$", visa_resource, re.IGNORECASE
        )

        layout.addWidget(QLabel("Connection Type"))
        self._conn_type_combo = QComboBox()
        self._conn_type_combo.addItems(["TCP/IP (LAN)", "TCP/IP (Socket)", "USB"])
        self._conn_type_combo.setCurrentIndex(2 if is_usb else (1 if socket_m else 0))
        layout.addWidget(self._conn_type_combo)

        self._ip_label = QLabel("IP Address")
        layout.addWidget(self._ip_label)
        self._ip_edit = QLineEdit()
        self._ip_edit.setPlaceholderText("e.g. 192.168.3.99")
        layout.addWidget(self._ip_edit)

        self._port_label = QLabel("Port")
        layout.addWidget(self._port_label)
        self._port_edit = QLineEdit()
        self._port_edit.setPlaceholderText("e.g. 30000")
        self._port_edit.setText(socket_m.group(2) if socket_m else "30000")
        layout.addWidget(self._port_edit)

        self._usb_label = QLabel("USB Resource String")
        layout.addWidget(self._usb_label)
        self._usb_edit = QLineEdit()
        self._usb_edit.setPlaceholderText("e.g. USB0::0x2A8D::0x1802::MY56006098::INSTR")
        layout.addWidget(self._usb_edit)

        if is_usb:
            self._usb_edit.setText(visa_resource)
            self._ip_label.hide()
            self._ip_edit.hide()
            self._port_label.hide()
            self._port_edit.hide()
        else:
            ip = visa_resource.split("::")[1] if "::" in visa_resource else ""
            self._ip_edit.setText(device.get("display_ip") or ip)
            self._usb_label.hide()
            self._usb_edit.hide()
            if not socket_m:
                self._port_label.hide()
                self._port_edit.hide()

        layout.addWidget(QLabel("Serial Number (optional)"))
        self._serial_edit = QLineEdit()
        self._serial_edit.setPlaceholderText("e.g. MY56006098")
        self._serial_edit.setText(device.get("serial", ""))
        layout.addWidget(self._serial_edit)

        self._auto_connect_cb = QCheckBox("Auto Connect (connect on startup)")
        self._auto_connect_cb.setChecked(bool(device.get("auto_connect", False)))
        layout.addWidget(self._auto_connect_cb)

        if lock_address:
            # 已连接 / 连接中的仪器仅允许修改自动连接
            self._conn_type_combo.setEnabled(False)
            self._ip_edit.setEnabled(False)
            self._port_edit.setEnabled(False)
            self._usb_edit.setEnabled(False)
            self._serial_edit.setEnabled(False)
            lock_hint = QLabel(
                "Connected or connecting instrument: only Auto Connect can be changed."
            )
            lock_hint.setStyleSheet(dss.HINT_TEXT_STYLE)
            layout.addWidget(lock_hint)

        self._conn_type_combo.currentIndexChanged.connect(self._on_conn_type_changed)

        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(8)
        btn_layout.addStretch()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setDefault(False)
        cancel_btn.setAutoDefault(False)
        cancel_btn.clicked.connect(self.reject)
        ok_btn = QPushButton("Save")
        ok_btn.setStyleSheet(dss.PRIMARY_BTN_STYLE)
        ok_btn.setDefault(True)
        ok_btn.setAutoDefault(True)
        ok_btn.clicked.connect(self._on_save)
        btn_layout.addWidget(cancel_btn)
        btn_layout.addWidget(ok_btn)
        layout.addLayout(btn_layout)

    def _on_conn_type_changed(self, index):
        lan = index in (0, 1)
        self._ip_label.setVisible(lan)
        self._ip_edit.setVisible(lan)
        self._port_label.setVisible(index == 1)
        self._port_edit.setVisible(index == 1)
        self._usb_label.setVisible(index == 2)
        self._usb_edit.setVisible(index == 2)

    def _on_save(self):
        conn_index = self._conn_type_combo.currentIndex()
        if conn_index in (0, 1):
            ip = self._ip_edit.text().strip()
            # 容忍粘贴完整 VISA 地址（如 TCPIP0::10.31.71.168::30000::SOCKET）：
            # 提取 host（Socket 模式顺带提取端口），否则原样拼包会产生双重包裹的非法地址
            if "::" in ip:
                parts = ip.split("::")
                if parts[0].upper().startswith("TCPIP") and len(parts) >= 2:
                    ip = parts[1].strip()
                    if conn_index == 1 and len(parts) >= 3 and parts[2].isdigit():
                        self._port_edit.setText(parts[2])
            if not ip:
                QMessageBox.warning(self, "输入不完整", "请填写 IP 地址。")
                return
            if "::" in ip:
                QMessageBox.warning(self, "Invalid Address", "Please enter a valid IP address.")
                return
            if conn_index == 0:
                visa_resource = f"TCPIP0::{ip}::hislip0::INSTR"
            else:
                port_text = self._port_edit.text().strip() or "30000"
                try:
                    port = int(port_text)
                    if not (1 <= port <= 65535):
                        raise ValueError(port_text)
                except ValueError:
                    QMessageBox.warning(self, "输入不完整", "请填写合法端口号 (1-65535)。")
                    return
                visa_resource = f"TCPIP0::{ip}::{port}::SOCKET"
            display_ip = ip
        else:
            usb_str = self._usb_edit.text().strip()
            if not usb_str:
                QMessageBox.warning(self, "输入不完整", "请填写 USB 资源串。")
                return
            visa_resource = usb_str
            display_ip = usb_str
        serial = self._serial_edit.text().strip() or visa_resource
        self._result = {
            "serial": serial,
            "model": "Power Supply",
            "display_ip": display_ip,
            "visa_resource": visa_resource,
            "auto_connect": self._auto_connect_cb.isChecked(),
        }
        self.accept()

    def result_device(self):
        return self._result


# ---------------------------------------------------------------------------
# 设置主对话框
# ---------------------------------------------------------------------------

class N6705CSettingsDialog(QDialog):
    """Datalog 页设置对话框（七标签页）。

    datalog_ui：N6705CDatalogUI 实例，用于仪器列表变更后的卡片联动
    （apply_instrument_settings / is_instrument_busy / 自动连接触发）。
    """

    def __init__(self, datalog_ui):
        super().__init__(datalog_ui)
        self._ui = datalog_ui
        self.setWindowTitle("Settings")
        self.setMinimumSize(640, 520)
        self.setStyleSheet(dss.dlg_style(combo=True) + _SETTINGS_QSS)

        self._settings = load_datalog_app_settings()
        self._ai_settings = AISettings.load()
        self._devices = load_default_devices()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        self._tabs = QTabWidget()
        self._tabs.addTab(self._build_instruments_tab(), "Instruments")
        self._tabs.addTab(self._build_network_tab(), "Network Scan")
        self._tabs.addTab(self._build_dlog_tab(), "DLog Save")
        self._tabs.addTab(self._build_waveform_tab(), "Waveform Summary")
        self._tabs.addTab(self._build_stage_resample_tab(), "Stage Resample")
        self._tabs.addTab(self._build_update_log_tab(), "Update Log")
        self._tabs.addTab(self._build_about_tab(), "About")
        layout.addWidget(self._tabs, 1)

        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(8)
        btn_layout.addStretch()
        self._cancel_btn = QPushButton("Cancel")
        self._cancel_btn.setDefault(False)
        self._cancel_btn.setAutoDefault(False)
        self._cancel_btn.clicked.connect(self.reject)
        self._apply_btn = QPushButton("Apply")
        self._apply_btn.setDefault(False)
        self._apply_btn.setAutoDefault(False)
        self._apply_btn.clicked.connect(self._apply_all)
        self._ok_btn = QPushButton("OK")
        self._ok_btn.setStyleSheet(dss.PRIMARY_BTN_STYLE)
        self._ok_btn.setDefault(True)
        self._ok_btn.setAutoDefault(True)
        self._ok_btn.clicked.connect(self._on_ok)
        btn_layout.addWidget(self._cancel_btn)
        btn_layout.addWidget(self._apply_btn)
        btn_layout.addWidget(self._ok_btn)
        layout.addLayout(btn_layout)

    # ---- Tab 1: Instruments -------------------------------------------------

    def _build_instruments_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        self._auto_connect_enabled_cb = QCheckBox(
            "Enable auto connect on startup (per-instrument Auto Connect below)"
        )
        self._auto_connect_enabled_cb.setChecked(
            bool(self._settings.get("auto_connect_enabled", True))
        )
        layout.addWidget(self._auto_connect_enabled_cb)

        hint = QLabel(
            "管理默认仪器列表（与左侧仪器连接面板的设备卡片同源）。"
            "已连接或连接中的仪器不能删除，地址不可修改。"
        )
        hint.setStyleSheet(dss.HINT_TEXT_STYLE)
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self._instruments_table = QTableWidget()
        self._instruments_table.setObjectName("settingsTable")
        self._instruments_table.setColumnCount(4)
        self._instruments_table.setHorizontalHeaderLabels(
            ["Model", "Serial", "Address", "Auto Connect"]
        )
        self._instruments_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self._instruments_table.setSelectionBehavior(QTableWidget.SelectRows)
        self._instruments_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self._instruments_table.verticalHeader().setVisible(False)
        self._instruments_table.horizontalHeader().setStretchLastSection(False)
        self._instruments_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self._instruments_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self._instruments_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self._instruments_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self._instruments_table.itemChanged.connect(self._on_instrument_item_changed)
        layout.addWidget(self._instruments_table, 1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        add_btn = QPushButton("Add...")
        add_btn.setDefault(False)
        add_btn.setAutoDefault(False)
        add_btn.clicked.connect(self._on_add_instrument)
        self._edit_instr_btn = QPushButton("Edit...")
        self._edit_instr_btn.setDefault(False)
        self._edit_instr_btn.setAutoDefault(False)
        self._edit_instr_btn.clicked.connect(self._on_edit_instrument)
        self._remove_instr_btn = QPushButton("Remove")
        self._remove_instr_btn.setDefault(False)
        self._remove_instr_btn.setAutoDefault(False)
        self._remove_instr_btn.clicked.connect(self._on_remove_instrument)
        btn_row.addWidget(add_btn)
        btn_row.addWidget(self._edit_instr_btn)
        btn_row.addWidget(self._remove_instr_btn)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        self._reload_instruments_table()
        return tab

    def _reload_instruments_table(self):
        table = self._instruments_table
        table.blockSignals(True)
        table.setRowCount(len(self._devices))
        for row, dev in enumerate(self._devices):
            visa_resource = dev.get("visa_resource", "")
            serial = dev.get("serial", "")
            busy = self._is_instrument_busy(serial, visa_resource)

            model_item = QTableWidgetItem(dev.get("model", "Power Supply"))
            serial_text = serial + ("  (connected)" if busy else "")
            serial_item = QTableWidgetItem(serial_text)
            addr_item = QTableWidgetItem(visa_resource)
            addr_item.setToolTip(visa_resource)
            auto_item = QTableWidgetItem()
            auto_item.setFlags(
                Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable
            )
            auto_item.setCheckState(
                Qt.Checked if dev.get("auto_connect") else Qt.Unchecked
            )
            for item in (model_item, serial_item, addr_item):
                item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            table.setItem(row, 0, model_item)
            table.setItem(row, 1, serial_item)
            table.setItem(row, 2, addr_item)
            table.setItem(row, 3, auto_item)
        table.blockSignals(False)

    def _on_instrument_item_changed(self, item):
        if item is None or item.column() != 3:
            return
        row = item.row()
        if 0 <= row < len(self._devices):
            self._devices[row]["auto_connect"] = item.checkState() == Qt.Checked

    def _is_instrument_busy(self, serial, visa_resource) -> bool:
        checker = getattr(self._ui, "is_instrument_busy", None)
        if callable(checker):
            return bool(checker(serial, visa_resource))
        return False

    def _selected_instrument_row(self) -> int:
        selected = self._instruments_table.selectedItems()
        if not selected:
            return -1
        return selected[0].row()

    def _on_add_instrument(self):
        dialog = _InstrumentEditDialog(self)
        if dialog.exec() != QDialog.Accepted or not dialog.result_device():
            return
        dev = dialog.result_device()
        if any(d.get("visa_resource") == dev["visa_resource"] for d in self._devices):
            QMessageBox.information(self, "已存在", "该地址的仪器已在列表中。")
            return
        self._devices.append(dev)
        self._reload_instruments_table()

    def _on_edit_instrument(self):
        row = self._selected_instrument_row()
        if not (0 <= row < len(self._devices)):
            QMessageBox.information(self, "未选择", "请先在列表中选择一台仪器。")
            return
        dev = dict(self._devices[row])
        busy = self._is_instrument_busy(dev.get("serial"), dev.get("visa_resource"))
        dialog = _InstrumentEditDialog(self, device=dev, lock_address=busy)
        if dialog.exec() != QDialog.Accepted or not dialog.result_device():
            return
        new_dev = dialog.result_device()
        if busy:
            # 地址锁定时保留原地址（理论上控件已禁用，双保险）
            new_dev["visa_resource"] = dev["visa_resource"]
            new_dev["display_ip"] = dev.get("display_ip", "")
        elif any(
            d.get("visa_resource") == new_dev["visa_resource"]
            for i, d in enumerate(self._devices) if i != row
        ):
            QMessageBox.information(self, "已存在", "该地址已被列表中另一台仪器使用。")
            return
        self._devices[row] = new_dev
        self._reload_instruments_table()

    def _on_remove_instrument(self):
        row = self._selected_instrument_row()
        if not (0 <= row < len(self._devices)):
            QMessageBox.information(self, "未选择", "请先在列表中选择一台仪器。")
            return
        dev = self._devices[row]
        if self._is_instrument_busy(dev.get("serial"), dev.get("visa_resource")):
            QMessageBox.information(
                self, "无法删除", "该仪器已连接或正在连接中，请先断开连接后再删除。"
            )
            return
        del self._devices[row]
        self._reload_instruments_table()

    # ---- Tab 2: Network Scan ------------------------------------------------

    def _build_network_tab(self) -> QWidget:
        from core.n6705c.search_worker import _load_extra_subnets

        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        hint = QLabel(
            "mDNS 只能自动发现本广播域（同一网段）内的仪器；被路由器 / VLAN 隔开的"
            "其它网段需在此配置后才会被主动扫描（CIDR 格式，如 10.31.40.0/24）。\n"
            "配置在下次点击 Refresh Search 时生效。"
        )
        hint.setStyleSheet(dss.HINT_TEXT_STYLE)
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self._subnet_list = QListWidget()
        self._subnet_list.setObjectName("settingsList")
        self._subnet_list.setSelectionMode(QAbstractItemView.SingleSelection)
        for cidr in _load_extra_subnets():
            self._subnet_list.addItem(cidr)
        layout.addWidget(self._subnet_list, 1)

        add_row = QHBoxLayout()
        add_row.setSpacing(8)
        self._subnet_edit = QLineEdit()
        self._subnet_edit.setPlaceholderText("e.g. 10.31.40.0/24")
        add_subnet_btn = QPushButton("Add")
        add_subnet_btn.setDefault(False)
        add_subnet_btn.setAutoDefault(False)
        add_subnet_btn.clicked.connect(self._on_add_subnet)
        remove_subnet_btn = QPushButton("Remove")
        remove_subnet_btn.setDefault(False)
        remove_subnet_btn.setAutoDefault(False)
        remove_subnet_btn.clicked.connect(self._on_remove_subnet)
        add_row.addWidget(self._subnet_edit, 1)
        add_row.addWidget(add_subnet_btn)
        add_row.addWidget(remove_subnet_btn)
        layout.addLayout(add_row)
        return tab

    def _on_add_subnet(self):
        cidr = self._subnet_edit.text().strip()
        if not cidr:
            return
        try:
            net = ipaddress.ip_network(cidr, strict=False)
        except ValueError:
            QMessageBox.warning(
                self, "格式错误", f"无效的网段（CIDR）：{cidr}\n示例：10.31.40.0/24"
            )
            return
        normalized = str(net)
        existing = [
            self._subnet_list.item(i).text() for i in range(self._subnet_list.count())
        ]
        if normalized in existing or cidr in existing:
            QMessageBox.information(self, "已存在", f"网段 {cidr} 已在列表中。")
            return
        self._subnet_list.addItem(cidr)
        self._subnet_edit.clear()

    def _on_remove_subnet(self):
        row = self._subnet_list.currentRow()
        if row < 0:
            QMessageBox.information(self, "未选择", "请先选择一个网段。")
            return
        self._subnet_list.takeItem(row)

    # ---- Tab 3: DLog Save ---------------------------------------------------

    def _build_dlog_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        save_cfg = self._settings.get("dlog_save", {})

        hint = QLabel(
            "录制（含手动停止）正常结束后，自动把原始 .dlog 写入指定目录，"
            "不再弹出保存对话框；多台仪器时第二台文件自动追加 _unit1 后缀。"
        )
        hint.setStyleSheet(dss.HINT_TEXT_STYLE)
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self._auto_save_cb = QCheckBox("Auto save after recording stops")
        self._auto_save_cb.setChecked(bool(save_cfg.get("auto_save", False)))
        layout.addWidget(self._auto_save_cb)

        form = QFormLayout()
        form.setSpacing(8)

        dir_row = QWidget()
        dir_layout = QHBoxLayout(dir_row)
        dir_layout.setContentsMargins(0, 0, 0, 0)
        dir_layout.setSpacing(8)
        self._save_dir_edit = QLineEdit(save_cfg.get("save_dir", ""))
        self._save_dir_edit.setPlaceholderText(f"默认: {default_dlog_save_dir()}")
        browse_btn = QPushButton("Browse...")
        browse_btn.setDefault(False)
        browse_btn.setAutoDefault(False)
        browse_btn.clicked.connect(self._on_browse_save_dir)
        dir_layout.addWidget(self._save_dir_edit, 1)
        dir_layout.addWidget(browse_btn)
        form.addRow("Save Directory", dir_row)

        self._name_template_edit = QLineEdit(
            save_cfg.get("name_template", "dlog_{datetime}")
        )
        self._name_template_edit.setPlaceholderText("dlog_{datetime}")
        self._name_template_edit.textChanged.connect(self._refresh_save_preview)
        form.addRow("Name Template", self._name_template_edit)

        self._auto_increment_cb = QCheckBox("Auto increment sequence number")
        self._auto_increment_cb.setChecked(bool(save_cfg.get("auto_increment", False)))
        self._auto_increment_cb.toggled.connect(self._refresh_save_preview)
        form.addRow("", self._auto_increment_cb)

        self._next_seq_spin = QSpinBox()
        self._next_seq_spin.setRange(1, 999999)
        try:
            self._next_seq_spin.setValue(max(1, int(save_cfg.get("next_seq", 1))))
        except (TypeError, ValueError):
            self._next_seq_spin.setValue(1)
        self._next_seq_spin.valueChanged.connect(self._refresh_save_preview)
        form.addRow("Next Sequence", self._next_seq_spin)

        layout.addLayout(form)

        tpl_hint = QLabel(
            "模板占位符：{date}=20261023，{time}=153012，{datetime}=20261023_153012，"
            "{seq}=001（仅勾选序号递增时生效；模板不含 {seq} 时自动追加 _NNN）。"
        )
        tpl_hint.setStyleSheet(dss.HINT_TEXT_STYLE)
        tpl_hint.setWordWrap(True)
        layout.addWidget(tpl_hint)

        self._save_preview_label = QLabel("")
        self._save_preview_label.setStyleSheet(dss.HINT_TEXT_STYLE)
        self._save_preview_label.setWordWrap(True)
        layout.addWidget(self._save_preview_label)
        layout.addStretch(1)
        self._refresh_save_preview()
        return tab

    def _on_browse_save_dir(self):
        current = self._save_dir_edit.text().strip() or default_dlog_save_dir()
        path = QFileDialog.getExistingDirectory(
            self, "Select Save Directory", current
        )
        if path:
            self._save_dir_edit.setText(path)

    def _refresh_save_preview(self):
        preview_cfg = {
            "dlog_save": {
                "save_dir": self._save_dir_edit.text(),
                "name_template": self._name_template_edit.text(),
                "auto_increment": self._auto_increment_cb.isChecked(),
                "next_seq": self._next_seq_spin.value(),
            }
        }
        paths, _ = build_auto_save_paths(preview_cfg, 1)
        self._save_preview_label.setText(f"预览: {paths[0]}" if paths else "")

    # ---- Tab 4: Waveform Summary --------------------------------------------

    def _build_waveform_tab(self) -> QWidget:
        from core.ai.algorithms import available, get

        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        hint = QLabel(
            "选择波形摘要（右上角「导出波形摘要」按钮与 AI 波形分析共用）使用的事件"
            "检测算法；切换算法会显示该算法的常用参数，仅保存与默认不同的覆盖值。"
        )
        hint.setStyleSheet(dss.HINT_TEXT_STYLE)
        hint.setWordWrap(True)
        layout.addWidget(hint)

        form = QFormLayout()
        form.setSpacing(8)
        self._wave_algo_combo = QComboBox()
        self._wave_event_algos = available("event")
        for algo_name in self._wave_event_algos:
            self._wave_algo_combo.addItem(algo_name, algo_name)
        cur = self._ai_settings.waveform_event_algo
        idx = self._wave_algo_combo.findData(cur)
        if idx < 0 and self._wave_event_algos:
            idx = 0
        if idx >= 0:
            self._wave_algo_combo.setCurrentIndex(idx)
        self._wave_algo_combo.setToolTip("kind=event 的算法自动列举；新增算法会自动出现")
        form.addRow("事件算法", self._wave_algo_combo)
        layout.addLayout(form)

        self._wave_param_form = QFormLayout()
        self._wave_param_form.setSpacing(8)
        param_box = QWidget()
        param_box.setLayout(self._wave_param_form)
        layout.addWidget(param_box)

        sep_hint = QLabel("—— 摘要分段渲染参数 ——")
        sep_hint.setStyleSheet(dss.HINT_TEXT_STYLE)
        layout.addWidget(sep_hint)

        ws_cfg = self._settings.get("waveform_summary", {})
        summary_form = QFormLayout()
        summary_form.setSpacing(8)

        self._max_stages_spin = QSpinBox()
        self._max_stages_spin.setRange(1, 500)
        self._max_stages_spin.setValue(int(ws_cfg.get("max_stages", 40)))
        self._max_stages_spin.setToolTip("每通道最多输出的阶段（段）数量，超出部分被合并截断")
        summary_form.addRow("Max Stages", self._max_stages_spin)

        self._lttb_spin = QSpinBox()
        self._lttb_spin.setRange(100, 100000)
        self._lttb_spin.setSingleStep(100)
        self._lttb_spin.setValue(int(ws_cfg.get("lttb_threshold", 3000)))
        self._lttb_spin.setToolTip("原始波形先经 LTTB 保形降采样到该点数以内再分段")
        summary_form.addRow("LTTB Threshold (points)", self._lttb_spin)

        self._pelt_max_n_spin = QSpinBox()
        self._pelt_max_n_spin.setRange(100, 100000)
        self._pelt_max_n_spin.setSingleStep(100)
        self._pelt_max_n_spin.setValue(int(ws_cfg.get("pelt_max_n", 4000)))
        self._pelt_max_n_spin.setToolTip("PELT 变点检测允许的最大输入点数（性能保护上限）")
        summary_form.addRow("PELT Max Points (points)", self._pelt_max_n_spin)

        layout.addLayout(summary_form)
        layout.addStretch(1)

        self._wave_param_editors: dict = {}
        self._wave_get_algo = get
        self._wave_algo_combo.currentIndexChanged.connect(self._rebuild_wave_params)
        self._rebuild_wave_params()
        return tab

    def _rebuild_wave_params(self):
        """按当前所选算法的 params_cls 重建参数控件，回填已保存覆盖值。"""
        while self._wave_param_form.rowCount() > 0:
            self._wave_param_form.removeRow(0)
        self._wave_param_editors = {}

        algo_name = self._wave_algo_combo.currentData()
        if not algo_name:
            return
        try:
            instance = self._wave_get_algo(algo_name)
        except KeyError:
            return
        params_cls = getattr(instance, "params_cls", None)
        if params_cls is None:
            return

        saved = self._ai_settings.waveform_algo_params.get(algo_name, {})
        for fld in dataclasses.fields(params_cls):
            default = saved.get(fld.name, fld.default)
            if fld.type in ("int", int):
                editor = QSpinBox()
                editor.setRange(0, 10_000_000)
                editor.setValue(int(default))
            else:
                editor = QDoubleSpinBox()
                editor.setDecimals(6)
                editor.setRange(0.0, 1_000_000.0)
                editor.setSingleStep(0.01)
                editor.setValue(float(default))
            editor.setToolTip(f"{fld.name}（默认 {fld.default}）")
            self._wave_param_form.addRow(fld.name, editor)
            self._wave_param_editors[fld.name] = editor

    # ---- Tab 5: Stage Resample ----------------------------------------------

    def _build_stage_resample_tab(self) -> QWidget:
        tab = QWidget()
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(12, 12, 12, 12)
        outer.setSpacing(8)

        hint = QLabel(
            "Stage Resample export (Export dialog) compresses the waveform into "
            "stage boundary times + stage means. Parameters below apply to every "
            "exported channel. An external stage log file, if provided in the "
            "export dialog, takes priority over automatic detection."
        )
        hint.setStyleSheet(dss.HINT_TEXT_STYLE)
        hint.setWordWrap(True)
        outer.addWidget(hint)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        form = QFormLayout(body)
        form.setSpacing(8)

        self._rs_min_size_spin = QSpinBox()
        self._rs_min_size_spin.setRange(2, 1000)
        self._rs_min_size_spin.setToolTip(
            "Minimum points per stage. Lower keeps shorter spikes; higher rejects glitch segments.")
        form.addRow("Min Stage Size (points)", self._rs_min_size_spin)

        self._rs_beta_spin = QDoubleSpinBox()
        self._rs_beta_spin.setRange(0.1, 1000.0)
        self._rs_beta_spin.setDecimals(2)
        self._rs_beta_spin.setSingleStep(0.5)
        self._rs_beta_spin.setToolTip(
            "PELT penalty coefficient (penalty = beta * sigma^2 * ln N). Higher = fewer, coarser stages.")
        form.addRow("PELT Penalty Beta", self._rs_beta_spin)

        self._rs_jump_spin = QSpinBox()
        self._rs_jump_spin.setRange(1, 1000)
        self._rs_jump_spin.setToolTip(
            "PELT candidate grid step. Higher = faster but boundary error up to ±jump points.")
        form.addRow("PELT Jump (points)", self._rs_jump_spin)

        self._rs_lshort_spin = QSpinBox()
        self._rs_lshort_spin.setRange(0, 100)
        self._rs_lshort_spin.setToolTip(
            "Segments with length ≤ this value are absorbed into the closer neighbor (transition points).")
        form.addRow("Short Segment Absorb (points)", self._rs_lshort_spin)

        self._rs_abs_tol_spin = QDoubleSpinBox()
        self._rs_abs_tol_spin.setRange(0.0, 10000.0)
        self._rs_abs_tol_spin.setDecimals(3)
        self._rs_abs_tol_spin.setSingleStep(0.1)
        self._rs_abs_tol_spin.setToolTip(
            "Merge adjacent stages when mean difference ≤ this absolute tolerance (in exported unit A/V/W).")
        form.addRow("Abs Merge Tol (A/V/W)", self._rs_abs_tol_spin)

        self._rs_rel_tol_spin = QDoubleSpinBox()
        self._rs_rel_tol_spin.setRange(0.0, 1.0)
        self._rs_rel_tol_spin.setDecimals(3)
        self._rs_rel_tol_spin.setSingleStep(0.01)
        self._rs_rel_tol_spin.setToolTip(
            "Relative merge tolerance for large levels: merge when diff ≤ rel_tol * max(|m1|, |m2|).")
        form.addRow("Rel Merge Tol", self._rs_rel_tol_spin)

        self._rs_pull_cb = QCheckBox("Pull the point before a spike into the spike stage")
        self._rs_pull_cb.setToolTip(
            "Approximates stage splits that include one pre-spike plateau point (not inferable from waveform).")
        form.addRow("Pull Pre-Spike", self._rs_pull_cb)

        self._rs_pull_max_len_spin = QSpinBox()
        self._rs_pull_max_len_spin.setRange(1, 100)
        self._rs_pull_max_len_spin.setToolTip(
            "Only spikes with length ≤ this value are pulled; keeps long pulses (e.g. 9-point 200 A) untouched.")
        form.addRow("Pull Max Spike Len (points)", self._rs_pull_max_len_spin)

        self._rs_spike_ratio_spin = QDoubleSpinBox()
        self._rs_spike_ratio_spin.setRange(1.0, 100.0)
        self._rs_spike_ratio_spin.setDecimals(2)
        self._rs_spike_ratio_spin.setSingleStep(0.1)
        self._rs_spike_ratio_spin.setToolTip(
            "Spike criterion: stage mean > ratio * |previous stage mean|. Higher = only very tall spikes pulled.")
        form.addRow("Spike Ratio", self._rs_spike_ratio_spin)

        self._rs_time_mode_combo = QComboBox()
        self._rs_time_mode_combo.addItems(["next_start", "midpoint", "last"])
        self._rs_time_mode_combo.setToolTip(
            "Boundary time: next_start = first sample of next stage; midpoint = halfway; last = last sample of stage.")
        form.addRow("Boundary Time Mode", self._rs_time_mode_combo)

        self._rs_step_cb = QCheckBox("Emit start + end point per stage (true step)")
        self._rs_step_cb.setToolTip(
            "Enable when downstream tools interpolate linearly, otherwise steps become ramps.")
        form.addRow("Step Format", self._rs_step_cb)

        self._rs_round_t_spin = QSpinBox()
        self._rs_round_t_spin.setRange(0, 9)
        self._rs_round_t_spin.setToolTip("Decimal digits for time columns in exported files.")
        form.addRow("Time Decimals (digits)", self._rs_round_t_spin)

        self._rs_round_y_spin = QSpinBox()
        self._rs_round_y_spin.setRange(0, 9)
        self._rs_round_y_spin.setToolTip("Decimal digits for value columns in exported files.")
        form.addRow("Value Decimals (digits)", self._rs_round_y_spin)

        scroll.setWidget(body)
        outer.addWidget(scroll, 1)
        self._reload_stage_resample_controls()
        return tab

    def _reload_stage_resample_controls(self):
        """把 self._settings['stage_resample'] 回填到控件（构建 / RESET 共用）。"""
        rs = self._settings.get("stage_resample", {})
        defaults = _DEFAULT_SETTINGS["stage_resample"]
        self._rs_min_size_spin.setValue(int(rs.get("min_size", defaults["min_size"])))
        self._rs_beta_spin.setValue(float(rs.get("beta", defaults["beta"])))
        self._rs_jump_spin.setValue(int(rs.get("jump", defaults["jump"])))
        self._rs_lshort_spin.setValue(int(rs.get("L_short", defaults["L_short"])))
        self._rs_abs_tol_spin.setValue(float(rs.get("abs_tol", defaults["abs_tol"])))
        self._rs_rel_tol_spin.setValue(float(rs.get("rel_tol", defaults["rel_tol"])))
        self._rs_pull_cb.setChecked(bool(rs.get("pull_pre_spike", defaults["pull_pre_spike"])))
        self._rs_pull_max_len_spin.setValue(int(rs.get("pull_max_len", defaults["pull_max_len"])))
        self._rs_spike_ratio_spin.setValue(float(rs.get("spike_ratio", defaults["spike_ratio"])))
        mode = rs.get("time_mode", defaults["time_mode"])
        idx = self._rs_time_mode_combo.findText(mode)
        self._rs_time_mode_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self._rs_step_cb.setChecked(bool(rs.get("step_format", defaults["step_format"])))
        self._rs_round_t_spin.setValue(int(rs.get("round_t", defaults["round_t"])))
        self._rs_round_y_spin.setValue(int(rs.get("round_y", defaults["round_y"])))

    # ---- Tab 6: Update Log ----------------------------------------------------

    def _build_update_log_tab(self) -> QWidget:
        # 懒导入：datalog 包 __init__ 会拉起主页面，模块级 import 形成循环依赖
        from ui.pages.power_analyzer.datalog.widgets import MiniSlideToggle

        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        lang_row = QHBoxLayout()
        lang_row.setSpacing(8)
        lang_row.addWidget(QLabel("Language"))
        self._update_log_lang_toggle = MiniSlideToggle("EN", "中文")
        self._update_log_lang_toggle.toggled.connect(self._render_update_log)
        lang_row.addWidget(self._update_log_lang_toggle)
        lang_row.addStretch()
        layout.addLayout(lang_row)

        # 单一富文本视图：支持跨行选中 / Ctrl+A 全选 / 右键复制（多 QLabel 方案只能单行选中）
        self._update_log_view = QTextEdit()
        self._update_log_view.setObjectName("updateLogView")
        self._update_log_view.setReadOnly(True)
        self._update_log_view.setFrameShape(QFrame.NoFrame)
        self._update_log_view.setTextInteractionFlags(
            Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard
        )
        layout.addWidget(self._update_log_view, 1)
        self._render_update_log("EN")
        return tab

    def _render_update_log(self, lang):
        use_en = lang == "EN"
        parts = []
        for date, en_items, zh_items in _UPDATE_LOG_ENTRIES:
            rows = [
                '<tr><td><span style="font-size:13px; font-weight:800; color:#eaf2ff;">'
                f"{date}</span></td></tr>"
            ]
            for en_text, zh_text in zip(en_items, zh_items):
                text = en_text if use_en else zh_text
                rows.append(
                    '<tr><td><span style="font-size:12px; color:#9fb6dd;">'
                    f"- {text}</span></td></tr>"
                )
            parts.append(
                '<table border="0" cellpadding="6" cellspacing="0" width="100%" '
                'bgcolor="#0c1a35">' + "".join(rows) + "</table>"
            )
            parts.append('<p style="font-size:5px; margin:0;">&nbsp;</p>')
        self._update_log_view.setHtml("".join(parts))

    # ---- Tab 7: About ---------------------------------------------------------

    def _build_about_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        try:
            from version import version_string
            app_version = version_string()
        except Exception:
            logger.debug("version 模块不可用，About 页回退显示应用名", exc_info=True)
            app_version = "KK_Lab"

        try:
            import PySide6
            pyside_version = PySide6.__version__
        except Exception:
            pyside_version = "unknown"
        from PySide6.QtCore import qVersion

        form = QFormLayout()
        form.setSpacing(6)
        form.addRow("Software", QLabel(app_version))
        form.addRow("Module", QLabel("Power Control — Datalog"))
        form.addRow("Python", QLabel(platform.python_version()))
        form.addRow("PySide6 / Qt", QLabel(f"{pyside_version} / {qVersion()}"))
        layout.addLayout(form)

        config_dir = get_user_data_dir()
        layout.addWidget(QLabel("Config Directory"))
        dir_row = QHBoxLayout()
        dir_row.setSpacing(8)
        dir_edit = QLineEdit(config_dir)
        dir_edit.setReadOnly(True)
        open_dir_btn = QPushButton("Open Folder")
        open_dir_btn.setDefault(False)
        open_dir_btn.setAutoDefault(False)
        open_dir_btn.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(config_dir))
        )
        dir_row.addWidget(dir_edit, 1)
        dir_row.addWidget(open_dir_btn)
        layout.addLayout(dir_row)

        n6705c_dir = get_user_data_dir("n6705c")
        files_hint = QLabel(
            "本页相关配置文件：\n"
            f"  {os.path.join(n6705c_dir, 'default_devices.json')}  —— 默认仪器列表\n"
            f"  {os.path.join(n6705c_dir, 'discovery.json')}  —— 跨网段扫描配置\n"
            f"  {os.path.join(n6705c_dir, 'datalog_settings.json')}  —— 本对话框设置\n"
            f"  {os.path.join(n6705c_dir, 'window_geometry.json')}  —— 窗口位置记忆\n"
            f"  {os.path.join(get_user_data_dir('ai'), 'config.json')}  —— AI 配置（含波形算法）"
        )
        files_hint.setStyleSheet(dss.HINT_TEXT_STYLE)
        files_hint.setWordWrap(True)
        layout.addWidget(files_hint)

        layout.addStretch(1)

        reset_row = QHBoxLayout()
        reset_row.setSpacing(8)
        reset_btn = QPushButton("RESET JSON")
        reset_btn.setStyleSheet(_RESET_BTN_STYLE)
        reset_btn.setDefault(False)
        reset_btn.setAutoDefault(False)
        reset_btn.setToolTip("删除/重置上述配置文件，还原到默认配置")
        reset_btn.clicked.connect(self._on_reset_json)
        reset_row.addWidget(reset_btn)
        reset_hint = QLabel("还原默认配置：清空仪器列表、网段、本页设置与波形算法参数。")
        reset_hint.setStyleSheet(dss.HINT_TEXT_STYLE)
        reset_hint.setWordWrap(True)
        reset_row.addWidget(reset_hint, 1)
        layout.addLayout(reset_row)
        return tab

    def _on_reset_json(self):
        n6705c_dir = get_user_data_dir("n6705c")
        ret = QMessageBox.question(
            self,
            "RESET JSON",
            "将执行以下还原操作：\n\n"
            "1. 清空默认仪器列表（default_devices.json）\n"
            "2. 清空跨网段扫描配置（discovery.json）\n"
            "3. 重置本页设置（datalog_settings.json，含 DLog 保存 / 摘要 / 阶段重采样参数）\n"
            "4. 清除窗口位置记忆（window_geometry.json）\n"
            "5. 波形摘要算法恢复默认（stalta，清空参数覆盖）\n\n"
            "已连接的仪器不会断开。是否继续？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ret != QMessageBox.Yes:
            return

        errors = []

        if not save_default_devices([]):
            errors.append("default_devices.json")

        from core.n6705c.search_worker import save_extra_subnets
        if not save_extra_subnets([]):
            errors.append("discovery.json")

        for filename in (_SETTINGS_FILENAME, "window_geometry.json"):
            path = os.path.join(n6705c_dir, filename)
            try:
                if os.path.isfile(path):
                    os.remove(path)
            except OSError:
                logger.error("删除 %s 失败", path, exc_info=True)
                errors.append(filename)

        self._ai_settings.waveform_event_algo = "stalta"
        self._ai_settings.waveform_algo_params = {}
        if not self._ai_settings.save():
            errors.append("ai/config.json")

        # 内存态与控件同步回默认
        self._settings = load_datalog_app_settings()
        self._devices = []
        self._reload_instruments_table()
        self._subnet_list.clear()
        self._auto_connect_enabled_cb.setChecked(
            bool(self._settings.get("auto_connect_enabled", True))
        )
        dlog_cfg = self._settings.get("dlog_save", {})
        self._auto_save_cb.setChecked(bool(dlog_cfg.get("auto_save", False)))
        self._save_dir_edit.setText(dlog_cfg.get("save_dir", ""))
        self._name_template_edit.setText(dlog_cfg.get("name_template", "dlog_{datetime}"))
        self._auto_increment_cb.setChecked(bool(dlog_cfg.get("auto_increment", False)))
        self._next_seq_spin.setValue(int(dlog_cfg.get("next_seq", 1)))
        ws_cfg = self._settings.get("waveform_summary", {})
        self._max_stages_spin.setValue(int(ws_cfg.get("max_stages", 40)))
        self._lttb_spin.setValue(int(ws_cfg.get("lttb_threshold", 3000)))
        self._pelt_max_n_spin.setValue(int(ws_cfg.get("pelt_max_n", 4000)))
        self._reload_stage_resample_controls()
        idx = self._wave_algo_combo.findData("stalta")
        if idx >= 0:
            self._wave_algo_combo.setCurrentIndex(idx)
        self._rebuild_wave_params()
        self._refresh_save_preview()

        # 主页面联动：清空未连接的设备卡片
        apply_fn = getattr(self._ui, "apply_instrument_settings", None)
        if callable(apply_fn):
            apply_fn([], auto_connect_enabled=False)

        if errors:
            QMessageBox.warning(
                self, "RESET JSON",
                "部分文件重置失败（详见日志）：\n" + "\n".join(errors),
            )
        else:
            QMessageBox.information(
                self, "RESET JSON", "已还原到默认配置。"
            )

    # ---- 应用（OK / Apply） ---------------------------------------------------

    def _on_ok(self):
        if self._apply_all():
            self.accept()

    def _apply_all(self) -> bool:
        """把各标签页的变更落盘并联动主页面；任一校验失败返回 False 不关闭。"""
        # 1) Instruments：设备列表 + 自动连接总开关
        auto_connect_enabled = self._auto_connect_enabled_cb.isChecked()
        if not save_default_devices(self._devices):
            QMessageBox.warning(self, "保存失败", "写入 default_devices.json 失败，请查看日志。")
            return False
        apply_fn = getattr(self._ui, "apply_instrument_settings", None)
        if callable(apply_fn):
            apply_fn(list(self._devices), auto_connect_enabled=auto_connect_enabled)

        # 2) Network Scan：extra_subnets
        from core.n6705c.search_worker import save_extra_subnets
        subnets = [
            self._subnet_list.item(i).text().strip()
            for i in range(self._subnet_list.count())
            if self._subnet_list.item(i).text().strip()
        ]
        if not save_extra_subnets(subnets):
            QMessageBox.warning(self, "保存失败", "写入 discovery.json 失败，请查看日志。")
            return False

        # 3) DLog Save
        template = self._name_template_edit.text().strip() or "dlog_{datetime}"
        self._settings["auto_connect_enabled"] = auto_connect_enabled
        self._settings["dlog_save"] = {
            "auto_save": self._auto_save_cb.isChecked(),
            "save_dir": self._save_dir_edit.text().strip(),
            "name_template": template,
            "auto_increment": self._auto_increment_cb.isChecked(),
            "next_seq": self._next_seq_spin.value(),
        }

        # 4) Waveform Summary
        self._settings["waveform_summary"] = {
            "max_stages": self._max_stages_spin.value(),
            "lttb_threshold": self._lttb_spin.value(),
            "pelt_max_n": self._pelt_max_n_spin.value(),
        }
        self._apply_waveform_algo_settings()

        # 5) Stage Resample
        self._settings["stage_resample"] = {
            "min_size": self._rs_min_size_spin.value(),
            "beta": self._rs_beta_spin.value(),
            "jump": self._rs_jump_spin.value(),
            "L_short": self._rs_lshort_spin.value(),
            "abs_tol": self._rs_abs_tol_spin.value(),
            "rel_tol": self._rs_rel_tol_spin.value(),
            "pull_pre_spike": self._rs_pull_cb.isChecked(),
            "pull_max_len": self._rs_pull_max_len_spin.value(),
            "spike_ratio": self._rs_spike_ratio_spin.value(),
            "time_mode": self._rs_time_mode_combo.currentText(),
            "step_format": self._rs_step_cb.isChecked(),
            "round_t": self._rs_round_t_spin.value(),
            "round_y": self._rs_round_y_spin.value(),
        }

        if not save_datalog_app_settings(self._settings):
            QMessageBox.warning(self, "保存失败", "写入 datalog_settings.json 失败，请查看日志。")
            return False
        if not self._ai_settings.save():
            QMessageBox.warning(self, "保存失败", "写入 AI 配置失败，请查看日志。")
            return False
        return True

    def _apply_waveform_algo_settings(self):
        """把波形算法标签页的选择与参数写回 AISettings（仅存非默认覆盖值）。"""
        algo_name = self._wave_algo_combo.currentData()
        if not algo_name:
            return
        self._ai_settings.waveform_event_algo = algo_name
        try:
            instance = self._wave_get_algo(algo_name)
        except KeyError:
            return
        params_cls = getattr(instance, "params_cls", None)
        if params_cls is None:
            return
        overrides = {}
        for fld in dataclasses.fields(params_cls):
            editor = self._wave_param_editors.get(fld.name)
            if editor is None:
                continue
            value = editor.value()
            if value != fld.default:
                overrides[fld.name] = value
        params_map = dict(self._ai_settings.waveform_algo_params)
        if overrides:
            params_map[algo_name] = overrides
        else:
            params_map.pop(algo_name, None)
        self._ai_settings.waveform_algo_params = params_map
