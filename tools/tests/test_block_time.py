"""One definition of the chain's block time (change: one-block-time;
audit 2026-12-07, item A5). The fleet, the notifier and the site use the
figures of common/atlas_chain.py, and no module defines its own."""

import ast
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
for folder in ("common", "fleet", "telegram"):
    sys.path.insert(0, os.path.join(ROOT, folder))

import atlas_chain  # noqa: E402
import atlas_fleet_mining  # noqa: E402
import atlas_fleet_signals  # noqa: E402
import atlas_telegram  # noqa: E402
import atlas_telegram_messages  # noqa: E402

SKIP_DIRS = {"var", "node_modules", "__pycache__", "tests"}
OWNER = os.path.join("common", "atlas_chain.py")
# A name that holds a block time or a count of blocks in a day.
BLOCK_TIME_NAME = re.compile(r"BLOCKS?_(SECONDS|PER_DAY|MS|TIME)")


def python_files():
    for folder, dirs, files in os.walk(ROOT):
        dirs[:] = sorted(name for name in dirs
                         if name not in SKIP_DIRS and not name.startswith("."))
        for name in sorted(files):
            if name.endswith(".py"):
                yield os.path.join(folder, name)


def literal_block_times(path):
    """Top-level names that look like a block time and are set to a
    number written in the file."""
    with open(path, "r", encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    found = []
    for node in tree.body:
        if not (isinstance(node, ast.Assign)
                and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, (int, float))):
            continue
        for target in node.targets:
            if (isinstance(target, ast.Name)
                    and BLOCK_TIME_NAME.search(target.id)):
                found.append(target.id)
    return found


class BlockTimeTest(unittest.TestCase):
    def test_the_target_is_twelve_seconds_and_7200_blocks_a_day(self):
        self.assertEqual(atlas_chain.BLOCK_SECONDS, 12)
        self.assertEqual(atlas_chain.BLOCKS_PER_DAY, 7200)
        self.assertIsInstance(atlas_chain.BLOCKS_PER_DAY, int)
        self.assertEqual(atlas_chain.BLOCK_SECONDS_MEASURED, 12.015)

    def test_the_components_use_the_shared_figures(self):
        self.assertIs(atlas_fleet_mining.BLOCKS_PER_DAY,
                      atlas_chain.BLOCKS_PER_DAY)
        self.assertEqual(atlas_fleet_mining.ACTIVITY_WINDOW_BLOCKS,
                         7 * atlas_chain.BLOCKS_PER_DAY)
        self.assertIs(atlas_telegram_messages.BLOCKS_PER_DAY,
                      atlas_chain.BLOCKS_PER_DAY)
        self.assertIs(atlas_telegram.BLOCKS_PER_DAY,
                      atlas_chain.BLOCKS_PER_DAY)
        self.assertIs(atlas_fleet_signals.BLOCK_SECONDS_ASSUMED,
                      atlas_chain.BLOCK_SECONDS_MEASURED)

    def test_a_day_of_blocks_reads_as_one_day(self):
        self.assertEqual(atlas_telegram._block_days("7200"), "1 day")
        self.assertEqual(atlas_telegram._block_days("432000"), "60 days")

    def test_only_atlas_chain_writes_a_block_time_as_a_number(self):
        owners = {}
        for path in python_files():
            names = literal_block_times(path)
            if names:
                owners[os.path.relpath(path, ROOT)] = sorted(names)
        self.assertEqual(owners, {OWNER: ["BLOCK_SECONDS",
                                          "BLOCK_SECONDS_MEASURED"]})

    def test_the_site_counts_blocks_at_the_target(self):
        path = os.path.join(ROOT, "web", "src", "data", "block.ts")
        with open(path, "r", encoding="utf-8") as handle:
            match = re.search(r"^export const BLOCK_MS = ([\d_]+);$",
                              handle.read(), re.MULTILINE)
        self.assertIsNotNone(match, "BLOCK_MS not found in block.ts")
        self.assertEqual(int(match.group(1).replace("_", "")),
                         atlas_chain.BLOCK_SECONDS * 1000)


if __name__ == "__main__":
    unittest.main()
