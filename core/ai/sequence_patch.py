"""序列 Patch 模型 + 应用器（F5.2）。

AI 优化 Orchestrator 序列有两种回报：
  - 完整序列（短序列最稳）：由 ScriptDraft 走完整往返；
  - 结构化 patch（长序列省 token、diff 清晰）：由本模块定义并应用于 v2 dict。

Patch 作用于"序列 dict"（{version, sequence, instruments, metadata}）的 sequence 树。
原有 path（顶层从 0 开始的索引链，进入容器节点 children）操作保持兼容；多步增删改
优先使用稳定 uid 定位，避免数组下标漂移。

应用是"非破坏"的：在输入 dict 的深拷贝上操作，返回新 dict + issues，调用方负责
再走 serialization 反序列化 + preflight 校验。

本模块纯逻辑，禁 import Qt，不引入额外依赖。
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from log_config import get_logger

logger = get_logger(__name__)

OP_INSERT = "insert"
OP_DELETE = "delete"
OP_EDIT = "edit"
OP_UPDATE_PARAMS = "update_params"
OP_INSERT_BEFORE = "insert_before"
OP_INSERT_AFTER = "insert_after"
OP_INSERT_INTO = "insert_into"
OP_MOVE = "move"
PATCH_OPS = (
    OP_INSERT,
    OP_DELETE,
    OP_EDIT,
    OP_UPDATE_PARAMS,
    OP_INSERT_BEFORE,
    OP_INSERT_AFTER,
    OP_INSERT_INTO,
    OP_MOVE,
)


@dataclass(frozen=True)
class PatchIssue:
    severity: str
    message: str
    op: str = ""

    def format(self) -> str:
        prefix = f"[{self.severity.upper()}]"
        location = f"({self.op})" if self.op else ""
        return f"{prefix} patch{location}: {self.message}"


@dataclass
class PatchOp:
    """单条 patch 操作。

    path 用于兼容 insert/delete/edit；uid/target_uid 用于稳定节点寻址。
    node 为插入的新节点，params 浅合并时值为 None 表示删除该参数键。
    move 的 position 取 before/after/into；insert_into 与 move into 可指定 index。
    """

    op: str
    path: list[int] = field(default_factory=list)
    uid: str = ""
    target_uid: str = ""
    node: dict[str, Any] | None = None
    params: dict[str, Any] | None = None
    position: str = ""
    index: int | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PatchOp":
        raw_path = data.get("path", [])
        path: list[int] = []
        if isinstance(raw_path, list):
            for item in raw_path:
                try:
                    path.append(int(item))
                except (TypeError, ValueError):
                    continue
        node = data.get("node")
        if not isinstance(node, dict):
            node = None
        params = data.get("params")
        if not isinstance(params, dict):
            params = None
        raw_index = data.get("index")
        index: int | None = None
        if raw_index is not None:
            try:
                index = int(raw_index)
            except (TypeError, ValueError):
                index = None
        return cls(
            op=str(data.get("op", "")).lower(),
            path=path,
            uid=str(data.get("uid", "") or "").strip(),
            target_uid=str(data.get("target_uid", "") or "").strip(),
            node=node,
            params=params,
            position=str(data.get("position", "") or "").lower().strip(),
            index=index,
        )


@dataclass
class SequencePatch:
    """一组有序 patch 操作。"""

    ops: list[PatchOp] = field(default_factory=list)
    title: str = ""
    notes: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SequencePatch":
        raw_ops = data.get("ops", [])
        ops: list[PatchOp] = []
        if isinstance(raw_ops, list):
            for item in raw_ops:
                if isinstance(item, dict):
                    ops.append(PatchOp.from_dict(item))
        return cls(
            ops=ops,
            title=str(data.get("title", "")),
            notes=str(data.get("notes", "")),
        )


@dataclass
class PatchApplyResult:
    """patch 应用结果：新序列 dict + issues。"""

    sequence_data: dict[str, Any]
    issues: list[PatchIssue] = field(default_factory=list)

    @property
    def errors(self) -> list[PatchIssue]:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def has_errors(self) -> bool:
        return bool(self.errors)


@dataclass(frozen=True)
class _NodeLocation:
    parent: list[Any]
    index: int
    node: dict[str, Any]


def _children_list(node: dict[str, Any]) -> list[Any]:
    children = node.get("children")
    if not isinstance(children, list):
        children = []
        node["children"] = children
    return children


def _resolve_parent_list(
    sequence: list[Any], path: list[int]
) -> tuple[list[Any] | None, int, str]:
    """按 path 定位目标所在的父列表与目标索引。"""
    if not path:
        return None, -1, "path 不能为空。"
    current = sequence
    for depth, raw_index in enumerate(path[:-1]):
        if not isinstance(current, list):
            return None, -1, f"path 第 {depth} 级不是列表。"
        if raw_index < 0 or raw_index >= len(current):
            return None, -1, f"path 第 {depth} 级索引越界：{raw_index}。"
        node = current[raw_index]
        if not isinstance(node, dict):
            return None, -1, f"path 第 {depth} 级目标不是节点。"
        current = _children_list(node)
    if not isinstance(current, list):
        return None, -1, "目标父级不是列表。"
    return current, path[-1], ""


def _uid_index(sequence: list[Any]) -> dict[str, list[_NodeLocation]]:
    index: dict[str, list[_NodeLocation]] = {}

    def _walk(nodes: list[Any]) -> None:
        for node_index, node in enumerate(nodes):
            if not isinstance(node, dict):
                continue
            uid = str(node.get("uid", "") or "").strip()
            if uid:
                index.setdefault(uid, []).append(_NodeLocation(nodes, node_index, node))
            children = node.get("children")
            if isinstance(children, list):
                _walk(children)

    _walk(sequence)
    return index


def _resolve_uid(
    sequence: list[Any], uid: str, *, field_name: str = "uid"
) -> tuple[_NodeLocation | None, str]:
    if not uid:
        return None, f"{field_name} 不能为空。"
    matches = _uid_index(sequence).get(uid, [])
    if not matches:
        return None, f"{field_name} '{uid}' 不存在。"
    if len(matches) > 1:
        return None, f"{field_name} '{uid}' 重复（{len(matches)} 处），无法唯一定位。"
    return matches[0], ""


def _resolve_path_node(
    sequence: list[Any], path: list[int], op_name: str
) -> tuple[_NodeLocation | None, str]:
    parent, index, err = _resolve_parent_list(sequence, path)
    if err or parent is None:
        return None, err or "定位失败。"
    if index < 0 or index >= len(parent):
        return None, f"{op_name} 索引越界：{index}。"
    target = parent[index]
    if not isinstance(target, dict):
        return None, f"{op_name} 目标不是节点。"
    return _NodeLocation(parent, index, target), ""


def _resolve_edit_node(
    sequence: list[Any], op: PatchOp
) -> tuple[_NodeLocation | None, str]:
    if op.uid:
        return _resolve_uid(sequence, op.uid)
    return _resolve_path_node(sequence, op.path, op.op)


def _iter_node_uids(node: dict[str, Any]):
    uid = str(node.get("uid", "") or "").strip()
    if uid:
        yield uid
    children = node.get("children")
    if isinstance(children, list):
        for child in children:
            if isinstance(child, dict):
                yield from _iter_node_uids(child)


def _validate_new_node(sequence: list[Any], node: dict[str, Any] | None) -> str:
    if not isinstance(node, dict) or not node.get("node_type"):
        return "缺少有效 node（需含 node_type）。"
    new_uids = list(_iter_node_uids(node))
    duplicates = sorted({uid for uid in new_uids if new_uids.count(uid) > 1})
    if duplicates:
        return f"新节点内部 uid 重复：{', '.join(duplicates)}。"
    existing = _uid_index(sequence)
    collisions = sorted(uid for uid in new_uids if uid in existing)
    if collisions:
        return f"新节点 uid 已存在：{', '.join(collisions)}。"
    return ""


def _allows_children(node: dict[str, Any]) -> bool:
    from core.orchestrator.nodes import NODE_REGISTRY

    node_cls = NODE_REGISTRY.get(str(node.get("node_type", "")))
    if node_cls is None:
        return isinstance(node.get("children"), list)
    try:
        return bool(node_cls().accepts_children)
    except Exception:  # noqa: BLE001 - 探测失败按非容器处理
        logger.warning(
            "探测节点容器属性失败：%s", getattr(node_cls, "node_type", "?"), exc_info=True
        )
        return False


def _merge_params(target: dict[str, Any], op: PatchOp) -> PatchIssue | None:
    if not op.params:
        return PatchIssue("warning", f"{op.op} 未提供 params，跳过。", op=op.op)
    params = target.get("params")
    if not isinstance(params, dict):
        params = {}
        target["params"] = params
    for key, value in op.params.items():
        if value is None:
            params.pop(key, None)
        else:
            params[key] = value
    return None


def _insert_at(
    parent: list[Any], index: int, node: dict[str, Any], op_name: str
) -> PatchIssue | None:
    if index < 0 or index > len(parent):
        return PatchIssue("error", f"{op_name} 索引越界：{index}。", op=op_name)
    parent.insert(index, copy.deepcopy(node))
    return None


def _apply_path_insert(
    sequence: list[Any], op: PatchOp, issues: list[PatchIssue]
) -> None:
    parent, index, err = _resolve_parent_list(sequence, op.path)
    if err or parent is None:
        issues.append(PatchIssue("error", err or "定位失败。", op=op.op))
        return
    node_err = _validate_new_node(sequence, op.node)
    if node_err:
        issues.append(PatchIssue("error", f"insert {node_err}", op=op.op))
        return
    issue = _insert_at(parent, index, op.node or {}, op.op)
    if issue is not None:
        issues.append(issue)


def _apply_uid_insert(
    sequence: list[Any], op: PatchOp, issues: list[PatchIssue]
) -> None:
    target, err = _resolve_uid(sequence, op.target_uid, field_name="target_uid")
    if err or target is None:
        issues.append(PatchIssue("error", err or "target_uid 定位失败。", op=op.op))
        return
    node_err = _validate_new_node(sequence, op.node)
    if node_err:
        issues.append(PatchIssue("error", node_err, op=op.op))
        return
    if op.op == OP_INSERT_INTO:
        if not _allows_children(target.node):
            issues.append(
                PatchIssue(
                    "error",
                    f"target_uid '{op.target_uid}' 不是容器节点，不能插入 children。",
                    op=op.op,
                )
            )
            return
        parent = _children_list(target.node)
        index = len(parent) if op.index is None else op.index
    else:
        parent = target.parent
        index = target.index + (1 if op.op == OP_INSERT_AFTER else 0)
    issue = _insert_at(parent, index, op.node or {}, op.op)
    if issue is not None:
        issues.append(issue)


def _apply_move(sequence: list[Any], op: PatchOp, issues: list[PatchIssue]) -> None:
    if op.position not in ("before", "after", "into"):
        issues.append(
            PatchIssue("error", "move position 必须为 before/after/into。", op=op.op)
        )
        return
    source, err = _resolve_uid(sequence, op.uid)
    if err or source is None:
        issues.append(PatchIssue("error", err or "uid 定位失败。", op=op.op))
        return
    target, err = _resolve_uid(sequence, op.target_uid, field_name="target_uid")
    if err or target is None:
        issues.append(PatchIssue("error", err or "target_uid 定位失败。", op=op.op))
        return
    if op.target_uid in set(_iter_node_uids(source.node)):
        issues.append(
            PatchIssue(
                "error",
                "不能把节点移动到自身或其子树中，否则会形成环。",
                op=op.op,
            )
        )
        return
    if op.position == "into" and not _allows_children(target.node):
        issues.append(
            PatchIssue(
                "error",
                f"target_uid '{op.target_uid}' 不是容器节点，不能移入 children。",
                op=op.op,
            )
        )
        return

    moving_node = source.parent.pop(source.index)
    target, err = _resolve_uid(sequence, op.target_uid, field_name="target_uid")
    if err or target is None:
        issues.append(PatchIssue("error", err or "移动后 target_uid 定位失败。", op=op.op))
        return
    if op.position == "into":
        parent = _children_list(target.node)
        index = len(parent) if op.index is None else op.index
    else:
        parent = target.parent
        index = target.index + (1 if op.position == "after" else 0)
    if index < 0 or index > len(parent):
        issues.append(PatchIssue("error", f"move 索引越界：{index}。", op=op.op))
        return
    parent.insert(index, moving_node)


def apply_patch(sequence_data: dict[str, Any], patch: SequencePatch) -> PatchApplyResult:
    """在 sequence_data 深拷贝上顺序应用 patch，返回新 dict + issues。

    path 操作仍按索引顺序执行；uid 操作每次重新定位，不受前序增删导致的下标漂移影响。
    """
    new_data = copy.deepcopy(sequence_data) if isinstance(sequence_data, dict) else {}
    sequence = new_data.get("sequence")
    if not isinstance(sequence, list):
        sequence = []
        new_data["sequence"] = sequence

    issues: list[PatchIssue] = []
    if not patch.ops:
        issues.append(PatchIssue("warning", "patch 不含任何操作。"))
        return PatchApplyResult(new_data, issues)

    for op in patch.ops:
        if op.op not in PATCH_OPS:
            issues.append(PatchIssue("error", f"未知操作：{op.op or '(空)'}", op=op.op))
            continue

        if op.op == OP_INSERT:
            _apply_path_insert(sequence, op, issues)
        elif op.op in (OP_INSERT_BEFORE, OP_INSERT_AFTER, OP_INSERT_INTO):
            _apply_uid_insert(sequence, op, issues)
        elif op.op == OP_MOVE:
            _apply_move(sequence, op, issues)
        elif op.op == OP_DELETE:
            if op.uid:
                target, err = _resolve_uid(sequence, op.uid)
            else:
                target, err = _resolve_path_node(sequence, op.path, op.op)
            if err or target is None:
                issues.append(PatchIssue("error", err or "delete 定位失败。", op=op.op))
                continue
            target.parent.pop(target.index)
        elif op.op in (OP_EDIT, OP_UPDATE_PARAMS):
            target, err = _resolve_edit_node(sequence, op)
            if err or target is None:
                issues.append(PatchIssue("error", err or f"{op.op} 定位失败。", op=op.op))
                continue
            issue = _merge_params(target.node, op)
            if issue is not None:
                issues.append(issue)

    return PatchApplyResult(new_data, issues)
