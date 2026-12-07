"""The MCP server base (change: mcp-server-base; audit 2026-12-07, M2-3)."""

import ast
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
COMMON = os.path.dirname(HERE)
sys.path.insert(0, COMMON)

import atlas_mcp  # noqa: E402

TOOLS = [{"name": "echo", "description": "x",
          "inputSchema": {"type": "object"}}]


def call(name, arguments):
    if name == "echo":
        return {"status": "ok", "arguments": arguments}
    return atlas_mcp.structured_error("atlas-test", "invalid",
                                      "unknown tool: %r" % name, False)


def handle(message):
    return atlas_mcp.handle_message("atlas-test", "1.2.3", TOOLS, call,
                                    message)


def imports_of(path):
    with open(path, encoding="utf-8") as handle_:
        tree = ast.parse(handle_.read())
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            found.add(node.module or "")
    return found


class SurfaceTests(unittest.TestCase):
    def test_the_base_imports_nothing_that_can_reach_out(self):
        # The servers are read-only by their import lists. The base they
        # all load must not widen that.
        self.assertEqual(
            imports_of(os.path.join(COMMON, "atlas_mcp.py")),
            {"__future__", "json", "os", "sys", "secrets", "typing",
             "atlas_redact", "atlas_time"})
        self.assertEqual(
            imports_of(os.path.join(COMMON, "atlas_time.py")),
            {"__future__", "datetime"})


class ProtocolTests(unittest.TestCase):
    def test_initialize_names_the_server_and_agrees_a_version(self):
        for asked, agreed in (("2024-11-05", "2024-11-05"),
                              ("2025-03-26", "2025-03-26"),
                              ("1999-01-01", atlas_mcp.PROTOCOL_VERSION),
                              (None, atlas_mcp.PROTOCOL_VERSION)):
            params = {"protocolVersion": asked} if asked else {}
            answer = handle({"jsonrpc": "2.0", "id": 1,
                             "method": "initialize", "params": params})
            self.assertEqual(answer["result"], {
                "protocolVersion": agreed,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "atlas-test", "version": "1.2.3"}})

    def test_ping_and_the_tool_list(self):
        self.assertEqual(handle({"id": 2, "method": "ping"}),
                         {"jsonrpc": "2.0", "id": 2, "result": {}})
        self.assertEqual(handle({"id": 3, "method": "tools/list"})["result"],
                         {"tools": TOOLS})

    def test_a_tool_result_is_one_text_block(self):
        answer = handle({"id": 4, "method": "tools/call", "params": {
            "name": "echo", "arguments": {"a": 1}}})
        self.assertFalse(answer["result"]["isError"])
        content = answer["result"]["content"]
        self.assertEqual([block["type"] for block in content], ["text"])
        self.assertEqual(json.loads(content[0]["text"]),
                         {"status": "ok", "arguments": {"a": 1}})

    def test_a_tool_error_is_marked_and_keeps_its_shape(self):
        answer = handle({"id": 5, "method": "tools/call",
                         "params": {"name": "absent"}})
        self.assertTrue(answer["result"]["isError"])
        error = json.loads(answer["result"]["content"][0]["text"])["error"]
        self.assertEqual(sorted(error), ["category", "component",
                                         "correlation_id", "message",
                                         "retry_safe"])
        self.assertEqual((error["category"], error["component"],
                          error["retry_safe"]),
                         ("invalid", "atlas-test", False))
        self.assertRegex(error["correlation_id"], r"^[0-9a-f]{12}$")

    def test_a_call_without_a_name_or_with_bad_arguments_is_refused(self):
        for params in ({}, {"name": 7}, {"name": "echo", "arguments": [1]}):
            answer = handle({"id": 6, "method": "tools/call",
                             "params": params})
            self.assertEqual(answer["error"]["code"],
                             atlas_mcp.INVALID_PARAMS)

    def test_an_unknown_method_and_messages_that_need_no_answer(self):
        self.assertEqual(
            handle({"id": 7, "method": "resources/list"})["error"]["code"],
            atlas_mcp.METHOD_NOT_FOUND)
        self.assertIsNone(handle({"method": "resources/list"}))
        self.assertIsNone(handle({"method": "notifications/initialized"}))
        self.assertIsNone(handle({"id": 8, "method": 12}))
        self.assertIsNone(handle({"id": 9}))


class ServeTests(unittest.TestCase):
    def run_lines(self, text):
        out = io.StringIO()
        atlas_mcp.serve(handle, io.StringIO(text), out)
        return [json.loads(line) for line in out.getvalue().splitlines()]

    def test_one_answer_per_request_line(self):
        answers = self.run_lines(
            json.dumps({"id": 1, "method": "ping"}) + "\n\n"
            + json.dumps({"method": "notifications/initialized"}) + "\n"
            + json.dumps({"id": 2, "method": "tools/list"}) + "\n")
        self.assertEqual([answer["id"] for answer in answers], [1, 2])

    def test_bad_input_is_answered_and_the_loop_goes_on(self):
        answers = self.run_lines(
            "{not json\n[1, 2]\n" + json.dumps({"id": 3, "method": "ping"})
            + "\n")
        self.assertEqual([answer.get("error", {}).get("code")
                          for answer in answers],
                         [atlas_mcp.PARSE_ERROR, atlas_mcp.PARSE_ERROR, None])
        self.assertEqual(answers[2]["id"], 3)


class ErrorAndAuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.path = os.path.join(self.tmp, "deep", "tool-audit.jsonl")

    def lines(self, path=None):
        with open(path or self.path, encoding="utf-8") as handle_:
            return [json.loads(line) for line in handle_]

    def test_an_error_message_is_redacted(self):
        made_up = "api_key=" + "hunter2" + "hunter2"
        error = atlas_mcp.structured_error(
            "atlas-test", "store-error", "upstream said %s" % made_up,
            True)["error"]
        self.assertNotIn("hunter2", error["message"])
        self.assertIn("[REDACTED]", error["message"])
        self.assertTrue(error["retry_safe"])

    def test_a_server_can_pass_its_own_redaction(self):
        error = atlas_mcp.structured_error(
            "atlas-test", "x", "abc", False,
            redact=lambda text: text.upper())["error"]
        self.assertEqual(error["message"], "ABC")

    def test_the_outcome_of_a_payload(self):
        self.assertEqual(atlas_mcp.outcome({"status": "ok"}), "ok")
        self.assertEqual(atlas_mcp.outcome({}), "error")
        self.assertEqual(atlas_mcp.outcome(
            {"error": {"category": "stale-state"}}), "stale-state")

    def test_a_call_is_logged_redacted_then_capped(self):
        log = atlas_mcp.AuditLog(self.path)
        log.record("tool", {"query": "x" * 100 + " api_key=hunter2hunter2",
                            "n": 7}, "ok")
        (line,) = self.lines()
        self.assertEqual(sorted(line), ["outcome", "params", "timestamp",
                                        "tool"])
        self.assertNotIn("hunte", json.dumps(line))
        self.assertLessEqual(len(line["params"]["query"]), 120)
        self.assertEqual(line["params"]["n"], "7")

    def test_a_full_log_is_rotated_once(self):
        log = atlas_mcp.AuditLog(self.path)
        saved = atlas_mcp.AUDIT_MAX_BYTES
        atlas_mcp.AUDIT_MAX_BYTES = 200
        self.addCleanup(setattr, atlas_mcp, "AUDIT_MAX_BYTES", saved)
        for number in range(6):
            log.record("tool", {"n": number}, "ok")
        self.assertTrue(os.path.exists(self.path + ".1"))
        kept = self.lines() + self.lines(self.path + ".1")
        self.assertLessEqual(len(kept), 6)
        self.assertEqual(self.lines()[-1]["params"]["n"], "5")

    def test_a_log_that_cannot_be_written_does_not_raise(self):
        blocker = os.path.join(self.tmp, "file")
        with open(blocker, "w", encoding="utf-8") as handle_:
            handle_.write("x")
        atlas_mcp.AuditLog(os.path.join(blocker, "audit.jsonl")).record(
            "tool", {}, "ok")


class FileReadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)

    def write(self, data):
        path = os.path.join(self.tmp, "file.txt")
        with open(path, "wb") as handle_:
            handle_.write(data)
        return path

    def test_a_file_inside_the_limit_is_read_whole(self):
        path = self.write(b"one\ntwo\nthree")
        self.assertEqual(atlas_mcp.read_text_lines(path),
                         (["one", "two", "three"], False))
        self.assertEqual(atlas_mcp.read_text_lines(path, 13),
                         (["one", "two", "three"], False))

    def test_a_larger_file_stops_at_the_last_whole_line(self):
        path = self.write(b"one\ntwo\nthree\nfour\n")
        self.assertEqual(atlas_mcp.read_text_lines(path, 10),
                         (["one", "two"], True))

    def test_one_line_longer_than_the_limit_gives_no_lines(self):
        path = self.write(b"x" * 100)
        self.assertEqual(atlas_mcp.read_text_lines(path, 10), ([], True))

    def test_bytes_that_are_not_text_do_not_raise(self):
        path = self.write(b"ok\n\xff\xfe\n")
        lines, truncated = atlas_mcp.read_text_lines(path)
        self.assertEqual((lines[0], len(lines), truncated), ("ok", 2, False))

    def test_the_default_limit_is_read_at_call_time(self):
        path = self.write(b"one\ntwo\nthree\n")
        saved = atlas_mcp.MAX_FILE_BYTES
        atlas_mcp.MAX_FILE_BYTES = 5
        self.addCleanup(setattr, atlas_mcp, "MAX_FILE_BYTES", saved)
        self.assertEqual(atlas_mcp.read_text_lines(path), (["one"], True))

    def test_a_missing_file_raises(self):
        with self.assertRaises(OSError):
            atlas_mcp.read_text_lines(os.path.join(self.tmp, "absent"))

    def test_the_limit_covers_every_indexed_file(self):
        self.assertGreaterEqual(atlas_mcp.MAX_FILE_BYTES, 4 * 524288)


if __name__ == "__main__":
    unittest.main()
