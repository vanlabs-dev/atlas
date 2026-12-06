"""Every MCP server's audit line is redacted, not only capped (audit WP14,
B10). The servers documented "redacted" but stored tool arguments as given."""

import ast
import importlib.util
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SERVERS = ("knowledge/atlas_kb_server.py", "repotrack/atlas_repo_server.py",
           "livedata/atlas_live_server.py", "fleet/atlas_fleet_server.py")
SECRET = "hunter2hunter2"


def load(rel):
    name = "audit_" + os.path.basename(rel)[:-3]
    spec = importlib.util.spec_from_file_location(name,
                                                  os.path.join(ROOT, rel))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses look their module up here
    spec.loader.exec_module(module)
    return module


class AuditRedactionTest(unittest.TestCase):
    def test_every_server_redacts_before_capping(self):
        for rel in SERVERS:
            with self.subTest(server=rel):
                server = load(rel)
                with tempfile.TemporaryDirectory() as tmp:
                    log = server.AuditLog(os.path.join(tmp, "audit.jsonl"))
                    # The secret starts at character 115: a cap applied
                    # first would leave "hunte" for the redactor to miss.
                    log.record("tool", {
                        "query": "x" * 100 + " api_key=" + SECRET,
                        "plain": "subnet 7 emissions"}, "ok")
                    with open(log.path, encoding="utf-8") as handle:
                        line = json.loads(handle.read())
                self.assertNotIn("hunte", json.dumps(line))
                self.assertIn("[REDACTED]", line["params"]["query"])
                self.assertLessEqual(len(line["params"]["query"]), 120)
                self.assertEqual(line["params"]["plain"],
                                 "subnet 7 emissions")

    def test_shared_rules_module_stays_pure(self):
        # The read-only servers may import it only while it can do nothing
        # but match text.
        path = os.path.join(ROOT, "inventory", "atlas_redact.py")
        with open(path, encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.add(node.module or "")
        self.assertEqual(imported, {"__future__", "re", "typing"})

    def test_inventory_reexports_the_same_oracle(self):
        inventory = load("inventory/atlas_inventory.py")
        redact = load("inventory/atlas_redact.py")
        self.assertEqual(inventory.REDACTION_MARKER, redact.REDACTION_MARKER)
        self.assertEqual([p.pattern for p, _ in inventory._REDACTION_RULES],
                         [p.pattern for p, _ in redact._REDACTION_RULES])


if __name__ == "__main__":
    unittest.main()
