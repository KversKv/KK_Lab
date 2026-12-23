from __future__ import annotations

from core.ai import context_budget, nudges, profiles
from core.ai.page_contract import CAP_APPLY_CONFIG
from core.ai.prompt_manager import (
    _DEFAULT_SEND_SHAPE_POINTS_CAP,
    BudgetConfig,
    PromptManager,
    format_waveform_digest,
)
from core.ai.providers.page_provider import PageContextProvider
from core.ai.providers.sequence_provider import (
    SequenceContextProvider,
    should_include_node_catalog,
)
from core.ai.providers.waveform_provider import build_digest


def test_html_comments_stripped_from_prompt_files():
    assert profiles.strip_html_comments("<!-- comment -->\nhello") == "hello"
    assert profiles.strip_html_comments("<!-- only comment -->") == ""
    project_prompt = profiles.get_project_prompt()
    assert "<!--" not in project_prompt
    assert "KK_Lab" in project_prompt
    # 随包/本机仅含注释的模板不应注入正文
    assert "<!--" not in profiles.get_user_prompt()


def test_duplicate_scpi_nudge_removed():
    assert nudges.page_nudges("power_analyser") == []
    assert nudges.force_tool_nudge()


def test_conditional_global_rules_scoped_to_capabilities_and_pages():
    pm_no_cap = PromptManager(enable_log_masking=False)
    msgs_datalog = pm_no_cap.build_messages(
        page_key="datalog",
        history=[],
        user_text="帮我看下波形均值",
        capabilities=set(),
    )
    sys_datalog = msgs_datalog[0]["content"]
    assert "[配置草案两步流]" not in sys_datalog
    assert "[配方优先]" not in sys_datalog

    msgs_pmu = pm_no_cap.build_messages(
        page_key="pmu_dcdc_efficiency",
        history=[],
        user_text="改电流范围",
        capabilities={CAP_APPLY_CONFIG},
    )
    sys_pmu = msgs_pmu[0]["content"]
    assert "[配置草案两步流]" in sys_pmu
    assert "[配方优先]" in sys_pmu


def test_on_demand_playbooks_loaded_only_when_relevant():
    pm = PromptManager(enable_log_masking=False)

    # Power Analyser: 常规设电压不注入 Arb Set 字典，提及 Arb 才注入
    pa_plain = pm.build_messages("power_analyser", [], "把 CH1 设到 3.3V")[0]["content"]
    pa_arb = pm.build_messages("power_analyser", [], "帮我配置一个 Arb Set 正弦波")[0]["content"]
    assert "[Arb Set 任意波形配置规范]" not in pa_plain
    assert "[Arb Set 任意波形配置规范]" in pa_arb

    # Datalog: 常规波形解读不注入 Stage Resample 三阶段 SOP，提及重采样才注入
    dl_plain = pm.build_messages("datalog", [], "分析一下最大电流峰值")[0]["content"]
    dl_resample = pm.build_messages("datalog", [], "帮我做 Stage Resample 阶段标定")[0]["content"]
    assert "[Stage Resample 三阶段闭环规范]" not in dl_plain
    assert "[Stage Resample 三阶段闭环规范]" in dl_resample

    # Single LDO: 简单改参不注入长 Datasheet 规划手册，附带 Spec/附件时注入
    ldo_plain = pm.build_messages("module_test_single_ldo", [], "把负载步进改成 50mA")[0]["content"]
    ldo_spec = pm.build_messages(
        "module_test_single_ldo",
        [],
        "请分析附件",
        extra_context="[Attachment: dut.pdf]\nVIN 3.0~5.5V VOUT 1.8V Imax 500mA",
    )[0]["content"]
    assert "item_catalog" in ldo_plain
    assert "完整方案按四节输出" not in ldo_plain
    assert "完整方案按四节输出" in ldo_spec


def test_orchestrator_node_catalog_gated_and_canvas_placed_in_user_message():
    canvas = {
        "version": 2,
        "sequence": [{"uid": "n1", "node_type": "Delay", "params": {"seconds": 1}}],
    }
    assert not should_include_node_catalog("启动测试序列", canvas)
    assert should_include_node_catalog("在末尾添加一个 Delay 节点", canvas)
    assert should_include_node_catalog("帮我看一下", {"version": 2, "sequence": []})

    pm = PromptManager(enable_log_masking=False)
    pm.add_provider(PageContextProvider(lambda: "orchestrator"))
    pm.add_provider(SequenceContextProvider(lambda: canvas))

    run_msgs = pm.build_messages("orchestrator", [], "启动测试")
    assert "[可用节点类型目录（生成序列草案时" not in run_msgs[0]["content"]
    assert "[当前 Orchestrator 画布序列" not in run_msgs[0]["content"]
    assert "[当前 Orchestrator 画布序列" in run_msgs[-1]["content"]

    edit_msgs = pm.build_messages("orchestrator", [], "新增一个电压循环节点")
    assert "[可用节点类型目录（生成序列草案时" in edit_msgs[0]["content"]
    assert "[当前 Orchestrator 画布序列" in edit_msgs[-1]["content"]


def test_extra_context_kept_out_of_system_prefix_for_cache_stability():
    pm = PromptManager(enable_log_masking=False)
    m1 = pm.build_messages("pmu_dcdc_efficiency", [], "问题 1")
    m2 = pm.build_messages(
        "pmu_dcdc_efficiency",
        [],
        "问题 2",
        extra_context="[Attachment: spec.txt]\ncontent",
    )
    assert m1[0]["content"] == m2[0]["content"]
    assert "[Attachment: spec.txt]" in m2[-1]["content"]


def test_fit_messages_accounts_for_tools_tokens():
    tools = [
        {
            "type": "function",
            "function": {
                "name": f"tool_{i}",
                "description": "测试工具描述" * 20,
                "parameters": {"type": "object", "properties": {}},
            },
        }
        for i in range(10)
    ]
    tools_tok = context_budget.estimate_tools_tokens(tools)
    assert tools_tok > 200

    msgs = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "旧问题 " * 80},
        {"role": "assistant", "content": "旧回答 " * 80},
        {"role": "user", "content": "最新问题"},
    ]
    kept_without_tools = context_budget.fit_messages(
        msgs, window=2000, reserve_output=100, soft_budget_ratio=1.0, extra_reserved_tokens=0
    )
    kept_with_tools = context_budget.fit_messages(
        msgs,
        window=2000,
        reserve_output=100,
        soft_budget_ratio=1.0,
        extra_reserved_tokens=1750,
    )
    assert len(kept_without_tools) == len(msgs)
    assert len(kept_with_tools) < len(msgs)
    assert kept_with_tools[0]["role"] == "system"
    assert kept_with_tools[-1]["content"] == "最新问题"


def test_lean_waveform_digest_cap():
    n = 2000
    data = {"CH1 I": {"time": [i * 1e-3 for i in range(n)], "values": [1.0] * n}}
    digest = build_digest(data)
    digest.downsampled["CH1 I"] = {
        "time": data["CH1 I"]["time"],
        "values": data["CH1 I"]["values"],
    }
    lean = format_waveform_digest(digest, max_shape_points=_DEFAULT_SEND_SHAPE_POINTS_CAP)
    shape = next(ln for ln in lean.splitlines() if ln.startswith("- CH1 I:"))
    assert shape.count("(") <= _DEFAULT_SEND_SHAPE_POINTS_CAP
    assert f"≤{_DEFAULT_SEND_SHAPE_POINTS_CAP} 点" in lean


def test_system_override_skips_heavy_page_profile():
    pm = PromptManager(enable_log_masking=False)
    pm.add_provider(PageContextProvider(lambda: "module_test_single_ldo"))
    msgs = pm.build_messages(
        "module_test_single_ldo",
        [],
        "分析日志",
        include_playbooks=False,
        system_override="日志分析专用系统提示。",
    )
    assert "日志分析专用系统提示。" in msgs[0]["content"]
    assert "Single LDO" in msgs[0]["content"]
    assert "item_catalog" not in msgs[0]["content"]
