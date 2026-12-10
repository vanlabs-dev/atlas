"""The sandbox settings of the job units (change: unit-sandbox; audit
2026-12-07, item O4). Three units carry them first; a unit added to the
list must keep them."""

import configparser
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SANDBOXED = (
    "sitedata/systemd/atlas-sitedata.service",
    "sitedata/systemd/atlas-sitelogos.service",
    "livedata/systemd/atlas-poll-chain-head.service",
    "telegram/systemd/atlas-alerts.service",
)
SETTINGS = {"NoNewPrivileges": "yes", "PrivateTmp": "yes"}
# The Pi boots with the memory controller off, so a memory limit would
# not be enforced. No unit may carry one until that changes (see
# docs/open-items.md), or the limit goes live untested after a reboot.
UNENFORCED = ("MemoryMax", "MemoryHigh", "MemorySwapMax")


def service_section(path):
    """The [Service] keys of a unit. A key that repeats (ExecStart) keeps
    its last value, which is enough for the keys read here."""
    parser = configparser.RawConfigParser(strict=False, interpolation=None)
    parser.optionxform = str
    with open(os.path.join(ROOT, path), "r", encoding="utf-8") as handle:
        parser.read_file(handle)
    return dict(parser.items("Service"))


def all_units():
    for folder, dirs, files in os.walk(ROOT):
        dirs[:] = sorted(name for name in dirs if name not in (
            "var", "node_modules") and not name.startswith("."))
        if os.path.basename(folder) != "systemd":
            continue
        for name in sorted(files):
            if name.endswith(".service"):
                yield os.path.relpath(os.path.join(folder, name), ROOT)


class UnitSandboxTest(unittest.TestCase):
    def test_the_sandboxed_units_carry_the_settings(self):
        for path in SANDBOXED:
            service = service_section(path)
            for key, value in SETTINGS.items():
                self.assertEqual(service.get(key), value,
                                 "%s: %s" % (path, key))

    def test_a_sandboxed_unit_is_a_user_unit_that_runs_from_the_repo(self):
        # PrivateTmp needs a user namespace in a user unit. A unit that
        # sets User= is a system unit and takes a different path.
        for path in SANDBOXED:
            service = service_section(path)
            self.assertNotIn("User", service, path)
            self.assertEqual(service.get("WorkingDirectory"),
                             "/home/pi/atlas", path)

    def test_no_unit_carries_a_memory_limit_the_device_cannot_enforce(self):
        units = list(all_units())
        self.assertIn(SANDBOXED[0], units)
        for path in units:
            service = service_section(path)
            for key in UNENFORCED:
                self.assertNotIn(key, service, "%s: %s" % (path, key))


if __name__ == "__main__":
    unittest.main()
