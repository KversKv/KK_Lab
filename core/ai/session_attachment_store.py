"""会话级附件缓存（纯逻辑，无 Qt）。

解决多轮对话中「第一轮上传 PDF/MD/TXT 附件，第二轮追问时模型失忆」的问题：
  - 发送时从 extra_context 解析 `[Attachment: <name>]` 块存入当前会话缓存；
  - 后续轮次在 [实时运行态] 仅注入 1 行索引（文件名 + 体量），不重复灌全文；
  - 模型按需调用 read_session_attachment(name, keyword?, offset?, limit?) 精准回读。
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from typing import Any

_ATTACHMENT_HEADER_RE = re.compile(r"^\[Attachment:\s*([^\]]+)\]\s*$", re.MULTILINE)
_MAX_ATTACHMENTS_PER_SESSION = 6
_MAX_CONTENT_CHARS = 500_000


@dataclass(frozen=True)
class SessionAttachment:
    name: str
    content: str
    chars: int
    lines: int


def parse_attachment_blocks(extra_context: str) -> list[tuple[str, str]]:
    """从 extra_context 中提取所有 `[Attachment: <name>]` 段落。"""
    if not extra_context or "[Attachment:" not in extra_context:
        return []
    matches = list(_ATTACHMENT_HEADER_RE.finditer(extra_context))
    if not matches:
        return []
    blocks: list[tuple[str, str]] = []
    for idx, match in enumerate(matches):
        name = match.group(1).strip()
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(extra_context)
        body = extra_context[start:end].strip()
        if name and body:
            blocks.append((name, body))
    return blocks


class SessionAttachmentStore:
    """线程安全的会话级附件只读缓存（按 session_key 隔离）。"""

    def __init__(self, max_per_session: int = _MAX_ATTACHMENTS_PER_SESSION):
        self._lock = threading.RLock()
        self._max_per_session = max(1, int(max_per_session))
        self._by_session: dict[str, list[SessionAttachment]] = {}

    def record_from_extra_context(
        self, session_key: str, extra_context: str
    ) -> list[str]:
        """解析 extra_context 中的附件并存入 session_key；返回本次登记的文件名。"""
        blocks = parse_attachment_blocks(extra_context)
        if not blocks:
            return []
        recorded: list[str] = []
        with self._lock:
            items = self._by_session.setdefault(session_key or "_default", [])
            for name, body in blocks:
                content = body[:_MAX_CONTENT_CHARS]
                entry = SessionAttachment(
                    name=name,
                    content=content,
                    chars=len(content),
                    lines=content.count("\n") + 1,
                )
                items[:] = [it for it in items if it.name != name]
                items.append(entry)
                recorded.append(name)
            if len(items) > self._max_per_session:
                del items[: len(items) - self._max_per_session]
        return recorded

    def has_attachments(self, session_key: str) -> bool:
        with self._lock:
            return bool(self._by_session.get(session_key or "_default"))

    def list_summaries(self, session_key: str) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._by_session.get(session_key or "_default", ()))
        return [
            {"name": it.name, "chars": it.chars, "lines": it.lines}
            for it in items
        ]

    def clear(self, session_key: str | None = None) -> None:
        with self._lock:
            if session_key is None:
                self._by_session.clear()
            else:
                self._by_session.pop(session_key or "_default", None)

    def read(
        self,
        session_key: str,
        name: str = "",
        *,
        keyword: str = "",
        offset: int = 0,
        limit: int = 4000,
    ) -> dict[str, Any]:
        """读取指定会话的附件片段或按关键字检索匹配上下文行。"""
        with self._lock:
            items = list(self._by_session.get(session_key or "_default", ()))
        if not items:
            return {
                "ok": False,
                "_message": "当前会话没有已缓存的附件。",
            }

        target = self._resolve_item(items, name)
        if target is None:
            available = [it.name for it in items]
            return {
                "ok": False,
                "available": available,
                "_message": f"未找到附件「{name}」，可用附件：{', '.join(available)}",
            }

        clamped_limit = max(200, min(int(limit or 4000), 12000))
        kw = (keyword or "").strip()
        if kw:
            return self._search_keyword(target, kw, clamped_limit)

        start = max(0, int(offset or 0))
        end = min(target.chars, start + clamped_limit)
        chunk = target.content[start:end]
        return {
            "ok": True,
            "name": target.name,
            "total_chars": target.chars,
            "offset": start,
            "end_offset": end,
            "has_more": end < target.chars,
            "content": chunk,
            "_message": f"已读取 {target.name} [{start}:{end}/{target.chars}]。",
        }

    @staticmethod
    def _resolve_item(
        items: list[SessionAttachment], name: str
    ) -> SessionAttachment | None:
        key = (name or "").strip()
        if not key:
            return items[-1]
        for it in reversed(items):
            if it.name == key:
                return it
        lowered = key.lower()
        for it in reversed(items):
            if lowered in it.name.lower():
                return it
        return None

    @staticmethod
    def _search_keyword(
        target: SessionAttachment, keyword: str, char_limit: int
    ) -> dict[str, Any]:
        lines = target.content.splitlines()
        lowered = keyword.lower()
        hit_indices = [
            idx for idx, line in enumerate(lines) if lowered in line.lower()
        ]
        if not hit_indices:
            return {
                "ok": True,
                "name": target.name,
                "keyword": keyword,
                "matches": 0,
                "content": "",
                "_message": f"在 {target.name} 中未找到包含「{keyword}」的行。",
            }

        snippets: list[str] = []
        used_chars = 0
        last_end = -1
        for idx in hit_indices:
            lo = max(0, idx - 2)
            hi = min(len(lines), idx + 3)
            if lo <= last_end:
                lo = last_end
            if lo >= hi:
                continue
            block_lines = [f"L{i + 1}: {lines[i]}" for i in range(lo, hi)]
            block = "\n".join(block_lines)
            if used_chars + len(block) > char_limit and snippets:
                break
            snippets.append(block)
            used_chars += len(block)
            last_end = hi

        return {
            "ok": True,
            "name": target.name,
            "keyword": keyword,
            "matches": len(hit_indices),
            "content": "\n---\n".join(snippets),
            "_message": f"在 {target.name} 中命中 {len(hit_indices)} 处「{keyword}」。",
        }
