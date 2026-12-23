"""ActionSpec + ActionRegistry（AIAssist_Architecture.md §8）。

ActionSpec 描述一个受控动作的元数据（名称 / 描述 / 参数 Schema / 风险等级 /
是否需确认 / 结果 Schema / 类别）。executor 不在 spec 上，由 dispatcher 按 name
路由到 handlers/*。

ActionRegistry 负责注册 / 查找 / 渲染 OpenAI tools 列表（供原生 function calling）。

本模块纯逻辑，禁 import Qt。不引入额外依赖（打包体积铁律）。
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

from core.ai import kk_lab_memory
from core.ai.page_contract import ACTION_CAPABILITY_MAP
from log_config import get_logger

logger = get_logger(__name__)

CATEGORY_QUERY = "query"
CATEGORY_UI = "ui"
CATEGORY_TEST_CONFIG = "test_config"
CATEGORY_TEST_SEQUENCE = "test_sequence"
CATEGORY_SERIAL = "serial"
CATEGORY_INSTRUMENT = "instrument"
CATEGORY_I2C = "i2c"
CATEGORY_SCOPE = "scope"
CATEGORY_CHAMBER = "chamber"
CATEGORY_SCRIPT = "script"
CATEGORY_EXPORT = "export"
CATEGORY_SCHEDULE = "schedule"


@dataclass(frozen=True)
class ToolFilterContext:
    """当前连接态、页面与意图上下文；None 不参与过滤，保持旧调用方全量行为。"""

    connected_instrument_types: set[str] = field(default_factory=set)
    page_key: str | None = None
    serial_manager_available: bool = False
    has_connected_serial_session: bool = False
    has_page_ui_actions: bool | None = None
    has_pending_tasks: bool = False
    has_active_scheduled_tasks: bool = False
    has_artifacts: bool = False
    has_session_attachments: bool = False
    include_memory_admin: bool = False
    include_schedule_tools: bool = False
    include_diagnostic_tools: bool = False
    user_intent_text: str = ""


_ALWAYS_AVAILABLE_TOOLS = {
    "get_instrument_status",
    "find_instrument_sessions",
    "scan_instruments",
    "connect_instrument",
    "open_page",
}
_POWER_INSTRUMENT_TYPES = {
    "n6705c",
    "it2705",
    "power",
    "power_supply",
    "power_analyser",
}
_SCOPE_INSTRUMENT_TYPES = {"scope", "oscilloscope", "dsox4034a", "mso64b"}
_CHAMBER_INSTRUMENT_TYPES = {"chamber", "thermal_chamber", "vt6002", "mt3065", "wt2040"}
_I2C_PAGE_KEYS = {"i2c_control", "gpio", "orchestrator", "collection"}
_I2C_PAGE_PREFIXES = ("pmu", "charger", "module_test", "consumption_test", "vmin")
_I2C_EXCLUDED_PAGE_KEYS = {"module_test_single_ldo", "module_test_single_dcdc"}

_DATALOG_ONLY_TOOLS = frozenset({
    "get_waveform_window",
    "get_waveform_segments",
    "resample_waveform_stages",
    "apply_stage_resample_params",
    "export_datalog_csv",
    "export_waveform_csv",
})
_SCOPE_EXPORT_TOOLS = frozenset({"save_scope_screenshot"})
_SERIAL_QUERY_TOOLS = frozenset({"get_serial_status", "get_recent_serial_logs"})
_ORCHESTRATOR_ONLY_QUERY_TOOLS = frozenset({"get_test_sequence_status"})
_REDUNDANT_CONTEXT_TOOLS = frozenset({"get_current_page"})
_UI_PANEL_TOGGLE_TOOLS = frozenset({"toggle_ai_panel"})
_UI_ACTION_TOOLS = frozenset({"list_ui_actions", "ui_invoke"})
_CONNECTED_INSTRUMENT_TOOLS = frozenset({
    "query_instrument",
    "disconnect_instrument",
    "disconnect_all_instruments",
    "get_instrument_capabilities",
    "get_instrument_errors",
    "ping_instrument",
})
_REDUNDANT_POWER_READ_TOOLS = frozenset({
    "measure_voltage",
    "measure_current",
    "get_channel_output_state",
    "get_channel_limits",
})
_POWER_CHANNEL_TOOLS = frozenset({
    "read_power_channel",
    "configure_power_channel",
    "set_output_off_mode",
    "set_instrument_output",
    "set_instrument_voltage",
    "set_instrument_current",
    "set_current_limit",
})
_MEMORY_ADMIN_TOOLS = frozenset({
    "index_kk_lab_memory",
    "generate_quick_action_from_test_item",
    "export_test_case_to_eval_draft",
    "delete_kk_lab_memory",
    "promote_local_kk_lab_memory",
})
_MEMORY_CORE_TOOLS = frozenset({"search_kk_lab_memory", "archive_kk_lab_memory"})
_MEMORY_LIST_TOOLS = frozenset({"list_kk_lab_memory"})
_TASK_QUERY_TOOLS = frozenset({"list_pending_tasks", "get_task_result"})
_ARTIFACT_TOOLS = frozenset({"get_artifact_list"})
_ATTACHMENT_QUERY_TOOLS = frozenset({"read_session_attachment"})
_DIAGNOSTIC_TOOLS = frozenset({
    "get_recent_audit_log",
    "get_recent_app_logs",
    "get_app_log_errors",
    "run_instrument_selftest",
})

_MEMORY_ADMIN_INTENT_RE = re.compile(
    r"(?i)(索引|删除.*记忆|删.*条目|提升.*记忆|同步到项目|promote|eval|快捷指令草稿|管理记忆|memory.*(index|delete|promote|admin))"
)
_MEMORY_GENERAL_INTENT_RE = re.compile(
    r"(?i)(记忆|配方|经验|沉淀|归档|memory|lesson|archive|recipe)"
)
_SCHEDULE_INTENT_RE = re.compile(
    r"(?i)(定时|延迟|分钟后|秒后|小时后|预约|计划任务|稍后|倒计时|schedule|timer|cancel.*task)"
)
_TASK_INTENT_RE = re.compile(
    r"(?i)(后台任务|异步任务|挂起任务|任务状态|任务结果|task_id|pending)"
)
_ARTIFACT_INTENT_RE = re.compile(
    r"(?i)(产物|导出.*列表|已导出|artifact)"
)
_DIAGNOSTIC_INTENT_RE = re.compile(
    r"(?i)(日志|报错|错误|异常|故障|告警|审计|自检|诊断|排查|崩溃|error|warn|log|audit|selftest|diag)"
)
_PANEL_TOGGLE_INTENT_RE = re.compile(
    r"(?i)(关闭.*面板|隐藏.*面板|打开.*面板|折叠.*面板|toggle.*panel)"
)


def _context_allows(spec: ActionSpec, context: ToolFilterContext) -> bool:
    name = spec.name
    if name in _ALWAYS_AVAILABLE_TOOLS:
        return True

    page_key = (context.page_key or "").strip().lower()
    connected = {
        str(item).strip().lower() for item in context.connected_instrument_types
    }
    intent = context.user_intent_text or ""

    if name in _REDUNDANT_CONTEXT_TOOLS:
        return False
    if name in _REDUNDANT_POWER_READ_TOOLS:
        return False
    if name in _DATALOG_ONLY_TOOLS:
        return page_key == "datalog"
    if name in _ORCHESTRATOR_ONLY_QUERY_TOOLS:
        return page_key == "orchestrator"
    if name in _UI_PANEL_TOGGLE_TOOLS:
        return bool(_PANEL_TOGGLE_INTENT_RE.search(intent))
    if name in _UI_ACTION_TOOLS:
        return context.has_page_ui_actions is not False

    scope_allowed = page_key == "oscilloscope" or bool(
        connected & _SCOPE_INSTRUMENT_TYPES
    )
    if spec.category == CATEGORY_SCOPE or name in _SCOPE_EXPORT_TOOLS:
        return scope_allowed

    if spec.category == CATEGORY_CHAMBER:
        return page_key == "thermal_chamber" or bool(
            connected & _CHAMBER_INSTRUMENT_TYPES
        )

    serial_allowed = context.serial_manager_available and (
        context.has_connected_serial_session or page_key == "kk_serials"
    )
    if spec.category == CATEGORY_SERIAL or name in _SERIAL_QUERY_TOOLS:
        return serial_allowed

    if spec.category == CATEGORY_I2C:
        if page_key in _I2C_EXCLUDED_PAGE_KEYS:
            return False
        return page_key in _I2C_PAGE_KEYS or page_key.startswith(_I2C_PAGE_PREFIXES)

    if name in _POWER_CHANNEL_TOOLS:
        return bool(connected & _POWER_INSTRUMENT_TYPES)
    if name in _CONNECTED_INSTRUMENT_TOOLS:
        return bool(connected)

    if name in _MEMORY_ADMIN_TOOLS:
        return context.include_memory_admin or bool(
            _MEMORY_ADMIN_INTENT_RE.search(intent)
        )
    if name in _MEMORY_LIST_TOOLS:
        return context.include_memory_admin or bool(
            _MEMORY_GENERAL_INTENT_RE.search(intent)
        )
    if name in _MEMORY_CORE_TOOLS:
        if _MEMORY_GENERAL_INTENT_RE.search(intent):
            return True
        return not page_key or kk_lab_memory.is_valid_page_key(page_key)

    if spec.category == CATEGORY_SCHEDULE:
        return (
            context.include_schedule_tools
            or context.has_active_scheduled_tasks
            or bool(_SCHEDULE_INTENT_RE.search(intent))
        )
    if name in _TASK_QUERY_TOOLS:
        return context.has_pending_tasks or bool(_TASK_INTENT_RE.search(intent))
    if name in _ARTIFACT_TOOLS:
        return context.has_artifacts or bool(_ARTIFACT_INTENT_RE.search(intent))
    if name in _ATTACHMENT_QUERY_TOOLS:
        return context.has_session_attachments
    if name in _DIAGNOSTIC_TOOLS:
        if name == "run_instrument_selftest" and not connected:
            return False
        return context.include_diagnostic_tools or bool(
            _DIAGNOSTIC_INTENT_RE.search(intent)
        )

    return True


@dataclass(frozen=True)
class ActionSpec:
    """受控动作元数据（AIAssist_Architecture.md §8）。"""

    name: str
    description: str
    parameters_schema: dict = field(default_factory=dict)
    risk_level: str = "low"
    require_confirmation: bool = False
    result_schema: dict = field(default_factory=dict)
    category: str = CATEGORY_QUERY
    run_in_background: bool = False

    def to_tool(self) -> dict[str, Any]:
        """渲染为 OpenAI tools 中的一个 function 描述。"""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters_schema
                or {"type": "object", "properties": {}},
            },
        }


class ActionRegistry:
    """动作注册表：注册 / 查找 / 渲染 tools。"""

    def __init__(self) -> None:
        self._specs: dict[str, ActionSpec] = {}

    def register(self, spec: ActionSpec) -> None:
        if spec.name in self._specs:
            logger.warning("Action 已存在，覆盖注册: %s", spec.name)
        self._specs[spec.name] = spec

    def register_many(self, specs) -> None:
        for spec in specs:
            self.register(spec)

    def get(self, name: str) -> ActionSpec | None:
        return self._specs.get(name)

    def has(self, name: str) -> bool:
        return name in self._specs

    def all_specs(self) -> list[ActionSpec]:
        return list(self._specs.values())

    def names(self) -> list[str]:
        return list(self._specs.keys())

    def to_tools(
        self,
        capabilities: set[str] | None = None,
        filter_context: ToolFilterContext | None = None,
    ) -> list[dict[str, Any]]:
        """按页面能力与实时连接上下文渲染 OpenAI tools 列表。

        两个参数均缺省时返回全量，保持旧调用方行为。capabilities 仅过滤
        ACTION_CAPABILITY_MAP 中的页级动作；filter_context 仅过滤仪器专用类别。
        """
        caps = set(capabilities) if capabilities is not None else None
        tools: list[dict[str, Any]] = []
        for spec in self._specs.values():
            if caps is not None:
                required = ACTION_CAPABILITY_MAP.get(spec.name)
                if required is not None and not any(cap in caps for cap in required):
                    continue
            if filter_context is not None and not _context_allows(spec, filter_context):
                continue
            tools.append(spec.to_tool())
        return tools
