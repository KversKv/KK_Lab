"""Single LDO Module Test Runner（绑定独立 Single LDO items 注册表）。"""
from __future__ import annotations

from core.module_test._runner_base import ModuleTestRunner
from core.module_test.single_ldo.items import SINGLE_LDO_ITEMS


class SingleLDOTestRunner(ModuleTestRunner):
    """Single LDO 模块测试编排线程。"""

    def __init__(self, *, config, n6705c, scope=None, chamber=None, out_dir="", parent=None):
        super().__init__(
            module_type="single_ldo",
            items_registry=SINGLE_LDO_ITEMS,
            config=config,
            n6705c=n6705c,
            scope=scope,
            chamber=chamber,
            out_dir=out_dir,
            parent=parent,
        )
