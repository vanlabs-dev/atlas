"""One list of secret values for the process and one way to strip them.

A component registers each credential it loads. `redact` then removes
every registered value, and every secret-shaped string the shared rules
know, from text on its way to a log, a store, an error or a message. All
of it leaves the same marker.
"""

from __future__ import annotations

import os
import sys
from typing import Any, List, Optional

MARKER = "[REDACTED]"

# A shorter value would match ordinary words and numbers.
MIN_LENGTH = 8

REGISTERED: List[str] = []
_RULES: Any = None


def _rules() -> Any:
    """The pattern rules (`inventory/atlas_redact.py`: `re` and `typing`
    only), loaded on first use."""
    global _RULES
    if _RULES is None:
        folder = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "inventory")
        if folder not in sys.path:
            sys.path.insert(0, folder)
        import atlas_redact
        _RULES = atlas_redact
    return _RULES


def register(value: Optional[str]) -> None:
    """Remember a secret value for the life of the process."""
    if value and len(value) >= MIN_LENGTH and value not in REGISTERED:
        REGISTERED.append(value)


def redact_values(text: str) -> str:
    """Strip the registered values only."""
    for value in REGISTERED:
        if value in text:
            text = text.replace(value, MARKER)
    return text


def redact(text: str) -> str:
    """Strip the registered values, then every secret shape the shared
    rules know. Over-redaction is acceptable; under-redaction is not."""
    return _rules().redact(redact_values(text))


def describe(exc: BaseException, limit: int = 300) -> str:
    """One redacted line for a caught error: its type, then its message.
    For a path that absorbs an error and goes on, so the log still names
    the failure."""
    message = " ".join(str(exc).split())
    line = type(exc).__name__ + (": " + message if message else "")
    return redact(line)[:limit]


def redact_tree(value: Any) -> Any:
    """Redact every string inside a structure. Redact before serializing:
    a pattern that spans a quote would corrupt serialized JSON."""
    if isinstance(value, dict):
        return {key: redact_tree(item) for key, item in value.items()}
    if isinstance(value, list):
        return [redact_tree(item) for item in value]
    if isinstance(value, str):
        return redact(value)
    return value
