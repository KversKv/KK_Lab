"""PageContextProvider：把"当前在哪个页面"翻译成简短上下文文本。

仅依赖一个轻量回调 page_key_getter（由 UI 层注入，读 MainWindow.current_instrument_ui
及导航子键），本类不直接 import ui，保持 core 不反向依赖 ui。
"""
from __future__ import annotations

from typing import Callable

from core.ai.providers.base import ContextProvider
from core.ai.profiles import get_profile

_PAGE_LABELS: dict[str, str] = {
    "power_analyser": "Power Control 通用电源控制",
    "datalog": "Datalog 数据记录",
    "oscilloscope": "示波器",
    "thermal_chamber": "VT6002 温箱",
    "pmu_test": "PMU 测试",
    "pmu_dcdc_efficiency": "PMU DCDC 效率测试",
    "pmu_output_voltage": "PMU 输出电压线性度测试",
    "pmu_is_gain": "PMU IS Gain 测试",
    "pmu_oscp": "PMU OSCP 保护点测试",
    "pmu_psrr": "PMU PSRR 扫频测试",
    "pmu_gpadc": "PMU GPADC 测试",
    "pmu_ft_calib": "PMU FT 校准检查",
    "charger_test": "充电测试",
    "charger_config_traverse": "Charger 配置遍历测试",
    "charger_status_register": "Charger 状态寄存器测试",
    "charger_iterm": "Charger Iterm 测试",
    "charger_regulation_voltage": "Charger 调压测试",
    "module_test": "Module 测试（LDO/DCDC）",
    "module_test_ldo": "BES LDO 模块测试",
    "module_test_dcdc": "BES DCDC 模块测试",
    "module_test_single_ldo": "Single LDO 模块测试",
    "module_test_single_dcdc": "Single DCDC 模块测试",
    "consumption_test": "功耗测试",
    "orchestrator": "Orchestrator 自定义测试",
    "vmin_hunter": "VminHunter",
    "kk_serials": "KK 串口工具",
    "i2c_control": "I2C 读写工具",
    "gpio": "BES GPIO 控制台",
    "collection": "Collection 集合页",
}


class PageContextProvider(ContextProvider):
    def __init__(self, page_key_getter: Callable[[], str | None]):
        self._getter = page_key_getter

    def name(self) -> str:
        return "page"

    def build_context(self, page_key: str | None) -> str:
        key = page_key if page_key is not None else self._getter()
        if not key:
            return ""
        label = _PAGE_LABELS.get(key, key)
        profile = get_profile(key)
        return f"当前页面：{label}（profile={profile.get('label', key)}）。"
