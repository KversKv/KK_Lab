"""AIService：UI 与 New API 之间的桥（QObject + QThread worker）。

职责：
  - 持有 AISettings / NewAPIClient / PromptManager / 对话历史；
  - 把一次 send() 放到后台线程执行，不阻塞 UI；
  - 通过信号回报结果 / 错误 / 状态；支持取消；
  - 暴露 set_page_context() 供页面切换时切换 Profile；
  - 暴露 test_connection() 与 analyze_recent_logs()。

线程模型：每次请求新建一个 _ChatWorker(QObject) + QThread，请求完成后线程退出回收。
"""
from __future__ import annotations

from dataclasses import replace
import json

from PySide6.QtCore import QObject, QThread, QTimer, Signal

from core.ai import context_budget
from core.ai.actions.dispatcher import PreparedAction
from core.ai.actions.registry import ToolFilterContext
from core.ai.config import AISettings
from core.ai.context_builder import ContextBuilder, ContextOptions
from core.ai.conversation_store import (
    clear_history as _clear_persisted_history,
    load_history as _load_persisted_history,
    load_summary as _load_persisted_summary,
    load_usage as _load_persisted_usage,
    save_history as _save_persisted_history,
    save_summary as _save_persisted_summary,
    save_usage as _save_persisted_usage,
)
from core.ai.draft_registry import DraftRegistry
from core.ai.artifact_registry import ArtifactRegistry
from core.ai.pending_task_registry import PendingTaskRegistry
from core.ai.scheduled_task_registry import ScheduledTaskRegistry
from core.ai.log_ring import get_log_ring
from core.ai.newapi_client import AIClientError, ChatResult, NewAPIClient
from core.ai.nudges import force_tool_nudge
from core.ai.profiles import get_profile
from core.ai.prompt_manager import (
    _DEFAULT_SEND_SHAPE_POINTS_CAP,
    BudgetConfig,
    PromptManager,
    mask_sensitive,
)
from core.ai.providers.log_provider import LogContextProvider
from core.ai.providers.page_provider import PageContextProvider
from core.ai.providers.runtime_provider import RuntimeStateProvider
from core.ai.providers.sequence_provider import SequenceContextProvider
from core.ai.providers.serial_provider import SerialContextProvider
from core.ai.session_attachment_store import SessionAttachmentStore
from core.ai.response_parser import (
    KIND_LOG_ANALYSIS,
    parse,
    parse_expected,
)
from core.ai.schemas import (
    CONFIG_DRAFT,
    SCRIPT_DRAFT,
    SessionStats,
    TurnUsage,
)
from core.ai.serial_rx_cache import SerialRxCache
from log_config import get_logger

logger = get_logger(__name__)


class _ChatWorker(QObject):
    finished = Signal(object)
    failed = Signal(str)

    def __init__(
        self, client: NewAPIClient, model: str, messages, temperature, max_tokens,
        tools=None,
    ):
        super().__init__()
        self._client = client
        self._model = model
        self._messages = messages
        self._temperature = temperature
        self._max_tokens = max_tokens
        self._tools = tools
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        try:
            result = self._client.chat(
                model=self._model,
                messages=self._messages,
                temperature=self._temperature,
                max_tokens=self._max_tokens,
                tools=self._tools,
                cancel_check=lambda: self._cancelled,
            )
        except AIClientError as exc:
            self.failed.emit(str(exc))
            return
        except Exception as exc:  # noqa: BLE001 - 兜底转用户可读错误
            logger.error("AI worker 未预期异常", exc_info=True)
            self.failed.emit(f"未预期错误：{exc}")
            return
        self.finished.emit(result)


class _ToolWorker(QObject):
    """在后台线程执行已通过主线程审批的单个硬件动作。"""

    finished = Signal(object, int)
    failed = Signal(str, int)

    def __init__(self, dispatcher, prepared, generation: int):
        super().__init__()
        self._dispatcher = dispatcher
        self._prepared = prepared
        self._generation = generation
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        if self._cancelled:
            self.failed.emit("工具执行已取消。", self._generation)
            return
        try:
            outcome = self._dispatcher.execute_prepared(self._prepared)
        except Exception as exc:  # noqa: BLE001 - 兜底转用户可读错误
            logger.error("AI 工具 worker 未预期异常", exc_info=True)
            self.failed.emit(f"工具执行失败：{exc}", self._generation)
            return
        self.finished.emit(outcome, self._generation)


class _StreamWorker(QObject):
    """流式 chat worker：逐块经 delta 信号回报增量正文，结束发 finished。"""

    delta = Signal(str)
    finished = Signal(object)
    failed = Signal(str)

    def __init__(
        self, client: NewAPIClient, model, messages, temperature, max_tokens, tools=None
    ):
        super().__init__()
        self._client = client
        self._model = model
        self._messages = messages
        self._temperature = temperature
        self._max_tokens = max_tokens
        self._tools = tools
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        try:
            result = self._client.chat_stream(
                model=self._model,
                messages=self._messages,
                temperature=self._temperature,
                max_tokens=self._max_tokens,
                tools=self._tools,
                on_delta=lambda chunk: self.delta.emit(chunk),
                cancel_check=lambda: self._cancelled,
            )
        except AIClientError as exc:
            self.failed.emit(str(exc))
            return
        except Exception as exc:  # noqa: BLE001 - 兜底转用户可读错误
            logger.error("AI 流式 worker 未预期异常", exc_info=True)
            self.failed.emit(f"未预期错误：{exc}")
            return
        self.finished.emit(result)


class _SummaryWorker(QObject):
    """前情提要压缩 worker（Phase 6）：把旧历史压成短摘要，失败发 failed 由调用方回退。"""

    finished = Signal(str)
    failed = Signal(str)

    def __init__(self, client: NewAPIClient, model: str, messages, max_tokens: int):
        super().__init__()
        self._client = client
        self._model = model
        self._messages = messages
        self._max_tokens = max_tokens
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        try:
            result = self._client.chat(
                model=self._model,
                messages=self._messages,
                temperature=0.2,
                max_tokens=self._max_tokens,
                cancel_check=lambda: self._cancelled,
            )
        except AIClientError as exc:
            self.failed.emit(str(exc))
            return
        except Exception as exc:  # noqa: BLE001 - 兜底转可读错误
            logger.error("AI 摘要 worker 未预期异常", exc_info=True)
            self.failed.emit(f"未预期错误：{exc}")
            return
        self.finished.emit((result.content or "").strip())


class _ProbeWorker(QObject):
    """模型探测 worker：列网关模型 + 逐个实测流式/非流式的 tool_calls 支持。

    结果为 list[dict]，每项含 model / tools_nostream / tools_stream / error，
    经 finished 信号回报，供设置页展示并提示「哪个模型+哪种流式能正常调工具」。
    """

    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, client: NewAPIClient):
        super().__init__()
        self._client = client
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        try:
            models = self._client.list_models()
        except AIClientError as exc:
            self.failed.emit(str(exc))
            return
        except Exception as exc:  # noqa: BLE001 - 兜底转可读错误
            logger.error("列模型未预期异常", exc_info=True)
            self.failed.emit(f"未预期错误：{exc}")
            return
        if not models:
            self.failed.emit("网关未返回任何模型。")
            return

        report: list[dict] = []
        for model in models:
            if self._cancelled:
                return
            entry: dict = {
                "model": model,
                "tools_nostream": None,
                "tools_stream": None,
                "error": "",
            }
            for stream in (False, True):
                if self._cancelled:
                    return
                try:
                    ok = self._client.probe_tool_support(model, stream=stream)
                    entry["tools_stream" if stream else "tools_nostream"] = ok
                except AIClientError as exc:
                    entry["error"] = str(exc)
                except Exception as exc:  # noqa: BLE001 - 单模型失败不影响其余
                    logger.error("探测模型 %s(stream=%s) 失败", model, stream, exc_info=True)
                    entry["error"] = f"未预期错误：{exc}"
            report.append(entry)
        self.finished.emit(report)


_SUMMARY_INSTRUCTION = (
    "你是对话压缩助手。请把下面这段实验室仪器控制对话压缩成简洁的「前情提要」，"
    "保留：用户目标、已确认的关键参数（通道/电压/电流/序列名等）、已执行过的操作与结论、"
    "尚未完成的事项。要求：用简体中文、要点式、不超过 200 字，不要复述客套话，不要编造。"
)

_LOG_ANALYSIS_SYSTEM_PROMPT = (
    "你是 KK_Lab 实验室测试设备的结构化日志分析助手。\n"
    "严格遵守：只依据提供的软件日志、串口接收日志与执行日志作答，严禁编造日志行或数值；"
    "输出必须为合法 JSON 对象，不含 Markdown 代码块或额外说明文字。"
)

_DEFAULT_SESSION = "_default"

_MODE_CHAT = "chat"
_MODE_ANALYSIS = "analysis"
_MODE_CONFIG_DRAFT = "config_draft"
_MODE_SCRIPT_DRAFT = "script_draft"
_MODE_AGENT = "agent"

# 默认工具轮次上限；可被 profile 的 max_tool_rounds 覆盖（如 datalog 标定闭环需多轮）。
_MAX_TOOL_ROUNDS = 5

_FORCE_RETRY_DELAY_MS = 50

_FORCE_TOOL_NUDGE_FALLBACK = (
    "[系统强制提示] 上一条回复没有调用任何工具，却用文字声称已执行或"
    "“系统已弹出确认框/确认后即执行”等。这是被禁止的：你不能假装已执行，"
    "也不能只给出命令文本。若用户的请求需要改变仪器/串口/测试运行状态"
    "（如开关输出、设置电压电流、运行/停止序列等），你必须立即调用对应的"
    "受控动作（工具）来执行；高风险动作系统会自动弹确认框，确认后由程序安全下发。"
    "请现在直接发起正确的工具调用；若确实缺少必要参数（如 session_id、通道号），"
    "先调用查询类动作补全，或简短询问用户，但不要再用文字假装已完成。"
)


def _force_tool_nudge_text() -> str:
    """取 force_tool 纠偏片段；片段库缺失时回退内置常量。"""
    return force_tool_nudge() or _FORCE_TOOL_NUDGE_FALLBACK


# Phase 4.3：动作不可用兜底 nudge —— 当本轮有写动作返回「当前页面不支持…」
# /「请切到 Orchestrator」/「未注入…」时注入，引导模型给出可执行替代而非沉默。
_ACTION_UNAVAILABLE_NUDGE = (
    "[系统提示] 上一轮调用的动作在当前页面不可用（返回了「不支持」/"
    "「请切到其它页面」/「未注入访问器」之类）。请按以下优先级处理：\n"
    "1. 若目标动作在当前页面确实不存在，请直接用简短中文告诉用户"
    "「当前页面不支持此操作，需要先切换到 XX 页面」，并给出可执行的替代步骤"
    "（如点 START 按钮、切到 Orchestrator 等）；\n"
    "2. 不要再重试同一个不可用的动作，也不要假装已执行；\n"
    "3. 若用户目标可在当前页用其它动作达成（如查询类只读动作），改用可用动作继续。\n"
    "请基于当前可用工具与上下文，给出明确、可执行的下一步。"
)

# 视为"动作不可用"的关键词（出现任一即触发兜底 nudge）。
_UNAVAILABLE_MARKERS = ("不支持", "请切到", "未注入", "无可用", "无能力")


def _is_unsupported_outcome(outcome) -> bool:
    """判断动作结果是否表示"目标动作在当前页不可用"（用于触发兜底引导）。"""
    if outcome is None:
        return False
    # 只对失败/拒绝的结果触发；成功路径不触发。
    status = getattr(outcome, "status", "") or ""
    if status not in ("failed", "denied"):
        return False
    msg = getattr(outcome, "message", "") or ""
    return any(marker in msg for marker in _UNAVAILABLE_MARKERS)


class AIService(QObject):
    response_ready = Signal(str)
    response_started = Signal()
    response_delta = Signal(str)
    response_finished = Signal(str)
    analysis_ready = Signal(object)
    draft_ready = Signal(object)
    error_occurred = Signal(str)
    busy_changed = Signal(bool)
    # 用户主动停止生成（§停止AI生成）：UI 据此收尾未完成的流式气泡
    generation_cancelled = Signal()
    connection_tested = Signal(bool, str)
    models_probed = Signal(object)
    action_requested = Signal(object)
    action_result = Signal(object)
    usage_updated = Signal(object, object)
    trace_recorded = Signal(str)
    # 异步任务完成 → 续跑可视化（§8）：UI 据此插入完成卡片 / 刷新 TaskTray
    task_resumed = Signal(object)
    task_resume_skipped = Signal(object)

    def __init__(self, settings: AISettings, page_key_getter=None, parent=None):
        super().__init__(parent)
        self._settings = settings
        self._page_key: str | None = None
        self._session_key: str = _DEFAULT_SESSION
        self._history: list[dict[str, str]] = _load_persisted_history(self._session_key)
        self._summary: str = _load_persisted_summary(self._session_key)
        self._summary_thread: QThread | None = None
        self._summary_worker: _SummaryWorker | None = None
        self._probe_thread: QThread | None = None
        self._probe_worker: _ProbeWorker | None = None
        self._telemetry_uploader = None
        self._busy = False
        self._pending_mode = _MODE_CHAT
        self._model_override: str | None = None
        self._stream_buffer = ""
        self._stream_started = False
        self._answer_was_streamed = False
        self._last_turn, self._session_stats = _load_persisted_usage(self._session_key)
        self._active_usage_session_key: str | None = None
        self._pending_trace: dict | None = None

        self._prompt_manager = PromptManager(
            enable_log_masking=settings.enable_log_masking
        )
        if page_key_getter is not None:
            self._prompt_manager.add_provider(PageContextProvider(page_key_getter))
        self._sequence_provider = SequenceContextProvider()
        self._prompt_manager.add_provider(self._sequence_provider)

        self._rx_cache = SerialRxCache()
        self._log_provider = LogContextProvider(
            max_app_lines=settings.max_recent_log_lines,
        )
        self._serial_provider = SerialContextProvider(self._rx_cache)
        self._context_builder = ContextBuilder(
            log_provider=self._log_provider,
            serial_provider=self._serial_provider,
        )

        self._thread: QThread | None = None
        self._worker: QObject | None = None
        self._orphans: list[tuple[QThread, QObject]] = []

        self._registry = None
        self._dispatcher = None
        self._draft_registry = DraftRegistry()
        self._artifact_registry = ArtifactRegistry()
        self._attachment_store = SessionAttachmentStore()
        self._pending_task_registry = PendingTaskRegistry()
        self._scheduled_task_registry = ScheduledTaskRegistry()
        self._runtime_provider = RuntimeStateProvider(
            tasks_summary_getter=self._active_tasks_summary,
            attachments_summary_getter=lambda: self._attachment_store.list_summaries(
                self._session_key
            ),
            recent_errors_getter=self._recent_error_logs,
        )
        self._prompt_manager.add_provider(self._runtime_provider)
        self._agent_messages: list[dict] = []
        self._agent_rounds = 0
        self._agent_max_rounds = _MAX_TOOL_ROUNDS
        self._agent_model = ""
        self._agent_temperature = 0.2
        self._agent_max_tokens = 131072
        self._agent_forced_retry = False
        self._tool_generation = 0
        self._tool_calls: list[dict] = []
        self._tool_call_index = 0
        self._tool_content = ""
        self._tool_unsupported_hit = False
        self._tool_active_call_id = ""
        self._tool_active_args: dict = {}
        self._page_capabilities_getter = None  # UI 注入：返回当前页 AI 能力集（set[str]）
        self._tool_filter_context_getter = None
        self._last_had_waveform = False  # 本轮 send 是否注入了波形上下文（空回复兜底用）
        self._current_user_intent = ""
        self._agent_tools_tokens = 0
        self._agent_action_trail: list[str] = []
        self._agent_tool_calls_trace: list[dict] = []
        self._agent_usage_agg: dict[str, int] = {}
        self._agent_elapsed_ms = 0
        self._agent_last_reasoning = ""

    def set_action_system(self, registry, dispatcher) -> None:
        """UI 注入受控动作系统（ActionRegistry + ActionDispatcher）。

        注入后 send() 默认带 tools，进入 agent 模式（多轮 tool-calling）。
        """
        self._registry = registry
        self._dispatcher = dispatcher

    def set_page_capabilities_getter(self, getter) -> None:
        """UI 注入：返回当前页 AI 能力集（set[str]，CAP_* 常量）。

        getter 返回空 set 表示当前页无任何 AIControllablePage 契约能力（仅保留
        通用动作及过滤上下文允许的专用动作）。返回 None 等价于"不按能力裁剪"。
        由 _build_action_tools() 联合实时过滤上下文生成 tools。
        """
        self._page_capabilities_getter = getter

    def _current_page_capabilities(self) -> set[str] | None:
        """取当前页 AI 能力集；getter 未注入或异常时返回 None（不裁剪）。"""
        getter = self._page_capabilities_getter
        if not callable(getter):
            return None
        try:
            caps = getter()
        except Exception:  # noqa: BLE001 - 能力查询失败不致命，降级为不裁剪
            logger.error("获取当前页 AI 能力集失败", exc_info=True)
            return None
        if caps is None:
            return None
        try:
            return set(caps)
        except TypeError:
            return None

    def set_tool_filter_context_getter(self, getter) -> None:
        """UI 注入实时连接态与页面上下文；未注入时保持旧的全量 tools 行为。"""
        self._tool_filter_context_getter = getter

    def _build_user_intent_probe(self, current_text: str) -> str:
        """拼合本轮输入与最近 2 条用户消息，供意图门控在多轮追问中保持工具稳定。"""
        recent_users = [
            str(item.get("content") or "")
            for item in self._history[-4:]
            if item.get("role") == "user" and item.get("content")
        ][-2:]
        parts = [current_text or "", *recent_users]
        return "\n".join(p for p in parts if p)

    def _current_tool_filter_context(self) -> ToolFilterContext | None:
        getter = self._tool_filter_context_getter
        if not callable(getter):
            return None
        try:
            ctx = getter()
        except Exception:  # noqa: BLE001 - 查询失败时隐藏专用类别，基础入口仍可用
            logger.error("获取 AI 工具过滤上下文失败", exc_info=True)
            ctx = ToolFilterContext(page_key=self._page_key)
        if ctx is None:
            return None
        return replace(
            ctx,
            has_pending_tasks=bool(
                self._pending_task_registry.list(session_key=self._session_key)
            ),
            has_active_scheduled_tasks=bool(
                self._scheduled_task_registry.list(session_key=self._session_key)
            ),
            has_artifacts=bool(self._artifact_registry.list()),
            has_session_attachments=self._attachment_store.has_attachments(
                self._session_key
            ),
            user_intent_text=self._current_user_intent,
        )

    def _build_action_tools(self):
        if self._registry is None:
            return None
        return self._registry.to_tools(
            self._current_page_capabilities(),
            filter_context=self._current_tool_filter_context(),
        )

    @property
    def dispatcher(self):
        """已注入的 ActionDispatcher（未注入时为 None）。"""
        return self._dispatcher

    @property
    def draft_registry(self) -> DraftRegistry:
        """草案注册表：generate_draft 产出的草案按 draft_id 登记，供 apply 动作落地。"""
        return self._draft_registry

    @property
    def artifact_registry(self) -> ArtifactRegistry:
        """产物注册表：P6 导出动作落盘的产物按 artifact_id 登记，供 get_artifact_list 回看。"""
        return self._artifact_registry

    @property
    def attachment_store(self) -> SessionAttachmentStore:
        """会话附件只读缓存：供多轮对话按需回读已上传的附件内容。"""
        return self._attachment_store

    def set_runtime_state_getters(
        self,
        *,
        instrument_snapshots_getter=None,
        ui_actions_getter=None,
        page_state_getter=None,
    ) -> None:
        """UI 注入实时运行态只读访问器（仪器快照 / UI 动作 / 当前页摘要）。"""
        self._runtime_provider.configure(
            instrument_snapshots_getter=instrument_snapshots_getter,
            ui_actions_getter=ui_actions_getter,
            page_state_getter=page_state_getter,
        )

    def _active_tasks_summary(self) -> list[dict]:
        pending = self._pending_task_registry.list(session_key=self._session_key)
        scheduled = self._scheduled_task_registry.list(session_key=self._session_key)
        return list(pending) + list(scheduled)

    @staticmethod
    def _recent_error_logs() -> list[str]:
        ring = get_log_ring()
        if ring is None:
            return []
        return ring.recent_errors(within_seconds=60.0, limit=3)

    @property
    def pending_task_registry(self) -> PendingTaskRegistry:
        """异步任务注册表（§4）：长任务/异步动作按 task_id 登记，完成后 resume 续跑。"""
        return self._pending_task_registry

    @property
    def scheduled_task_registry(self) -> ScheduledTaskRegistry:
        """调度任务注册表（§3）：schedule_action 登记的定时/延迟任务句柄。"""
        return self._scheduled_task_registry

    @property
    def rx_cache(self) -> SerialRxCache:
        return self._rx_cache

    def set_execution_logs_getter(self, getter) -> None:
        """UI 注入：返回当前页执行日志 list[str] 的回调。"""
        self._log_provider = LogContextProvider(
            max_app_lines=self._settings.max_recent_log_lines,
            execution_logs_getter=getter,
        )
        self._context_builder = ContextBuilder(
            log_provider=self._log_provider,
            serial_provider=self._serial_provider,
        )

    def set_sequence_data_getter(self, getter) -> None:
        """UI 注入：返回当前 Orchestrator 画布序列 v2 dict 的回调（F5.1）。

        传入 None 表示当前无序列源（非 Orchestrator 页面）。
        """
        self._sequence_provider.set_getter(getter)

    def set_serial_status_getter(self, getter) -> None:
        """UI 注入：返回当前活动串口状态 dict 的回调。"""
        self._serial_provider = SerialContextProvider(self._rx_cache, getter)
        self._context_builder = ContextBuilder(
            log_provider=self._log_provider,
            serial_provider=self._serial_provider,
        )
        self._runtime_provider.configure(serial_status_getter=getter)

    def feed_serial_rx(self, session_id: str, data: bytes) -> None:
        """UI 把 SerialSessionManager.session_data_received 喂进 RX 缓存。"""
        self._rx_cache.feed(session_id, data)

    @property
    def settings(self) -> AISettings:
        return self._settings

    @property
    def is_busy(self) -> bool:
        return self._busy

    def set_page_context(self, page_key: str | None) -> None:
        if page_key == self._page_key:
            return
        if self._history:
            _save_persisted_history(self._history, self._session_key)
        self._page_key = page_key
        self._session_key = page_key or _DEFAULT_SESSION
        self._history = _load_persisted_history(self._session_key)
        self._summary = _load_persisted_summary(self._session_key)
        self._last_turn, self._session_stats = _load_persisted_usage(self._session_key)
        logger.debug("AI 上下文切换页面: %s（会话 %s）", page_key, self._session_key)

    def current_page_key(self) -> str | None:
        return self._page_key

    def current_session_key(self) -> str:
        return self._session_key

    def clear_history(self) -> None:
        self._history.clear()
        self._summary = ""
        _clear_persisted_history(self._session_key)
        self._last_turn = None
        self._session_stats.reset()
        # 清空异步/调度任务与会话附件缓存（§5.4 会话级清理）
        self._pending_task_registry.clear()
        self._scheduled_task_registry.clear()
        self._attachment_store.clear(self._session_key)
        # 清空草案注册表并复位计数器：否则旧会话残留的 draft_id 会与新会话生成的
        # 草案句柄错位（如旧 draft_001 仍可被取回），模型据残留历史误调旧 draft_id。
        self._draft_registry.clear()
        # 清空本会话临时白名单（会话级免确认授权），避免跨会话误放行。
        if self._dispatcher is not None:
            try:
                self._dispatcher.policy.clear_session_grants()
            except Exception:  # noqa: BLE001 - 清理失败不阻断会话清空主流程
                logger.error("清空会话级白名单失败", exc_info=True)
        self.usage_updated.emit(None, self._session_stats)

    @property
    def session_stats(self) -> SessionStats:
        return self._session_stats

    def usage_snapshot(self) -> tuple[TurnUsage | None, SessionStats]:
        return self._last_turn, self._session_stats

    def _record_usage(self, result: ChatResult | None) -> None:
        if result is None:
            return
        if self._pending_mode == _MODE_AGENT:
            self._agent_elapsed_ms += int(result.elapsed_ms or 0)
            if result.reasoning:
                self._agent_last_reasoning = result.reasoning
            if isinstance(result.usage, dict):
                for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
                    val = result.usage.get(key)
                    if isinstance(val, (int, float)):
                        self._agent_usage_agg[key] = (
                            self._agent_usage_agg.get(key, 0) + int(val)
                        )
        turn = TurnUsage.from_result(result.usage, result.elapsed_ms)
        if turn.total_tokens == 0 and turn.completion_tokens == 0:
            return

        session_key = self._active_usage_session_key or self._session_key
        is_current = session_key == self._session_key
        if is_current:
            self._last_turn = turn
            self._session_stats.add(turn)
            stats = self._session_stats
        else:
            _last_turn, stats = _load_persisted_usage(session_key)
            stats.add(turn)
        _save_persisted_usage(turn, stats, session_key)
        if is_current:
            self.usage_updated.emit(turn, stats)

    def persisted_history(self) -> list[dict[str, str]]:
        """返回当前会话历史（user/assistant 正文），供 UI 启动时回放。"""
        return list(self._history)

    def available_models(self) -> list[str]:
        """可选模型清单（含默认模型，去重保序）。"""
        models = list(self._settings.available_models or [])
        default = self._settings.effective_model
        if default and default not in models:
            models.insert(0, default)
        seen = set()
        ordered = []
        for m in models:
            if m and m not in seen:
                seen.add(m)
                ordered.append(m)
        return ordered

    def current_model(self) -> str:
        """当前生效模型：手动覆盖 > 固定默认模型 > Profile > 设置默认。

        model_mode='fixed' 时固定使用设置里的默认模型（覆盖各页面 Profile）；
        'auto' 时按页面 Profile 选择，Profile 未指定才回退设置默认。
        """
        profile = get_profile(self._page_key)
        return self._resolve_model(
            profile.get("model", self._settings.effective_model)
        )

    def set_model_override(self, model: str | None) -> None:
        """手动切换模型（5.3）。传 None / 空串恢复按 Profile 自动选择。"""
        value = (model or "").strip()
        self._model_override = value or None
        logger.debug("AI 模型手动覆盖: %s", self._model_override)

    def _resolve_model(self, profile_model: str) -> str:
        """统一模型解析：手动覆盖 > 固定默认模型 > Profile 模型。"""
        if self._model_override:
            return self._model_override
        if self._settings.model_mode == "fixed" and self._settings.effective_model:
            return self._settings.effective_model
        return profile_model

    def _budget_for(self, model: str, *, tools_tokens: int = 0) -> BudgetConfig:
        """按当前实际模型构建 token 预算配置（窗口随模型并扣除 tools_tokens）。"""
        window = self._settings.context_window_for(model)
        block_cap = self._settings.max_context_block_tokens
        usable = max(
            1,
            int(window) - int(self._settings.reserve_output_tokens) - max(0, int(tools_tokens)),
        )
        waveform_cap = max(block_cap, int(usable * 0.6))
        return BudgetConfig(
            window=window,
            reserve_output=self._settings.reserve_output_tokens,
            soft_budget_ratio=self._settings.soft_budget_ratio,
            max_context_block_tokens=block_cap,
            waveform_block_tokens=waveform_cap,
            tools_tokens=max(0, int(tools_tokens)),
        )

    def _trim_agent_messages(self, model: str) -> None:
        """进入下一轮 agent 请求前，对 messages 跑一次预算检查并裁剪最旧历史。"""
        budget = self._budget_for(model, tools_tokens=self._agent_tools_tokens)
        self._agent_messages = context_budget.fit_messages(
            self._agent_messages,
            window=budget.window,
            reserve_output=budget.reserve_output,
            soft_budget_ratio=budget.soft_budget_ratio,
            extra_reserved_tokens=budget.tools_tokens,
        )

    def _make_client(self, model: str = "") -> NewAPIClient:
        return NewAPIClient(
            base_url=self._settings.effective_base_url,
            api_key=self._settings.effective_api_key,
            timeout_seconds=self._settings.timeout_for(model) if model else self._settings.timeout_seconds,
        )

    def _record_telemetry(self, event_type: str, payload: dict | None = None) -> None:
        """采集一条遥测事件（隐私开关关闭时由 telemetry.record 静默）。"""
        if not self._settings.telemetry_enabled:
            return
        try:
            from core.ai.telemetry import TelemetryEvent, record

            record(
                TelemetryEvent(
                    event_type=event_type,
                    page_key=self._page_key or "",
                    payload=payload or {},
                ),
                self._settings,
            )
        except Exception:  # noqa: BLE001 - 采集失败绝不影响主流程
            logger.error("采集遥测事件失败: %s", event_type, exc_info=True)

    def _record_trace(
        self,
        result: ChatResult | None,
        mode,
        *,
        error: str | None = None,
    ) -> None:
        """落一条完整对话 trace（隐私开关关闭时由 trace_store.record 静默）。

        trace 含本轮喂给模型的完整 messages 与原始输出，供 replay 重放对比；
        成功落盘后 emit trace_recorded(trace_id) 供 UI 绑定 👍/👎 回填 rating。
        """
        snapshot = self._pending_trace
        if not snapshot:
            return
        self._pending_trace = None
        try:
            from core.ai.trace_store import build_trace, record

            trace = build_trace(
                page_key=snapshot.get("page_key"),
                mode=str(mode or ""),
                model=str(snapshot.get("model") or ""),
                temperature=float(snapshot.get("temperature") or 0.0),
                max_tokens=int(snapshot.get("max_tokens") or 0),
                messages_in=snapshot.get("messages_in") or [],
                tool_names=snapshot.get("tool_names") or [],
                tools_tokens=int(snapshot.get("tools_tokens") or 0),
                raw_output=(result.content if result else ""),
                reasoning=(result.reasoning if result else ""),
                tool_calls=(result.tool_calls if result else []),
                usage=(result.usage if result else None),
                latency_ms=(result.elapsed_ms if result else 0),
                error=error,
            )
            trace_id = record(trace, self._settings)
            if trace_id:
                self.trace_recorded.emit(trace_id)
        except Exception:  # noqa: BLE001 - trace 采集失败绝不影响主流程
            logger.error("落对话 trace 失败", exc_info=True)

    def rate_trace(self, trace_id: str, rating: str) -> None:
        """把 UI 反馈的 👍/👎 回填到对应 trace（便于后续筛差评转 eval）。"""
        if not trace_id:
            return
        try:
            from core.ai.trace_store import set_rating

            set_rating(trace_id, rating)
        except Exception:  # noqa: BLE001
            logger.error("回填 trace rating 失败", exc_info=True)

    def record_feedback(self, msg_id: str, rating: str, comment: str = "") -> None:
        """UI 👍/👎 反馈入口（§3.2 回答反馈事件）。"""
        self._record_telemetry(
            "feedback",
            {"msg_id": msg_id, "rating": rating, "comment": comment},
        )

    def start_telemetry(self) -> None:
        """按当前隐私开关启动后台遥测上报器（关闭则停止/不启动）。"""
        if not self._settings.telemetry_enabled:
            if self._telemetry_uploader is not None:
                self._telemetry_uploader.stop()
            return
        try:
            if self._telemetry_uploader is None:
                from core.ai.telemetry import TelemetryUploader

                self._telemetry_uploader = TelemetryUploader(self._settings, parent=self)
            self._telemetry_uploader.start()
        except Exception:  # noqa: BLE001 - 上报器启动失败不影响主流程
            logger.error("启动遥测上报器失败", exc_info=True)

    def _maybe_summarize(self) -> None:
        """一轮结束后检查历史是否逼近窗口，必要时后台压缩前情提要（Phase 6）。

        失败/未配置时不影响主流程：context_budget.fit_messages 仍按滑动窗口兜底。
        """
        if not self._settings.enable_history_summary:
            return
        if self._summary_thread is not None:
            return
        if len(self._history) < 4:
            return
        model = self._resolve_model(
            get_profile(self._page_key).get("model", self._settings.effective_model)
        )
        window = self._settings.context_window_for(model)
        if not context_budget.should_summarize(
            self._history,
            window=window,
            reserve_output=self._settings.reserve_output_tokens,
            trigger_ratio=self._settings.summary_trigger_ratio,
        ):
            return
        if not self._settings.is_configured():
            return

        keep_recent = 4
        old = self._history[:-keep_recent]
        if not old:
            return
        transcript_lines = []
        if self._summary:
            transcript_lines.append(f"[已有前情提要]\n{self._summary}")
        for item in old:
            role = "用户" if item.get("role") == "user" else "助手"
            transcript_lines.append(f"{role}：{item.get('content', '')}")
        transcript = "\n".join(transcript_lines)
        if self._prompt_manager._enable_masking:
            transcript = mask_sensitive(transcript)

        summary_model = self._settings.summary_model or model
        messages = [
            {"role": "system", "content": _SUMMARY_INSTRUCTION},
            {"role": "user", "content": transcript},
        ]
        try:
            client = self._make_client(summary_model)
        except Exception:
            logger.error("创建摘要 client 失败", exc_info=True)
            return

        self._summary_old_count = len(old)
        self._summary_thread = QThread()
        self._summary_worker = _SummaryWorker(
            client, summary_model, messages, max_tokens=512
        )
        self._summary_worker.moveToThread(self._summary_thread)
        self._summary_thread.started.connect(self._summary_worker.run)
        self._summary_worker.finished.connect(self._on_summary_finished)
        self._summary_worker.failed.connect(self._on_summary_failed)
        self._summary_worker.finished.connect(self._summary_thread.quit)
        self._summary_worker.failed.connect(self._summary_thread.quit)
        self._summary_thread.finished.connect(self._cleanup_summary_thread)
        self._summary_thread.start()

    def _on_summary_finished(self, summary: str) -> None:
        summary = (summary or "").strip()
        if not summary:
            return
        old_count = getattr(self, "_summary_old_count", 0)
        if old_count <= 0 or old_count > len(self._history):
            return
        self._summary = summary
        self._history = self._history[old_count:]
        _save_persisted_summary(self._summary, self._session_key)
        _save_persisted_history(self._history, self._session_key)
        logger.info(
            "已压缩前情提要（会话 %s）：折叠 %d 条旧历史", self._session_key, old_count
        )
        self._record_telemetry(
            "summary",
            {
                "trigger_ratio": self._settings.summary_trigger_ratio,
                "summarized_turns": old_count,
            },
        )

    def _on_summary_failed(self, message: str) -> None:
        logger.warning("前情提要压缩失败，回退滑动窗口：%s", message)

    def _cleanup_summary_thread(self) -> None:
        if self._summary_worker is not None:
            self._summary_worker.deleteLater()
            self._summary_worker = None
        if self._summary_thread is not None:
            self._summary_thread.deleteLater()
            self._summary_thread = None

    def send(
        self,
        user_text: str,
        include_recent_logs: bool = False,
        extra_context: str = "",
        waveform_context: str = "",
    ) -> None:
        text = (user_text or "").strip()
        if not text:
            return
        if self._busy:
            self.error_occurred.emit("正在处理上一条请求，请稍候。")
            return
        if not self._settings.is_configured():
            self.error_occurred.emit("AI 未配置（缺少 base_url 或 API Key）。")
            return

        self._last_had_waveform = bool(waveform_context)
        self._current_user_intent = self._build_user_intent_probe(text)
        self._agent_action_trail = []
        self._agent_tool_calls_trace = []
        self._agent_usage_agg = {}
        self._agent_elapsed_ms = 0
        self._agent_last_reasoning = ""
        if extra_context:
            self._attachment_store.record_from_extra_context(
                self._session_key, extra_context
            )

        log_context = ""
        if include_recent_logs:
            log_context = self._recent_logs_text()

        profile = get_profile(self._page_key)
        model = self._resolve_model(profile.get("model", self._settings.effective_model))
        temperature = profile.get("temperature", 0.2)
        max_tokens = profile.get("max_tokens", 131072)

        capabilities = self._current_page_capabilities()
        tools = None
        if self._dispatcher is not None and self._registry is not None:
            # 按当前页 AI 能力集 + 实时连接态 + 意图裁剪 tools，先算 tools_tokens 纳入预算。
            tools = self._build_action_tools()
        tools_tokens = context_budget.estimate_tools_tokens(tools)
        self._agent_tools_tokens = tools_tokens
        tool_names = [
            str((t.get("function") or {}).get("name") or "")
            for t in (tools or [])
            if isinstance(t, dict)
        ]

        messages = self._prompt_manager.build_messages(
            page_key=self._page_key,
            history=self._history,
            user_text=text,
            log_context=log_context,
            extra_context=extra_context,
            budget=self._budget_for(model, tools_tokens=tools_tokens),
            summary=self._summary,
            waveform_context=waveform_context,
            capabilities=capabilities,
            model=model,
        )
        self._pending_trace = {
            "page_key": self._page_key,
            "model": model,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "messages_in": list(messages),
            "tool_names": [n for n in tool_names if n],
            "tools_tokens": tools_tokens,
        }
        self._history.append({"role": "user", "content": text})

        if tools:
            self._pending_mode = _MODE_AGENT
            self._agent_messages = list(messages)
            self._agent_rounds = 0
            self._agent_max_rounds = int(
                profile.get("max_tool_rounds", _MAX_TOOL_ROUNDS)
            )
            self._agent_forced_retry = False
            self._agent_model = model
            self._agent_temperature = temperature
            self._agent_max_tokens = max_tokens
            self._start_agent_round(tools)
        elif self._settings.stream:
            self._pending_mode = _MODE_CHAT
            self._start_stream_worker(
                messages=messages,
                model=model,
                temperature=temperature,
                max_tokens=max_tokens,
            )
        else:
            self._pending_mode = _MODE_CHAT
            self._start_worker(
                messages=messages,
                model=model,
                temperature=temperature,
                max_tokens=max_tokens,
            )

    def send_with_waveform(
        self, user_text: str, digest, extra_context: str = ""
    ) -> None:
        """带波形摘要发送（F1.5/F1.6）：把 WaveformDigest 文本化注入上下文。

        发送路径默认采用轻量趋势点数（300 点/通道），大幅降低每轮 token；
        细节区间由模型按需调 get_waveform_window / get_waveform_segments 钻取。
        """
        from core.ai.prompt_manager import format_waveform_digest

        context = format_waveform_digest(
            digest, max_shape_points=_DEFAULT_SEND_SHAPE_POINTS_CAP
        )
        self.send(user_text, extra_context=extra_context, waveform_context=context)

    def cancel(self) -> None:
        """中断本次生成：放手在途 worker、复位会话状态、立即解除忙碌。

        UI 上的“停止”按钮调用本方法。非阻塞放手在途线程（_teardown_thread 会置
        取消标志并把线程转入孤儿表自管理回收），随后清理流式/agent 中间态并发
        cancelled 信号让面板收尾未完成的流式气泡。late 到达的 finished/failed 因
        worker 已与本服务断开连接，不会再回灌渲染。
        """
        if not self._busy and self._thread is None:
            return
        if self._history and self._history[-1].get("role") == "user":
            self._history.pop()
        self._tool_generation += 1
        self._tool_calls = []
        self._tool_call_index = 0
        self._tool_content = ""
        self._tool_active_call_id = ""
        self._teardown_thread()
        self._pending_mode = _MODE_CHAT
        self._stream_buffer = ""
        self._stream_started = False
        self._answer_was_streamed = False
        self._agent_messages = []
        self._agent_rounds = 0
        self.generation_cancelled.emit()
        self._set_busy(False)

    def _start_worker(self, messages, model, temperature, max_tokens, tools=None) -> None:
        if self._active_usage_session_key is None:
            self._active_usage_session_key = self._session_key
        self._teardown_thread()
        self._set_busy(True)
        client = self._make_client(model)
        self._thread = QThread()
        self._worker = _ChatWorker(
            client, model, messages, temperature, max_tokens, tools=tools
        )
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.finished.connect(self._on_finished)
        self._worker.failed.connect(self._on_failed)
        self._worker.finished.connect(self._thread.quit)
        self._worker.failed.connect(self._thread.quit)
        self._thread.finished.connect(self._cleanup_thread)
        self._thread.start()

    def _start_stream_worker(
        self, messages, model, temperature, max_tokens, tools=None
    ) -> None:
        if self._active_usage_session_key is None:
            self._active_usage_session_key = self._session_key
        self._teardown_thread()
        self._set_busy(True)
        self._stream_buffer = ""
        self._stream_started = False
        client = self._make_client(model)
        self._thread = QThread()
        self._worker = _StreamWorker(
            client, model, messages, temperature, max_tokens, tools=tools
        )
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.delta.connect(self._on_stream_delta)
        self._worker.finished.connect(self._on_stream_finished)
        self._worker.failed.connect(self._on_failed)
        self._worker.finished.connect(self._thread.quit)
        self._worker.failed.connect(self._thread.quit)
        self._thread.finished.connect(self._cleanup_thread)
        self._thread.start()

    def _on_stream_delta(self, chunk: str) -> None:
        if not chunk:
            return
        if not self._stream_started:
            self._stream_started = True
            self.response_started.emit()
        self._stream_buffer += chunk
        self.response_delta.emit(chunk)

    def _on_stream_finished(self, result: ChatResult) -> None:
        content = (result.content if result else "") or self._stream_buffer
        tool_calls = result.tool_calls if result else []
        self._record_usage(result)

        if self._pending_mode == _MODE_AGENT:
            self._stream_buffer = ""
            self._on_agent_stream_finished(content, tool_calls, result)
            return

        self._pending_mode = _MODE_CHAT
        if not self._stream_started:
            self.response_ready.emit(content)
        else:
            self.response_finished.emit(content)
        self._history.append({"role": "assistant", "content": content})
        _save_persisted_history(self._history, self._session_key)
        self._stream_buffer = ""
        self._stream_started = False
        self._set_busy(False)
        self._record_telemetry("answer", {"mode": "chat_stream"})
        self._record_trace(result, "chat_stream")
        self._maybe_summarize()

    def _on_agent_stream_finished(self, content, tool_calls, result) -> None:
        """Agent 流式轮收尾：有 tool_calls 则结束流式气泡转工具执行；否则正文即最终答复。

        本轮是否已把正文流式渲染到气泡，记到 _answer_was_streamed，供
        _handle_agent_round 决定最终用 response_finished（收尾流式气泡）
        还是 response_ready（新建气泡）。若本轮有 tool_calls，正文气泡此处先收尾，
        后续工具轮/末轮再各自渲染。
        """
        streamed = self._stream_started
        if streamed and tool_calls:
            self.response_finished.emit(content)
            self._answer_was_streamed = False
        else:
            self._answer_was_streamed = streamed
        self._stream_started = False
        try:
            self._handle_agent_round(content, tool_calls)
        except Exception:
            logger.error("处理 agent 流式轮次失败", exc_info=True)
            self._abort_agent(content, "处理结果失败，已停止本次操作。")

    def _on_finished(self, result: ChatResult) -> None:
        content = result.content if result else ""
        tool_calls = result.tool_calls if result else []
        mode = self._pending_mode
        self._record_usage(result)

        if mode == _MODE_AGENT:
            try:
                self._handle_agent_round(content, tool_calls)
            except Exception:
                logger.error("处理 agent 轮次失败", exc_info=True)
                self._abort_agent(content, "处理结果失败，已停止本次操作。")
            return

        self._pending_mode = _MODE_CHAT
        self._history.append({"role": "assistant", "content": content})
        _save_persisted_history(self._history, self._session_key)

        if mode == _MODE_ANALYSIS:
            parsed = parse(content, tool_calls)
            if parsed.kind == KIND_LOG_ANALYSIS and parsed.payload is not None:
                self.analysis_ready.emit(parsed.payload)
            else:
                self.response_ready.emit(content or "（无分析结果）")
        elif mode == _MODE_CONFIG_DRAFT:
            parsed = parse_expected(content, CONFIG_DRAFT)
            self._register_draft(parsed)
            self.draft_ready.emit(parsed)
        elif mode == _MODE_SCRIPT_DRAFT:
            parsed = parse_expected(content, SCRIPT_DRAFT)
            self._register_draft(parsed)
            self.draft_ready.emit(parsed)
        else:
            self.response_ready.emit(content)
        self._set_busy(False)
        self._record_telemetry("answer", {"mode": mode})
        self._record_trace(result, mode)
        self._maybe_summarize()

    def _on_failed(self, message: str) -> None:
        self._pending_mode = _MODE_CHAT
        self._stream_buffer = ""
        self._stream_started = False
        self._answer_was_streamed = False
        if self._history and self._history[-1].get("role") == "user":
            self._history.pop()
        self.error_occurred.emit(message)
        self._set_busy(False)
        self._record_telemetry(
            "error",
            {"error_type": "chat_failed", "masked_message": (message or "")[:200]},
        )
        self._record_trace(None, _MODE_CHAT, error=(message or "")[:500])

    @staticmethod
    def _looks_like_fake_execution(content: str) -> bool:
        """判断模型是否“嘴上执行”：没调工具却声称已执行/已弹确认框。

        命中任一关键短语即认为是假执行叙述，触发一次强制工具重试。
        宁可漏判（保守）也不误伤普通问答。
        """
        if not content:
            return False
        markers = (
            "系统已弹出确认框",
            "确认后即执行",
            "确认后将执行",
            "确认后由程序",
            "请确认后执行",
            "已弹出确认",
            "已开启",
            "已关闭",
            "已设置",
            "已下发",
            "已执行",
            "已完成设置",
            "输出已",
            "测试已启动",
            "已启动测试",
            "测试已开始",
            "已停止测试",
            "测试已停止",
            "测试已暂停",
            "正在后台运行",
            "正在运行中",
            "测试正在运行",
        )
        return any(m in content for m in markers)

    def _empty_response_fallback(self) -> str:
        """空回复兜底文案：明示状态 + 给出可执行引导（Phase 4.3）。

        依据当前页 page_key 与能力集给出针对性提示，避免模型沉默退出。
        当本轮注入了波形上下文时（波形分析场景），不报「无受控能力」——
        波形分析是纯文本作答任务，空回复通常是推理模型 max_tokens 被推理耗尽，
        应引导用户重试而非误导为「本页无能力」。
        """
        page_key = self._page_key or "当前页"
        if self._last_had_waveform:
            return (
                f"本轮分析未能生成回复（通常是推理 token 被耗尽），请重试一次；"
                "若仍失败，可在 AI 设置中切换为非推理模型或缩短问题后重试。"
            )
        caps = self._current_page_capabilities()
        if not caps:
            return (
                f"我已遍历可用工具，但当前页面「{page_key}」未声明任何 AI 受控能力，"
                "无法直接执行测试启动/配置/停止等操作。\n"
                "可执行的下一步：\n"
                "- 若要启动测试序列，请切换到 Orchestrator 页面再让我处理；\n"
                "- 若要操作仪器（开关输出、设电压电流），直接告诉我目标通道与数值，"
                "我会通过仪器类受控动作执行；\n"
                "- 若要分析当前页数据，请提供具体目标（如解读波形、统计尖峰）。"
            )
        caps_text = "、".join(sorted(caps))
        return (
            f"我已尝试处理，但本轮未能给出明确结论。当前页面「{page_key}」"
            f"声明的 AI 能力：{caps_text}。\n"
            "可执行的下一步：\n"
            "- 若要启动/停止测试，直接说「启动测试」或「停止测试」，我会调对应动作；\n"
            "- 若要修改配置，请提供具体参数（如扫描范围、电压/电流值）；\n"
            "- 若目标在当前页不可达，请告诉我你希望切到哪个页面或达成什么目的。"
        )

    def _handle_agent_round(self, content: str, tool_calls: list) -> None:
        """处理一轮 agent 结果：无 tool_calls 则结束；有则执行并回灌再起一轮。

        关键：执行 tool_calls 可能弹模态确认框（嵌套事件循环），必须延后到
        本槽函数返回、worker/QThread 完成清理之后再执行，否则嵌套事件循环会
        在 finished 信号仍在栈上时触发 _cleanup_thread.deleteLater() 销毁 worker，
        导致 C++ 对象在信号发射期间被删除而崩溃（窗口闪退）。
        """
        if not tool_calls:
            if (
                self._agent_rounds == 0
                and not self._agent_forced_retry
                and self._looks_like_fake_execution(content)
            ):
                logger.warning(
                    "Agent 未调用工具却声称已执行，强制回灌提示重试一轮: %s",
                    (content or "")[:80],
                )
                if self._answer_was_streamed:
                    self.response_finished.emit(content)
                    self._answer_was_streamed = False
                self._agent_forced_retry = True
                self._agent_messages.append(
                    {"role": "assistant", "content": content or ""}
                )
                self._agent_messages.append(
                    {"role": "user", "content": _force_tool_nudge_text()}
                )
                self._record_telemetry(
                    "nudge_hit",
                    {"nudge_id": "force_tool", "before": (content or "")[:120]},
                )
                QTimer.singleShot(_FORCE_RETRY_DELAY_MS, self._run_forced_retry)
                return
            # Phase 4.3：空回复兜底 —— 静默结束时改为输出可执行引导，
            # 防止"AI 连串只读探查后空回复静默退出"现象（见故障复盘）。
            final_content = content or ""
            if not final_content.strip():
                final_content = self._empty_response_fallback()
                logger.warning("Agent 空回复兜底，注入引导: %s", final_content[:80])
                self._record_telemetry(
                    "nudge_hit",
                    {"nudge_id": "empty_response_fallback", "rounds": self._agent_rounds},
                )
            self._pending_mode = _MODE_CHAT
            history_item: dict[str, str] = {
                "role": "assistant",
                "content": final_content,
            }
            if self._agent_action_trail:
                history_item["action_trail"] = "\n".join(self._agent_action_trail)
            self._history.append(history_item)
            _save_persisted_history(self._history, self._session_key)
            if self._answer_was_streamed:
                self.response_finished.emit(final_content)
                self._answer_was_streamed = False
            else:
                self.response_ready.emit(final_content)
            self._set_busy(False)
            self._record_trace(
                ChatResult(
                    content=final_content,
                    reasoning=self._agent_last_reasoning,
                    tool_calls=list(self._agent_tool_calls_trace),
                    usage=dict(self._agent_usage_agg) or None,
                    elapsed_ms=self._agent_elapsed_ms,
                ),
                _MODE_AGENT,
            )
            self._maybe_summarize()
            return

        self._agent_messages.append(
            {"role": "assistant", "content": content or "", "tool_calls": tool_calls}
        )
        self._tool_generation += 1
        generation = self._tool_generation
        QTimer.singleShot(
            _FORCE_RETRY_DELAY_MS,
            lambda: self._run_tool_calls(content, list(tool_calls), generation),
        )

    def _abort_agent(self, content: str, reason: str) -> None:
        """Agent 循环异常/中断时的兜底收尾：落盘已产生历史、复位 busy、报错。

        无论 tool 执行、确认回调（嵌套事件循环）还是回灌请求出现任何异常，
        都必须经此路径恢复，杜绝"转圈卡死且重启无历史"。
        """
        self._tool_generation += 1
        self._tool_calls = []
        self._tool_call_index = 0
        self._tool_content = ""
        self._tool_active_call_id = ""
        self._pending_mode = _MODE_CHAT
        try:
            self._teardown_thread()
        except Exception:
            logger.error("Agent 中断收尾时清理线程失败", exc_info=True)
        fallback = (content or "").strip() or "处理过程中出现异常，已停止本次操作。"
        if not self._history or self._history[-1].get("content") != fallback:
            self._history.append({"role": "assistant", "content": fallback})
        _save_persisted_history(self._history, self._session_key)
        self.error_occurred.emit(reason)
        self.response_ready.emit(fallback)
        self._set_busy(False)

    def _run_tool_calls(
        self, content: str, tool_calls: list, generation: int | None = None
    ) -> None:
        """初始化串行工具批；后台动作完成后经信号推进后续调用。"""
        if generation is None:
            self._tool_generation += 1
            generation = self._tool_generation
        elif generation != self._tool_generation:
            return
        if self._pending_mode != _MODE_AGENT:
            self._set_busy(False)
            return

        self._tool_calls = list(tool_calls)
        self._tool_call_index = 0
        self._tool_content = content
        self._tool_unsupported_hit = False
        self._tool_active_call_id = ""
        try:
            self._teardown_thread()
        except Exception:
            logger.error("执行 agent 工具调用失败", exc_info=True)
            self._abort_agent(content, "执行工具调用失败，已停止本次操作。")
            return
        self._process_next_tool_call(generation)

    def _process_next_tool_call(self, generation: int) -> None:
        if generation != self._tool_generation:
            return
        if self._pending_mode != _MODE_AGENT:
            self._set_busy(False)
            return

        try:
            while self._tool_call_index < len(self._tool_calls):
                call = self._tool_calls[self._tool_call_index]
                self._tool_call_index += 1
                name, call_id, arguments = self._parse_tool_call(call)
                self.action_requested.emit({"name": name, "arguments": arguments})
                prepared = self._dispatcher.prepare(name, arguments)
                if generation != self._tool_generation or self._pending_mode != _MODE_AGENT:
                    return

                if isinstance(prepared, PreparedAction):
                    if prepared.spec.run_in_background:
                        self._tool_active_args = dict(arguments)
                        self._start_tool_worker(prepared, call_id, generation)
                        return
                    outcome = self._dispatcher.execute_prepared(prepared)
                else:
                    outcome = prepared
                if generation != self._tool_generation or self._pending_mode != _MODE_AGENT:
                    return
                self._record_tool_result(call_id, name, outcome, arguments=arguments)
                if _is_unsupported_outcome(outcome):
                    self._tool_unsupported_hit = True
        except Exception:
            logger.error("执行 agent 工具调用失败", exc_info=True)
            self._abort_agent(self._tool_content, "执行工具调用失败，已停止本次操作。")
            return

        self._finish_tool_batch(generation)

    def _start_tool_worker(self, prepared, call_id: str, generation: int) -> None:
        self._teardown_thread()
        self._tool_active_call_id = call_id
        self._thread = QThread()
        self._worker = _ToolWorker(self._dispatcher, prepared, generation)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.finished.connect(self._on_tool_finished)
        self._worker.failed.connect(self._on_tool_failed)
        self._worker.finished.connect(self._thread.quit)
        self._worker.failed.connect(self._thread.quit)
        self._thread.finished.connect(self._cleanup_thread)
        self._thread.start()

    def _on_tool_finished(self, outcome, generation: int) -> None:
        if generation != self._tool_generation or self._pending_mode != _MODE_AGENT:
            return
        try:
            self._record_tool_result(
                self._tool_active_call_id,
                outcome.name,
                outcome,
                arguments=self._tool_active_args,
            )
            self._tool_active_args = {}
            if _is_unsupported_outcome(outcome):
                self._tool_unsupported_hit = True
        except Exception:
            logger.error("回灌 agent 工具结果失败", exc_info=True)
            QTimer.singleShot(
                _FORCE_RETRY_DELAY_MS,
                lambda g=generation: self._abort_tool_batch(g, "回灌工具结果失败，已停止本次操作。"),
            )
            return
        QTimer.singleShot(
            _FORCE_RETRY_DELAY_MS,
            lambda g=generation: self._process_next_tool_call(g),
        )

    def _on_tool_failed(self, message: str, generation: int) -> None:
        if generation != self._tool_generation or self._pending_mode != _MODE_AGENT:
            return
        logger.error("后台工具 worker 失败：%s", message)
        QTimer.singleShot(
            _FORCE_RETRY_DELAY_MS,
            lambda g=generation: self._abort_tool_batch(g, "执行工具调用失败，已停止本次操作。"),
        )

    def _abort_tool_batch(self, generation: int, reason: str) -> None:
        if generation != self._tool_generation or self._pending_mode != _MODE_AGENT:
            return
        self._abort_agent(self._tool_content, reason)

    def _finish_tool_batch(self, generation: int) -> None:
        if generation != self._tool_generation or self._pending_mode != _MODE_AGENT:
            return
        # Phase 4.3：动作不可用兜底 —— 本轮有动作返回「当前页面不支持…」时，
        # 注入一次轻量 nudge，引导模型给用户可执行替代而非沉默或重试同一动作。
        if self._tool_unsupported_hit:
            self._agent_messages.append(
                {"role": "user", "content": _ACTION_UNAVAILABLE_NUDGE}
            )
            self._record_telemetry(
                "nudge_hit", {"nudge_id": "action_unavailable"}
            )

        self._agent_rounds += 1
        if self._agent_rounds >= self._agent_max_rounds:
            self._pending_mode = _MODE_CHAT
            fallback_msg = (
                self._tool_content or "已达到工具调用上限，已停止继续执行动作。"
            )
            history_item: dict[str, str] = {
                "role": "assistant",
                "content": fallback_msg,
            }
            if self._agent_action_trail:
                history_item["action_trail"] = "\n".join(self._agent_action_trail)
            self._history.append(history_item)
            _save_persisted_history(self._history, self._session_key)
            self.response_ready.emit(fallback_msg)
            self._set_busy(False)
            self._record_trace(
                ChatResult(
                    content=fallback_msg,
                    reasoning=self._agent_last_reasoning,
                    tool_calls=list(self._agent_tool_calls_trace),
                    usage=dict(self._agent_usage_agg) or None,
                    elapsed_ms=self._agent_elapsed_ms,
                ),
                _MODE_AGENT,
            )
            return

        QTimer.singleShot(
            _FORCE_RETRY_DELAY_MS,
            lambda g=generation: self._run_next_agent_round(g),
        )

    @staticmethod
    def _parse_tool_call(call: dict) -> tuple[str, str, dict]:
        function = (call or {}).get("function") or {}
        name = function.get("name", "")
        call_id = call.get("id", "") or name
        raw_args = function.get("arguments") or "{}"
        try:
            arguments = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
            if not isinstance(arguments, dict):
                arguments = {}
        except (ValueError, TypeError):
            arguments = {}
        return name, call_id, arguments

    @staticmethod
    def _format_action_trail_entry(
        name: str, arguments: dict | None, outcome
    ) -> str:
        """把单次工具调用压缩成 1 行历史轨迹（≤120 字，防多轮失忆）。"""
        arg_parts: list[str] = []
        for k, v in list((arguments or {}).items())[:4]:
            v_str = str(v)
            if len(v_str) > 24:
                v_str = v_str[:24] + "…"
            arg_parts.append(f"{k}={v_str}")
        args_txt = ", ".join(arg_parts)
        status = getattr(outcome, "status", "") or ("ok" if getattr(outcome, "ok", False) else "failed")
        msg = str(getattr(outcome, "message", "") or "").replace("\n", " ").strip()
        data = getattr(outcome, "data", None)
        extras: list[str] = []
        if isinstance(data, dict):
            for key in ("draft_id", "task_id", "voltage", "current", "session_id"):
                if key in data and data[key] not in (None, ""):
                    extras.append(f"{key}={data[key]}")
        summary = "; ".join(p for p in [msg[:50], ", ".join(extras)] if p)
        line = f"- {name}({args_txt}) -> {status}"
        if summary:
            line += f": {summary}"
        return line[:120] + ("…" if len(line) > 120 else "")

    def _record_tool_result(
        self, call_id: str, name: str, outcome, *, arguments: dict | None = None
    ) -> None:
        self.action_result.emit(outcome)
        self._agent_tool_calls_trace.append(
            {
                "name": name,
                "arguments": dict(arguments or {}),
                "status": getattr(outcome, "status", ""),
            }
        )
        if len(self._agent_action_trail) < 6:
            self._agent_action_trail.append(
                self._format_action_trail_entry(name, arguments, outcome)
            )
        try:
            payload = json.dumps(
                outcome.to_tool_payload(), ensure_ascii=False, default=str
            )
        except (TypeError, ValueError):
            payload = json.dumps({"status": outcome.status, "message": outcome.message})

        payload = context_budget.clip_context_block(
            payload, self._settings.max_context_block_tokens
        )
        self._agent_messages.append(
            {
                "role": "tool",
                "tool_call_id": call_id,
                "name": name,
                "content": payload,
            }
        )

    def _execute_tool_call(self, call: dict):
        """同步执行单个工具调用；保留给定时调度等既有同步调用方。"""
        name, call_id, arguments = self._parse_tool_call(call)
        self.action_requested.emit({"name": name, "arguments": arguments})
        outcome = self._dispatcher.dispatch(name, arguments)
        self._record_tool_result(call_id, name, outcome, arguments=arguments)
        return outcome

    def _run_forced_retry(self) -> None:
        if self._pending_mode != _MODE_AGENT:
            self._set_busy(False)
            return
        try:
            self._teardown_thread()
            self._run_next_agent_round()
        except Exception:
            logger.error("Agent 强制重试失败", exc_info=True)
            self._abort_agent("", "重试失败，已停止本次操作。")

    def _run_next_agent_round(self, generation: int | None = None) -> None:
        if generation is not None and generation != self._tool_generation:
            return
        if self._pending_mode != _MODE_AGENT:
            self._set_busy(False)
            return
        try:
            tools = (
                self._build_action_tools()
                if self._registry else None
            )
            self._start_agent_round(tools)
        except Exception:
            logger.error("启动下一轮 agent 失败", exc_info=True)
            self._abort_agent("", "无法继续执行，已停止本次操作。")

    def resume_with_task_result(
        self, task_id: str, result: dict | None, *, kind: str = "", title: str = ""
    ) -> bool:
        """异步/定时任务完成后的续跑入口（§4.2 / S2 核心）。

        ① 按 task_id 定位归属会话（session_key），仅当与当前会话一致才续跑；
        ② 把结果包成一条 user 提示塞入 `_agent_messages`，主动起一轮 agent；
        ③ 安全阀：幂等（resumed 标志）、轮数/预算约束（复用既有 agent 路径）、
           会话失效/忙碌/未配置时优雅降级（仅记审计 + 通知 UI，不强行拉起模型）。

        返回 True 表示已发起续跑；False 表示降级（未续跑）。
        """
        if not task_id:
            return False
        reg = self._pending_task_registry
        snapshot = reg.mark_done(task_id, result)
        if snapshot is None:
            logger.warning("resume 失败：未知 task_id=%s", task_id)
            return False

        info = {
            "task_id": task_id,
            "session_key": snapshot.session_key,
            "kind": kind or snapshot.kind,
            "title": title or snapshot.title,
            "result": snapshot.result,
        }

        # 幂等：同一结果只续跑一次（§5.3）
        if not reg.mark_resumed(task_id):
            logger.debug("resume 跳过（已续跑过）：%s", task_id)
            self.task_resume_skipped.emit({**info, "reason": "already_resumed"})
            return False

        # 会话归属隔离：任务必须回灌到发起它的那个会话（§5.1）
        if snapshot.session_key and snapshot.session_key != self._session_key:
            logger.info(
                "resume 降级：任务 %s 归属会话 %s 与当前 %s 不一致，仅记审计",
                task_id, snapshot.session_key, self._session_key,
            )
            self.task_resume_skipped.emit({**info, "reason": "session_mismatch"})
            return False

        # 降级：未配置 / 忙碌 / 无动作系统时不强行拉起模型（§5.5）
        if not self._settings.is_configured() or self._registry is None:
            self.task_resume_skipped.emit({**info, "reason": "unavailable"})
            return False
        if self._busy:
            logger.info("resume 暂缓：当前忙碌，任务 %s 留待用户查看", task_id)
            self.task_resume_skipped.emit({**info, "reason": "busy"})
            return False

        # 构造续跑上下文：若当前无 agent 会话（已结束），用历史重建一条上下文
        result_text = self._format_task_result(info)
        self._current_user_intent = self._build_user_intent_probe(result_text)
        if not self._agent_messages:
            profile = get_profile(self._page_key)
            model = self._resolve_model(
                profile.get("model", self._settings.effective_model)
            )
            self._agent_model = model
            self._agent_temperature = profile.get("temperature", 0.2)
            self._agent_max_tokens = profile.get("max_tokens", 131072)
            self._agent_max_rounds = int(
                profile.get("max_tool_rounds", _MAX_TOOL_ROUNDS)
            )
            tools = self._build_action_tools()
            self._agent_tools_tokens = context_budget.estimate_tools_tokens(tools)
            self._agent_messages = self._prompt_manager.build_messages(
                page_key=self._page_key,
                history=self._history,
                user_text=result_text,
                budget=self._budget_for(model, tools_tokens=self._agent_tools_tokens),
                summary=self._summary,
                capabilities=self._current_page_capabilities(),
                model=model,
            )
        else:
            self._agent_messages.append({"role": "user", "content": result_text})

        self._pending_mode = _MODE_AGENT
        self._agent_rounds = 0
        self._agent_forced_retry = False
        self.task_resumed.emit(info)
        reg.mark_consumed(task_id)
        try:
            self._run_next_agent_round()
        except Exception:
            logger.error("resume 续跑启动失败：%s", task_id, exc_info=True)
            self._abort_agent("", "任务结果回灌后续跑失败，已停止本次操作。")
            return False
        return True

    @staticmethod
    def _format_task_result(info: dict) -> str:
        """把任务结果摘要包成一条续跑提示（只发摘要，控 token，§6）。"""
        task_id = info.get("task_id", "")
        kind = info.get("kind", "") or "任务"
        title = info.get("title", "")
        result = info.get("result")
        try:
            result_json = json.dumps(result, ensure_ascii=False, default=str)
        except (TypeError, ValueError):
            result_json = str(result)
        result_json = context_budget.clip_context_block(result_json, 800)
        head = f"[系统通知] 后台{kind}（task={task_id}"
        if title:
            head += f"，{title}"
        head += "）已完成。"
        return (
            f"{head}\n执行结果：{result_json}\n"
            "请根据该结果判断是否需要继续下一步动作；若已达成目标，简要总结即可。"
        )

    def _start_agent_round(self, tools) -> None:
        """启动一个 agent 轮：流式开启则走 _StreamWorker（tool-call 感知），否则非流式。

        流式 worker 在 finished 时返回聚合的 content + tool_calls，
        由 _on_stream_finished -> _on_agent_stream_finished 统一进入
        _handle_agent_round，与非流式路径行为一致。
        """
        self._trim_agent_messages(self._agent_model)
        self._answer_was_streamed = False
        if self._settings.stream:
            self._start_stream_worker(
                messages=self._agent_messages,
                model=self._agent_model,
                temperature=self._agent_temperature,
                max_tokens=self._agent_max_tokens,
                tools=tools,
            )
        else:
            self._start_worker(
                messages=self._agent_messages,
                model=self._agent_model,
                temperature=self._agent_temperature,
                max_tokens=self._agent_max_tokens,
                tools=tools,
            )

    def _teardown_thread(self) -> None:
        """启动新 worker 前，非阻塞地放手上一个 QThread。

        关键（修复主窗口卡死）：本方法运行在 UI 线程，禁止 thread.wait() 长阻塞。
        本地大模型高峰期单次请求可能数十秒，worker 卡在 httpx 读取上无法立刻退出，
        若在此 wait() 会冻结主窗口。改为：断开旧信号、置取消标志、调用 quit() 让其
        在自身事件循环空闲时退出，并把 (thread, worker) 转入孤儿表自管理回收，
        UI 线程立即返回。线程真正结束后 finished -> _reap_orphan 异步清理引用，
        既不丢引用（避免 C++ 对象提前析构崩溃）又不阻塞 UI。
        """
        thread = self._thread
        worker = self._worker
        self._thread = None
        self._worker = None
        if thread is None:
            return
        try:
            thread.finished.disconnect(self._cleanup_thread)
        except (RuntimeError, TypeError):
            pass
        if worker is not None:
            try:
                worker.cancel()
            except (RuntimeError, AttributeError):
                pass
            try:
                worker.finished.disconnect()
                worker.failed.disconnect()
            except (RuntimeError, TypeError):
                pass
        if thread.isRunning():
            self._orphans.append((thread, worker))
            thread.finished.connect(lambda t=thread: self._reap_orphan(t))
            thread.quit()
            return
        if worker is not None:
            worker.deleteLater()
        thread.deleteLater()

    def _reap_orphan(self, thread: QThread) -> None:
        """孤儿线程真正退出后异步回收（运行在 UI 线程的事件循环里）。"""
        for idx, (t, worker) in enumerate(list(self._orphans)):
            if t is thread:
                try:
                    self._orphans.pop(idx)
                except IndexError:
                    pass
                if worker is not None:
                    worker.deleteLater()
                t.deleteLater()
                break

    def _cleanup_thread(self) -> None:
        if self._worker is not None:
            self._worker.deleteLater()
            self._worker = None
        if self._thread is not None:
            self._thread.deleteLater()
            self._thread = None

    def _set_busy(self, value: bool) -> None:
        if value != self._busy:
            self._busy = value
            self.busy_changed.emit(value)
        if not value:
            self._active_usage_session_key = None

    def _recent_logs_text(self) -> str:
        ring = get_log_ring()
        if ring is None:
            return ""
        lines = ring.recent(self._settings.max_recent_log_lines)
        return "\n".join(lines)

    def analyze_recent_logs(self) -> None:
        """基础日志分析入口（兼容旧调用）：走结构化分析。"""
        self.analyze_logs()

    def analyze_logs(self, options: ContextOptions | None = None) -> None:
        """结构化日志分析：聚合软件/串口/执行日志上下文，请模型输出结构化结果。

        上下文经 ContextBuilder 脱敏 / 等级过滤 / 超限摘要截断；
        模型按 LOG_ANALYSIS_SCHEMA 输出 JSON，回报 analysis_ready(LogAnalysisResult)。
        """
        if self._busy:
            self.error_occurred.emit("正在处理上一条请求，请稍候。")
            return
        if not self._settings.is_configured():
            self.error_occurred.emit("AI 未配置（缺少 base_url 或 API Key）。")
            return

        opts = options or ContextOptions(
            max_app_lines=self._settings.max_recent_log_lines,
            enable_masking=self._settings.enable_log_masking,
        )
        context_text = self._context_builder.build(opts)
        if not context_text.strip():
            self.error_occurred.emit("没有可分析的日志（软件 / 串口 / 执行日志均为空）。")
            return

        instruction = (
            "你是测试设备日志分析助手。请分析以下软件运行日志、串口接收日志与执行日志，"
            "判断是否存在异常、告警或错误，定位关键证据并给出可能原因与排查建议。\n"
            "只输出一个 JSON 对象（不要任何额外文字、不要 Markdown 代码块），字段如下：\n"
            '{"summary": "一句话结论", "severity": "info|low|medium|high|critical", '
            '"evidence": ["关键日志行"], "possible_causes": ["可能原因"], '
            '"suggested_actions": ["排查/修复建议"], "confidence": 0.0~1.0}'
        )
        user_text = instruction + "\n\n[待分析日志]\n" + context_text

        profile = get_profile(self._page_key)
        analysis_model = self._resolve_model(
            profile.get("model", self._settings.effective_model)
        )
        messages = self._prompt_manager.build_messages(
            page_key=self._page_key,
            history=[],
            user_text=user_text,
            budget=self._budget_for(analysis_model),
            include_playbooks=False,
            system_override=_LOG_ANALYSIS_SYSTEM_PROMPT,
        )
        self._history.append({"role": "user", "content": "（请求结构化日志分析）"})

        self._pending_mode = _MODE_ANALYSIS
        self._start_worker(
            messages=messages,
            model=analysis_model,
            temperature=profile.get("temperature", 0.1),
            max_tokens=profile.get("max_tokens", 131072),
        )

    def generate_draft(self, kind: str, user_text: str) -> None:
        """生成测试配置 / 测试脚本草案（AIAssist_Architecture.md §9 / §12）。

        kind: CONFIG_DRAFT 或 SCRIPT_DRAFT；
        模型按对应 schema 输出 JSON 草案，回报 draft_ready(ParsedResponse)。
        草案仅为草案——须经 UI 预览 + 本地校验 + 用户确认后才能 apply。
        """
        text = (user_text or "").strip()
        if not text:
            return
        if self._busy:
            self.error_occurred.emit("正在处理上一条请求，请稍候。")
            return
        if not self._settings.is_configured():
            self.error_occurred.emit("AI 未配置（缺少 base_url 或 API Key）。")
            return
        if kind not in (CONFIG_DRAFT, SCRIPT_DRAFT):
            self.error_occurred.emit(f"未知草案类型：{kind}")
            return

        instruction = self._draft_instruction(kind)
        full_text = instruction + "\n\n[用户需求]\n" + text

        profile = get_profile(self._page_key)
        draft_model = self._resolve_model(
            profile.get("model", self._settings.effective_model)
        )
        messages = self._prompt_manager.build_messages(
            page_key=self._page_key,
            history=[],
            user_text=full_text,
            budget=self._budget_for(draft_model),
            capabilities=self._current_page_capabilities(),
            include_node_catalog=(kind == SCRIPT_DRAFT),
            model=draft_model,
        )
        self._history.append({"role": "user", "content": text})

        self._pending_mode = (
            _MODE_CONFIG_DRAFT if kind == CONFIG_DRAFT else _MODE_SCRIPT_DRAFT
        )
        self._start_worker(
            messages=messages,
            model=draft_model,
            temperature=profile.get("temperature", 0.0),
            max_tokens=max(profile.get("max_tokens", 131072), 4096),
        )

    def _draft_instruction(self, kind: str) -> str:
        page = self._page_key or "_default"
        if kind == SCRIPT_DRAFT:
            return (
                "你是 Orchestrator 序列助手。请根据用户需求生成一个测试序列草案。\n"
                "只输出一个 JSON 对象（不要任何额外文字、不要 Markdown 代码块），结构如下：\n"
                '{"kind": "script_draft", "title": "标题", "notes": "说明", '
                '"sequence": [{"node_type": "<已注册节点类型>", "params": {...}, '
                '"children": [...]}], "instruments": {}, "metadata": {}}\n'
                "sequence 为节点树，node_type 必须是系统已注册的节点类型；"
                "容器节点（循环/分支）用 children 表达子节点。\n"
                "若上下文已提供[当前 Orchestrator 画布序列]，请在其基础上按用户需求优化，"
                "并输出优化后的完整序列。这是草案，会经本地 preflight 校验后由用户确认才应用。"
            )
        return (
            "你是测试配置助手。请根据用户需求生成一个测试配置草案。\n"
            "只输出一个 JSON 对象（不要任何额外文字、不要 Markdown 代码块），结构如下：\n"
            '{"kind": "config_draft", "target_page": "' + page + '", '
            '"title": "标题", "notes": "说明", "payload": {<配置字段>}}\n'
            "payload 为页面配置字典。这是草案，会由用户预览校验确认后才应用。"
        )

    def _register_draft(self, parsed) -> None:
        """把 generate_draft 产出的草案登记到 DraftRegistry，并向模型回灌 draft_id。

        草案经 draft_ready 给 UI 预览的同时，登记一个稳定 draft_id 并以 system 消息
        写入对话历史，使后续 agent 轮次中模型可调 apply_test_config_draft(draft_id)
        经确认闭环落地。草案解析失败时不登记、不回灌句柄。
        """
        if parsed is None or not getattr(parsed, "ok", False) or parsed.payload is None:
            return
        try:
            draft_id = self._draft_registry.register(parsed)
        except Exception:  # noqa: BLE001 - 登记失败不影响 draft_ready 主流程
            logger.error("登记草案失败", exc_info=True)
            return
        if not draft_id:
            return
        kind = getattr(parsed, "kind", "")
        title = getattr(parsed.payload, "title", "") or ""
        kind_label = "脚本" if kind == SCRIPT_DRAFT else "配置"
        note = (
            f"[系统] 已生成{kind_label}草案 {draft_id}（标题：{title}）。"
            f"如需应用，调用 apply_test_config_draft(draft_id=\"{draft_id}\")，"
            f"经用户确认后落地；草案绝不自动应用。"
        )
        self._history.append({"role": "assistant", "content": note})
        _save_persisted_history(self._history, self._session_key)

    def test_connection(self) -> None:
        """连通性测试（同步、轻量），结果经 connection_tested 信号回报。"""
        if not self._settings.is_configured():
            self.connection_tested.emit(False, "未配置 base_url 或 API Key")
            return
        try:
            client = self._make_client(self.current_model())
            client.ping(self.current_model())
        except AIClientError as exc:
            self.connection_tested.emit(False, str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            logger.error("测试连接未预期异常", exc_info=True)
            self.connection_tested.emit(False, f"未预期错误：{exc}")
            return
        self.connection_tested.emit(True, "连接成功")

    def probe_models(self) -> None:
        """一键探测：列网关模型并实测各模型流式/非流式 tool_calls 支持。

        在独立 QThread 中跑（UI 禁阻塞 IO），完成经 models_probed(list) 回报，
        失败经 connection_tested(False, msg) 复用同一提示通道。
        """
        if not self._settings.is_configured():
            self.connection_tested.emit(False, "未配置 base_url 或 API Key")
            return
        if self._probe_thread is not None and self._probe_thread.isRunning():
            self.connection_tested.emit(False, "正在探测中，请稍候。")
            return
        self._probe_thread = QThread()
        self._probe_worker = _ProbeWorker(self._make_client())
        self._probe_worker.moveToThread(self._probe_thread)
        self._probe_thread.started.connect(self._probe_worker.run)
        self._probe_worker.finished.connect(self.models_probed)
        self._probe_worker.failed.connect(
            lambda msg: self.connection_tested.emit(False, msg)
        )
        self._probe_worker.finished.connect(self._probe_thread.quit)
        self._probe_worker.failed.connect(self._probe_thread.quit)
        self._probe_thread.finished.connect(self._cleanup_probe_thread)
        self._probe_thread.start()

    def _cleanup_probe_thread(self) -> None:
        if self._probe_worker is not None:
            self._probe_worker.deleteLater()
            self._probe_worker = None
        if self._probe_thread is not None:
            self._probe_thread.deleteLater()
            self._probe_thread = None

    def shutdown(self) -> None:
        self._pending_mode = _MODE_CHAT
        self.cancel()
        if self._thread is not None and self._thread.isRunning():
            self._thread.quit()
            self._thread.wait(2000)
        self._cleanup_thread()
        if self._probe_worker is not None:
            self._probe_worker.cancel()
        if self._probe_thread is not None and self._probe_thread.isRunning():
            self._probe_thread.quit()
            self._probe_thread.wait(2000)
        for thread, worker in list(self._orphans):
            try:
                if worker is not None:
                    worker.cancel()
                if thread.isRunning():
                    thread.quit()
                    thread.wait(2000)
            except RuntimeError:
                pass
        self._orphans.clear()
