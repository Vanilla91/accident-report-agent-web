"""Placeholder detection for Word templates.

Placeholder format:
- [t线路名称] = text placeholder
- [tx报告日期] = user-required text placeholder
- [p电缆外观] = image placeholder
"""
from __future__ import annotations

import re
from app.models import PlaceholderInfo, PlaceholderType

# Matches any [content] pattern (non-greedy, no nested brackets)
PLACEHOLDER_RE = re.compile(r"\[([^\[\]]+)\]")

TEXT_PREFIX = "t"
USER_TEXT_PREFIX = "tx"
IMAGE_PREFIX = "p"


def extract_placeholders(text: str) -> list[tuple[str, str]]:
    """Extract all [xxx] placeholders from text.

    Returns list of (full_tag, key) tuples.
    """
    return [(m.group(0), m.group(1)) for m in PLACEHOLDER_RE.finditer(text)]


def classify_placeholder(key: str) -> PlaceholderType:
    """Determine whether a placeholder key represents text or image."""
    normalized = key.strip().lower()
    if normalized.startswith(IMAGE_PREFIX):
        return PlaceholderType.IMAGE
    return PlaceholderType.TEXT


def requires_user_input(key: str) -> bool:
    """Return True if the placeholder must be filled by the user."""
    return key.strip().lower().startswith(USER_TEXT_PREFIX)


def make_label(key: str) -> str:
    """Derive a human-readable label from a placeholder key."""
    label = key.strip()
    if not label:
        return ""
    lowered = label.lower()
    if lowered.startswith(USER_TEXT_PREFIX):
        label = label[len(USER_TEXT_PREFIX):].strip()
    elif lowered.startswith(TEXT_PREFIX) or lowered.startswith(IMAGE_PREFIX):
        label = label[1:].strip()
    return label


def build_placeholder_info(
    key: str,
    full_tag: str,
    heading_context: str = "",
    heading_level: int = 0,
) -> PlaceholderInfo:
    return PlaceholderInfo(
        key=key,
        full_tag=full_tag,
        type=classify_placeholder(key),
        label=make_label(key),
        heading_context=heading_context,
        heading_level=heading_level,
        requires_user_input=requires_user_input(key),
    )
