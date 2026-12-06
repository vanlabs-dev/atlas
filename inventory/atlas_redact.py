"""Secret redaction rules shared by every Atlas component.

Pure: it imports only `re` and `typing`, so the read-only MCP servers can
import it without widening their import surface. `atlas_inventory`
re-exports these names unchanged. Over-redaction is acceptable;
under-redaction is not.
"""

from __future__ import annotations

import re
from typing import List, Tuple

REDACTION_MARKER = "[REDACTED]"


_SECRET_NAME = (
    r"(?:api[_-]?key|apikey|secret|token|passwd|password|pwd|credential[s]?"
    r"|auth(?:orization)?|bearer|private[_-]?key|access[_-]?key|seed(?:[_-]?phrase)?"
    r"|mnemonic|session[_-]?id|cookie)"
)

_REDACTION_RULES: List[Tuple[re.Pattern, str]] = [
    # PEM blocks (private keys, certificates — over-redaction is safe)
    (
        re.compile(r"-----BEGIN [A-Z0-9 ]+-----.*?-----END [A-Z0-9 ]+-----", re.S),
        REDACTION_MARKER,
    ),
    # Authorization headers / Bearer / Basic tokens
    (
        re.compile(r"(?i)\b(authorization\s*[:=]\s*)(\S.*)$", re.M),
        r"\1" + REDACTION_MARKER,
    ),
    (
        re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9+/=._~-]{8,}"),
        r"\1 " + REDACTION_MARKER,
    ),
    # name=value / name: value where the name looks secret-bearing
    (
        re.compile(
            r"(?i)\b([A-Za-z0-9_.-]*" + _SECRET_NAME + r"[A-Za-z0-9_.-]*)"
            r"(\s*[=:]\s*)([^\s'\"]+|'[^']*'|\"[^\"]*\")"
        ),
        r"\1\2" + REDACTION_MARKER,
    ),
    # CLI flags with a space-separated value: --password hunter2, -p hunter2 is
    # too ambiguous; restrict to explicit long flags. The flag must start a
    # word: "subnet-token mechanism" is prose, not a flag.
    (
        re.compile(
            r"(?i)(?<![\w-])(--?(?:password|passwd|pwd|token|secret|api-?key|auth)) +(\S+)"
        ),
        r"\1 " + REDACTION_MARKER,
    ),
    # URL credentials: scheme://user:pass@host
    (
        re.compile(r"(://[^/\s:@]+):([^@\s/]+)@"),
        r"\1:" + REDACTION_MARKER + "@",
    ),
    # JWTs
    (
        re.compile(r"\beyJ[A-Za-z0-9_-]{4,}\.eyJ[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{4,}\b"),
        REDACTION_MARKER,
    ),
    # Well-known API key formats
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), REDACTION_MARKER),
    (re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"), REDACTION_MARKER),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"), REDACTION_MARKER),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), REDACTION_MARKER),
    (re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b"), REDACTION_MARKER),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{30,}"), REDACTION_MARKER),
]


def redact(text: str) -> str:
    """Redact secret-looking material from *text*.

    Applied to every piece of captured output before it is persisted or
    displayed. Over-redaction is acceptable; under-redaction is not.
    """
    for pattern, replacement in _REDACTION_RULES:
        text = pattern.sub(replacement, text)
    return text
