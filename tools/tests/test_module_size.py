"""No source file is over 3,000 lines (change: split-large-modules; audit
2026-12-07, item M2-4). A file near the limit is split by responsibility
before it grows past it."""

import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
MAX_LINES = 3000
SOURCE_SUFFIXES = (".py", ".sh", ".ts", ".tsx", ".mjs", ".css")
SKIP_DIRS = {"var", "node_modules", "__pycache__"}


def source_files():
    for folder, dirs, files in os.walk(ROOT):
        dirs[:] = sorted(name for name in dirs
                         if name not in SKIP_DIRS and not name.startswith("."))
        for name in sorted(files):
            if name.endswith(SOURCE_SUFFIXES):
                yield os.path.join(folder, name)


def line_count(path):
    with open(path, "rb") as handle:
        return sum(1 for _ in handle)


class ModuleSizeTest(unittest.TestCase):
    def test_the_scan_finds_the_source_files(self):
        found = {os.path.relpath(path, ROOT) for path in source_files()}
        self.assertIn(os.path.join("livedata", "atlas_live.py"), found)
        self.assertIn(os.path.join("telegram", "atlas_telegram.py"), found)
        self.assertIn(os.path.join("tools", "run_tests.py"), found)

    def test_no_source_file_is_over_the_limit(self):
        over = {os.path.relpath(path, ROOT): count
                for path, count in ((path, line_count(path))
                                    for path in source_files())
                if count > MAX_LINES}
        self.assertEqual(over, {})


if __name__ == "__main__":
    unittest.main()
