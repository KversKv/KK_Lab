"""sequence_diff 纯逻辑单测。"""
from __future__ import annotations

from core.ai.sequence_diff import diff_sequences, format_sequence_diff


def _node(uid: str, seconds: int = 1, children: list[dict] | None = None) -> dict:
    node = {
        "node_type": "Delay",
        "uid": uid,
        "params": {"seconds": seconds},
    }
    if children is not None:
        node["children"] = children
    return node


def test_added_and_removed_nodes():
    old = [_node("keep"), _node("remove")]
    new = [_node("keep"), _node("add")]

    result = diff_sequences(old, new)

    assert [change.uid for change in result.added] == ["add"]
    assert [change.uid for change in result.removed] == ["remove"]
    assert result.unchanged_count == 1
    text = format_sequence_diff(result)
    assert "+ [ADD] Delay @ 2 (uid=add)" in text
    assert "- [DEL] Delay @ 2 (uid=remove)" in text


def test_nodes_without_uid_are_added_or_removed():
    result = diff_sequences([_node("")], [_node("")])

    assert len(result.added) == 1
    assert len(result.removed) == 1
    assert result.unchanged_count == 0


def test_parameter_modification():
    result = diff_sequences([_node("delay", seconds=1)], [_node("delay", seconds=2)])

    assert result.change_count == 1
    assert result.modified[0].details == ("seconds: 1 -> 2",)
    assert "~ [MOD] Delay @ 1 (uid=delay) | seconds: 1 -> 2" in format_sequence_diff(result)


def test_nested_container_child_modification():
    old = [{
        "node_type": "LoopRange",
        "uid": "loop",
        "params": {"start": 0, "stop": 2},
        "children": [_node("child", seconds=1)],
    }]
    new = [{
        "node_type": "LoopRange",
        "uid": "loop",
        "params": {"start": 0, "stop": 2},
        "children": [_node("child", seconds=3)],
    }]

    result = diff_sequences(old, new)

    assert result.unchanged_count == 1
    assert len(result.modified) == 1
    change = result.modified[0]
    assert change.uid == "child"
    assert change.path == (0, 0)
    assert "Delay @ 1.1" in format_sequence_diff(result)


def test_parent_and_position_changes():
    old = [_node("first"), _node("moving"), {
        "node_type": "LoopRange",
        "uid": "loop",
        "params": {},
        "children": [],
    }]
    new = [_node("moving"), _node("first"), {
        "node_type": "LoopRange",
        "uid": "loop",
        "params": {},
        "children": [],
    }]

    result = diff_sequences(old, new)

    moving = next(change for change in result.modified if change.uid == "moving")
    assert "position: 2 -> 1" in moving.details

    old_nested = [_node("moving"), {
        "node_type": "LoopRange",
        "uid": "loop",
        "params": {},
        "children": [],
    }]
    new_nested = [{
        "node_type": "LoopRange",
        "uid": "loop",
        "params": {},
        "children": [_node("moving")],
    }]
    nested_result = diff_sequences(old_nested, new_nested)
    nested_moving = next(change for change in nested_result.modified if change.uid == "moving")
    assert any(detail.startswith("parent: root -> LoopRange") for detail in nested_moving.details)


def test_empty_canvas_marks_new_sequence():
    result = diff_sequences([], [_node("parent", children=[_node("child")])])

    assert result.is_new_sequence is True
    assert len(result.added) == 2
    assert format_sequence_diff(result).startswith("New sequence: current canvas is empty; 2 nodes to add.")


def test_large_diff_is_truncated_with_remaining_count():
    old = [_node(f"node-{index}", seconds=1) for index in range(12)]
    new = [_node(f"node-{index}", seconds=2) for index in range(12)]

    text = format_sequence_diff(diff_sequences(old, new), max_lines=5)
    lines = text.splitlines()

    assert len(lines) == 6
    assert lines[-2] == "... 8 more changes"
    assert lines[-1] == "Unchanged: 0 nodes"
