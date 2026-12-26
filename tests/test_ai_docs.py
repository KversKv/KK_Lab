"""AI 协作文档守卫：链接完整性、禁绝对路径、篇幅预算、§N 索引一致、子模块地图一致。

随 pytest 自动运行（无 Qt 依赖，自动标记 `unit`）。
基线只减不增：修订文档后若超标项已收敛，请同步下调本文件中的基线。
"""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {".git", ".venv", "dist", "build", "__pycache__", "node_modules", "Results", "Temp", "Temp_Docs"}

LINK_RE = re.compile(r"(!?)\[([^\]]*)\]\(([^)]+)\)")
INLINE_CODE_RE = re.compile(r"`[^`]*`")
FENCE_RE = re.compile(r"^\s*(```|~~~)")
SECTION_RE = re.compile(r"^## (\d+)\. ")
INDEX_ROW_RE = re.compile(r"^\|\s*(\d+)\s*\|")
POINTER_RE = re.compile(r"03(?:_GOTCHAS)?\s*§\s*(\d+)")
BULLET_RE = re.compile(r"^\s*(?:[-*]|\d+\.)\s+")
BAD_TARGET_CHARS = set("?*+()[]{}|\\^$<>=:;,\"'`")

BULLET_MAX = 300
ROUTER_MAX = 4 * 1024
LEAF_MAX = 5 * 1024
MEMORY_MAX = 5 * 1024

# 已超预算的文件：基线 = 归一化换行后的实测字节数，只允许变小。
SIZE_BASELINE = {
    "ui/modules/serialCom_module/AGENTS.md": 6672,
    "core/module_test/AGENTS.md": 6304,
    "ui/pages/power_analyzer/datalog/AGENTS.md": 5880,
    "ui/pages/pmu_test/gpadc_test/AGENTS.md": 5711,
    "core/ai/AGENTS.md": 5452,
    "ui/pages/module_test/AGENTS.md": 5211,
    "ui/pages/pmu_test/AGENTS.md": 4951,
    "ui/pages/power_analyzer/AGENTS.md": 4697,
}


def _router_agents(agents: list[Path]) -> set[str]:
    """存在下级 AGENTS.md 的非根文件视为中间路由层（预算 4 KB）。"""
    dirs = {p.parent for p in agents if p.parent != ROOT}
    return {
        p.relative_to(ROOT).as_posix()
        for p in agents
        if p.parent != ROOT and any(d != p.parent and p.parent in d.parents for d in dirs)
    }


def _norm_size(path: Path) -> int:
    """换行归一化后的 UTF-8 字节数（避免 CRLF/LF 差异造成误判）。"""
    text = path.read_text(encoding="utf-8", errors="replace")
    return len(text.replace("\r\n", "\n").encode("utf-8"))


def _iter_md() -> list[Path]:
    out: list[Path] = []
    patterns = (
        "AGENTS.md",
        "**/AGENTS.md",
        "docs/ai/**/*.md",
        "docs/plans/*.md",
        ".trae/rules/*.md",
        ".agents/skills/**/SKILL.md",
    )
    seen: set[Path] = set()
    for pat in patterns:
        for p in ROOT.glob(pat):
            if p in seen or not p.is_file():
                continue
            seen.add(p)
            if any(part in SKIP_DIRS for part in p.relative_to(ROOT).parts):
                continue
            out.append(p)
    return sorted(out)


def _iter_agents() -> list[Path]:
    return [p for p in _iter_md() if p.name == "AGENTS.md"]


def _visible_lines(text: str) -> list[str]:
    """返回去掉围栏代码块与行内代码后的行（保留原始行号语义）。"""
    out: list[str] = []
    in_fence = False
    for line in text.splitlines():
        if FENCE_RE.match(line):
            in_fence = not in_fence
            out.append("")
            continue
        out.append("" if in_fence else INLINE_CODE_RE.sub("", line))
    return out


def _split_target(inner: str) -> str:
    s = inner.strip()
    if s.startswith("<") and ">" in s:
        return s[1 : s.index(">")]
    m = re.match(r"^(\S+)", s)
    return m.group(1) if m else s


def _looks_like_path(target: str) -> bool:
    if target.lower().startswith("file:///"):
        return True
    if target.startswith(("#", "http://", "https://", "mailto:", "data:")):
        return False
    if any(c in BAD_TARGET_CHARS for c in target):
        return False
    return ("/" in target) or ("." in target)


def test_no_broken_or_absolute_links() -> None:
    problems: list[str] = []
    for path in _iter_md():
        rel = path.relative_to(ROOT).as_posix()
        lines = _visible_lines(path.read_text(encoding="utf-8", errors="replace"))
        for raw in lines:
            for _bang, label, inner in LINK_RE.findall(raw):
                target = _split_target(inner)
                if not target:
                    continue
                if target.lower().startswith("file:///"):
                    problems.append(f"{rel}: 绝对路径链接 [{label}]({target})")
                    continue
                if not _looks_like_path(target):
                    continue
                clean = unquote(target.split("#")[0])
                if not clean:
                    continue
                if not (path.parent / clean).exists():
                    problems.append(f"{rel}: 失效链接 [{label}]({target})")
    assert not problems, "文档链接问题：\n" + "\n".join(problems)


def test_no_absolute_paths_outside_code() -> None:
    problems: list[str] = []
    for path in _iter_md():
        rel = path.relative_to(ROOT).as_posix()
        for raw in _visible_lines(path.read_text(encoding="utf-8", errors="replace")):
            if "file:///" in raw:
                problems.append(f"{rel}: {raw.strip()[:120]}")
    assert not problems, "文档中出现本机绝对路径：\n" + "\n".join(problems)


def test_bullet_length_budget() -> None:
    problems: list[str] = []
    for path in _iter_agents():
        rel = path.relative_to(ROOT).as_posix()
        for raw in _visible_lines(path.read_text(encoding="utf-8", errors="replace")):
            if not BULLET_RE.match(raw):
                continue
            length = len(raw.strip())
            if length > BULLET_MAX:
                problems.append(f"{rel}: bullet {length} 字 > {BULLET_MAX}：{raw.strip()[:80]}")
    assert not problems, "AGENTS.md 单条 bullet 超预算：\n" + "\n".join(problems)


def test_agents_size_budget() -> None:
    agents = _iter_agents()
    routers = _router_agents(agents)
    problems: list[str] = []
    for path in agents:
        rel = path.relative_to(ROOT).as_posix()
        if rel == "AGENTS.md":
            continue
        size = _norm_size(path)
        limit = ROUTER_MAX if rel in routers else LEAF_MAX
        if rel in SIZE_BASELINE:
            if size > SIZE_BASELINE[rel]:
                problems.append(f"{rel}: {size} B > 基线 {SIZE_BASELINE[rel]} B（超标文件只减不增）")
            continue
        if size > limit:
            problems.append(f"{rel}: {size} B > 预算 {limit} B")
    assert not problems, "AGENTS.md 篇幅超预算：\n" + "\n".join(problems)


def test_memory_size_budget() -> None:
    memory = ROOT / "docs/ai/memory.md"
    size = _norm_size(memory)
    assert size <= MEMORY_MAX, f"memory.md {size} B > {MEMORY_MAX} B（只保留长期约定，不记变更履历）"


def _index_numbers() -> set[int]:
    index = ROOT / "docs/ai/03_GOTCHAS.md"
    return {
        int(m.group(1))
        for line in index.read_text(encoding="utf-8").splitlines()
        if (m := INDEX_ROW_RE.match(line))
    }


def test_gotchas_index_matches_domain_files() -> None:
    index_numbers = _index_numbers()
    assert index_numbers, "03_GOTCHAS.md 索引为空"
    assert index_numbers == set(range(1, max(index_numbers) + 1)), "§N 索引必须从 1 连续"

    seen: dict[int, str] = {}
    duplicates: list[str] = []
    for path in sorted((ROOT / "docs/ai/gotchas").glob("*.md")):
        rel = path.relative_to(ROOT).as_posix()
        for line in path.read_text(encoding="utf-8").splitlines():
            m = SECTION_RE.match(line)
            if not m:
                continue
            n = int(m.group(1))
            if n in seen:
                duplicates.append(f"§{n} 同时出现在 {seen[n]} 与 {rel}")
            seen[n] = rel
    assert not duplicates, "分域坑点文件存在重复 §N：\n" + "\n".join(duplicates)
    assert set(seen) == index_numbers, (
        f"索引与分域文件不一致：仅索引 {sorted(index_numbers - set(seen))}，"
        f"仅分域 {sorted(set(seen) - index_numbers)}"
    )


def test_gotchas_pointers_resolve() -> None:
    index_numbers = _index_numbers()
    problems: list[str] = []
    for path in _iter_md():
        rel = path.relative_to(ROOT).as_posix()
        text = path.read_text(encoding="utf-8", errors="replace")
        for n in {int(m.group(1)) for m in POINTER_RE.finditer(text)}:
            if n not in index_numbers:
                problems.append(f"{rel}: 03§{n} 在索引中不存在")
    assert not problems, "失效的 03§N 指针：\n" + "\n".join(problems)


def _root_map_targets() -> set[str]:
    root = ROOT / "AGENTS.md"
    targets: set[str] = set()
    for raw in _visible_lines(root.read_text(encoding="utf-8")):
        for _bang, _label, inner in LINK_RE.findall(raw):
            target = _split_target(inner)
            if target.endswith("AGENTS.md"):
                resolved = (root.parent / target.split("#")[0]).resolve()
                targets.add(resolved.relative_to(ROOT).as_posix())
    return targets


def test_submodule_map_matches_disk() -> None:
    mapped = _root_map_targets()
    missing = [t for t in mapped if not (ROOT / t).exists()]
    assert not missing, f"根 AGENTS.md 子模块地图指向不存在的文件：{missing}"

    problems: list[str] = []
    for path in _iter_agents():
        rel = path.relative_to(ROOT).as_posix()
        if rel == "AGENTS.md" or rel in mapped:
            continue
        parent = path.parent
        covered = False
        while parent != ROOT and parent != parent.parent:
            candidate = parent / "AGENTS.md"
            if candidate.exists() and candidate.relative_to(ROOT).as_posix() in mapped:
                covered = True
                break
            parent = parent.parent
        if not covered:
            problems.append(rel)
    assert not problems, f"磁盘上的 AGENTS.md 未被根子模块地图（直接或经父级）覆盖：{problems}"
