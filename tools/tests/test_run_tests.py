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
SKIP = ("import unittest\nclass T(unittest.TestCase):\n"
        "    def test_a(self): self.skipTest('no tool')\n"
        "    def test_b(self): self.skipTest('no tool')\n"
        "    def test_c(self): pass\n")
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

    def test_a_tests_dir_with_no_tests_is_searched_further(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(os.path.join(tmp, "a", "tests", "helper.py"), "")
            write(os.path.join(tmp, "a", "tests", "unit", "tests",
                               "test_a.py"), "")
            write(os.path.join(tmp, "b", "tests", "test_b.py"), "")
            write(os.path.join(tmp, "b", "tests", "more", "tests",
                               "test_c.py"), "")
            found = {os.path.relpath(s.path, tmp)
                     for s in run_tests.find_suites(tmp)}
            self.assertEqual(found, {
                os.path.join("a", "tests", "unit", "tests"),
                os.path.join("b", "tests")})  # below a suite: not searched

    def test_repo_suites_the_old_readme_loop_missed(self):
        found = {os.path.relpath(s.path, ROOT)
                 for s in run_tests.find_suites(ROOT)}
        for suite in ("hermes/memory/tests", "hermes/modelval/tests",
                      "hardening/apply/tests", "hermes/tests",
                      "upgrade/tests", "tools/tests"):
            self.assertIn(suite, found)
        self.assertNotIn("web/tests", found)


class RequiredToolTest(unittest.TestCase):
    """A test whose tool is missing skips, except where the tools are
    required."""

    def outcome(self, required):
        saved = os.environ.pop(run_tests.REQUIRE_ENV, None)
        if required:
            os.environ[run_tests.REQUIRE_ENV] = "1"
        try:
            run_tests.skip_unless_required(self, "no tool")
        finally:
            os.environ.pop(run_tests.REQUIRE_ENV, None)
            if saved is not None:
                os.environ[run_tests.REQUIRE_ENV] = saved

    def test_skips_by_default(self):
        with self.assertRaises(unittest.SkipTest):
            self.outcome(required=False)

    def test_fails_where_the_tools_are_required(self):
        with self.assertRaises(AssertionError) as ctx:
            self.outcome(required=True)
        self.assertIn("no tool", str(ctx.exception))
        self.assertNotIsInstance(ctx.exception, unittest.SkipTest)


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

    def test_skipped_tests_are_counted_per_suite(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(os.path.join(tmp, "a", "tests", "test_a.py"), SKIP)
            write(os.path.join(tmp, "b", "tests", "test_b.py"), PASS)
            write(os.path.join(tmp, "c", "tests", "test_c.py"),
                  SKIP + FAIL.replace("class T", "class F"))
            result = self.run_main(tmp)
            self.assertEqual(result.returncode, 1)
            self.assertIn("Skipped tests: a/tests 2, c/tests 2",
                          result.stdout)
            self.assertIn("FAILED 1 of 3: c/tests", result.stdout)

    def test_no_skip_is_said_plainly(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(os.path.join(tmp, "a", "tests", "test_a.py"), PASS)
            result = self.run_main(tmp)
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertIn("No test was skipped.", result.stdout)

    def test_suite_output_is_passed_through(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(os.path.join(tmp, "a", "tests", "test_a.py"),
                  PASS + "print('from the suite')\n")
            write(os.path.join(tmp, "b", "tests", "test_b.sh"),
                  "echo from the shell suite\n")
            result = self.run_main(tmp)
            self.assertIn("from the suite", result.stdout)
            self.assertIn("from the shell suite", result.stdout)
            self.assertIn("Ran 1 test", result.stdout)

    def test_no_suites_is_a_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.run_main(tmp).returncode, 1)


if __name__ == "__main__":
    unittest.main()
