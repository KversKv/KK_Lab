from __future__ import annotations

import html
import re
from dataclasses import dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True, slots=True)
class MarkdownBlock:
    kind: str
    raw: str
    language: str = ""


@dataclass(frozen=True, slots=True)
class IncrementalMarkdown:
    completed: tuple[MarkdownBlock, ...]
    tail: MarkdownBlock | None
    offset: int


_CURSOR_HTML = '<span style="color:#2dd4bf;">▍</span>'
_FENCE_OPEN_RE = re.compile(r"^[ \t]*```([^\n`]*)\r?\n$")
_FENCE_CLOSE_RE = re.compile(r"^[ \t]*```[ \t]*(?:\r?\n)?$")
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_LIST_RE = re.compile(r"^(\s*)([-+*]|\d+[.)])\s+(.+)$")
_NUMERIC_CELL_RE = re.compile(
    r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
    r"(?:\s*(?:%|[a-zA-ZµμΩ°]+(?:/[a-zA-Z]+)?))?$"
)
_SAFE_LINK_SCHEMES = {"http", "https", "mailto"}


def _line_spans(text: str, start: int = 0) -> list[tuple[int, str]]:
    spans: list[tuple[int, str]] = []
    position = start
    for line in text[start:].splitlines(keepends=True):
        spans.append((position, line))
        position += len(line)
    return spans


def _is_fence_open(line: str) -> bool:
    return _FENCE_OPEN_RE.match(line) is not None


def _is_fence_close(line: str) -> bool:
    return _FENCE_CLOSE_RE.match(line) is not None


def _table_cells(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split("|")]


def _is_table_delimiter(line: str) -> bool:
    cells = _table_cells(line)
    return bool(cells) and all(
        re.fullmatch(r":?-{1,}:?", cell.replace(" ", "")) for cell in cells
    )


def _is_table_row(line: str) -> bool:
    return line.lstrip().startswith("|")


def _looks_like_table(lines: list[tuple[int, str]], index: int, *, final: bool) -> bool:
    if index + 1 >= len(lines) or not _is_table_row(lines[index][1]):
        return False
    delimiter = lines[index + 1][1]
    if not final and not delimiter.endswith("\n"):
        return False
    return _is_table_delimiter(delimiter)


def parse_markdown_incremental(
    text: str, offset: int = 0, *, final: bool = False
) -> IncrementalMarkdown:
    completed: list[MarkdownBlock] = []
    tail: MarkdownBlock | None = None
    position = max(0, min(offset, len(text)))

    while position < len(text):
        lines = _line_spans(text, position)
        if not lines:
            break
        if not lines[0][1].strip():
            position += len(lines[0][1])
            continue

        first_line = lines[0][1]
        if _is_fence_open(first_line):
            language = _FENCE_OPEN_RE.match(first_line).group(1).strip()
            closing_end = None
            for line_start, line in lines[1:]:
                if _is_fence_close(line):
                    closing_end = line_start + len(line)
                    break
            if closing_end is None:
                tail = MarkdownBlock("code", text[position:], language)
                break
            completed.append(MarkdownBlock("code", text[position:closing_end], language))
            position = closing_end
            continue

        if _looks_like_table(lines, 0, final=final):
            boundary = None
            for line_start, line in lines[2:]:
                if not line.strip() or not _is_table_row(line):
                    boundary = line_start
                    break
            if boundary is None:
                tail = MarkdownBlock("table", text[position:])
                break
            completed.append(MarkdownBlock("table", text[position:boundary]))
            position = boundary
            continue

        boundary = None
        for line_index, (line_start, line) in enumerate(lines[1:], start=1):
            if (
                not line.strip()
                or _is_fence_open(line)
                or _looks_like_table(lines, line_index, final=final)
            ):
                boundary = line_start
                break
        if boundary is None:
            tail = MarkdownBlock("md", text[position:])
            break
        completed.append(MarkdownBlock("md", text[position:boundary]))
        position = boundary

    if final and tail is not None:
        completed.append(tail)
        tail = None
        position = len(text)
    return IncrementalMarkdown(tuple(completed), tail, position)


def split_markdown_blocks(text: str) -> list[MarkdownBlock]:
    parsed = parse_markdown_incremental(text, final=True)
    return list(parsed.completed)


def code_block_content(raw: str) -> tuple[str, str]:
    lines = raw.splitlines(keepends=True)
    if not lines:
        return "", ""
    match = _FENCE_OPEN_RE.match(lines[0])
    language = match.group(1).strip() if match else ""
    body = lines[1:]
    if body and _is_fence_close(body[-1]):
        body = body[:-1]
    return language, "".join(body)


def complete_inline_markdown(text: str) -> str:
    result = text
    backticks = len(re.findall(r"(?<!\\)`", result))
    if backticks % 2:
        result += "`"
    double_stars = len(re.findall(r"(?<!\\)\*\*", result))
    if double_stars % 2:
        result += "**"
    without_double = re.sub(r"(?<!\\)\*\*", "", result)
    single_stars = len(re.findall(r"(?<!\\)\*", without_double))
    if single_stars % 2:
        result += "*"
    return result


def _safe_link(label: str, target: str) -> str:
    decoded_target = html.unescape(target).strip()
    scheme = urlsplit(decoded_target).scheme.lower()
    if scheme not in _SAFE_LINK_SCHEMES:
        return f"{label} ({html.escape(decoded_target, quote=True)})"
    href = html.escape(decoded_target, quote=True)
    return f'<a href="{href}" style="color:#2dd4bf;text-decoration:none;">{label}</a>'


def render_inline(text: str, *, streaming: bool = False) -> str:
    source = complete_inline_markdown(text) if streaming else text
    protected: list[str] = []

    def protect_code(match: re.Match) -> str:
        token = f"\x00{len(protected)}\x00"
        protected.append(
            '<code style="background-color:#1c2432;color:#5eead4;'
            "font-family:Consolas,'Courier New',monospace;font-size:12px;\">"
            f"{html.escape(match.group(1))}</code>"
        )
        return token

    source = re.sub(r"(?<!\\)`([^`\n]+)`", protect_code, source)
    escaped = html.escape(source, quote=False)
    escaped = re.sub(
        r"\[([^\]]+)\]\(([^)\s]+)(?:\s+[^)]*)?\)",
        lambda match: _safe_link(match.group(1), match.group(2)),
        escaped,
    )
    escaped = re.sub(r"(?<!~)~~(.+?)~~(?!~)", r"<s>\1</s>", escaped)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)
    escaped = re.sub(r"(?<![\w_])__init__(?![\w_])", "\x00dunder_init\x00", escaped)
    escaped = re.sub(r"(?<![\w_])__(.+?)__(?![\w_])", r"<b>\1</b>", escaped)
    escaped = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<i>\1</i>", escaped)
    escaped = re.sub(r"(?<![\w_])_([^_\n]+)_(?![\w_])", r"<i>\1</i>", escaped)
    escaped = escaped.replace("\x00dunder_init\x00", "__init__")
    escaped = escaped.replace("\\`", "`").replace("\\*", "*").replace("\\~", "~")
    for index, rendered in enumerate(protected):
        escaped = escaped.replace(f"\x00{index}\x00", rendered)
    return escaped.replace("\n", "<br>")


def _numeric_cell_style(text: str) -> str:
    raw = text.strip()
    if not _NUMERIC_CELL_RE.fullmatch(raw):
        return "color:#cbd5e1;"
    number_match = re.match(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)", raw)
    try:
        value = float(number_match.group(0)) if number_match else 0.0
    except ValueError:
        value = 0.0
    if value == 0:
        color = "#94a3b8"
    elif value < 0:
        color = "#fbbf24"
    else:
        color = "#6ee7b7"
    return f"color:{color};font-family:Consolas,'Courier New',monospace;"


def render_table(raw: str, *, streaming: bool = False) -> str:
    if streaming:
        lines = [line for line in raw.splitlines(keepends=True) if line.endswith("\n")]
        lines = [line.rstrip("\r\n") for line in lines]
    else:
        lines = raw.splitlines()
    lines = [line for line in lines if line.strip()]
    if len(lines) < 2 or not _is_table_delimiter(lines[1]):
        return ""

    header = _table_cells(lines[0])
    column_count = len(header)
    parts = [
        '<table width="100%" cellspacing="0" cellpadding="6" border="0" '
        'style="background-color:#161b24;border:1px solid #273042;">',
        '<tr style="background-color:#1c222e;">',
    ]
    for cell in header:
        parts.append(
            '<th align="left" bgcolor="#1c222e" style="color:#94a3b8;'
            'font-size:12px;font-weight:600;border-bottom:1px solid #273042;">'
            f"{render_inline(cell, streaming=streaming)}</th>"
        )
    parts.append("</tr>")
    for row_index, line in enumerate(lines[2:]):
        cells = _table_cells(line)
        background = "#121721" if row_index % 2 == 0 else "#161d2b"
        parts.append(f'<tr style="background-color:{background};">')
        for column in range(column_count):
            cell = cells[column] if column < len(cells) else ""
            parts.append(
                f'<td bgcolor="{background}" style="font-size:12px;'
                f'border-bottom:1px solid #232c3d;{_numeric_cell_style(cell)}">'
                f"{render_inline(cell, streaming=streaming)}</td>"
            )
        parts.append("</tr>")
    parts.append("</table>")
    if streaming:
        parts.append(f'<p style="margin:0;color:#2dd4bf;">{_CURSOR_HTML}</p>')
    return "".join(parts)


def _render_list(lines: list[str], *, streaming: bool) -> str:
    result: list[str] = []
    stack: list[tuple[int, str]] = []
    for line in lines:
        match = _LIST_RE.match(line)
        if match is None:
            continue
        indent = len(match.group(1).replace("\t", "    "))
        marker = match.group(2)
        tag = "ol" if marker[0].isdigit() else "ul"
        while stack and indent < stack[-1][0]:
            result.append(f"</{stack.pop()[1]}>")
        if not stack or indent > stack[-1][0]:
            result.append(
                f'<{tag} style="margin-top:0;margin-bottom:5px;margin-left:18px;'
                'color:#cbd5e1;font-size:13px;">'
            )
            stack.append((indent, tag))
        elif tag != stack[-1][1]:
            result.append(f"</{stack.pop()[1]}>")
            result.append(
                f'<{tag} style="margin-top:0;margin-bottom:5px;margin-left:18px;'
                'color:#cbd5e1;font-size:13px;">'
            )
            stack.append((indent, tag))
        result.append(
            '<li style="margin-top:1px;margin-bottom:1px;">'
            f"{render_inline(match.group(3), streaming=streaming)}</li>"
        )
    while stack:
        result.append(f"</{stack.pop()[1]}>")
    return "".join(result)


def _render_quote(lines: list[str], *, streaming: bool) -> str:
    content = "\n".join(re.sub(r"^\s*>\s?", "", line) for line in lines)
    return (
        '<table width="100%" cellspacing="0" cellpadding="0" border="0">'
        '<tr><td width="3" bgcolor="#14b8a6"></td>'
        '<td bgcolor="#151c28" style="padding:7px 10px;color:#aebbd0;'
        'font-size:13px;font-style:italic;">'
        f"{render_inline(content, streaming=streaming)}</td></tr></table>"
    )


def render_markdown(text: str, *, streaming: bool = False) -> str:
    lines = text.splitlines()
    parts: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        if not line.strip():
            index += 1
            continue
        heading = _HEADING_RE.match(line)
        if heading:
            level = min(len(heading.group(1)), 4)
            size = {1: 16, 2: 15, 3: 14, 4: 13}[level]
            parts.append(
                f'<h{level} style="color:#f1f5f9;font-size:{size}px;font-weight:700;'
                'margin-top:7px;margin-bottom:6px;">'
                f"{render_inline(heading.group(2), streaming=streaming)}</h{level}>"
            )
            index += 1
            continue
        if re.fullmatch(r"\s{0,3}([-*_])(?:\s*\1){2,}\s*", line):
            parts.append(
                '<hr style="color:#273042;background-color:#273042;'
                'height:1px;border:none;">'
            )
            index += 1
            continue
        if line.lstrip().startswith(">"):
            end = index + 1
            while end < len(lines) and lines[end].lstrip().startswith(">"):
                end += 1
            parts.append(_render_quote(lines[index:end], streaming=streaming))
            index = end
            continue
        if _LIST_RE.match(line):
            end = index + 1
            while end < len(lines) and _LIST_RE.match(lines[end]):
                end += 1
            parts.append(_render_list(lines[index:end], streaming=streaming))
            index = end
            continue
        if (
            index + 1 < len(lines)
            and _is_table_row(line)
            and _is_table_delimiter(lines[index + 1])
        ):
            end = index + 2
            while end < len(lines) and _is_table_row(lines[end]):
                end += 1
            parts.append(render_table("\n".join(lines[index:end]) + "\n"))
            index = end
            continue

        end = index + 1
        while end < len(lines):
            candidate = lines[end]
            if (
                not candidate.strip()
                or _HEADING_RE.match(candidate)
                or _LIST_RE.match(candidate)
                or candidate.lstrip().startswith(">")
                or re.fullmatch(r"\s{0,3}([-*_])(?:\s*\1){2,}\s*", candidate)
            ):
                break
            if (
                end + 1 < len(lines)
                and _is_table_row(candidate)
                and _is_table_delimiter(lines[end + 1])
            ):
                break
            end += 1
        paragraph = "\n".join(lines[index:end])
        parts.append(
            '<p style="color:#cbd5e1;font-size:13px;line-height:155%;'
            'margin-top:0;margin-bottom:7px;">'
            f"{render_inline(paragraph, streaming=streaming)}</p>"
        )
        index = end
    if streaming:
        if parts and parts[-1].endswith("</p>"):
            parts[-1] = parts[-1][:-4] + _CURSOR_HTML + "</p>"
        else:
            parts.append(f'<p style="margin:0;">{_CURSOR_HTML}</p>')
    if parts:
        parts[-1] = parts[-1].replace("margin-bottom:7px", "margin-bottom:0px")
    return "".join(parts)


def render_block(block: MarkdownBlock, *, streaming: bool = False) -> str:
    if block.kind == "table":
        return render_table(block.raw, streaming=streaming)
    if block.kind == "code":
        _language, code = code_block_content(block.raw)
        return (
            '<pre style="background-color:#0d1017;color:#cbd5e1;'
            "font-family:Consolas,'Courier New',monospace;font-size:12px;\">"
            f"{html.escape(code)}</pre>"
        )
    return render_markdown(block.raw, streaming=streaming)
