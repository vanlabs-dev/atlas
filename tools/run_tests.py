#!/usr/bin/env python3
"""Run every Atlas test suite: one command for the README, CI and the
upgrade gate, so no suite can be skipped by one of them.

A suite is a `tests` directory, outermost only, that holds `test_*.py`
(run with `unittest discover`) or `test_*.sh` (each run with bash). `web/`
is a separate Node project with its own checks; `var/`, `openspec/`,
`triage/` and `.git/` hold no suites.

Every suite runs even when an earlier one fails. The exit status is 1 when
any suite fails, and also when no suite is found.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from typing import List, NamedTuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_TOP = (".git", "var", "openspec", "triage", "web", "node_modules")


class Suite(NamedTuple):
    path: str
    python: bool
    shell: List[str]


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
        dirs[:] = []
        python = any(n.startswith("test_") and n.endswith(".py")
                     for n in files)
        shell = sorted(n for n in files
                       if n.startswith("test_") and n.endswith(".sh"))
        if python or shell:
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
    for suite in suites:
        rel = os.path.relpath(suite.path, args.root)
        for cmd in commands(suite):
            label = rel if cmd[0] != "bash" else "%s/%s" % (rel, cmd[1])
            print("== %s" % label, flush=True)
            if subprocess.run(cmd, cwd=suite.path).returncode != 0:
                failed.append(label)
    total = sum(len(commands(s)) for s in suites)
    if failed:
        print("\nFAILED %d of %d: %s" % (len(failed), total,
                                          ", ".join(failed)))
        return 1
    print("\nAll %d suites passed." % total)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
