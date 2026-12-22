"""Orchestrator 序列精确差异计算与确认预览格式化（纯逻辑，禁 import Qt）。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class SequenceNodeChange:
    """单个节点差异；path 为顶层从 0 开始的索引链。"""

    kind: str
    node_type: str
    uid: str
    path: tuple[int, ...]
    details: tuple[str, ...] = ()


@dataclass
class SequenceDiffResult:
    """序列差异结果；is_new_sequence 表示原画布为空。"""

    added: list[SequenceNodeChange] = field(default_factory=list)
    removed: list[SequenceNodeChange] = field(default_factory=list)
    modified: list[SequenceNodeChange] = field(default_factory=list)
    unchanged_count: int = 0
    is_new_sequence: bool = False

    @property
    def changes(self) -> list[SequenceNodeChange]:
        return [*self.added, *self.removed, *self.modified]

    @property
    def change_count(self) -> int:
        return len(self.added) + len(self.removed) + len(self.modified)


@dataclass(frozen=True)
class _NodeRecord:
    node: dict[str, Any]
    uid: str
    node_type: str
    path: tuple[int, ...]
    parent_key: str
    parent_label: str
    position: int


def _path_text(path: tuple[int, ...]) -> str:
    return ".".join(str(index + 1) for index in path) or "root"


def _flatten(nodes: list[dict]) -> list[_NodeRecord]:
    records: list[_NodeRecord] = []

    def _walk(
        items: list[Any],
        parent_path: tuple[int, ...],
        parent_key: str,
        parent_label: str,
    ) -> None:
        for index, node in enumerate(items):
            if not isinstance(node, dict):
                continue
            path = (*parent_path, index)
            uid = str(node.get("uid", "") or "").strip()
            node_type = str(node.get("node_type", "") or "Unknown")
            records.append(
                _NodeRecord(
                    node=node,
                    uid=uid,
                    node_type=node_type,
                    path=path,
                    parent_key=parent_key,
                    parent_label=parent_label,
                    position=index + 1,
                )
            )
            children = node.get("children")
            if isinstance(children, list):
                child_key = f"uid:{uid}" if uid else f"path:{_path_text(path)}"
                child_label = f"{node_type} @ {_path_text(path)}"
                _walk(children, path, child_key, child_label)

    _walk(nodes, (), "root", "root")
    return records


def _change(kind: str, record: _NodeRecord, details: tuple[str, ...] = ()) -> SequenceNodeChange:
    return SequenceNodeChange(
        kind=kind,
        node_type=record.node_type,
        uid=record.uid,
        path=record.path,
        details=details,
    )


def _param_changes(old_node: dict[str, Any], new_node: dict[str, Any]) -> list[str]:
    old_params = old_node.get("params")
    new_params = new_node.get("params")
    if not isinstance(old_params, dict):
        old_params = {}
    if not isinstance(new_params, dict):
        new_params = {}
    missing = object()
    details: list[str] = []
    for key in sorted(set(old_params) | set(new_params), key=str):
        old_value = old_params.get(key, missing)
        new_value = new_params.get(key, missing)
        if old_value == new_value:
            continue
        old_text = "(missing)" if old_value is missing else repr(old_value)
        new_text = "(missing)" if new_value is missing else repr(new_value)
        details.append(f"{key}: {old_text} -> {new_text}")
    return details


def diff_sequences(old_nodes: list[dict], new_nodes: list[dict]) -> SequenceDiffResult:
    """按 uid 匹配新旧节点树，比较参数、父节点与同父级下的位置。"""
    old_records = _flatten(old_nodes)
    new_records = _flatten(new_nodes)
    old_by_uid = {record.uid: record for record in old_records if record.uid}
    new_by_uid = {record.uid: record for record in new_records if record.uid}
    result = SequenceDiffResult(is_new_sequence=not old_records)

    for record in new_records:
        old_record = old_by_uid.get(record.uid) if record.uid else None
        if old_record is None:
            result.added.append(_change("added", record))
            continue
        details = _param_changes(old_record.node, record.node)
        if old_record.node_type != record.node_type:
            details.insert(0, f"node_type: {old_record.node_type} -> {record.node_type}")
        if old_record.parent_key != record.parent_key:
            details.append(f"parent: {old_record.parent_label} -> {record.parent_label}")
        if old_record.position != record.position:
            details.append(f"position: {old_record.position} -> {record.position}")
        if details:
            result.modified.append(_change("modified", record, tuple(details)))
        else:
            result.unchanged_count += 1

    for record in old_records:
        if not record.uid or record.uid not in new_by_uid:
            result.removed.append(_change("removed", record))
    return result


def _format_change(change: SequenceNodeChange) -> str:
    prefix = {"added": "+ [ADD]", "removed": "- [DEL]", "modified": "~ [MOD]"}[change.kind]
    location = f"{change.node_type} @ {_path_text(change.path)}"
    uid_text = f" (uid={change.uid})" if change.uid else ""
    detail_text = f" | {'; '.join(change.details)}" if change.details else ""
    return f"{prefix} {location}{uid_text}{detail_text}"


def format_sequence_diff(diff: SequenceDiffResult, max_lines: int = 40) -> str:
    """生成英文差异摘要，差异行超限时保留截断条数说明。"""
    if diff.is_new_sequence:
        return (
            f"New sequence: current canvas is empty; {len(diff.added)} nodes to add.\n"
            "Unchanged: 0 nodes"
        )
    changes = diff.changes
    if not changes:
        return f"No sequence changes.\nUnchanged: {diff.unchanged_count} nodes"

    line_limit = max(1, int(max_lines))
    if len(changes) > line_limit:
        visible_count = line_limit - 1
        lines = [_format_change(change) for change in changes[:visible_count]]
        lines.append(f"... {len(changes) - visible_count} more changes")
    else:
        lines = [_format_change(change) for change in changes]
    lines.append(f"Unchanged: {diff.unchanged_count} nodes")
    return "\n".join(lines)
