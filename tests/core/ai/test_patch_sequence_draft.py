# -*- coding: utf-8 -*-
"""patch_sequence_draft：uid 增量编辑、校验拒绝与草案落地闭环。"""
from __future__ import annotations

import copy
import os
import sys

import pytest

_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from core.ai.actions.builder import build_registry  # noqa: E402
from core.ai.actions.handlers.deps import ActionDeps  # noqa: E402
from core.ai.actions.handlers.test import build_handlers  # noqa: E402
from core.ai.draft_registry import DraftRegistry  # noqa: E402
from core.ai.page_contract import ACTION_CAPABILITY_MAP, CAP_APPLY_SCRIPT  # noqa: E402
from core.ai.providers.sequence_provider import SequenceContextProvider  # noqa: E402
from core.ai.schemas import SCRIPT_DRAFT  # noqa: E402
from core.ai.sequence_patch import SequencePatch, apply_patch  # noqa: E402


def _delay(uid: str, seconds=1, **extra):
    return {
        "node_type": "Delay",
        "uid": uid,
        "params": {"seconds": seconds, **extra},
    }


def _loop(uid: str, children):
    return {
        "node_type": "LoopRange",
        "uid": uid,
        "params": {"var_name": "i", "start": 0, "stop": 2, "step": 1},
        "children": children,
    }


def _base_data():
    return {
        "version": 2,
        "sequence": [
            _delay("n_first"),
            _loop("n_loop", [_delay("n_child", 2)]),
            _delay("n_last", 3),
        ],
        "instruments": {"power": {"type": "N6705C"}},
        "metadata": {"name": "base"},
    }


def _apply(base, ops):
    return apply_patch(base, SequencePatch.from_dict({"ops": ops}))


def _make_deps(base_data, script_callback=None):
    return ActionDeps(
        test_config_getter=lambda: base_data,
        draft_registry=DraftRegistry(),
        script_apply_callback=script_callback or (lambda nodes: (True, "")),
    )


def test_uid_update_params_merges_and_deletes_without_mutating_base():
    base = {"version": 2, "sequence": [_delay("n_delay", 1, obsolete="x")]}
    original = copy.deepcopy(base)

    result = _apply(
        base,
        [
            {
                "op": "update_params",
                "uid": "n_delay",
                "params": {"seconds": 2.5, "obsolete": None},
            },
            {"op": "edit", "uid": "n_delay", "params": {"seconds": 3}},
        ],
    )

    assert result.has_errors is False
    params = result.sequence_data["sequence"][0]["params"]
    assert params == {"seconds": 3}
    assert base == original


def test_uid_insert_before_after_and_into():
    result = _apply(
        _base_data(),
        [
            {
                "op": "insert_before",
                "target_uid": "n_first",
                "node": _delay("n_before"),
            },
            {
                "op": "insert_after",
                "target_uid": "n_first",
                "node": _delay("n_after"),
            },
            {
                "op": "insert_into",
                "target_uid": "n_loop",
                "index": 0,
                "node": _delay("n_inside"),
            },
            {
                "op": "insert_into",
                "target_uid": "n_loop",
                "node": _delay("n_append"),
            },
        ],
    )

    assert result.has_errors is False
    sequence = result.sequence_data["sequence"]
    assert [node["uid"] for node in sequence] == [
        "n_before",
        "n_first",
        "n_after",
        "n_loop",
        "n_last",
    ]
    assert [node["uid"] for node in sequence[3]["children"]] == [
        "n_inside",
        "n_child",
        "n_append",
    ]


def test_uid_insert_into_rejects_non_container():
    result = _apply(
        _base_data(),
        [
            {
                "op": "insert_into",
                "target_uid": "n_first",
                "node": _delay("n_new"),
            }
        ],
    )

    assert result.has_errors is True
    assert any("不是容器节点" in issue.message for issue in result.errors)


def test_uid_delete_removes_nested_node():
    result = _apply(_base_data(), [{"op": "delete", "uid": "n_child"}])

    assert result.has_errors is False
    sequence = result.sequence_data["sequence"]
    assert len(sequence) == 3
    assert sequence[1]["children"] == []


def test_uid_move_before_after_and_into_reindexes_targets():
    result = _apply(
        _base_data(),
        [
            {"op": "move", "uid": "n_last", "target_uid": "n_first", "position": "before"},
            {"op": "move", "uid": "n_first", "target_uid": "n_loop", "position": "after"},
            {
                "op": "move",
                "uid": "n_last",
                "target_uid": "n_loop",
                "position": "into",
                "index": 0,
            },
        ],
    )

    assert result.has_errors is False
    sequence = result.sequence_data["sequence"]
    assert [node["uid"] for node in sequence] == ["n_loop", "n_first"]
    assert [node["uid"] for node in sequence[0]["children"]] == ["n_last", "n_child"]


@pytest.mark.parametrize("position", ["before", "after", "into"])
def test_uid_move_rejects_target_inside_source_subtree(position):
    base = _base_data()
    original = copy.deepcopy(base)

    result = _apply(
        base,
        [
            {
                "op": "move",
                "uid": "n_loop",
                "target_uid": "n_child",
                "position": position,
            }
        ],
    )

    assert result.has_errors is True
    assert any("形成环" in issue.message for issue in result.errors)
    assert result.sequence_data == original


def test_uid_missing_duplicate_and_insert_collision_are_errors():
    missing = _apply(
        _base_data(),
        [{"op": "update_params", "uid": "n_missing", "params": {"seconds": 2}}],
    )
    assert any("不存在" in issue.message for issue in missing.errors)

    duplicate_base = {
        "version": 2,
        "sequence": [_delay("n_same"), _delay("n_same", 2)],
    }
    duplicate = _apply(
        duplicate_base,
        [{"op": "update_params", "uid": "n_same", "params": {"seconds": 3}}],
    )
    assert any("重复" in issue.message for issue in duplicate.errors)

    collision = _apply(
        _base_data(),
        [
            {
                "op": "insert_after",
                "target_uid": "n_first",
                "node": _delay("n_last"),
            }
        ],
    )
    assert any("已存在" in issue.message for issue in collision.errors)


def test_legacy_path_insert_edit_delete_remains_compatible():
    result = _apply(
        {"version": 2, "sequence": [_delay("n_a"), _delay("n_b", 2)]},
        [
            {"op": "edit", "path": [0], "params": {"seconds": 4}},
            {"op": "insert", "path": [1], "node": _delay("n_x", 3)},
            {"op": "delete", "path": [2]},
        ],
    )

    assert result.has_errors is False
    sequence = result.sequence_data["sequence"]
    assert [node["uid"] for node in sequence] == ["n_a", "n_x"]
    assert sequence[0]["params"]["seconds"] == 4


def test_patch_action_rejects_missing_uid_and_preflight_errors():
    deps = _make_deps(_base_data())
    handler = build_handlers(deps)["patch_sequence_draft"]

    missing = handler(
        {"ops": [{"op": "update_params", "uid": "n_missing", "params": {"seconds": 2}}]}
    )
    assert missing["ok"] is False
    assert any("不存在" in error for error in missing["errors"])
    assert deps.draft_registry.list() == []

    invalid = handler(
        {"ops": [{"op": "update_params", "uid": "n_first", "params": {"seconds": "abc"}}]}
    )
    assert invalid["ok"] is False
    assert invalid["errors"]
    assert deps.draft_registry.list() == []


def test_patch_action_registers_full_draft_and_applies_two_step_flow():
    base = _base_data()
    base.update({"available": True, "kind": "sequence", "step_count": 3})
    original = copy.deepcopy(base)
    applied = []

    def _apply_nodes(nodes):
        applied.append(nodes)
        return True, "脚本草案已应用到画布。"

    deps = _make_deps(base, script_callback=_apply_nodes)
    handlers = build_handlers(deps)
    result = handlers["patch_sequence_draft"](
        {
            "ops": [
                {"op": "update_params", "uid": "n_child", "params": {"seconds": 4.5}},
                {"op": "delete", "uid": "n_last"},
            ],
            "title": "局部调参",
            "notes": "仅修改 Delay 并删除末尾节点",
        }
    )

    assert result["ok"] is True
    assert result["kind"] == SCRIPT_DRAFT
    assert result["op_count"] == 2
    assert len(result["changes"]) == 2
    assert "apply_test_config_draft" in result["_message"]
    entry = deps.draft_registry.get(result["draft_id"])
    assert entry is not None
    payload = entry["payload"]
    assert len(payload.sequence) == 2
    assert payload.sequence[1]["children"][0]["params"]["seconds"] == 4.5
    assert payload.sequence[1]["children"][0]["uid"] == "n_child"
    assert payload.metadata["patch_ops"][0]["uid"] == "n_child"
    assert payload.instruments == base["instruments"]
    assert base == original

    apply_result = handlers["apply_test_config_draft"]({"draft_id": result["draft_id"]})
    assert apply_result["ok"] is True
    assert len(applied) == 1
    nodes = applied[0]
    assert len(nodes) == 2
    assert nodes[1].children[0].uid == "n_child"
    assert nodes[1].children[0].params["seconds"] == 4.5


def test_patch_action_capability_and_tool_registration():
    assert ACTION_CAPABILITY_MAP["patch_sequence_draft"] == (CAP_APPLY_SCRIPT,)
    registry = build_registry()
    spec = registry.get("patch_sequence_draft")
    assert spec.risk_level == "low"
    tools = {tool["function"]["name"] for tool in registry.to_tools({CAP_APPLY_SCRIPT})}
    assert "patch_sequence_draft" in tools


def test_sequence_provider_includes_uid_and_param_truncation_count():
    node = _delay("n_delay")
    node["params"] = {f"p{index}": index for index in range(1, 9)}
    provider = SequenceContextProvider(
        lambda: {"version": 2, "sequence": [node]}
    )

    context = provider.build_context("orchestrator")
    node_line = next(line for line in context.splitlines() if "(uid=n_delay)" in line)
    assert "p1=1" in node_line
    assert "p6=6" in node_line
    assert "... (+2 more params)" in node_line
    assert "p7=7" not in node_line
