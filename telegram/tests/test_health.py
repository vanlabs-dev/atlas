"""Out-of-band health watch (changes: alert-delivery-reliability,
health-watch-timers): gateway, scan heartbeat, LLM, unit failure streaks,
stopped timers, stalled grounding job. No systemd, no network."""

import copy
import datetime
import json
import os
import sys
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_HERE))
sys.path.insert(0, _HERE)

import atlas_health as ah  # noqa: E402
import atlas_telegram as tg  # noqa: E402
from test_notifier import make_config  # noqa: E402

with open(os.path.join(_HERE, "fixtures", "gateway_state.json")) as _f:
    STATE = json.load(_f)
NOW = datetime.datetime(2026, 11, 3, 4, 3, tzinfo=datetime.timezone.utc)
ROOT = os.path.dirname(os.path.dirname(_HERE))


def systemd_time(moment):
    """A time as `systemctl show` prints it under TZ=UTC."""
    return moment.strftime("%a %Y-%m-%d %H:%M:%S UTC")


class FakeReaders(ah.Readers):
    def __init__(self):
        self.units = {"hermes-gateway.service": {
            "ActiveState": "active", "MainPID": "1808391", "NRestarts": "0"}}
        self.state = copy.deepcopy(STATE)
        self.logs = {}
        self.clock = NOW
        self.local = datetime.datetime(2026, 11, 3, 17, 3)
        # A timer not named in `units` fired at the current time, and the
        # grounding job just succeeded, unless a test says otherwise.
        self.grounding = "fresh"

    def show(self, unit, props, system=False):
        if unit.endswith(".timer") and unit not in self.units:
            return {"LastTriggerUSec": systemd_time(self.clock),
                    "ActiveState": "active", "LoadState": "loaded"}
        return dict(self.units.get(unit, {}))

    def read_text(self, path):
        if "gateway_state" in path:
            if self.state is None:
                return None
            if isinstance(self.state, str):
                return self.state
            return json.dumps(self.state)
        if path.endswith(os.path.join("grounding", "state.json")):
            if self.grounding == "fresh":
                return json.dumps({"last_success": self.clock.strftime(
                    "%Y-%m-%dT%H:%M:%SZ")})
            return self.grounding
        return None

    def tail(self, path, limit):
        return self.logs.get(os.path.basename(path), "")

    def now(self):
        return self.clock

    def now_local(self):
        return self.local


class Base(unittest.TestCase):
    def setUp(self):
        tg._SECRET_VALUES.clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.config = make_config(self.tmp.name)
        self.conn = tg.open_store(self.config["db"])
        ah.open_health(self.conn)
        self.readers = FakeReaders()
        self.sent = []
        self.deliver = True
        # Start every test with a fresh scan heartbeat.
        self.conn.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?)",
            (tg.SCAN_HEARTBEAT_KEY, NOW.isoformat()))
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def send(self, msg, event_class, event_id):
        if self.deliver:
            self.sent.append((event_id, msg.plain()))
        return self.deliver

    def tick(self, minutes=5):
        summary = ah.run_health(self.conn, self.config, self.send,
                                self.readers)
        self.readers.clock += datetime.timedelta(minutes=minutes)
        self.readers.local += datetime.timedelta(minutes=minutes)
        self.readers.state["updated_at"] = self.readers.clock.isoformat()
        return summary


class GatewayTests(Base):
    def test_healthy_gateway_is_silent(self):
        self.tick()
        self.tick()
        self.assertEqual(self.sent, [])

    def test_restart_does_not_page(self):
        self.tick()
        self.readers.units["hermes-gateway.service"]["NRestarts"] = "1"
        summary = self.tick()
        self.assertEqual(summary["gateway"]["reason"],
                         "the gateway service restarted")
        self.tick()
        self.assertEqual(self.sent, [])

    def test_down_two_ticks_pages_once_then_recovers(self):
        self.readers.units["hermes-gateway.service"]["ActiveState"] = (
            "activating")
        self.tick()
        self.assertEqual(self.sent, [])
        self.tick()
        self.tick()
        self.assertEqual(len(self.sent), 1)
        self.assertIn("The Hermes gateway is down", self.sent[0][1])
        self.assertIn("activating", self.sent[0][1])
        self.readers.units["hermes-gateway.service"]["ActiveState"] = (
            "active")
        self.tick()
        self.assertEqual(len(self.sent), 2)
        self.assertIn("The Hermes gateway is back", self.sent[1][1])
        self.assertTrue(self.sent[1][0].endswith(":recovered"))
        # A new outage pages again.
        self.readers.units["hermes-gateway.service"]["ActiveState"] = (
            "failed")
        self.tick()
        self.tick()
        self.assertEqual(len(self.sent), 3)

    def test_malformed_state_file(self):
        self.readers.state = "{not json"
        reason = ah.check_gateway(self.readers, self.conn,
                                  ah.health_config(self.config))
        self.assertEqual(reason, "Atlas cannot read the gateway state file")
        self.readers.state = None
        self.assertEqual(ah.check_gateway(self.readers, self.conn,
                                          ah.health_config(self.config)),
                         "Atlas cannot read the gateway state file")

    def test_state_fields(self):
        hcfg = ah.health_config(self.config)
        cases = [
            (("platforms", "telegram", "state"), "disconnected",
             "the gateway's Telegram link is disconnected"),
            (("platforms", "telegram", "needs_attention"), True,
             "the gateway's Telegram link needs attention"),
            (("pid",), 1, "the gateway state file is from another process"),
            (("gateway_state",), "stopping", "the gateway reports stopping"),
            (("updated_at",), "2026-11-03T03:00:00+00:00",
             "the gateway stopped updating its state 63 minutes ago"),
        ]
        for path, value, expected in cases:
            self.readers.state = copy.deepcopy(STATE)
            target = self.readers.state
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = value
            self.assertEqual(ah.check_gateway(self.readers, self.conn, hcfg),
                             expected, path)

    def test_pinned_shape_is_healthy(self):
        self.assertIsNone(ah.check_gateway(
            self.readers, self.conn, ah.health_config(self.config)))

    def test_unsent_page_retries_next_tick(self):
        self.readers.units["hermes-gateway.service"]["ActiveState"] = (
            "inactive")
        self.deliver = False
        self.tick()
        self.tick()
        self.deliver = True
        self.tick()
        self.assertEqual(len(self.sent), 1)


class ScanHeartbeatTests(Base):
    def test_stale_scan_pages_once(self):
        self.readers.clock = NOW + datetime.timedelta(hours=4)
        self.readers.state["updated_at"] = self.readers.clock.isoformat()
        self.tick()
        self.tick()
        scan = [s for s in self.sent if s[0].startswith("health:scan:")]
        self.assertEqual(len(scan), 1)
        self.assertIn("Atlas alerts are not being checked", scan[0][1])
        self.assertIn("atlas-alerts.service", scan[0][1])

    def test_fresh_deploy_waits_for_first_scan(self):
        self.conn.execute("DELETE FROM meta WHERE key = ?",
                          (tg.SCAN_HEARTBEAT_KEY,))
        self.tick(minutes=60)
        self.tick(minutes=60)
        self.assertEqual(self.sent, [])
        self.tick(minutes=120)
        self.tick()
        self.assertEqual(len([s for s in self.sent
                              if s[0].startswith("health:scan:")]), 1)


class LlmTests(Base):
    def test_expired_login_pages(self):
        self.readers.logs["agent.log"] = (
            "2026-11-03 16:00:01,000 INFO [x] agent.conversation_loop: "
            "API call #3: model=claude-opus-5-5 in=1 out=1\n"
            "2026-11-03 16:30:00,000 WARNING agent.conversation_loop: API "
            "call failed summary=Native API error: Failed to authenticate: "
            "OAuth session expired and could not be refreshed\n")
        self.tick()
        llm = [s for s in self.sent if s[0].startswith("health:llm:")]
        self.assertEqual(len(llm), 1)
        self.assertIn("the Claude login has expired", llm[0][1])
        self.assertNotIn("OAuth", llm[0][1])

    def test_success_after_failure_is_healthy(self):
        self.readers.logs["agent.log"] = (
            "2026-11-03 16:30:00,000 WARNING x: Failed to authenticate\n"
            "2026-11-03 16:40:00,000 INFO x: API call #1: model=m in=1\n")
        self.assertIsNone(ah.check_llm(self.readers, self.conn,
                                       ah.health_config(self.config)))

    def test_old_failure_outside_window_is_healthy(self):
        self.readers.logs["errors.log"] = (
            "2026-11-03 10:00:00,000 WARNING x: Failed to authenticate\n")
        self.assertIsNone(ah.check_llm(self.readers, self.conn,
                                       ah.health_config(self.config)))

    def _rewrite(self, event_id, note):
        tg.ledger_record(self.conn, event_id, "schema-drift",
                         (NOW - datetime.timedelta(minutes=10)).isoformat(),
                         None, "delivered", 1, None, rewrite=note)

    def test_single_fallback_is_healthy(self):
        self._rewrite("e1", "fallback:timeout: after 60s")
        self._rewrite("e2", "used")
        self.assertIsNone(ah.check_llm(self.readers, self.conn,
                                       ah.health_config(self.config)))

    def test_repeated_model_fallbacks_page(self):
        self._rewrite("e1", "fallback:model-error: exit 1")
        self._rewrite("e2", "fallback:timeout: after 60s")
        self.assertEqual(
            ah.check_llm(self.readers, self.conn,
                         ah.health_config(self.config)),
            "the plain-English rewrite failed 2 times in a row")

    def test_exposed_tools_page(self):
        # A call whose tool surface is not empty discards every rewrite;
        # that must reach the operator (change: rewrite-judge-lockdown).
        self._rewrite("e1", "fallback:tools-exposed: no init event")
        self._rewrite("e2", "fallback:tools-exposed: no init event")
        self.assertEqual(
            ah.check_llm(self.readers, self.conn,
                         ah.health_config(self.config)),
            "the plain-English rewrite failed 2 times in a row")


class UnitFailureTests(Base):
    def fail(self, unit="atlas-fleet.service", system=False):
        return ah.record_unit_failure(self.conn, unit, system,
                                      NOW.isoformat(), self.send)

    def test_three_failures_one_page(self):
        self.assertEqual(self.fail(), "paged")
        self.assertEqual(self.fail(), "counted")
        self.assertEqual(self.fail(), "counted")
        self.assertEqual(len(self.sent), 1)
        self.assertIn("Atlas job failed: atlas-fleet.service",
                      self.sent[0][1])
        self.assertIn("journalctl -b --user-unit=atlas-fleet.service",
                      self.sent[0][1])

    def test_fail_succeed_fail_pages_twice(self):
        self.fail()
        self.readers.units["atlas-fleet.service"] = {
            "Result": "success", "ActiveState": "inactive"}
        summary = self.tick()
        self.assertEqual(summary["units_closed"], ["atlas-fleet.service"])
        self.fail()
        self.assertEqual(len(self.sent), 2)

    def test_still_failed_keeps_streak(self):
        self.fail()
        self.readers.units["atlas-fleet.service"] = {
            "Result": "exit-code", "ActiveState": "failed"}
        self.tick()
        self.assertEqual(self.fail(), "counted")

    def test_system_unit_inspect_command(self):
        self.fail("atlas-dashboard.service", system=True)
        self.assertIn("journalctl -b -u atlas-dashboard.service",
                      self.sent[0][1])

    def test_unsent_page_is_retried_on_next_failure(self):
        self.deliver = False
        self.assertEqual(self.fail(), "unsent")
        self.deliver = True
        self.assertEqual(self.fail(), "paged")


class CliTests(unittest.TestCase):
    def test_health_and_unit_failed_commands(self):
        tg._SECRET_VALUES.clear()
        with tempfile.TemporaryDirectory() as tmp:
            env = os.path.join(tmp, "creds.env")
            with open(env, "w") as handle:
                handle.write("TELEGRAM_BOT_TOKEN=tok1234567890\n"
                             "TELEGRAM_ALERT_CHAT_ID=42\n")
            config = make_config(tmp, credential_env_files=[env])
            config["health"] = {
                "gateway_state_file": os.path.join(tmp, "missing.json"),
                "hermes_logs": []}
            sent = []

            def fake_send(msg, event_class, event_id=None, config=None,
                          poster=None):
                sent.append(event_id)
                return True
            original = tg.send_alert
            tg.send_alert = fake_send
            try:
                self.assertEqual(tg._cmd_unit_failed(
                    config, "atlas-probe.service", False), 0)
                self.assertEqual(tg._cmd_health(config), 0)
            finally:
                tg.send_alert = original
            self.assertTrue(sent[0].startswith(
                "unit-failure:atlas-probe.service:"))


class TemplateScrubTests(unittest.TestCase):
    """Every page this change sends must pass the scrubber, or it would turn
    into a withheld notice."""

    def test_all_templates_are_sendable(self):
        config = make_config(tempfile.gettempdir())
        _lex, glosses = tg.voice_maps(config)
        since = NOW.isoformat()
        msgs = []
        for check in (ah.CHECK_GATEWAY, ah.CHECK_SCAN, ah.CHECK_LLM,
                      ah.CHECK_DASHBOARD, ah.CHECK_GROUNDING,
                      ah.TIMER_PREFIX + "atlas-poll-chain-head.timer"):
            msgs.append(ah._outage_message(check, "the Claude login has "
                                           "expired", since))
            msgs.append(ah._recovery_message(check, since))
        sent = []
        conn = tg.open_store(os.path.join(tempfile.mkdtemp(), "t.db"))
        ah.open_health(conn)
        ah.record_unit_failure(conn, "atlas-upgrade.service", False, since,
                               lambda m, c, i: sent.append(m) or True)
        ah.record_unit_failure(conn, "atlas-dashboard.service", True, since,
                               lambda m, c, i: sent.append(m) or True)
        conn.close()
        msgs += sent
        msgs.append(tg.Message.from_dict(tg.withheld_event(
            config, "schema-drift", "schema-drift:42")["message"]))
        for msg in msgs:
            tg.assert_sendable(tg.render_plain(msg, 3500, glosses))
            tg.assert_sendable(tg.render_html(msg, 3500, glosses))


class DashboardTests(Base):
    def setUp(self):
        super().setUp()
        self.readers.units["atlas-dashboard.service"] = {
            "ActiveState": "active", "NRestarts": "0", "LoadState": "loaded"}

    def test_restart_loop_pages_once(self):
        self.tick()
        for n in range(1, 5):
            self.readers.units["atlas-dashboard.service"]["NRestarts"] = str(n)
            self.tick()
        board = [m for m in self.sent if m[0].startswith("health:dashboard:")]
        self.assertEqual(len(board), 1)
        self.assertIn("The Atlas LAN board is down", board[0][1])

    def test_not_installed_is_silent(self):
        self.readers.units["atlas-dashboard.service"] = {
            "LoadState": "not-found", "ActiveState": "inactive"}
        self.tick()
        self.tick()
        self.assertEqual(self.sent, [])


class HoursBase(Base):
    """Tests that run for hours: the alert scan keeps completing."""

    def tick(self, minutes=5):
        self.conn.execute("UPDATE meta SET value = ? WHERE key = ?",
                          (self.readers.clock.isoformat(),
                           tg.SCAN_HEARTBEAT_KEY))
        self.conn.commit()
        return super().tick(minutes)


class TimerTests(HoursBase):
    """change: health-watch-timers. A job that is no longer started."""

    FLEET = "atlas-fleet.timer"

    def fired(self, unit, hours_ago, state="active"):
        self.readers.units[unit] = {
            "LastTriggerUSec": systemd_time(
                self.readers.clock - datetime.timedelta(hours=hours_ago)),
            "ActiveState": state, "LoadState": "loaded"}

    def pages(self, unit):
        return [m for m in self.sent
                if m[0].startswith("health:timer:%s:" % unit)]

    def test_firing_timers_are_silent(self):
        for _ in range(3):
            summary = self.tick(minutes=60)
        self.assertEqual(self.sent, [])
        for unit in ah.DEFAULTS["timers"]:
            self.assertIsNone(summary["timer:" + unit]["reason"])

    def test_stopped_timer_pages_once_then_recovers(self):
        self.fired(self.FLEET, 2)
        self.tick(minutes=30)
        self.assertEqual(self.sent, [])  # 2 h: under the limit
        self.tick(minutes=30)
        self.tick(minutes=30)            # 3 h on the dot is not over it
        self.tick()
        self.tick()
        pages = self.pages(self.FLEET)
        self.assertEqual(len(pages), 1)
        self.assertEqual(len(self.sent), 1)  # no other timer paged
        text = pages[0][1]
        self.assertIn("An Atlas job is not being started: atlas-fleet.timer",
                      text)
        self.assertIn("the last start was 3 hours ago", text)
        self.assertIn("systemctl --user list-timers --all", text)
        del self.readers.units[self.FLEET]   # it fires again
        self.tick()
        self.assertEqual(len(self.sent), 2)
        self.assertTrue(self.sent[1][0].endswith(":recovered"))
        self.assertIn("An Atlas job is being started again: "
                      "atlas-fleet.timer", self.sent[1][1])
        self.tick()
        self.assertEqual(len(self.sent), 2)
        self.fired(self.FLEET, 4)            # a later stop pages again
        self.tick()
        self.assertEqual(len(self.pages(self.FLEET)), 3)

    def test_short_planned_stop_is_silent(self):
        self.fired("atlas-upgrade.timer", 0, state="inactive")
        for _ in range(4):
            self.tick()                      # stopped for 20 minutes
        del self.readers.units["atlas-upgrade.timer"]
        self.tick()
        self.assertEqual(self.sent, [])

    def test_stopped_state_is_named(self):
        self.fired(self.FLEET, 5, state="inactive")
        self.tick()
        self.assertIn("the last start was 5 hours ago and the timer is "
                      "inactive", self.pages(self.FLEET)[0][1])

    def test_two_stopped_timers_get_a_page_each(self):
        self.fired(self.FLEET, 4)
        self.tick()
        self.fired("atlas-probe.timer", 4)
        self.tick()
        self.assertEqual(len(self.pages(self.FLEET)), 1)
        self.assertEqual(len(self.pages("atlas-probe.timer")), 1)

    def test_unreadable_timer_pages_only_after_the_limit(self):
        for props, words in (
                ({}, "systemd gave no answer about it for 3 hours"),
                ({"LoadState": "not-found", "ActiveState": "inactive",
                  "LastTriggerUSec": ""}, "it is not installed"),
                ({"LoadState": "loaded", "ActiveState": "active",
                  "LastTriggerUSec": ""}, "it has not fired for 3 hours"),
                ({"LoadState": "loaded", "ActiveState": "active",
                  "LastTriggerUSec": "Mon 2026-11-03 17:03:00 NZDT"},
                 "it has not fired for 3 hours")):
            with self.subTest(props=props):
                self.sent.clear()
                self.conn.execute("DELETE FROM health_state")
                self.conn.execute(
                    "DELETE FROM meta WHERE key LIKE 'health:first_look:%'")
                self.conn.commit()
                self.readers.units[self.FLEET] = props
                self.tick(minutes=120)       # first look
                self.tick(minutes=65)
                self.assertEqual(self.sent, [])
                self.tick()
                self.assertEqual(len(self.pages(self.FLEET)), 1)
                self.assertIn(words, self.sent[0][1])

    def test_a_blip_after_months_does_not_page(self):
        self.readers.units[self.FLEET] = {}  # unreadable at the first look
        self.tick()
        del self.readers.units[self.FLEET]   # then healthy for a long time
        self.tick(minutes=60 * 24 * 60)
        self.readers.units[self.FLEET] = {}  # one empty answer
        self.tick()
        self.assertEqual(self.sent, [])

    def test_limit_comes_from_the_config(self):
        self.config["health"] = {"timers": {"atlas-backup.timer": 30}}
        self.fired("atlas-backup.timer", 29)
        self.fired(self.FLEET, 99)           # no longer watched
        summary = self.tick(minutes=120)
        self.assertEqual(self.sent, [])
        self.assertNotIn("timer:" + self.FLEET, summary)
        self.fired("atlas-backup.timer", 31)
        self.tick()
        self.assertEqual(len(self.pages("atlas-backup.timer")), 1)

    def test_timer_removed_from_config_closes_its_outage(self):
        self.fired(self.FLEET, 4)
        self.tick()
        self.assertEqual(len(self.sent), 1)
        self.config["health"] = {"timers": {}}
        self.tick()
        self.assertEqual(len(self.sent), 1)  # no recovery note, no row
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM health_state").fetchone()[0], 0)

    def test_systemd_time_parsing(self):
        self.assertEqual(
            ah._systemd_time("Mon 2026-12-07 00:10:02 UTC"),
            datetime.datetime(2026, 12, 7, 0, 10, 2,
                              tzinfo=datetime.timezone.utc))
        for bad in (None, "", "n/a", "Mon 2026-12-07 13:10:02 NZDT",
                    "Mon 2026-13-07 00:10:02 UTC", "2026-12-07 00:10:02"):
            self.assertIsNone(ah._systemd_time(bad), bad)

    def test_every_repo_timer_is_watched_or_a_named_exception(self):
        found = set()
        for _folder, dirs, files in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d not in (
                ".git", "node_modules", "var", "web")]
            found.update(n for n in files if n.endswith(".timer"))
        self.assertTrue(found)
        watched = set(ah.DEFAULTS["timers"])
        left_out = set(ah.UNWATCHED_TIMERS)
        self.assertEqual(found - watched - left_out, set(),
                         "add each to DEFAULTS['timers'] or, with a "
                         "reason, to UNWATCHED_TIMERS")
        self.assertEqual((watched | left_out) - found, set(),
                         "these timers are no longer in the repo")
        self.assertEqual(watched & left_out, set())

    def test_show_asks_systemd_for_utc(self):
        seen = {}

        def fake_run(cmd, **kwargs):
            seen.update(cmd=cmd, env=kwargs.get("env"))
            return type("Done", (), {
                "stdout": "LastTriggerUSec=Mon 2026-12-07 00:10:02 UTC\n"})()
        original = ah.subprocess.run
        ah.subprocess.run = fake_run
        try:
            props = ah.Readers().show("atlas-fleet.timer",
                                      ["LastTriggerUSec"])
        finally:
            ah.subprocess.run = original
        self.assertEqual(seen["env"]["TZ"], "UTC")
        self.assertEqual(seen["env"]["LC_ALL"], "C")
        self.assertIn("--user", seen["cmd"])
        self.assertIsNotNone(ah._systemd_time(props["LastTriggerUSec"]))


class GroundingTests(HoursBase):
    """change: health-watch-timers. The grounding job ends with status 0
    after a handled failure; its last good run is the signal."""

    def pages(self):
        return [m for m in self.sent
                if m[0].startswith("health:grounding:")]

    def last_success(self, hours_ago):
        self.readers.grounding = json.dumps({
            "last_run": self.readers.clock.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "last_error": "test: a suite failed",
            "last_success": (self.readers.clock - datetime.timedelta(
                hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")})

    def test_quiet_runs_are_silent(self):
        for _ in range(4):
            summary = self.tick(minutes=60)
        self.assertEqual(self.sent, [])
        self.assertIsNone(summary["grounding"]["reason"])

    def test_stalled_job_pages_once_then_recovers(self):
        self.last_success(2)
        self.tick(minutes=61)
        self.assertEqual(self.sent, [])
        self.tick()
        self.tick()
        self.assertEqual(len(self.pages()), 1)
        self.assertEqual(len(self.sent), 1)
        text = self.sent[0][1]
        self.assertIn("Chain grounding has stalled", text)
        self.assertIn("the last successful run was 3 hours ago", text)
        self.assertIn("GROUNDING.md is not being refreshed", text)
        self.assertIn("python3 grounding/atlas_grounding.py status", text)
        self.readers.grounding = "fresh"
        self.tick()
        self.assertEqual(len(self.sent), 2)
        self.assertIn("Chain grounding is running again", self.sent[1][1])

    def test_missing_or_malformed_state_pages_after_the_limit(self):
        for raw in (None, "{not json", "[]", '{"last_success": null}',
                    '{"last_success": "yesterday"}'):
            with self.subTest(raw=raw):
                self.sent.clear()
                self.conn.execute("DELETE FROM health_state")
                self.conn.execute(
                    "DELETE FROM meta WHERE key LIKE 'health:first_look:%'")
                self.conn.commit()
                self.readers.grounding = raw
                self.tick(minutes=179)
                self.tick(minutes=2)
                self.assertEqual(self.sent, [])
                self.tick()
                self.assertEqual(len(self.pages()), 1)
                self.assertIn("Atlas cannot read a successful run",
                              self.sent[0][1])

    def test_the_state_path_and_time_format_are_the_jobs_own(self):
        sys.path.insert(0, os.path.join(ROOT, "grounding"))
        import atlas_grounding as ag
        job = ag.Job(root=ROOT)
        self.assertEqual(
            tg.resolve(ah.DEFAULTS["grounding_state_file"], ROOT),
            job.state_path)
        self.assertEqual(ah._parse(ag.utc(NOW.timestamp())), NOW)


if __name__ == "__main__":
    unittest.main()
