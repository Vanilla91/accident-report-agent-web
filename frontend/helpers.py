"""Small helpers shared by the Streamlit UI and tests."""
from __future__ import annotations


def unique_placeholders(placeholders: list[dict]) -> list[dict]:
    """Keep first occurrence of each placeholder key for manual inputs."""
    result = []
    seen = set()
    for placeholder in placeholders:
        key = placeholder["key"]
        if key in seen:
            continue
        seen.add(key)
        result.append(placeholder)
    return result
