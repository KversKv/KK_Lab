"""Module Test 子页面基类（四个模块共用）——装配 + 对外契约 + run flow。

布局（P3）：InfoBanner ×2 → LeftRail(连接/DUT Card) + QSplitter(TestPlanPanel
| DetailDock 结果/日志) → RunControlBar。子类仅靠 5 个类属性差异化
（MODULE_TYPE / PAGE_KEY / ITEMS_REGISTRY / RUNNER_CLS / STANDALONE_ITEMS，
新增模块 ≤15 行）。运行态由 RunState + _apply_run_state() 单一入口驱动。
对外契约（公共 API / AI 契约 / 构造透传）与重构前完全一致。
"""
from __future__ import annotations

import os
import time
from typing import Any

from PySide6.QtCore import Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QHBoxLayout, QMessageBox, QScrollArea, QSplitter, QVBoxLayout, QWidget,
)

from core.module_test._common import (
    VOLT_METHOD_SCOPE, cfg_int, validate_selected_items,
)
from core.module_test.module_config import ModuleConfigWorker
from core.module_test.result_model import ItemResult, ModuleTestResult
from core.module_test.saved_results import (
    SavedResultsExportWorker, list_saved_results, save_item_result,
)
from debug_config import DEBUG_MOCK
from log_config import get_logger
from ui.modules.n6705c_module_frame import N6705CConnectionMixin, get_power_analyzer_channels
from ui.modules.oscilloscope_module_frame import OscilloscopeConnectionMixin
from ui.pages.module_test._sections.ai_contract import ModuleTestAIContract
from ui.pages.module_test._sections.config_store import ModuleConfigStore
from ui.pages.module_test._sections.detail_dock import DetailDock
from ui.pages.module_test._sections import module_theme
from ui.pages.module_test._sections.left_rail import LeftRail
from ui.pages.module_test._sections.test_plan_panel import TestPlanPanel
from ui.pages.module_test.dialogs.config_manager_dialog import ConfigManagerDialog
from ui.pages.module_test.dialogs.item_params_dialog import ItemParamsDialog
from ui.pages.module_test.dialogs.saved_results_dialog import SavedResultsDialog
from ui.theme import apply_qss
from ui.widgets.banner import InfoBanner
from ui.widgets.config_memory import ConfigMemory
from ui.widgets.run_control_bar import RunControlBar, RunState
from ui.widgets.toast import Toast

_logger = get_logger(__name__)


class ModuleTestSubPageBase(QWidget, N6705CConnectionMixin,
                            OscilloscopeConnectionMixin, ModuleTestAIContract):
    """Module Test 子页面共用基类（装配 + 契约 + run flow）。"""

    MODULE_TYPE: str = ""
    PAGE_KEY: str = ""
    ITEMS_REGISTRY: dict[str, tuple[str, Any, bool, bool, Any]] = {}
    RUNNER_CLS: type = None  # type: ignore[assignment]
    STANDALONE_ITEMS: tuple[str, ...] = ()
    # 是否包含 IIC 相关内容（DUT I2C 配置分组 / Module Config 卡片与启动链路）；
    # Single LDO / Single DCDC 为独立芯片无 I2C 接口，子类置 False
    IIC_ENABLED: bool = True

    # 顶层 CommandBar / 枢纽监听用（附加信号，不破坏既有契约）
    connectionStateChanged = Signal()
    runStateChanged = Signal(object)      # RunState
    configNameChanged = Signal()

    def __init__(self, *, n6705c_top=None, mso64b_top=None, chamber_ui=None,
                 instrument_manager=None, ui_action_registry=None):
        super().__init__()
        self._n6705c_top = n6705c_top
        self._mso64b_top = mso64b_top
        self._chamber_ui = chamber_ui
        self._instrument_manager = instrument_manager
        self._ui_action_registry = ui_action_registry

        self.init_n6705c_connection(n6705c_top, instrument_manager=instrument_manager)
        self.init_oscilloscope_connection(mso64b_top, instrument_manager=instrument_manager)

        self._runner = None
        self.is_test_running = False
        self._run_state = RunState.IDLE
        self._last_result = None
        self._last_report_path: str | None = None
        self._item_overrides: dict[str, dict] = {}
        # 判定标准（PASS/FAIL Criteria）：随模块配置保存/加载，runner 据此判项
        self._judge_criteria: dict[str, dict] = {}
        self._current_config_path: str | None = None
        self._config_prompted = False
        self._run_start_ts = 0.0
        self._item_start_ts: dict[str, float] = {}
        self._counts = {"pass": 0, "fail": 0, "na": 0}
        # Module Config 后台执行线程（手动执行 / 测试前自动执行共用）
        self._modcfg_thread: QThread | None = None
        self._modcfg_worker: ModuleConfigWorker | None = None
        self._modcfg_after = None  # 执行完成后的回调（如继续启动测试）
        # 逐项结果累积（item_key -> (ItemResult, 所属运行 ModuleTestResult)）：
        # 跨多次运行保留每项最新结果，供「保存结果」落盘后聚合导出
        self._item_results: dict[str, tuple[ItemResult, ModuleTestResult]] = {}
        # 已保存结果聚合导出后台线程
        self._export_thread: QThread | None = None
        self._export_worker: SavedResultsExportWorker | None = None

        self._build_ui()
        self._wire_shortcuts()
        self._register_dut_channel_combos()
        self.sync_n6705c_from_top()
        self.sync_oscilloscope_from_top()
        # 初始同步一次 scope 状态到测试项表（未连接时 (scope) 项显示"未接示波器"）
        self.test_plan.set_scope_connected(bool(self.scope_connected))
        self._register_ai_ui_actions()
        self._apply_run_state(RunState.IDLE)
        # 上次配置自动记忆：静默回填（不动命名配置路径 / 首次引导横幅）；
        # 用户之后显式选择命名配置会覆盖本次恢复（命名配置胜出）
        self._config_memory = ConfigMemory(f"module_test/{self.MODULE_TYPE}", self)
        self._config_memory.bind_interface(self.get_test_config, self._store.restore)
        self._config_memory.watch(self)
        self._config_memory.restore()

    # ================================================================== UI 装配
    def _register_dut_channel_combos(self):
        """DUT 通道分配下拉接入电源通道动态化（N6705C=4 / IT2705=8）。

        注意 scope_vout_ch_combo 是示波器通道，不在登记范围。
        """
        dut = getattr(getattr(self, "left_rail", None), "dut_panel", None)
        if dut is None:
            return
        for name in ("vbat_ch_combo", "vin_ch_combo", "vout_ch_combo",
                     "force_ch_combo", "iload_ch_combo"):
            combo = getattr(dut, name, None)
            if combo is not None:
                self.register_power_channel_combo(combo, text_fmt="CH {}")

    def _build_ui(self) -> None:
        # Module Test 页面专属 Option A 暗色主题：单次合并注入 controls + table +
        # module_dark，避免连续 apply_qss 互相覆盖。
        self.setObjectName("ModuleTestSubPage")
        module_theme.apply_qss_theme(self)
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        self._config_banner = InfoBanner(
            "No configuration loaded: select an existing config or proceed with defaults.",
            actions=[("choose", "Select Config"), ("default", "Use Default")],
            severity="warning")
        self._config_banner.actionTriggered.connect(self._on_config_banner_action)
        self._config_banner.hide()
        root.addWidget(self._config_banner)
        self._alert_banner = InfoBanner("", severity="warning")
        self._alert_banner.hide()
        root.addWidget(self._alert_banner)

        body = QHBoxLayout()
        body.setSpacing(10)
        self.left_rail = LeftRail(self, self.MODULE_TYPE,
                                  iic_enabled=self.IIC_ENABLED)
        if self.left_rail.module_config_panel is not None:
            self.left_rail.module_config_panel.execRequested.connect(
                self._on_exec_module_config)
        # 左栏包 QScrollArea：窗口高度不足时出滚动条，而非把表单行压扁
        # （pmu/charger/consumption 各页 left_scroll 同范式；宽度约束沿用 LeftRail 自身）
        self.left_scroll = QScrollArea()
        self.left_scroll.setObjectName("leftRailScroll")
        self.left_scroll.setWidgetResizable(True)
        self.left_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.left_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        # 宽度须额外 +竖滚动条宽：滚动条出现时视口被占去 ~7px，rail 又有 minWidth
        # 保底，widgetResizable 无法压缩它 → 右缘卡片边框/控件被静默裁掉
        vbar_w = self.left_scroll.verticalScrollBar().sizeHint().width()
        self.left_scroll.setMinimumWidth(self.left_rail.minimumWidth() + vbar_w)
        self.left_scroll.setMaximumWidth(self.left_rail.maximumWidth() + vbar_w)
        self.left_scroll.setWidget(self.left_rail)
        body.addWidget(self.left_scroll)
        center = QVBoxLayout()
        center.setSpacing(8)
        self.test_plan = TestPlanPanel(self.ITEMS_REGISTRY, self.STANDALONE_ITEMS)
        self.test_plan.paramsRequested.connect(self._open_item_params)
        self.test_plan.saveResultRequested.connect(self._on_save_item_result)
        self.test_plan.saveAllRequested.connect(self._on_save_all_results)
        self.detail_dock = DetailDock()
        self.detail_dock.openReportRequested.connect(self._on_open_report)
        self.detail_dock.openOutputDirRequested.connect(self._on_open_output_dir)
        self.detail_dock.clearResultsRequested.connect(self._on_clear_results)
        self.detail_dock.exportSavedRequested.connect(self._on_export_saved_results)
        self.detail_dock.locateLogRequested.connect(self._on_locate_log)
        splitter = QSplitter(Qt.Vertical)
        splitter.setObjectName("moduleRightSplitter")
        splitter.addWidget(self.test_plan)
        splitter.addWidget(self.detail_dock)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        center.addWidget(splitter, 1)
        body.addLayout(center, 1)
        root.addLayout(body, 1)

        self.run_bar = RunControlBar()
        self.run_bar.startRequested.connect(self._on_start_test)
        self.run_bar.stopRequested.connect(self._on_stop_test)
        root.addWidget(self.run_bar)
        self._store = ModuleConfigStore(
            module_type=self.MODULE_TYPE, dut_panel=self.left_rail.dut_panel,
            test_plan=self.test_plan, item_overrides=self._item_overrides,
            items_registry=self.ITEMS_REGISTRY,
            module_config_panel=self.left_rail.module_config_panel,
            judge_criteria=self._judge_criteria)
        module_theme.apply_subpage_extras(self)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "test_plan"):
            self.test_plan.set_compact_columns(self.test_plan.width() < 640)

    def _wire_shortcuts(self) -> None:
        QShortcut(QKeySequence("F5"), self, activated=self._on_start_test)
        QShortcut(QKeySequence(Qt.Key_Escape), self,
                  activated=self.run_bar.stop_btn.click)
        QShortcut(QKeySequence("Ctrl+S"), self, activated=self._on_save_config)
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self._on_open_config)
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self.test_plan.focus_search)
        QShortcut(QKeySequence("Ctrl+L"), self,
                  activated=self.detail_dock.log_panel.clear_log)

    # ================================================================== 运行状态机
    def _apply_run_state(self, state: RunState) -> None:
        """单一入口：控件禁用矩阵 / 左栏折叠 / Tab 跳转 / 信号广播。"""
        self._run_state = state
        running = state in (RunState.PRECHECK, RunState.RUNNING,
                            RunState.PAUSED, RunState.STOPPING)
        self.is_test_running = running
        self.run_bar.set_state(state)
        self.left_rail.connection_card.setEnabled(not running)
        self.left_rail.config_card.setEnabled(not running)
        if self.left_rail.module_config_card is not None:
            self.left_rail.module_config_card.setEnabled(not running)
        self.left_rail.set_running(running)
        if state is RunState.RUNNING:
            self.detail_dock.show_log_tab()
        elif state is RunState.FINISHED:
            self.detail_dock.show_result_tab()
        self.runStateChanged.emit(state)

    # ================================================================== precheck
    def _precheck(self, cfg: dict) -> bool:
        """启动前校验：未勾选 / 必填字段 / 仪器缺失 → Banner + 高亮，不弹窗。"""
        if not cfg["selected_items"]:
            self._show_alert("No test items selected. Check at least one item to run.", "info")
            return False
        err_row = self.left_rail.dut_panel.validate()
        if err_row is not None:
            self._show_alert("Required DUT fields are missing or invalid.", "error")
            self.left_rail.config_card.set_expanded(True)
            err_row.editor.setFocus()
            return False
        try:
            validate_selected_items(cfg, self.ITEMS_REGISTRY)
        except (TypeError, ValueError) as exc:
            self._show_alert(f"Invalid test parameters: {exc}", "error")
            return False
        missing = self._missing_instruments(cfg)
        if missing:
            detail = "; ".join(missing)
            self._show_alert(f"Missing required instruments: {detail}", "error")
            self.left_rail.show_connection()
            return False
        self._alert_banner.hide()
        return True

    def _show_alert(self, text: str, severity: str = "warning") -> None:
        self._alert_banner.set_text(text)
        self._alert_banner.set_severity(severity)
        self._alert_banner.show()

    def _missing_instruments(self, cfg: dict) -> list[str]:
        """汇总本次勾选项全程所需但未连接的仪器（空列表=齐全，DEBUG_MOCK 放行）。"""
        if DEBUG_MOCK:
            return []
        missing: list[str] = []
        if not self.is_connected or self.n6705c is None:
            missing.append("N6705C 电源分析仪")
        scope_names = [self.ITEMS_REGISTRY[k][0] for k in cfg.get("selected_items", [])
                       if k in self.ITEMS_REGISTRY and self.ITEMS_REGISTRY[k][2]]
        # 电压测试方式为示波器时，Vout 测量全程走示波器平均值，示波器必接
        volt_by_scope = str(cfg.get("volt_method", "")) == VOLT_METHOD_SCOPE
        if (scope_names or volt_by_scope) and not self.scope_connected:
            if volt_by_scope:
                missing.append("示波器（电压测试方式选择为示波器，全程需要）")
            else:
                missing.append(f"示波器（{len(scope_names)} 个勾选项需要：{'、'.join(scope_names)}）")
        return missing

    # ================================================================== Module Config 执行
    def _on_exec_module_config(self) -> None:
        """手动执行：立即经 I2C 下发 Module Config（不启动测试）。"""
        if self.is_test_running:
            return
        self._run_module_config(after=None)

    def _run_module_config(self, after) -> None:
        """后台执行 Module Config；``after`` 为成功/失败后都要调用的回调（可为 None）。

        手动执行与测试前自动执行共用此链路：解析/下发在 QThread，UI 不阻塞。
        """
        if self._modcfg_thread is not None:
            self.detail_dock.log_panel.append_log("[MODCFG] 上一次模块配置仍在执行中")
            return
        panel = self.left_rail.module_config_panel
        text = panel.config_text()
        if not text:
            self.detail_dock.log_panel.append_log("[MODCFG] 配置为空，跳过执行")
            if after is not None:
                after(True)
            return
        cfg = self.get_test_config()
        try:
            device_addr = cfg_int(cfg, "device_addr", 0)
            width_flag = int(cfg.get("width_flag", 0))
        except (ValueError, TypeError):
            self.detail_dock.log_panel.append_log(
                "[MODCFG] [ERROR] Device 地址 / Width Flag 无效，无法执行")
            if after is not None:
                after(False)
            return

        panel.set_running(True)
        self._modcfg_after = after
        worker = ModuleConfigWorker(
            config_text=text, device_addr=device_addr, width_flag=width_flag,
            is_mock=DEBUG_MOCK, n6705c=self.n6705c)
        thread = QThread(self)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.log.connect(self.detail_dock.log_panel.append_log)
        worker.finished.connect(self._on_modcfg_finished)
        worker.finished.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._on_modcfg_thread_cleaned)
        self._modcfg_thread = thread
        self._modcfg_worker = worker
        self.detail_dock.log_panel.append_log("[MODCFG] 模块配置后台执行开始")
        thread.start()

    def _on_modcfg_finished(self, ok: bool, msg: str) -> None:
        self.left_rail.module_config_panel.set_running(False)
        level = "" if ok else "[ERROR] "
        self.detail_dock.log_panel.append_log(f"[MODCFG] {level}{msg}")
        after, self._modcfg_after = self._modcfg_after, None
        if after is not None:
            after(ok)

    def _on_modcfg_thread_cleaned(self) -> None:
        self._modcfg_thread = None
        self._modcfg_worker = None

    # ================================================================== run flow
    def _on_start_test(self) -> None:
        if self.is_test_running:
            return
        self._apply_run_state(RunState.PRECHECK)
        cfg = self.get_test_config()
        if not self._precheck(cfg):
            self._apply_run_state(RunState.IDLE)
            return

        # 勾选「测试前执行模块配置」：先后台下发 Module Config，完成后再启动测试
        if (self.IIC_ENABLED and cfg.get("module_config_enabled")
                and cfg.get("module_config_yaml")):
            self.detail_dock.log_panel.append_log(
                "[MODCFG] 测试前执行模块配置（勾选启用）")
            self._run_module_config(after=lambda _ok: self._proceed_start_test(cfg))
            return
        self._proceed_start_test(cfg)

    def _proceed_start_test(self, cfg: dict) -> None:
        scope = self.Osc_ins if self.scope_connected else None
        self._runner = self.RUNNER_CLS(
            config=cfg, n6705c=self.n6705c, scope=scope, chamber=None,
        )
        self._runner.progress.connect(self._on_progress)
        self._runner.item_started.connect(self._on_item_started)
        self._runner.item_finished.connect(self._on_item_finished)
        self._runner.log.connect(self.detail_dock.log_panel.append_log)
        self._runner.finished_result.connect(self._on_finished)
        self._runner.failed.connect(self._on_failed)
        self._runner.confirm_request.connect(self._on_confirm_request)

        selected = cfg["selected_items"]
        self._counts = {"pass": 0, "fail": 0, "na": 0}
        self._item_start_ts = {}
        self._run_start_ts = time.monotonic()
        self.run_bar.set_total_text(f"0/{len(selected)}")
        self.run_bar.set_counts(0, 0, 0)
        self.run_bar.set_current_item("Preparing...")
        self.test_plan.enter_run_state(selected)
        self.detail_dock.log_panel.start_timer(len(selected))
        self.detail_dock.log_panel.append_log(
            f"[START] {self.MODULE_TYPE.upper()} Module Test started")
        self.set_system_status("Running")
        self._apply_run_state(RunState.RUNNING)
        self._runner.start()

    def _on_stop_test(self) -> None:
        if self._runner is not None and self.is_test_running:
            self._apply_run_state(RunState.STOPPING)
            self.detail_dock.log_panel.append_log("[STOP] 请求停止测试...")
            self._runner.request_stop()

    def _on_confirm_request(self, title: str, message: str) -> None:
        """Runner 确认请求（前置校验失败 / 输出饱和）：弹窗让用户决定是否继续。

        Runner 阻塞等待应答；选“继续”继续扫描，选“中止”或按 Esc 保持终止行为。
        倒计时 5s 未选择时默认选择“继续”。
        """
        box = QMessageBox(self)
        box.setWindowTitle(title)
        box.setIcon(QMessageBox.Warning)
        box.setText(message)
        continue_btn = box.addButton("继续", QMessageBox.YesRole)
        abort_btn = box.addButton("中止", QMessageBox.NoRole)
        box.setDefaultButton(abort_btn)
        box.setEscapeButton(abort_btn)
        apply_qss(box, "dialog")

        # 倒计时 5s：未选择时自动点击“继续”；用户任意操作（含 Esc）即停表
        countdown_left = 5

        def _on_countdown_tick() -> None:
            nonlocal countdown_left
            countdown_left -= 1
            if countdown_left <= 0:
                continue_btn.click()
                return
            continue_btn.setText(f"继续 ({countdown_left}s)")

        countdown_timer = QTimer(box)
        countdown_timer.setInterval(1000)
        countdown_timer.timeout.connect(_on_countdown_tick)
        box.finished.connect(countdown_timer.stop)
        continue_btn.setText(f"继续 ({countdown_left}s)")
        countdown_timer.start()
        box.exec()
        if self._runner is not None:
            self._runner.respond_confirm(box.clickedButton() is continue_btn)

    def _on_progress(self, percent: int, label: str) -> None:
        self.run_bar.set_progress(percent)
        self.detail_dock.log_panel.set_progress(percent)

    def _on_item_started(self, item_key: str) -> None:
        self._item_start_ts[item_key] = time.monotonic()
        self.test_plan.mark_item_running(item_key)
        name = self.ITEMS_REGISTRY.get(item_key, (item_key,))[0]
        self.run_bar.set_current_item(f"Running: {name}")
        done = self._counts["pass"] + self._counts["fail"] + self._counts["na"]
        total = len(self._item_start_ts) and self.test_plan.selected_keys() or []
        self.run_bar.set_total_text(f"{done}/{len(total) if total else '—'}")

    def _on_item_finished(self, item_key: str, summary: dict) -> None:
        verdict = summary.get("passed", "N/A")
        start = self._item_start_ts.pop(item_key, None)
        if start is not None:
            self.test_plan.set_item_duration(item_key, time.monotonic() - start)
        self.test_plan.mark_item_done(item_key, verdict)
        key = "pass" if verdict == "PASS" else ("fail" if verdict == "FAIL" else "na")
        self._counts[key] += 1
        done = sum(self._counts.values())
        selected = self.test_plan.selected_keys()
        self.run_bar.set_counts(self._counts["pass"], self._counts["fail"],
                                self._counts["na"])
        self.run_bar.set_total_text(f"{done}/{len(selected)}")
        self.run_bar.set_timing(time.monotonic() - self._run_start_ts, None)
        self.detail_dock.log_panel.update_step(done, item_key)
        self.detail_dock.log_panel.append_log(f"[ITEM] {item_key} -> {verdict}")

    def _on_finished(self, result) -> None:
        self._last_result = result
        for _item in result.items:  # 累积每项最新结果（跨多次运行）
            self._item_results[_item.item_key] = (_item, result)
        self.detail_dock.log_panel.flush_now()
        self.detail_dock.log_panel.stop_timer()
        self.test_plan.exit_run_state()
        self._last_report_path = result.summary.get("report_path")
        self.detail_dock.set_report_available(self._last_report_path is not None)
        self.set_system_status("就绪")
        s = result.summary
        self.detail_dock.log_panel.append_log(
            f"[DONE] 总体 {s.get('overall', 'N/A')}（PASS {s.get('pass', 0)}/"
            f"FAIL {s.get('fail', 0)}/N/A {s.get('norec', 0)}）"
        )
        elapsed = time.monotonic() - self._run_start_ts
        self.detail_dock.set_result(result, elapsed)
        aborted = bool(s.get("aborted"))
        overall = s.get("overall", "N/A")
        self.run_bar.set_current_item("Aborted" if aborted else (
            "Done" if overall == "PASS" else "Finished"))
        self.run_bar.set_timing(elapsed, None)
        self._apply_run_state(RunState.FINISHED)
        message = (f"Test aborted: {s.get('aborted')}" if aborted else
                   f"Test finished: {overall}")
        Toast.popup(self, message,
                    severity="success" if overall == "PASS" and not aborted else "warning")

    def _on_failed(self, msg: str) -> None:
        self.detail_dock.log_panel.flush_now()
        self.detail_dock.log_panel.stop_timer()
        self.test_plan.exit_run_state()
        self.set_system_status("测试失败", is_error=True)
        self.detail_dock.log_panel.append_log(f"[ERROR] {msg}")
        self._show_alert(f"测试失败：{msg}", "error")
        self._apply_run_state(RunState.ERROR)

    def _on_locate_log(self, keyword: str) -> None:
        self.detail_dock.show_log_tab()
        self.detail_dock.log_panel.locate(keyword)

    # ================================================================== 参数弹窗
    def _open_item_params(self, item_key: str) -> None:
        spec = self.ITEMS_REGISTRY.get(item_key)
        if not spec:
            return
        name, _run_fn, _needs_scope, _checked, params = spec
        # Load Regulation 支持「直接使用 Load Capability&Ripple 测试值」：
        # 顶部 master 开关，仅当 ripple 项已勾选时才允许开启
        follow = None
        if item_key.endswith("_load_reg"):
            ripple_key = item_key.replace("_load_reg", "_ripple")
            follow = {
                "key": "use_ripple_sweep",
                "label": "直接使用 Load Capability&&Ripple 测试值",
                "available": ripple_key in self.test_plan.selected_keys(),
                "unavailable_tip": "需先勾选 Load Capability&Ripple 测试项后才能启用",
                "note": "启用后跳过本项测量，直接以 Load Capability&Ripple 的实测"
                        "数据（Vout~Iload 扫描）生成本项结果；下方输入禁用。",
            }
        dlg = ItemParamsDialog(
            title=f"参数设置 - {name}",
            specs=params,
            current_override=self._item_overrides.get(item_key, {}),
            base_value_fn=self._base_param_value,
            parent=self,
            item_key=item_key,
            judge_payload=self._judge_criteria.get(item_key),
            follow_switch=follow,
            power_channels=get_power_analyzer_channels(self.n6705c),
        )
        if dlg.exec():
            override = dlg.get_override()
            if override:
                self._item_overrides[item_key] = override
            else:
                self._item_overrides.pop(item_key, None)
            self.test_plan.set_item_customized(item_key, bool(override))
            self._apply_item_judge_payload(item_key, dlg.get_judge_payload())

    def _base_param_value(self, base_key: str):
        """按 ParamSpec.base_key 从被测配置界面取当前值作弹窗预填。"""
        return self.get_test_config().get(base_key)

    # ================================================================== 判定标准
    def _apply_item_judge_payload(self, item_key: str, payload: dict) -> None:
        """把单个测试项的判定配置（``{"enabled", "rules"}``）原地写回共享 dict。"""
        rules = payload.get("rules") if payload else None
        if rules:
            self._judge_criteria[item_key] = {
                "enabled": payload.get("enabled", True),
                "rules": [dict(r) for r in rules],
            }
        else:
            self._judge_criteria.pop(item_key, None)
        n_rules = sum(len(v.get("rules", ()))
                      for v in self._judge_criteria.values())
        self.detail_dock.log_panel.append_log(
            f"[JUDGE] 判定标准已更新：{len(self._judge_criteria)} 个测试项 / "
            f"{n_rules} 条规则" if n_rules else "[JUDGE] 判定标准已清空")

    # ================================================================== 配置 IO（委托 ModuleConfigStore）
    def get_test_config(self) -> dict[str, Any]:
        return self._store.collect()

    def config_display_name(self) -> str:
        return (os.path.basename(self._current_config_path)
                if self._current_config_path else "")

    def _on_config_banner_action(self, key: str) -> None:
        if key == "choose":
            self._on_open_config()
        self._config_banner.hide()

    def _save_config_to(self, path: str, *, chip_version: str | None = None) -> None:
        cfg = self.get_test_config()
        if chip_version is not None:
            cfg["chip_version"] = chip_version
        if self._store.write_file(path, cfg):
            if chip_version is not None:
                self.left_rail.dut_panel.chip_version_edit.setText(chip_version)
            self._current_config_path = path
            self.detail_dock.log_panel.append_log(
                f"[INFO] 配置已保存：{os.path.basename(path)}")
            Toast.popup(self, "配置已保存", severity="success")
            self.configNameChanged.emit()
        else:
            self._show_alert("配置写入失败，详见日志。", "error")

    def _on_save_config(self) -> None:
        if self._current_config_path:
            self._save_config_to(self._current_config_path)
        else:
            self._on_save_config_as()

    def _on_save_config_as(self) -> None:
        result = self._store.prompt_save_path(self)
        if result:
            path, chip_version = result
            self._save_config_to(path, chip_version=chip_version)

    def _on_open_config(self) -> None:
        dlg = ConfigManagerDialog(
            self._store.configs_root(), self.MODULE_TYPE, parent=self,
            display_name=getattr(self, "DISPLAY_NAME", self.MODULE_TYPE.upper()))
        if dlg.exec() != ConfigManagerDialog.Accepted:
            return
        self._apply_selected_config(dlg)

    def _apply_selected_config(self, dlg) -> None:
        path = dlg.selected_path()
        if not path:
            return
        cfg = self._store.read_file(path)
        if cfg is None:
            self._show_alert("配置文件无效或损坏，详见日志。", "error")
            return
        identity = dlg.selected_identity()
        if identity is not None:
            cfg["chip_name"], cfg["chip_version"] = identity
        self._store.restore(cfg)
        self._current_config_path = path
        self._config_banner.hide()
        self.detail_dock.log_panel.append_log(
            f"[INFO] 已加载配置：{os.path.basename(path)}")
        Toast.popup(self, f"已加载配置：{os.path.basename(path)}", severity="success")
        self.configNameChanged.emit()

    def prompt_config_manager_once(self, *, force_dialog: bool = False) -> None:
        """首次进入本模块测试页提示加载配置（每子页一次）。

        默认改为非模态 InfoBanner；``force_dialog=True`` 兼容旧的弹窗行为。
        """
        if self._config_prompted:
            return
        self._config_prompted = True
        if force_dialog:
            QTimer.singleShot(0, self._show_config_manager_modeless)
        elif self._current_config_path is None:
            QTimer.singleShot(0, self._config_banner.show)

    def _show_config_manager_modeless(self) -> None:
        dlg = ConfigManagerDialog(
            self._store.configs_root(), self.MODULE_TYPE, parent=self,
            display_name=getattr(self, "DISPLAY_NAME", self.MODULE_TYPE.upper()))
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        dlg.setModal(False)
        dlg.accepted.connect(lambda: self._apply_selected_config(dlg))
        dlg.show()

    # ================================================================== 动作
    def _on_open_report(self) -> None:
        path = self._last_report_path
        if path and os.path.isfile(path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
        else:
            self.detail_dock.log_panel.append_log("[WARN] 报告文件不存在。")

    def _on_open_output_dir(self) -> None:
        path = self._last_report_path
        directory = (os.path.dirname(path) if path else
                     os.path.abspath("Results"))
        if os.path.isdir(directory):
            QDesktopServices.openUrl(QUrl.fromLocalFile(directory))

    # ================================================================== 保存结果 / 聚合导出
    def _on_save_item_result(self, item_key: str) -> None:
        """测试项「保存结果」：把该项最近一次运行结果（含 CSV/截图）落盘。"""
        pair = self._item_results.get(item_key)
        if pair is None:
            self.detail_dock.log_panel.append_log(
                f"[SAVE] {item_key} 本次会话尚无测试结果，请先运行该项。")
            Toast.popup(self, "该项本次会话尚无测试结果，请先运行",
                        severity="warning")
            return
        item, source = pair
        try:
            entry_dir = save_item_result(self.MODULE_TYPE, item, source)
        except Exception:  # noqa: BLE001 - 保存失败仅提示，不影响页面
            _logger.error("保存测试项结果失败: %s", item_key, exc_info=True)
            self.detail_dock.log_panel.append_log(
                f"[SAVE] [ERROR] {item_key} 结果保存失败，详见日志。")
            Toast.popup(self, "结果保存失败，详见日志", severity="error")
            return
        self.detail_dock.log_panel.append_log(
            f"[SAVE] {item.name} 结果已保存：{entry_dir}")
        Toast.popup(self, f"已保存：{item.name}", severity="success")

    def _on_save_all_results(self) -> None:
        """Save All：一键保存当前已勾选且本次会话已有结果的测试项。"""
        keys = self.test_plan.selected_keys()
        if not keys:
            Toast.popup(self, "未勾选任何测试项", severity="info")
            return
        saved, failed, no_result = 0, 0, 0
        for item_key in keys:
            pair = self._item_results.get(item_key)
            if pair is None:
                no_result += 1
                continue
            item, source = pair
            try:
                entry_dir = save_item_result(self.MODULE_TYPE, item, source)
            except Exception:  # noqa: BLE001 - 保存失败仅提示，不影响页面
                _logger.error("保存测试项结果失败: %s", item_key, exc_info=True)
                self.detail_dock.log_panel.append_log(
                    f"[SAVE] [ERROR] {item_key} 结果保存失败，详见日志。")
                failed += 1
                continue
            self.detail_dock.log_panel.append_log(
                f"[SAVE] {item.name} 结果已保存：{entry_dir}")
            saved += 1
        if saved == 0 and failed == 0:
            self.detail_dock.log_panel.append_log(
                "[SAVE] 勾选项本次会话均无测试结果，请先运行。")
            Toast.popup(self, "勾选项本次会话尚无测试结果，请先运行",
                        severity="warning")
            return
        summary = f"已保存 {saved} 项"
        if failed:
            summary += f"，失败 {failed} 项"
        if no_result:
            summary += f"，{no_result} 项无结果已跳过"
        self.detail_dock.log_panel.append_log(f"[SAVE] Save All 完成：{summary}")
        Toast.popup(self, summary,
                    severity="error" if failed else "success")

    def _on_export_saved_results(self) -> None:
        """导出已保存结果：弹窗勾选若干已保存项，后台聚合导出到 final 目录。"""
        if self._export_thread is not None:
            self.detail_dock.log_panel.append_log("[EXPORT] 上一次导出仍在进行中")
            return
        # 按当前 DUT 配置（芯片/模块）加载对应的一套已保存结果；未填则列全部
        dut_panel = self.left_rail.dut_panel
        entries = list_saved_results(
            self.MODULE_TYPE,
            chip_name=dut_panel.chip_name_edit.text().strip(),
            module_name=dut_panel.module_name_edit.text().strip())
        if not entries:
            Toast.popup(self, "暂无已保存的测试结果", severity="info")
            return
        dlg = SavedResultsDialog(
            self.MODULE_TYPE, entries,
            registry_order=list(self.ITEMS_REGISTRY), parent=self)
        if dlg.exec() != SavedResultsDialog.Accepted:
            return
        dirs = dlg.selected_dirs()
        if not dirs:
            Toast.popup(self, "未勾选任何测试结果", severity="info")
            return

        worker = SavedResultsExportWorker(self.MODULE_TYPE, dirs)
        thread = QThread(self)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.log.connect(self.detail_dock.log_panel.append_log)
        worker.finished.connect(self._on_export_finished)
        worker.finished.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._on_export_thread_cleaned)
        self._export_thread = thread
        self._export_worker = worker
        self.detail_dock.log_panel.append_log(
            f"[EXPORT] 开始聚合导出 {len(dirs)} 项已保存结果...")
        thread.start()

    def _on_export_finished(self, ok: bool, message: str,
                            report_path: str) -> None:
        if ok:
            Toast.popup(self, "汇总报告已导出", severity="success")
            if report_path and os.path.isfile(report_path):
                QDesktopServices.openUrl(QUrl.fromLocalFile(report_path))
        else:
            self.detail_dock.log_panel.append_log(f"[EXPORT] [ERROR] {message}")
            Toast.popup(self, message, severity="error")

    def _on_export_thread_cleaned(self) -> None:
        self._export_thread = None
        self._export_worker = None

    def _on_clear_results(self) -> None:
        self._last_result = None
        self._last_report_path = None
        self._item_results.clear()
        self.detail_dock.set_report_available(False)
        self.detail_dock.clear_summary()
        self.detail_dock.result_table.clear()
        self.detail_dock.log_panel.clear_log()
        self.detail_dock.log_panel.set_progress(0)
        self.run_bar.set_counts(0, 0, 0)
        self.run_bar.set_total_text("-/-")
        self.run_bar.set_progress(0)
        self.detail_dock.log_panel.append_log("[INFO] 已清空结果。")

    def _on_select_all_items(self) -> None:
        self.test_plan.toggle_all()

    # ================================================================== 公共 API（契约，签名不变）
    def update_test_result(self, result) -> None:
        self._last_result = result
        if result is not None and hasattr(result, "summary"):
            for _item in getattr(result, "items", []):
                self._item_results[_item.item_key] = (_item, result)
            self._last_report_path = result.summary.get("report_path")
            self.detail_dock.set_result(result, None)

    def clear_results(self) -> None:
        self._on_clear_results()

    def set_system_status(self, status: str, is_error: bool = False) -> None:
        if hasattr(self, "system_status_label"):
            text = status if status.startswith("●") else f"● {status}"
            self.system_status_label.setText(text)
            if is_error:
                obj = "statusErr"
            elif any(kw in status for kw in ("Searching", "Connecting",
                                              "Disconnecting", "Running", "进行中")):
                obj = "statusWarn"
            else:
                obj = "statusOk"
            self.system_status_label.setObjectName(obj)
            self.system_status_label.style().unpolish(self.system_status_label)
            self.system_status_label.style().polish(self.system_status_label)
        self.connectionStateChanged.emit()

    def set_scope_status(self, status, is_error: bool = False) -> None:
        """示波器状态经此 funnel（mixin 各路径），顺带广播连接态。"""
        super().set_scope_status(status, is_error)
        self.connectionStateChanged.emit()

    def _update_n6705c_connect_button_state(self, connected: bool) -> None:
        super()._update_n6705c_connect_button_state(connected)
        self.connectionStateChanged.emit()

    def update_instrument_info(self, instrument_info) -> None:
        pass

    def sync_n6705c_from_top(self) -> None:
        super().sync_n6705c_from_top()
        self.connectionStateChanged.emit()

    def sync_oscilloscope_from_top(self) -> None:
        super().sync_oscilloscope_from_top()
        if hasattr(self, "test_plan"):
            self.test_plan.set_scope_connected(self.scope_connected)
        self.connectionStateChanged.emit()

    def _on_mso64b_top_changed(self) -> None:
        """顶层示波器连接变化时联动刷新 (scope) 项提示（运行期除外）。"""
        super()._on_mso64b_top_changed()
        if getattr(self, "is_test_running", False):
            return
        if hasattr(self, "test_plan"):
            self.test_plan.set_scope_connected(self.scope_connected)
        self.connectionStateChanged.emit()

    def show_connection_panel(self) -> None:
        self.left_rail.show_connection()
        # 连接卡在左栏顶部：滚回顶确保展开后可见（左栏已包 QScrollArea）
        self.left_scroll.verticalScrollBar().setValue(0)
    # AI 契约（ai_* / _register_ai_ui_actions）由 _sections/ai_contract.py 的
    # ModuleTestAIContract mixin 提供。
