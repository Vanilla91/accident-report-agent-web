"""Heading detection for Word documents.

Detects:
- Word built-in heading styles (Heading 1 / 2 / 3)
- Chinese numbered headings: 一、、（一）、1.、1.1、(1)、第X章/节
"""
from __future__ import annotations

import re
from app.models import HeadingInfo

# Chinese numeral characters (simplified & traditional number forms)
_CHINESE_NUMERALS = "一二三四五六七八九十百千"
_PAREN_CHINESE_NUMERALS = "一二三四五六七八九十"

# Patterns for Chinese-style headings, ordered by specificity
HEADING_PATTERNS: list[tuple[re.Pattern, int]] = [
    # "第一章" / "第一节" — Level 1 / Level 2
    (re.compile(r"^第[一二三四五六七八九十百千]+章"), 1),
    (re.compile(r"^第[一二三四五六七八九十百千]+节"), 2),
    # "一、" — Level 1 (Chinese numeral + 、)
    (re.compile(r"^[一二三四五六七八九十]+、"), 1),
    # "（一）" — Level 2 (parenthesized Chinese numeral)
    (re.compile(r"^（[" + _PAREN_CHINESE_NUMERALS + r"]+）"), 2),
    # "1.1" / "1.1.1" — Level 3 / 4 (dotted decimal)
    (re.compile(r"^\d+\.\d+(\.\d+)*\s"), 3),
    # "1." / "1)" — Level 2 (simple numbered)
    (re.compile(r"^\d+[\.\)]\s"), 2),
    # "(1)" — Level 3
    (re.compile(r"^\(\d+\)\s?"), 3),
]

# Word built-in heading style names to level mapping
STYLE_HEADING_MAP = {
    "Heading 1": 1,
    "Heading 2": 2,
    "Heading 3": 3,
    "heading 1": 1,
    "heading 2": 2,
    "heading 3": 3,
    "1. Heading 1": 1,
    "1. Heading 2": 2,
    "1. Heading 3": 3,
    "标题 1": 1,
    "标题 2": 2,
    "标题 3": 3,
}


def detect_heading_level(text: str, style_name: str = "") -> int:
    """Detect heading level from text content and Word style.

    Returns 0 if not a heading, 1-3 for heading level.
    Priority: Word style > Chinese pattern match.
    """
    # Check Word built-in style first
    if style_name:
        level = STYLE_HEADING_MAP.get(style_name)
        if level:
            return level

    # Check Chinese patterns
    text_stripped = text.strip()
    for pattern, level in HEADING_PATTERNS:
        if pattern.match(text_stripped):
            return level

    return 0


def is_heading(text: str, style_name: str = "") -> bool:
    """Check if a paragraph is a heading."""
    return detect_heading_level(text, style_name) > 0


def build_heading_info(text: str, paragraph_index: int, style_name: str = "") -> HeadingInfo:
    """Create a HeadingInfo from paragraph text and metadata."""
    level = detect_heading_level(text, style_name)
    return HeadingInfo(
        text=text.strip(),
        level=level,
        paragraph_index=paragraph_index,
        style_name=style_name,
    )
