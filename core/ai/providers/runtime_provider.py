"""RuntimeStateProvider：把实验室实时运行态摘要为极简易变上下文（贴近本轮 user）。

设计目标：
  - 放进本轮 user 前缀（不写入 system），零破坏服务端 Prefix Cache；
  - 用 ~30~100 tokens 的实时快照消除大部分首轮探查空转（如查 session_id、查可用 UI 动作、
    查串口状态、查当前时间与近期错误），让模型首轮直接执行或准确判断前置条件；
  - 纯 Python，禁 import Qt，全部数据源通过轻量只读回调注入，异常静默降级。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Callable

from core.ai.providers.base import ContextProvider
from log_config import get_logger

logger = get_logger(__name__)

InstrumentSnapshotsGetter = Callable[[], "list[dict[str, Any]]"]
SerialStatusGetter = Callable[[], "dict[str, Any] | None"]
UIActionsGetter = Callable[[str | None], "list[dict[str, Any]]"]
PageStateGetter = Callable[[], "dict[str, Any] | None"]
TasksSummaryGetter = Callable[[], "list[dict[str, Any]]"]
AttachmentsSummaryGetter = Callable[[], "list[dict[str, Any]]"]
RecentErrorsGetter = Callable[[], "list[str]"]
NowGetter = Callable[[], datetime]

_MAX_ERROR_LINE_CHARS = 160


class RuntimeStateProvider(ContextProvider):
    """聚合实时运行态（时间/仪器/串口/UI动作/测试状态/挂起任务/会话附件/近期错误）。"""

    def __init__(
        self,
        *,
        instrument_snapshots_getter: InstrumentSnapshotsGetter | None = None,
        serial_status_getter: SerialStatusGetter | None = None,
        ui_actions_getter: UIActionsGetter | None = None,
        page_state_getter: PageStateGetter | None = None,
        tasks_summary_getter: TasksSummaryGetter | None = None,
        attachments_summary_getter: AttachmentsSummaryGetter | None = None,
        recent_errors_getter: RecentErrorsGetter | None = None,
        now_getter: NowGetter | None = None,
    ):
        self._instrument_getter = instrument_snapshots_getter
        self._serial_getter = serial_status_getter
        self._ui_actions_getter = ui_actions_getter
        self._page_state_getter = page_state_getter
        self._tasks_getter = tasks_summary_getter
        self._attachments_getter = attachments_summary_getter
        self._recent_errors_getter = recent_errors_getter
        self._now_getter = now_getter or datetime.now

    def name(self) -> str:
        return "runtime_state"

    def configure(
        self,
        *,
        instrument_snapshots_getter: InstrumentSnapshotsGetter | None = None,
        serial_status_getter: SerialStatusGetter | None = None,
        ui_actions_getter: UIActionsGetter | None = None,
        page_state_getter: PageStateGetter | None = None,
        tasks_summary_getter: TasksSummaryGetter | None = None,
        attachments_summary_getter: AttachmentsSummaryGetter | None = None,
        recent_errors_getter: RecentErrorsGetter | None = None,
    ) -> None:
        if instrument_snapshots_getter is not None:
            self._instrument_getter = instrument_snapshots_getter
        if serial_status_getter is not None:
            self._serial_getter = serial_status_getter
        if ui_actions_getter is not None:
            self._ui_actions_getter = ui_actions_getter
        if page_state_getter is not None:
            self._page_state_getter = page_state_getter
        if tasks_summary_getter is not None:
            self._tasks_getter = tasks_summary_getter
        if attachments_summary_getter is not None:
            self._attachments_getter = attachments_summary_getter
        if recent_errors_getter is not None:
            self._recent_errors_getter = recent_errors_getter

    def build_context(
        self,
        page_key: str | None,
        *,
        current_attachment_names: set[str] | None = None,
    ) -> str:
        lines: list[str] = ["[实时运行态]"]

        # 1. 当前本地时间（支持定时调度与日志时间对齐）
        try:
            now = self._now_getter()
            lines.append(f"- 时间：{now.strftime('%Y-%m-%d %H:%M')}")
        except Exception:  # noqa: BLE001
            logger.error("读取当前时间失败", exc_info=True)

        # 2. 已连接仪器会话快照（消除首轮查 session_id 空转）
        inst_line = self._format_instruments()
        if inst_line:
            lines.append(inst_line)

        # 3. 活动串口状态（仅串口页或已连接时输出）
        serial_line = self._format_serial(page_key)
        if serial_line:
            lines.append(serial_line)

        # 4. 当前页已登记 UI 动作（减少 list_ui_actions 空转）
        ui_line = self._format_ui_actions(page_key)
        if ui_line:
            lines.append(ui_line)

        # 5. 当前测试页只读摘要头（芯片/测试项/运行态/结果）
        page_line = self._format_page_state()
        if page_line:
            lines.append(page_line)

        # 6. 进行中的异步/定时任务
        tasks_line = self._format_tasks()
        if tasks_line:
            lines.append(tasks_line)

        # 7. 会话中历史轮次缓存的附件索引（排除本轮已全文注入的）
        attach_line = self._format_attachments(current_attachment_names or set())
        if attach_line:
            lines.append(attach_line)

        # 8. 近 60s 软件关键错误（无错误 0 注入）
        err_lines = self._format_recent_errors()
        lines.extend(err_lines)

        return "\n".join(lines) if len(lines) > 1 else ""

    def _format_instruments(self) -> str:
        if self._instrument_getter is None:
            return ""
        try:
            snapshots = self._instrument_getter() or []
        except Exception:  # noqa: BLE001
            logger.error("读取实时仪器快照失败", exc_info=True)
            return ""
        connected = [s for s in snapshots if s.get("connected")]
        if not connected:
            return "- 已连接仪器：无"
        items: list[str] = []
        for s in connected[:8]:
            sid = str(s.get("session_id") or "")
            itype = str(s.get("instrument_type") or "")
            if s.get("busy"):
                owner = str(s.get("busy_owner") or "busy")
                state = f"busy={owner}"
            else:
                state = "idle"
            items.append(f"{sid}({itype},{state})")
        return "- 已连接仪器：" + "; ".join(items)

    def _format_serial(self, page_key: str | None) -> str:
        if self._serial_getter is None:
            return ""
        try:
            status = self._serial_getter()
        except Exception:  # noqa: BLE001
            logger.error("读取实时串口状态失败", exc_info=True)
            return ""
        if not status:
            return ""
        connected = bool(status.get("connected"))
        if not connected and (page_key or "").strip().lower() != "kk_serials":
            return ""
        port = status.get("port") or "未配置"
        baud = status.get("baudrate") or "-"
        state = "已连接" if connected else "未连接"
        rx_b = status.get("rx_bytes", 0)
        return f"- 活动串口：{port} {baud} {state} (RX={rx_b}B)"

    def _format_ui_actions(self, page_key: str | None) -> str:
        if self._ui_actions_getter is None or not page_key:
            return ""
        try:
            actions = self._ui_actions_getter(page_key) or []
        except Exception:  # noqa: BLE001
            logger.error("读取实时 UI 动作列表失败", exc_info=True)
            return ""
        if not actions:
            return ""
        items: list[str] = []
        for a in actions[:10]:
            aid = str(a.get("id") or "")
            if not aid:
                continue
            state = "可用" if a.get("enabled", True) else "不可用"
            items.append(f"{aid}({state})")
        if not items:
            return ""
        return "- 当前页 UI 动作：" + ", ".join(items)

    def _format_page_state(self) -> str:
        if self._page_state_getter is None:
            return ""
        try:
            state = self._page_state_getter()
        except Exception:  # noqa: BLE001
            logger.error("读取实时页面状态摘要失败", exc_info=True)
            return ""
        if not isinstance(state, dict) or not state:
            return ""
        parts: list[str] = []
        for label, key in (
            ("芯片", "chip_name"),
            ("测试项", "test_item"),
            ("已选", "selected_count"),
            ("运行中", "running"),
            ("已有结果", "has_result"),
        ):
            val = state.get(key)
            if val is None or val == "":
                continue
            if isinstance(val, bool):
                val = "是" if val else "否"
            parts.append(f"{label}={val}")
        if not parts:
            return ""
        return "- 当前页状态：" + ", ".join(parts)

    def _format_tasks(self) -> str:
        if self._tasks_getter is None:
            return ""
        try:
            tasks = self._tasks_getter() or []
        except Exception:  # noqa: BLE001
            logger.error("读取活跃任务摘要失败", exc_info=True)
            return ""
        active = [
            t
            for t in tasks
            if str(t.get("status") or "").lower() in ("pending", "running", "scheduled")
        ]
        if not active:
            return ""
        items = [
            f"{t.get('task_id', '?')}({t.get('title') or t.get('kind') or 'task'},{t.get('status')})"
            for t in active[:5]
        ]
        return "- 活跃任务：" + "; ".join(items)

    def _format_attachments(self, current_names: set[str]) -> str:
        if self._attachments_getter is None:
            return ""
        try:
            summaries = self._attachments_getter() or []
        except Exception:  # noqa: BLE001
            logger.error("读取会话附件索引失败", exc_info=True)
            return ""
        prior = [s for s in summaries if s.get("name") not in current_names]
        if not prior:
            return ""
        items = [
            f"{s['name']}({s.get('chars', 0)}字)"
            for s in prior[-4:]
        ]
        return (
            "- 会话已有附件（可用 read_session_attachment 按关键字/偏移回读）："
            + ", ".join(items)
        )

    def _format_recent_errors(self) -> list[str]:
        if self._recent_errors_getter is None:
            return []
        try:
            errors = self._recent_errors_getter() or []
        except Exception:  # noqa: BLE001
            logger.error("读取近期错误日志失败", exc_info=True)
            return []
        if not errors:
            return []
        out: list[str] = []
        for raw in errors[-3:]:
            line = str(raw).strip()
            if len(line) > _MAX_ERROR_LINE_CHARS:
                line = line[:_MAX_ERROR_LINE_CHARS] + "…"
            if line:
                out.append(f"- 近期错误：{line}")
        return out
