"""The shared suite runner finds every suite and fails on any failure
(audit WP14, F4 and F5)."""

import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import run_tests  # noqa: E402

PASS = "import unittest\nclass T(unittest.TestCase):\n    def test(self): pass\n"
FAIL = ("import unittest\nclass T(unittest.TestCase):\n"
        "    def test(self): self.fail('x')\n")


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as handle:
        handle.write(text)


class FindSuitesTest(unittest.TestCase):
    def test_nested_and_shell_suites_are_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(os.path.join(tmp, "a", "tests", "test_a.py"), "")
            write(os.path.join(tmp, "a", "tests", "sub", "test_b.py"), "")
            write(os.path.join(tmp, "a", "deep", "tests", "test_c.py"), "")
            write(os.path.join(tmp, "b", "tests", "test_lib.sh"), "")
            write(os.path.join(tmp, "c", "tests", "helper.py"), "")
            for skipped in ("var", "web", "openspec", "triage"):
                write(os.path.join(tmp, skipped, "tests", "test_x.py"), "")
            got = {os.path.relpath(s.path, tmp): (s.python, s.shell)
                   for s in run_tests.find_suites(tmp)}
            self.assertEqual(got, {
                os.path.join("a", "tests"): (True, []),
                os.path.join("a", "deep", "tests"): (True, []),
                os.path.join("b", "tests"): (False, ["test_lib.sh"]),
            })
            self.assertEqual(run_tests.python_dirs(tmp), sorted([
                os.path.join(tmp, "a", "deep", "tests"),
                os.path.join(tmp, "a", "tests")]))

    def test_repo_suites_the_old_readme_loop_missed(self):
        found = {os.path.relpath(s.path, ROOT)
                 for s in run_tests.find_suites(ROOT)}
        for suite in ("hermes/memory/tests", "hermes/modelval/tests",
                      "hardening/apply/tests", "hermes/tests",
                      "upgrade/tests", "tools/tests"):
            self.assertIn(suite, found)
        self.assertNotIn("web/tests", found)


class MainTest(unittest.TestCase):
    def run_main(self, tree):
        return subprocess.run(
            [sys.executable, os.path.join(ROOT, "tools", "run_tests.py"),
             "--root", tree], capture_output=True, text=True)

    def test_a_failing_suite_does_not_stop_later_suites(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(os.path.join(tmp, "a", "tests", "test_a.py"), FAIL)
            write(os.path.join(tmp, "b", "tests", "test_b.py"), PASS)
            write(os.path.join(tmp, "c", "tests", "test_c.sh"), "exit 1\n")
            result = self.run_main(tmp)
            self.assertEqual(result.returncode, 1)
            self.assertIn("== b/tests", result.stdout)
            self.assertIn("FAILED 2 of 3", result.stdout)
            self.assertIn("c/tests/test_c.sh", result.stdout)

    def test_all_passing(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(os.path.join(tmp, "a", "tests", "test_a.py"), PASS)
            write(os.path.join(tmp, "b", "tests", "test_b.sh"), "exit 0\n")
            result = self.run_main(tmp)
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertIn("All 2 suites passed.", result.stdout)

    def test_no_suites_is_a_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.run_main(tmp).returncode, 1)


if __name__ == "__main__":
    unittest.main()
