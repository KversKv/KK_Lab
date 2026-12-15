#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Single LDO Module Test 子页面（独立 items 注册表 + Runner）。"""
from __future__ import annotations

from core.module_test.single_ldo.items import SINGLE_LDO_ITEMS
from core.module_test.single_ldo.single_ldo_runner import SingleLDOTestRunner
from ui.pages.module_test._base_subpage import ModuleTestSubPageBase


class SingleLDOTestUI(ModuleTestSubPageBase):
    """Single LDO 模块测试页（page_key=module_test_single_ldo）。"""

    DISPLAY_NAME = "Single LDO"
    MODULE_TYPE = "single_ldo"
    PAGE_KEY = "module_test_single_ldo"
    ITEMS_REGISTRY = SINGLE_LDO_ITEMS
    RUNNER_CLS = SingleLDOTestRunner
    IIC_ENABLED = False
    STANDALONE_ITEMS = (
        "single_ldo_psrr", "single_ldo_protection", "single_ldo_dropout",
        "single_ldo_current_limit",
    )
