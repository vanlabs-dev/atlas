"""The deliberate Pi deploy (change: pi-deploy-step)."""

import fcntl
import os
import re
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import atlas_deploy as ad  # noqa: E402

HERMES_DIRECT = """mcp_servers:
  atlas-kb:
    command: /usr/bin/python3
    args:
      - {root}/knowledge/atlas_kb_server.py
    enabled: true
  atlas-repo:
    command: /usr/bin/python3
    args:
      - {root}/repotrack/atlas_repo_server.py
  atlas-live:
    command: /usr/bin/python3
    args:
      - {root}/livedata/atlas_live_server.py
  atlas-fleet:
    command: /usr/bin/python3
    args:
      - {root}/fleet/atlas_fleet_server.py
"""


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as handle:
        handle.write(text)


class Tree(unittest.TestCase):
    """A repo with three units, empty user and system unit dirs, and a
    Hermes config with direct entries."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.root = os.path.join(self.tmp, "atlas")
        self.user = os.path.join(self.tmp, "user")
        self.system = os.path.join(self.tmp, "system")
        os.makedirs(self.user)
        os.makedirs(self.system)
        write(self.unit("livedata", "atlas-probe.timer"),
              "[Timer]\nOnCalendar=hourly\n[Install]\nWantedBy=timers.target\n")
        write(self.unit("livedata", "atlas-probe.service"),
              "[Service]\nType=oneshot\n")
        write(self.unit("fleet", "atlas-dashboard.service"),
              "[Service]\nUser=pi\n[Install]\nWantedBy=multi-user.target\n")
        self.hermes = os.path.join(self.tmp, "config.yaml")
        write(self.hermes, HERMES_DIRECT.format(root=self.root))

    def unit(self, component, name):
        return os.path.join(self.root, component, "systemd", name)

    def install_all(self):
        for name, src in ad.repo_units(self.root).items():
            target = self.system if ad.placement(name) == "system" \
                else self.user
            shutil.copy(src, os.path.join(target, name))

    def states(self):
        return {u.name: u.state for u in ad.unit_inventory(
            self.root, self.user, self.system)}


class InventoryTest(Tree):
    def test_states(self):
        self.install_all()
        write(os.path.join(self.user, "atlas-probe.timer"), "old\n")
        os.remove(os.path.join(self.user, "atlas-probe.service"))
        os.remove(os.path.join(self.system, "atlas-dashboard.service"))
        os.symlink("/dev/null", os.path.join(self.system,
                                             "atlas-dashboard.service"))
        self.assertEqual(self.states(), {
            "atlas-probe.timer": "differs",
            "atlas-probe.service": "missing",
            "atlas-dashboard.service": "masked"})
        self.assertEqual(ad.drifted_units(self.root, self.user, self.system),
                         ["atlas-probe.service", "atlas-probe.timer"])

    def test_every_repo_unit_is_placed_correctly(self):
        units = ad.repo_units(ROOT)
        for name in ad.SYSTEM_UNITS:
            self.assertIn(name, units, "SYSTEM_UNITS names a missing unit")
        for name, path in units.items():
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            system_like = re.search(r"^User=", text, re.M) or \
                "WantedBy=multi-user.target" in text
            if system_like:
                self.assertIn(name, ad.SYSTEM_UNITS,
                              "%s looks like a system unit" % name)
            if name in ad.SYSTEM_UNITS and "@" not in name:
                self.assertTrue(system_like, name)


class StaleTest(Tree):
    def test_july_system_copy_and_masked_unit(self):
        self.install_all()
        write(os.path.join(self.system, "atlas-probe.timer"), "july\n")
        os.symlink("/dev/null", os.path.join(self.system, "atlas-subnt.timer"))
        write(os.path.join(self.user, "atlas-gone.service"), "x\n")
        stale, masked = ad.stale_units(self.root, self.user, self.system)
        by_path = {s.path: s for s in stale}
        july = by_path[os.path.join(self.system, "atlas-probe.timer")]
        self.assertIn("user unit", july.reason)
        self.assertTrue(july.command.startswith("sudo rm "))
        gone = by_path[os.path.join(self.user, "atlas-gone.service")]
        self.assertEqual(gone.reason, "not in the repo")
        self.assertNotIn("sudo", gone.command)
        self.assertEqual(masked, [os.path.join(self.system,
                                               "atlas-subnt.timer")])
        self.assertEqual(len(stale), 2)


class McpTest(Tree):
    def test_direct_entries_pass(self):
        self.assertEqual(ad.mcp_findings(self.root, self.hermes), [])

    def test_wrapped_and_missing(self):
        text = HERMES_DIRECT.format(root=self.root).replace(
            "      - %s/repotrack/atlas_repo_server.py" % self.root,
            "      - /x/readers.py\n      - wrap\n      - repo")
        text = text.split("  atlas-fleet:")[0]
        write(self.hermes, text)
        found = ad.mcp_findings(self.root, self.hermes)
        self.assertEqual(len(found), 2)
        self.assertTrue(found[0].startswith("atlas-repo: runs /usr/bin/python3"
                                            " /x/readers.py wrap repo"))
        self.assertIn("atlas-fleet: no entry", found[1])

    def test_unreadable_config_is_a_finding(self):
        self.assertEqual(len(ad.mcp_findings(
            self.root, os.path.join(self.tmp, "absent.yaml"))), 1)


class FakeJob:
    def __init__(self, unsafe=None, code=None):
        self.unsafe = unsafe
        self.code = code or []

    def gateway_unsafe(self):
        return self.unsafe

    def code_commits(self, old, new):
        return list(self.code)


class FakeDeploy(ad.Deploy):
    def __init__(self, tree, **kw):
        super().__init__(tree.root, tree.user, tree.system, tree.hermes,
                         out=self.lines.append if hasattr(self, "lines")
                         else None)
        self.lines = []
        self.out = self.lines.append
        self.calls = []
        self.sent = []
        self.clock = 0.0
        self.head = ["aaaaaaaa1111", "bbbbbbbb2222"]
        self.log = ["b222222 fix: thing", "c333333 docs: words"]
        self.dirty = ""
        self.ancestor = True
        self.busy_polls = 0
        self.restart_rc = 0
        self.active_after_restart = "active"
        self.enabled = {}
        self.job = FakeJob(**kw)

    def run(self, cmd, timeout=ad.GIT_TIMEOUT):
        self.calls.append(cmd)
        ok = ad.Result(0, "", "")
        if cmd[:2] == ["git", "status"]:
            return ad.Result(0, self.dirty, "")
        if cmd[:2] == ["git", "merge-base"]:
            return ad.Result(0 if self.ancestor else 1, "", "")
        if cmd[:3] == ["git", "rev-parse", "HEAD"]:
            return ad.Result(0, self.head[0] + "\n", "")
        if cmd[:2] == ["git", "pull"]:
            self.head = self.head[1:] or self.head
            return ok
        if cmd[:2] == ["git", "log"]:
            return ad.Result(0, "\n".join(self.log), "")
        if cmd[:3] == ["systemctl", "--user", "list-units"]:
            if self.busy_polls > 0:
                self.busy_polls -= 1
                return ad.Result(0, "atlas-alerts.service loaded activating "
                                    "start Atlas alerts\n", "")
            return ok
        if cmd[:3] == ["systemctl", "--user", "is-enabled"]:
            return ad.Result(0, self.enabled.get(cmd[3], "disabled"), "")
        if cmd[:3] == ["systemctl", "--user", "restart"]:
            return ad.Result(self.restart_rc, "", "")
        if cmd[:3] == ["systemctl", "--user", "is-active"]:
            return ad.Result(0, self.active_after_restart + "\n", "")
        return ok

    def sleep(self, seconds):
        self.clock += seconds

    def now(self):
        return self.clock

    def send(self, msg):
        self.sent.append(msg)
        return True

    def upgrade_job(self):
        return self.job


class PlanTest(Tree):
    def test_nothing_pending_exits_zero(self):
        self.install_all()
        deploy = FakeDeploy(self)
        deploy.log = []
        self.assertEqual(deploy.plan(), 0)
        self.assertIn("Nothing pending.", deploy.lines)

    def test_commits_and_drift_exit_non_zero(self):
        self.install_all()
        write(os.path.join(self.system, "atlas-dashboard.service"), "old\n")
        deploy = FakeDeploy(self, code=["b222222 fix: thing"])
        self.assertEqual(deploy.plan(), 1)
        text = "\n".join(deploy.lines)
        self.assertIn("Commits a pull would bring: 2", text)
        self.assertIn("  code b222222 fix: thing", text)
        self.assertIn("       c333333 docs: words", text)
        self.assertIn("sudo cp ~/atlas/fleet/systemd/atlas-dashboard.service",
                      text)
        self.assertIn("try-restart atlas-dashboard.service", text)

    def test_masked_alone_does_not_fail(self):
        self.install_all()
        os.symlink("/dev/null", os.path.join(self.system, "atlas-subnt.timer"))
        deploy = FakeDeploy(self)
        deploy.log = []
        self.assertEqual(deploy.plan(), 0)
        self.assertIn("Masked on purpose: %s" % os.path.join(
            self.system, "atlas-subnt.timer"), deploy.lines)


class ApplyTest(Tree):
    def mutating(self, deploy):
        return [c for c in deploy.calls
                if c[:2] == ["git", "pull"]
                or c[:3] == ["systemctl", "--user", "daemon-reload"]
                or c[:3] == ["systemctl", "--user", "restart"]]

    def test_lock_held_changes_nothing(self):
        deploy = FakeDeploy(self)
        os.makedirs(os.path.dirname(deploy.lock_path))
        holder = os.open(deploy.lock_path, os.O_CREAT | os.O_RDWR)
        self.addCleanup(os.close, holder)
        fcntl.flock(holder, fcntl.LOCK_EX)
        self.assertEqual(deploy.apply(), 1)
        self.assertEqual(self.mutating(deploy), [])
        self.assertIn("held the lock", deploy.lines[-1])

    def test_wait_for_running_service_then_deploy(self):
        self.install_all()
        deploy = FakeDeploy(self)
        deploy.busy_polls = 2
        self.assertEqual(deploy.apply(), 0)
        self.assertEqual(deploy.clock, 2 * ad.POLL)
        self.assertTrue(self.mutating(deploy))

    def test_wait_expires_changes_nothing(self):
        deploy = FakeDeploy(self)
        deploy.busy_polls = 10 ** 6
        self.assertEqual(deploy.apply(), 1)
        self.assertEqual(self.mutating(deploy), [])
        self.assertIn("atlas-alerts.service", deploy.lines[-1])

    def test_dirty_tree_changes_nothing(self):
        deploy = FakeDeploy(self)
        deploy.dirty = " M livedata/atlas_live.py\n"
        self.assertEqual(deploy.apply(), 1)
        self.assertEqual(self.mutating(deploy), [])
        self.assertIn("livedata/atlas_live.py", deploy.lines[-1])

    def test_local_commits_change_nothing(self):
        deploy = FakeDeploy(self)
        deploy.ancestor = False
        self.assertEqual(deploy.apply(), 1)
        self.assertEqual(self.mutating(deploy), [])

    def test_units_installed_without_enablement_or_system_writes(self):
        self.install_all()
        write(os.path.join(self.user, "atlas-probe.timer"), "old\n")
        os.remove(os.path.join(self.user, "atlas-probe.service"))
        write(os.path.join(self.system, "atlas-dashboard.service"), "old\n")
        deploy = FakeDeploy(self)
        self.assertEqual(deploy.apply(), 0)
        self.assertEqual(self.states()["atlas-probe.timer"], "equal")
        self.assertEqual(self.states()["atlas-probe.service"], "equal")
        with open(os.path.join(self.system, "atlas-dashboard.service")) as h:
            self.assertEqual(h.read(), "old\n")
        reloads = [c for c in deploy.calls
                   if c == ["systemctl", "--user", "daemon-reload"]]
        self.assertEqual(len(reloads), 1)
        for call in deploy.calls:
            self.assertFalse(set(call) & {"enable", "disable", "start",
                                          "stop", "sudo"}, call)
        text = "\n".join(deploy.lines)
        self.assertIn("Not enabled (operator decides): atlas-probe.timer",
                      text)
        self.assertIn("Operator: sudo cp ~/atlas/fleet/systemd/"
                      "atlas-dashboard.service", text)

    def test_code_deploy_restarts_idle_gateway(self):
        self.install_all()
        deploy = FakeDeploy(self, code=["b222222 fix: thing"])
        self.assertEqual(deploy.apply(), 0)
        self.assertIn(["systemctl", "--user", "restart", "hermes-gateway"],
                      deploy.calls)
        self.assertIn("Gateway: restarted", deploy.lines)

    def test_busy_gateway_is_not_restarted(self):
        self.install_all()
        deploy = FakeDeploy(self, unsafe="the gateway is busy",
                            code=["b222222 fix: thing"])
        self.assertEqual(deploy.apply(), 0)
        self.assertNotIn(["systemctl", "--user", "restart",
                          "hermes-gateway"], deploy.calls)
        self.assertIn("Gateway: needed: the gateway is busy", deploy.lines)
        self.assertIn("/restart", deploy.sent[0].next_action)

    def test_failed_restart_is_reported(self):
        self.install_all()
        deploy = FakeDeploy(self, code=["b222222 fix: thing"])
        deploy.active_after_restart = "failed"
        self.assertEqual(deploy.apply(), 0)
        self.assertIn("Gateway: needed: the restart did not bring the "
                      "gateway back", deploy.lines)

    def test_docs_only_deploy_does_not_restart(self):
        self.install_all()
        deploy = FakeDeploy(self, code=[])
        self.assertEqual(deploy.apply(), 0)
        self.assertNotIn(["systemctl", "--user", "restart",
                          "hermes-gateway"], deploy.calls)


class ReportTest(Tree):
    def test_one_report_lists_commits_units_and_owed_steps(self):
        self.install_all()
        write(os.path.join(self.user, "atlas-probe.timer"), "old\n")
        write(os.path.join(self.system, "atlas-dashboard.service"), "old\n")
        deploy = FakeDeploy(self)
        deploy.log = ["%07x commit %d" % (n, n) for n in range(11)]
        deploy.enabled["atlas-probe.timer"] = "enabled"
        self.assertEqual(deploy.apply(), 0)
        self.assertEqual(len(deploy.sent), 1)
        msg = deploy.sent[0]
        text = msg.plain()
        self.assertEqual(msg.severity, "watch")
        self.assertIn("commit 0", text)
        self.assertIn("and 3 more", text)
        self.assertIn("Units installed: atlas-probe.timer", text)
        self.assertNotIn("not enabled", text)
        self.assertIn("1 step(s) need sudo", text)
        self.assertIn("atlas_deploy.py plan", text)

    def test_clean_deploy_is_done_severity(self):
        self.install_all()
        deploy = FakeDeploy(self)
        self.assertEqual(deploy.apply(), 0)
        self.assertEqual(deploy.sent[0].severity, "done")

    def test_no_change_sends_nothing(self):
        self.install_all()
        deploy = FakeDeploy(self)
        deploy.head = ["aaaaaaaa1111"]
        self.assertEqual(deploy.apply(), 0)
        self.assertEqual(deploy.sent, [])


if __name__ == "__main__":
    unittest.main()
