#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Single DCDC Module Test 子页面（独立 items 注册表 + Runner）。"""
from __future__ import annotations

from core.module_test.single_dcdc.items import SINGLE_DCDC_ITEMS
from core.module_test.single_dcdc.single_dcdc_runner import SingleDCDCTestRunner
from ui.pages.module_test._base_subpage import ModuleTestSubPageBase


class SingleDCDCTestUI(ModuleTestSubPageBase):
    """Single DCDC 模块测试页（page_key=module_test_single_dcdc）。"""

    DISPLAY_NAME = "Single DCDC"
    MODULE_TYPE = "single_dcdc"
    PAGE_KEY = "module_test_single_dcdc"
    ITEMS_REGISTRY = SINGLE_DCDC_ITEMS
    RUNNER_CLS = SingleDCDCTestRunner
    IIC_ENABLED = False
    STANDALONE_ITEMS = (
        "single_dcdc_psrr", "single_dcdc_inductor_current", "single_dcdc_startup",
        "single_dcdc_protection", "single_dcdc_topology",
    )
