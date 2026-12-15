"""Single DCDC Module Test Runner（绑定独立 Single DCDC items 注册表）。"""
from __future__ import annotations

from core.module_test._runner_base import ModuleTestRunner
from core.module_test.single_dcdc.items import SINGLE_DCDC_ITEMS


class SingleDCDCTestRunner(ModuleTestRunner):
    """Single DCDC 模块测试编排线程。"""

    def __init__(self, *, config, n6705c, scope=None, chamber=None, out_dir="", parent=None):
        super().__init__(
            module_type="single_dcdc",
            items_registry=SINGLE_DCDC_ITEMS,
            config=config,
            n6705c=n6705c,
            scope=scope,
            chamber=chamber,
            out_dir=out_dir,
            parent=parent,
        )
