#!/usr/bin/env python3
"""Run every Atlas test suite: one command for the README, CI and the
upgrade gate, so no suite can be skipped by one of them.

A suite is a `tests` directory that holds `test_*.py` (run with `unittest
discover`) or `test_*.sh` (each run with bash). Below a suite nothing else
is looked for; a `tests` directory with no test file of its own is searched
further. `web/` is a separate Node project with its own checks; `var/`,
`openspec/`, `triage/` and `.git/` hold no suites.

Every suite runs even when an earlier one fails. The exit status is 1 when
any suite fails, and also when no suite is found. The last lines count the
tests that were skipped, per suite, so a check that stopped running shows.

A test that needs a tool the machine may lack (bubblewrap, gitleaks) skips
without it. With ATLAS_REQUIRE_INTEGRATION=1, as in CI, such a test fails
instead: there the tools are installed, and a skip would hide a broken gate.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import unittest
from typing import List, NamedTuple, NoReturn, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_TOP = (".git", "var", "openspec", "triage", "web", "node_modules")
REQUIRE_ENV = "ATLAS_REQUIRE_INTEGRATION"
# unittest's last line: "OK (skipped=2)" or "FAILED (failures=1, skipped=2)".
_SKIPPED = re.compile(r"^(?:OK|FAILED) \(.*\bskipped=(\d+)")


class Suite(NamedTuple):
    path: str
    python: bool
    shell: List[str]


def skip_unless_required(test: unittest.TestCase, reason: str) -> NoReturn:
    """Skip a test whose tool is missing here. Where the tools are
    required (ATLAS_REQUIRE_INTEGRATION=1, set in CI) fail it instead."""
    if os.environ.get(REQUIRE_ENV) == "1":
        test.fail("%s, and %s=1 requires this test" % (reason, REQUIRE_ENV))
    test.skipTest(reason)


def find_suites(tree: str) -> List[Suite]:
    """Every outermost `tests` directory under tree that holds tests."""
    found: List[Suite] = []
    for current, dirs, files in os.walk(tree):
        rel = os.path.relpath(current, tree)
        if rel.split(os.sep)[0] in SKIP_TOP:
            dirs[:] = []
            continue
        dirs.sort()
        if os.path.basename(current) != "tests":
            continue
        python = any(n.startswith("test_") and n.endswith(".py")
                     for n in files)
        shell = sorted(n for n in files
                       if n.startswith("test_") and n.endswith(".sh"))
        if python or shell:
            dirs[:] = []
            found.append(Suite(current, python, shell))
    return sorted(found)


def python_dirs(tree: str) -> List[str]:
    return [s.path for s in find_suites(tree) if s.python]


def commands(suite: Suite) -> List[List[str]]:
    cmds: List[List[str]] = []
    if suite.python:
        cmds.append([sys.executable, "-m", "unittest", "discover", "-s", "."])
    cmds.extend(["bash", name] for name in suite.shell)
    return cmds


def run_suite_command(cmd: List[str], cwd: str) -> Tuple[int, int]:
    """Run one suite command and pass its output through as it comes.
    Returns (exit status, tests skipped)."""
    skipped = 0
    env = dict(os.environ, PYTHONUNBUFFERED="1")
    with subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True,
                          errors="replace") as proc:
        assert proc.stdout is not None
        for line in proc.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
            match = _SKIPPED.match(line)
            if match:
                skipped += int(match.group(1))
        return proc.wait(), skipped


def main(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=ROOT)
    parser.add_argument("--list", action="store_true",
                        help="print the suites and exit")
    args = parser.parse_args(argv)
    suites = find_suites(args.root)
    if not suites:
        print("no test suites found under %s" % args.root, file=sys.stderr)
        return 1
    if args.list:
        for suite in suites:
            for cmd in commands(suite):
                print("%s: %s" % (os.path.relpath(suite.path, args.root),
                                  " ".join(cmd[-1:] if cmd[0] == "bash"
                                           else ["unittest"])))
        return 0
    failed: List[str] = []
    skips: List[str] = []
    for suite in suites:
        rel = os.path.relpath(suite.path, args.root)
        for cmd in commands(suite):
            label = rel if cmd[0] != "bash" else "%s/%s" % (rel, cmd[1])
            print("== %s" % label, flush=True)
            status, skipped = run_suite_command(cmd, suite.path)
            if status != 0:
                failed.append(label)
            if skipped:
                skips.append("%s %d" % (label, skipped))
    total = sum(len(commands(s)) for s in suites)
    print()
    if skips:
        print("Skipped tests: %s" % ", ".join(skips))
    else:
        print("No test was skipped.")
    if failed:
        print("FAILED %d of %d: %s" % (len(failed), total,
                                       ", ".join(failed)))
        return 1
    print("All %d suites passed." % total)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
