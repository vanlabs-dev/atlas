"""The base of the four read-only MCP servers.

A server owns its tools: the tool table it lists and the function that
runs one tool call. Everything a client sees around a tool is here, once:
the JSON-RPC framing over stdio, the protocol handshake, the error shape
(ATLAS-TOOL-002), the call log (ATLAS-TOOL-004) and the bound on how much
of a file a tool reads.

This module can do nothing but frame messages, append to the call log
and read a bounded part of a file it is given: no process, network or
database import. The servers' tests pin their import lists, and
`common/tests/test_mcp.py` pins this one.
"""

from __future__ import annotations

import json
import os
import sys
import secrets as secretsmod
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

_COMMON = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _COMMON)
sys.path.insert(0, os.path.join(os.path.dirname(_COMMON), "inventory"))

import atlas_redact  # noqa: E402  (shared redaction rules; re/typing only)
from atlas_time import utc_now  # noqa: E402

PROTOCOL_VERSION = "2025-06-18"
SUPPORTED_PROTOCOL_VERSIONS = ("2024-11-05", "2025-03-26", "2025-06-18")

PARSE_ERROR = -32700
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602

AUDIT_FILE_NAME = "tool-audit.jsonl"
AUDIT_MAX_BYTES = 5 * 1024 * 1024
AUDIT_VALUE_CAP = 120

# The most a file tool reads of one file. Four times the size above which
# the indexers skip a file, so every file a search can return is read
# whole, and a huge file in a third-party repository cannot fill memory.
MAX_FILE_BYTES = 2 * 1024 * 1024
TRUNCATED_NOTE = (" The file is larger than the read limit: total_lines "
                  "counts only the part that was read.")

ToolCall = Callable[[str, Dict[str, Any]], Dict[str, Any]]
Redact = Callable[[str], str]


def correlation_id() -> str:
    return secretsmod.token_hex(6)


def structured_error(component: str, category: str, message: str,
                     retry_safe: bool,
                     redact: Redact = atlas_redact.redact) -> Dict[str, Any]:
    """ATLAS-TOOL-002 error payload (returned as tool content). The
    message is redacted: it can quote an argument or an upstream error."""
    return {
        "error": {
            "category": category,
            "component": component,
            "retry_safe": retry_safe,
            "message": redact(message),
            "correlation_id": correlation_id(),
        }
    }


def outcome(payload: Dict[str, Any]) -> str:
    """What the call log records for a tool result: its status, or the
    category of its error."""
    if "error" in payload:
        return str(payload["error"]["category"])
    return str(payload.get("status", "error"))


def audit_params(params: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """Tool arguments as the audit line stores them: redacted by the shared
    oracle first, then capped, so a cap can never cut a secret in half and
    hide it from the redactor (audit WP14, B10)."""
    return {key: atlas_redact.redact(str(value))[:AUDIT_VALUE_CAP]
            for key, value in (params or {}).items()}


class AuditLog:
    """Append-only, size-capped, redacted call log (ATLAS-TOOL-004)."""

    def __init__(self, path: str):
        self.path = path

    def record(self, tool: str, params: Dict[str, Any],
               outcome: str) -> None:
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            if (os.path.exists(self.path)
                    and os.path.getsize(self.path) > AUDIT_MAX_BYTES):
                os.replace(self.path, self.path + ".1")
            with open(self.path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps({
                    "timestamp": utc_now(),
                    "tool": tool,
                    "params": audit_params(params),
                    "outcome": outcome,
                }) + "\n")
        except OSError:
            pass  # auditing must never break the tool path


def result(request_id: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": payload}


def error(request_id: Any, code: int, message: str) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id,
            "error": {"code": code, "message": message}}


def handle_message(name: str, version: str,
                   tools: Sequence[Dict[str, Any]], call: ToolCall,
                   message: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Answer one JSON-RPC message, or return None when it needs no
    answer. `call(tool name, arguments)` runs one tool and returns its
    payload; a payload with an `error` key is a tool error."""
    method = message.get("method")
    request_id = message.get("id")
    if not isinstance(method, str):
        return None
    if method.startswith("notifications/"):
        return None
    if method == "initialize":
        params = message.get("params") or {}
        requested = params.get("protocolVersion")
        return result(request_id, {
            "protocolVersion": (requested
                                if requested in SUPPORTED_PROTOCOL_VERSIONS
                                else PROTOCOL_VERSION),
            "capabilities": {"tools": {}},
            "serverInfo": {"name": name, "version": version},
        })
    if method == "ping":
        return result(request_id, {})
    if method == "tools/list":
        return result(request_id, {"tools": list(tools)})
    if method == "tools/call":
        params = message.get("params") or {}
        tool = params.get("name")
        arguments = params.get("arguments") or {}
        if not isinstance(tool, str) or not isinstance(arguments, dict):
            return error(request_id, INVALID_PARAMS,
                         "tools/call needs a name and an arguments object")
        payload = call(tool, arguments)
        return result(request_id, {
            "content": [{"type": "text", "text": json.dumps(payload)}],
            "isError": "error" in payload,
        })
    if request_id is not None:
        return error(request_id, METHOD_NOT_FOUND,
                     "method not supported: %s" % method)
    return None


def serve(handle: Callable[[Dict[str, Any]], Optional[Dict[str, Any]]],
          stdin: Any = None, stdout: Any = None) -> None:
    """Read one JSON-RPC message per line until the input ends, and write
    each answer as one line. `handle` answers one message."""
    stdin = stdin if stdin is not None else sys.stdin
    stdout = stdout if stdout is not None else sys.stdout
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            response: Optional[Dict[str, Any]] = error(
                None, PARSE_ERROR, "invalid JSON")
        else:
            response = (handle(message) if isinstance(message, dict) else
                        error(None, PARSE_ERROR,
                              "expected a JSON-RPC object"))
        if response is not None:
            stdout.write(json.dumps(response) + "\n")
            stdout.flush()


def read_text_lines(path: str, max_bytes: Optional[int] = None
                    ) -> Tuple[List[str], bool]:
    """(lines, truncated) of a text file, reading at most `max_bytes`
    (default `MAX_FILE_BYTES`). When the file is larger, the lines are
    those that end inside the limit and `truncated` is True. Raises
    OSError as `open` does."""
    if max_bytes is None:
        max_bytes = MAX_FILE_BYTES
    with open(path, "rb") as handle:
        data = handle.read(max_bytes + 1)
    truncated = len(data) > max_bytes
    lines = data[:max_bytes].decode("utf-8", errors="replace").splitlines()
    if truncated and lines:
        lines.pop()  # the limit cut this line
    return lines, truncated
