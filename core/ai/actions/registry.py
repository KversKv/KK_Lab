"""ActionSpec + ActionRegistry（AIAssist_Architecture.md §8）。

ActionSpec 描述一个受控动作的元数据（名称 / 描述 / 参数 Schema / 风险等级 /
是否需确认 / 结果 Schema / 类别）。executor 不在 spec 上，由 dispatcher 按 name
路由到 handlers/*。

ActionRegistry 负责注册 / 查找 / 渲染 OpenAI tools 列表（供原生 function calling）。

本模块纯逻辑，禁 import Qt。不引入额外依赖（打包体积铁律）。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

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
    """当前连接态与页面上下文；None 不参与过滤，保持旧调用方全量行为。"""

    connected_instrument_types: set[str] = field(default_factory=set)
    page_key: str | None = None
    serial_manager_available: bool = False
    has_connected_serial_session: bool = False


_ALWAYS_AVAILABLE_TOOLS = {
    "get_instrument_status",
    "find_instrument_sessions",
    "scan_instruments",
    "connect_instrument",
    "open_page",
}
_SCOPE_INSTRUMENT_TYPES = {"scope", "oscilloscope", "dsox4034a", "mso64b"}
_CHAMBER_INSTRUMENT_TYPES = {"chamber", "thermal_chamber", "vt6002", "mt3065", "wt2040"}
_I2C_PAGE_KEYS = {"i2c_control", "gpio", "orchestrator", "collection"}
_I2C_PAGE_PREFIXES = ("pmu", "charger", "module_test", "consumption_test", "vmin")


def _context_allows(spec: ActionSpec, context: ToolFilterContext) -> bool:
    if spec.name in _ALWAYS_AVAILABLE_TOOLS:
        return True
    page_key = (context.page_key or "").strip().lower()
    if spec.category == CATEGORY_SCOPE:
        connected = {
            str(item).strip().lower() for item in context.connected_instrument_types
        }
        return page_key == "oscilloscope" or bool(connected & _SCOPE_INSTRUMENT_TYPES)
    if spec.category == CATEGORY_CHAMBER:
        connected = {
            str(item).strip().lower() for item in context.connected_instrument_types
        }
        return page_key == "thermal_chamber" or bool(
            connected & _CHAMBER_INSTRUMENT_TYPES
        )
    if spec.category == CATEGORY_SERIAL:
        return context.serial_manager_available and (
            context.has_connected_serial_session or page_key == "kk_serials"
        )
    if spec.category == CATEGORY_I2C:
        return page_key in _I2C_PAGE_KEYS or page_key.startswith(_I2C_PAGE_PREFIXES)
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
