"""DetailDock — 下部 Dock（自定义 Header Bar：QTabBar + 右侧摘要胶囊 | QStackedWidget）。

- 顶部独立 Header Bar（QFrame#detailTabHeader）：左侧 ``Results | Execution Logs``
  标签栏，右侧垂直居中的摘要胶囊（``#detailSummaryPill``，SVG 图标 + 统计信息），
  彻底规避 Qt ``QTabWidget.setCornerWidget`` 与底部分割线错位切字的问题；
- Results 页：单行统一工具栏（Copy/CSV + Export Saved/Report/Folder/Clear）+
  ResultTable（Result Summary 列 Stretch）；
- Execution Logs 页：紧凑 LogPanel（无重复标题/重复进度条/无效折叠按钮）；
- 全部图标走 resources/icons/*.svg（无 Emoji）。
"""
from __future__ import annotations

import os

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QHeaderView, QLabel, QPushButton, QStackedWidget,
    QTabBar, QVBoxLayout, QWidget,
)

from resource_path import get_resource_base
from ui.models.result_model import LOG_KEY, STATUS_KEY
from ui.theme import refresh_style
from ui.theme.tokens import module_dark_tokens
from ui.utils.icon_utils import tinted_svg_icon
from ui.widgets.log_panel import LogPanel
from ui.widgets.result_table import ResultTable

_ICONS_DIR = os.path.join(get_resource_base(), "resources", "icons")


def _summarize_item(item) -> str:
    """单测试项结果摘要（measured 头几个键值 / 行数 / notes）。"""
    measured = getattr(item, "measured", None)
    notes = getattr(item, "notes", "") or ""
    if isinstance(measured, dict) and measured:
        head = ", ".join(f"{k}={v}" for k, v in list(measured.items())[:3]
                         if k != "screenshots")
        return f"{head} ({len(measured)} metrics)" + (f" — {notes}" if notes else "")
    if isinstance(measured, list) and measured:
        return f"{len(measured)} rows" + (f" — {notes}" if notes else "")
    return notes or "—"


class _SyncedTabProxy:
    """保持 ``detail_dock.tabs`` 最小兼容接口（供外部查询/切换当前页）。"""

    def __init__(self, tab_bar: QTabBar, stack: QStackedWidget):
        self._bar = tab_bar
        self._stack = stack

    def currentIndex(self) -> int:
        return self._stack.currentIndex()

    def setCurrentIndex(self, index: int) -> None:
        self._bar.setCurrentIndex(index)
        self._stack.setCurrentIndex(index)

    def widget(self, index: int) -> QWidget | None:
        return self._stack.widget(index)

    def setTabText(self, index: int, text: str) -> None:
        self._bar.setTabText(index, text)

    def count(self) -> int:
        return self._stack.count()


class DetailDock(QWidget):
    """Results / Execution Logs 容器（独立 Header Bar + 卡片化外框）。"""

    openReportRequested = Signal()
    openOutputDirRequested = Signal()
    clearResultsRequested = Signal()
    exportSavedRequested = Signal()
    locateLogRequested = Signal(str)

    TAB_RESULT = 0
    TAB_LOG = 1

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("detailDockCard")
        self.setAttribute(Qt.WA_StyledBackground, True)

        theme = module_dark_tokens()
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # —— 顶部 Header Bar：左 TabBar + 右摘要状态胶囊（垂直居中，不压线）——
        header = QFrame(self)
        header.setObjectName("detailTabHeader")
        h_lay = QHBoxLayout(header)
        h_lay.setContentsMargins(6, 0, 10, 0)
        h_lay.setSpacing(8)

        self._tab_bar = QTabBar(header)
        self._tab_bar.setObjectName("detailTabBar")
        self._tab_bar.setDrawBase(False)
        self._tab_bar.setExpanding(False)
        self._tab_bar.setUsesScrollButtons(False)
        self._tab_bar.addTab("Results")
        self._tab_bar.addTab("Execution Logs")
        h_lay.addWidget(self._tab_bar, 0, Qt.AlignBottom)

        h_lay.addStretch(1)

        self._summary_pill = QFrame(header)
        self._summary_pill.setObjectName("detailSummaryPill")
        self._summary_pill.setProperty("hasData", "false")
        pill_lay = QHBoxLayout(self._summary_pill)
        pill_lay.setContentsMargins(8, 0, 8, 0)
        pill_lay.setSpacing(5)

        self._summary_icon = QLabel(self._summary_pill)
        self._summary_icon.setObjectName("detailSummaryIcon")
        self._summary_icon.setPixmap(
            tinted_svg_icon(os.path.join(_ICONS_DIR, "clock.svg"),
                            theme.text_muted, 12).pixmap(12, 12))
        pill_lay.addWidget(self._summary_icon, 0, Qt.AlignVCenter)

        self._summary_label = QLabel("No runs yet", self._summary_pill)
        self._summary_label.setObjectName("detailSummaryText")
        pill_lay.addWidget(self._summary_label, 0, Qt.AlignVCenter)

        h_lay.addWidget(self._summary_pill, 0, Qt.AlignVCenter)
        root.addWidget(header)

        # —— 内容区栈 ——
        self._stack = QStackedWidget(self)
        self._stack.setObjectName("detailDockStack")
        root.addWidget(self._stack, 1)

        self._tab_bar.currentChanged.connect(self._stack.setCurrentIndex)
        self.tabs = _SyncedTabProxy(self._tab_bar, self._stack)

        # —— Results 页 ——
        result_page = QWidget()
        r_lay = QVBoxLayout(result_page)
        r_lay.setContentsMargins(10, 8, 10, 8)
        r_lay.setSpacing(6)

        self.result_table = ResultTable()
        self.result_table.locateRequested.connect(self.locateLogRequested)
        self.result_table.copy_btn.hide()
        self.result_table.export_btn.hide()
        self.result_table.layout().setContentsMargins(0, 0, 0, 0)
        self.result_table.layout().setSpacing(0)
        self.result_table.empty._icon.setText("")
        self.result_table.empty._icon.setPixmap(
            tinted_svg_icon(os.path.join(_ICONS_DIR, "table.svg"),
                            theme.text_disabled, 28).pixmap(28, 28))
        self.result_table.empty.set_title("No test results yet")
        self.result_table.empty.set_hint(
            "Run selected tests to inspect measured values and verdicts here.")

        summary_row = QHBoxLayout()
        summary_row.setContentsMargins(0, 0, 0, 0)
        summary_row.setSpacing(6)

        self.copy_btn = self._make_btn(
            "Copy", "ghost", "copy.svg", theme.text_secondary,
            "Copy selected rows (TSV)", self.result_table.copy_selection)
        summary_row.addWidget(self.copy_btn)

        self.csv_btn = self._make_btn(
            "CSV", "ghost", "download.svg", theme.text_secondary,
            "Export current table as CSV", self.result_table.export_csv)
        summary_row.addWidget(self.csv_btn)

        summary_row.addStretch()

        self.export_saved_btn = self._make_btn(
            "Export Saved", "secondary", "upload.svg", theme.text_secondary,
            "Aggregate saved per-item results into a final report",
            self.exportSavedRequested)
        summary_row.addWidget(self.export_saved_btn)

        self.open_report_btn = self._make_btn(
            "Report", "secondary", "external-link.svg", theme.text_muted,
            "Open the latest generated HTML report",
            self.openReportRequested)
        self.open_report_btn.setEnabled(False)
        summary_row.addWidget(self.open_report_btn)

        sep = QFrame()
        sep.setFrameShape(QFrame.VLine)
        sep.setObjectName("detailSep")
        sep.setFixedHeight(16)
        summary_row.addWidget(sep)

        self.open_dir_btn = self._make_btn(
            "Folder", "text", "folder.svg", theme.text_secondary,
            "Open output results directory", self.openOutputDirRequested)
        summary_row.addWidget(self.open_dir_btn)

        self.clear_btn = self._make_btn(
            "Clear", "danger-text", "trash.svg", theme.state_error.fg,
            "Clear current results and logs", self.clearResultsRequested)
        summary_row.addWidget(self.clear_btn)

        r_lay.addLayout(summary_row)
        r_lay.addWidget(self.result_table, 1)
        self._stack.addWidget(result_page)

        # —— Execution Logs 页 ——
        self.log_panel = LogPanel(title="Execution Logs", compact=True)
        self._stack.addWidget(self.log_panel)

    @staticmethod
    def _make_btn(text: str, variant: str, icon_name: str, color: str,
                  tooltip: str, slot) -> QPushButton:
        btn = QPushButton(text)
        btn.setProperty("variant", variant)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setToolTip(tooltip)
        btn.setIcon(tinted_svg_icon(os.path.join(_ICONS_DIR, icon_name), color, 14))
        btn.setIconSize(QSize(14, 14))
        btn.clicked.connect(slot)
        return btn

    # ------------------------------------------------------------------ API
    def show_result_tab(self) -> None:
        self.tabs.setCurrentIndex(self.TAB_RESULT)

    def show_log_tab(self) -> None:
        self.tabs.setCurrentIndex(self.TAB_LOG)

    def set_summary(self, total: int, passed: int, failed: int,
                    elapsed_s: float | None) -> None:
        theme = module_dark_tokens()
        elapsed = "--:--" if elapsed_s is None else self._fmt(elapsed_s)
        pass_part = (
            f'<span style="color:{theme.state_success.fg};">Pass {passed}</span>'
            if passed else f"Pass {passed}"
        )
        fail_part = (
            f'<span style="color:{theme.state_error.fg};">Fail {failed}</span>'
            if failed else f"Fail {failed}"
        )
        self._summary_label.setText(
            f"Total {total} · {pass_part} · {fail_part} · {elapsed}")
        self._summary_icon.setPixmap(
            tinted_svg_icon(os.path.join(_ICONS_DIR, "activity.svg"),
                            theme.accent_default, 12).pixmap(12, 12))
        self._summary_pill.setProperty("hasData", "true")
        refresh_style(self._summary_pill)

    def clear_summary(self) -> None:
        theme = module_dark_tokens()
        self._summary_label.setText("No runs yet")
        self._summary_icon.setPixmap(
            tinted_svg_icon(os.path.join(_ICONS_DIR, "clock.svg"),
                            theme.text_muted, 12).pixmap(12, 12))
        self._summary_pill.setProperty("hasData", "false")
        refresh_style(self._summary_pill)

    def set_result(self, result, elapsed_s: float | None = None) -> None:
        """填充一次完整测试结果（行 + 汇总胶囊 + 报告可用态）。"""
        summary = getattr(result, "summary", {}) or {}
        rows = []
        for item in getattr(result, "items", []):
            verdict = ("PASS" if item.passed is True
                       else "FAIL" if item.passed is False else "N/A")
            rows.append({
                STATUS_KEY: verdict,
                "item": item.name,
                "detail": _summarize_item(item),
                "ts": getattr(item, "ts", ""),
                LOG_KEY: item.item_key,
            })
        self.result_table.set_columns(
            [(STATUS_KEY, "Verdict"), ("item", "Test Item"),
             ("detail", "Result Summary"), ("ts", "Time")])
        self.result_table.set_rows(rows)
        hdr = self.result_table.view.horizontalHeader()
        hdr.setStretchLastSection(False)
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.Stretch)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeToContents)

        self.set_summary(summary.get("total", 0), summary.get("pass", 0),
                         summary.get("fail", 0), elapsed_s)
        self.set_report_available(summary.get("report_path") is not None)

    def set_report_available(self, available: bool) -> None:
        theme = module_dark_tokens()
        self.open_report_btn.setEnabled(available)
        color = theme.text_secondary if available else theme.text_muted
        self.open_report_btn.setIcon(
            tinted_svg_icon(os.path.join(_ICONS_DIR, "external-link.svg"), color, 14))

    # 兼容旧引用：`execution_logs` 等价于日志面板
    execution_logs = property(lambda self: self.log_panel)

    @staticmethod
    def _fmt(seconds: float) -> str:
        s = max(0, int(seconds))
        return f"{s // 60:02d}:{s % 60:02d}"
