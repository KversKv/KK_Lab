from __future__ import annotations

import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from ui.ai.markdown_renderer import (  # noqa: E402
    code_block_content,
    complete_inline_markdown,
    parse_markdown_incremental,
    render_inline,
    render_markdown,
    render_table,
    split_markdown_blocks,
)


def test_inline_markup_preserves_single_tilde_and_styles_double_tilde():
    rendered = render_inline("Range 0.2~2.5 mA, ~0.409 s and ~~obsolete~~.")

    assert "0.2~2.5 mA" in rendered
    assert "~0.409 s" in rendered
    assert "<s>obsolete</s>" in rendered
    assert "<del>" not in rendered


def test_intraword_underscores_and_dunder_init_are_preserved():
    rendered = render_inline(
        "configure_power_channel pmu_dcdc_efficiency CH1_VOUT_MAX __init__ "
        "_italic_ __bold__"
    )

    assert "configure_power_channel" in rendered
    assert "pmu_dcdc_efficiency" in rendered
    assert "CH1_VOUT_MAX" in rendered
    assert "__init__" in rendered
    assert "<b>init</b>" not in rendered
    assert "<i>power</i>" not in rendered
    assert "<i>dcdc</i>" not in rendered
    assert "<i>italic</i>" in rendered
    assert "<b>bold</b>" in rendered


def test_inline_code_bold_emphasis_and_safe_links():
    rendered = render_inline(
        "Use `MEAS:VOLT?` with **precision** and *care*. "
        "[Guide](https://example.com) [Bad](javascript:alert(1))"
    )

    assert "background-color:#1c2432" in rendered
    assert "MEAS:VOLT?" in rendered
    assert "<b>precision</b>" in rendered
    assert "<i>care</i>" in rendered
    assert 'href="https://example.com"' in rendered
    assert "href=\"javascript" not in rendered


def test_headings_nested_lists_quote_and_horizontal_rule_render():
    rendered = render_markdown(
        "## Plan\n\n- First\n  - Nested\n1. Ordered\n\n> Evidence\n\n---"
    )

    assert "<h2" in rendered
    assert "font-size:15px" in rendered
    assert rendered.count("<ul") == 2
    assert "<ol" in rendered
    assert 'bgcolor="#151c28"' in rendered
    assert 'bgcolor="#14b8a6"' in rendered
    assert "<hr" in rendered


def test_table_uses_html_and_only_numeric_readings_get_value_style():
    rendered = render_table(
        "| Channel | Reading | Description |\n"
        "|---|---|---|\n"
        "| CH1 | 1.802 V | F1-CH1 I (channel current) |\n"
        "| CH2 | -0.5 mA | Negative reading |\n"
        "| CH3 | 0.000 V | Zero reading |\n"
        "| CH4 | 85% | Efficiency |"
    )

    assert '<table width="100%"' in rendered
    assert 'bgcolor="#1c222e"' in rendered
    assert 'bgcolor="#121721"' in rendered
    assert 'bgcolor="#161d2b"' in rendered
    assert "1.802 V" in rendered
    assert "#6ee7b7" in rendered
    assert "#fbbf24" in rendered
    assert "#94a3b8" in rendered
    description_cell = rendered.split("F1-CH1 I", 1)[0].rsplit("<td", 1)[-1]
    assert "font-family:Consolas" not in description_cell


def test_streaming_table_ignores_incomplete_last_row():
    raw = "| A | B |\n|---|---|\n| 1 V | 2 V |\n| 3 V | 4"
    rendered = render_table(raw, streaming=True)

    assert "1 V" in rendered
    assert "3 V" not in rendered
    assert "▍" in rendered


def test_short_gfm_table_delimiters_are_supported():
    for delimiter in ("|--|--|", "|:-|-:|"):
        raw = f"| A | B |\n{delimiter}\n| 1 V | 2 V |"
        parsed = parse_markdown_incremental(raw, final=True)
        assert [block.kind for block in parsed.completed] == ["table"]
        rendered = render_table(raw)
        assert '<table width="100%"' in rendered
        assert "1 V" in rendered
        assert "2 V" in rendered


def test_paragraph_adjacent_table_is_split_and_hides_incomplete_stream_row():
    text = (
        "Intro paragraph\n"
        "| A | B |\n"
        "|--|--|\n"
        "| 1 V | 2 V |\n"
        "| 3 V | 4"
    )
    parsed = parse_markdown_incremental(text, final=False)

    assert [block.kind for block in parsed.completed] == ["md"]
    assert parsed.completed[0].raw == "Intro paragraph\n"
    assert parsed.tail is not None
    assert parsed.tail.kind == "table"
    assert parsed.tail.raw.startswith("| A | B |")
    rendered = render_table(parsed.tail.raw, streaming=True)
    assert "1 V" in rendered
    assert "3 V" not in rendered


def test_incremental_parser_commits_only_closed_blocks_and_keeps_tail():
    text = (
        "## Plan\n\n"
        "| Item | Value |\n|---|---|\n| Efficiency | 85% |\n\n"
        "```python\nvalue = 1\n```\n"
        "Final **bold"
    )
    parsed = parse_markdown_incremental(text)

    assert [block.kind for block in parsed.completed] == ["md", "table", "code"]
    assert parsed.tail is not None
    assert parsed.tail.kind == "md"
    assert parsed.tail.raw == "Final **bold"
    assert parsed.offset == text.index("Final")
    assert code_block_content(parsed.completed[-1].raw) == ("python", "value = 1\n")


def test_incremental_parser_switches_to_code_as_soon_as_fence_opens():
    parsed = parse_markdown_incremental("Intro\n\n```scpi\n:MEASure:VOLTage?\n")

    assert [block.kind for block in parsed.completed] == ["md"]
    assert parsed.tail is not None
    assert parsed.tail.kind == "code"
    assert parsed.tail.language == "scpi"


def test_final_parser_commits_unclosed_tail_and_full_split_round_trip():
    text = "Paragraph\n\n```json\n{\"enabled\": true}"
    parsed = parse_markdown_incremental(text, final=True)

    assert parsed.tail is None
    assert parsed.offset == len(text)
    assert [block.kind for block in parsed.completed] == ["md", "code"]
    assert split_markdown_blocks(text) == list(parsed.completed)


def test_unclosed_inline_markup_is_completed_only_for_stream_preview():
    assert complete_inline_markdown("A **bold") == "A **bold**"
    assert complete_inline_markdown("A `code") == "A `code`"
    assert complete_inline_markdown("A *value") == "A *value*"

    rendered = render_inline("A **bold", streaming=True)
    assert "<b>bold</b>" in rendered
    assert "**" not in rendered
