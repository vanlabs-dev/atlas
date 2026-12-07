"""The repository's secret scan rules (.gitleaks.toml, .gitleaksignore):
each allowlist passes its one class of public value and nothing wider
(audit 2026-12-07, M0-5)."""

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
CONFIG = os.path.join(ROOT, ".gitleaks.toml")
IGNORE = os.path.join(ROOT, ".gitleaksignore")
sys.path.insert(0, os.path.join(ROOT, "tools"))

import run_tests  # noqa: E402

# Made-up values, built at run time so this file holds no secret-shaped
# string. None of them is or was a real credential.
_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
ADDRESS = "5" + "".join(_B58[(7 * i + 3) % len(_B58)] for i in range(47))
HEX_KEY = "0x" + hashlib.sha256(b"atlas test storage key").hexdigest()
TOKEN = "ghp_%s" % ("aB3dE5fG7hJ9kL1mN3pQ" "5rS7tU9vW1xY3z")


class ConfigShapeTest(unittest.TestCase):
    def test_default_rules_stay_on(self):
        with open(CONFIG, "rb") as handle:
            config = tomllib.load(handle)
        self.assertIs(config["extend"]["useDefault"], True)
        self.assertNotIn("disabledRules", config["extend"])

    def test_every_allowlist_is_narrow(self):
        with open(CONFIG, "rb") as handle:
            lists = tomllib.load(handle)["allowlists"]
        for entry in lists:
            self.assertTrue(entry.get("description"))
            self.assertNotIn("commits", entry)
            self.assertNotIn("stopwords", entry)
            for pattern in entry.get("paths", []) + entry.get("regexes", []):
                self.assertTrue(pattern.startswith("^"), pattern)
        # A whole path is allowed only for the planted redaction fixtures.
        whole = [e["paths"] for e in lists
                 if e.get("paths") and e.get("condition") != "AND"]
        self.assertEqual(whole, [[r"^inventory/tests/fixtures/"]])

    def test_ignored_findings_name_one_commit_each(self):
        with open(IGNORE, encoding="utf-8") as handle:
            lines = [line.strip() for line in handle
                     if line.strip() and not line.startswith("#")]
        self.assertTrue(lines)
        for line in lines:
            self.assertRegex(line, r"^[0-9a-f]{40}:[\w./-]+:[\w-]+:\d+$")
        self.assertEqual(len(lines), len(set(lines)))


@unittest.skipUnless(shutil.which("git"), "git not installed")
class ScanTest(unittest.TestCase):
    """The real scanner over a scratch repository that holds a copy of the
    rules."""

    def setUp(self):
        self.scanner = shutil.which("gitleaks") or os.path.expanduser(
            "~/.local/bin/gitleaks")
        if not os.access(self.scanner, os.X_OK):
            run_tests.skip_unless_required(self, "gitleaks not installed")
        self.repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.repo)
        self.env = dict(os.environ, HOME=self.repo, GIT_CONFIG_NOSYSTEM="1")
        self.git("init", "-q")
        self.git("config", "user.name", "t")
        self.git("config", "user.email", "t@example.invalid")
        shutil.copy(CONFIG, os.path.join(self.repo, ".gitleaks.toml"))

    def git(self, *args):
        done = subprocess.run(["git"] + list(args), cwd=self.repo,
                              env=self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)

    def found(self, path, text):
        """True when the scanner reports a finding for `text` at `path`."""
        full = os.path.join(self.repo, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "c")
        done = subprocess.run(
            [self.scanner, "git", "--redact", "--no-banner",
             "--log-level", "error", "."],
            cwd=self.repo, env=self.env, capture_output=True, text=True)
        self.assertIn(done.returncode, (0, 1), done.stderr)
        return done.returncode == 1

    def test_an_address_passes_and_a_token_does_not(self):
        self.assertFalse(self.found("a/fixture.json",
                                    '{"coldkey": "%s"}' % ADDRESS))
        self.assertTrue(self.found("a/other.json",
                                   '{"coldkey": "%s"}' % TOKEN))

    def test_an_address_with_one_more_character_is_not_an_address(self):
        self.assertTrue(self.found("a/fixture.json",
                                   '{"api_key": "%sQ"}' % ADDRESS))

    def test_raw_hex_passes_in_the_live_config_only(self):
        line = '{"key": "%s"}' % HEX_KEY
        self.assertFalse(self.found("livedata/config.json", line))
        self.assertTrue(self.found("livedata/other.json", line))

    def test_a_planted_key_passes_in_the_redaction_fixtures_only(self):
        line = "token = %s" % TOKEN
        self.assertFalse(self.found("inventory/tests/fixtures/dump.txt", line))
        self.assertTrue(self.found("inventory/tests/dump.txt", line))


class HistoryTest(unittest.TestCase):
    def test_the_workflow_scans_the_whole_history(self):
        with open(os.path.join(ROOT, ".github", "workflows", "tests.yml"),
                  encoding="utf-8") as handle:
            workflow = handle.read()
        job = workflow.split("\n  secrets:\n", 1)[1]
        self.assertIn("fetch-depth: 0", job)
        self.assertRegex(job, r"gitleaks git [^\n]*--redact")
        self.assertIsNone(re.search(r"--no-git|--log-opts", job))


if __name__ == "__main__":
    unittest.main()
