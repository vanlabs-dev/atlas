"""Every table of every store has a stated retention (change:
store-retention; audit 2026-12-07, P1).

A table that is in a schema and not in the store's `retention.json` fails
here, so a new table cannot grow without a decision.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "common"))

import atlas_store  # noqa: E402

# component -> (code that builds its whole schema on `c`, files that may
# hold the prune call)
STORES = {
    "repotrack": ("import atlas_repo as m\nc = m.open_store(db)\n",
                  ("atlas_repo.py",)),
    "knowledge": ("import atlas_kb as m\nc = m.open_store(db)\n",
                  ("atlas_kb.py",)),
    "livedata": ("import atlas_live as m\nc = m.open_store(db)\n"
                 "m.ensure_screener_schema(c)\n",
                 ("atlas_live.py",)),
    "telegram": ("import atlas_telegram as m\nimport atlas_health\n"
                 "c = m.open_store(db)\natlas_health.open_health(c)\n",
                 ("atlas_telegram.py",)),
    "fleet": ("import atlas_fleet as m\nimport atlas_fleet_index\n"
              "import atlas_fleet_metrics\nimport atlas_fleet_mining\n"
              "import atlas_fleet_signals\nimport atlas_fleet_orgrepos\n"
              "c = m.open_store(db)\n"
              "for part in (atlas_fleet_index, atlas_fleet_metrics,\n"
              "             atlas_fleet_mining, atlas_fleet_signals,\n"
              "             atlas_fleet_orgrepos):\n"
              "    part.ensure_schema(c)\n",
              ("atlas_fleet.py",)),
}
REPORT = (
    "import json\n"
    "rows = c.execute(\"SELECT name, sql FROM sqlite_master WHERE type = "
    "'table' AND name NOT LIKE 'sqlite_%'\").fetchall()\n"
    "virtual = [n for n, sql in rows if sql.upper().startswith("
    "'CREATE VIRTUAL')]\n"
    "tables = [n for n, _ in rows if n not in virtual and not any("
    "n.startswith(v + '_') for v in virtual)]\n"
    "print(json.dumps({t: [r[1] for r in c.execute("
    "'PRAGMA table_info(\"%s\")' % t)] for t in tables}))\n")


def schema_of(component):
    """{table: [columns]} of a new store, search-index tables left out."""
    with tempfile.TemporaryDirectory() as tmp:
        code = ("import sys\nsys.path.insert(0, %r)\ndb = %r\n%s%s" % (
            os.path.join(ROOT, component), os.path.join(tmp, "store.db"),
            STORES[component][0], REPORT))
        result = subprocess.run([sys.executable, "-c", code], cwd=tmp,
                                capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        raise AssertionError("%s schema: %s" % (component, result.stderr))
    return json.loads(result.stdout.strip().splitlines()[-1])


class RetentionPolicyTests(unittest.TestCase):
    def test_every_table_is_listed_and_nothing_else(self):
        for component in STORES:
            with self.subTest(component=component):
                policy = atlas_store.load_retention(
                    os.path.join(ROOT, component, "retention.json"))
                self.assertEqual(sorted(policy), sorted(schema_of(component)))

    def test_decision_records_are_kept_forever(self):
        records = {
            "repotrack": ("update_runs", "change_ranges", "audit"),
            "knowledge": ("intake_runs", "units", "audit"),
            "livedata": ("gate_events", "gate_state", "chain_param_events",
                         "spec_upgrades", "audit"),
            "telegram": ("events",),
            "fleet": ("signal_events", "signal_entries", "signal_outcomes",
                      "signal_adoptions", "signal_econ_verdicts",
                      "change_ranges", "epochs", "audit"),
        }
        for component, tables in records.items():
            policy = atlas_store.load_retention(
                os.path.join(ROOT, component, "retention.json"))
            for table in tables:
                with self.subTest(component=component, table=table):
                    self.assertEqual(policy[table], atlas_store.FOREVER)

    def test_a_limit_in_days_names_real_columns(self):
        for component in STORES:
            policy = atlas_store.load_retention(
                os.path.join(ROOT, component, "retention.json"))
            schema = schema_of(component)
            for table, rule in policy.items():
                if not isinstance(rule, dict) or "days" not in rule:
                    continue
                with self.subTest(component=component, table=table):
                    self.assertIn(rule["column"], schema[table])
                    if "keep_latest_per" in rule:
                        self.assertIn(rule["keep_latest_per"], schema[table])

    def test_a_store_with_a_limit_in_days_runs_the_prune_step(self):
        pruned = []
        for component, (_code, files) in STORES.items():
            policy = atlas_store.load_retention(
                os.path.join(ROOT, component, "retention.json"))
            if not any(isinstance(rule, dict) and "days" in rule
                       for rule in policy.values()):
                continue
            pruned.append(component)
            source = ""
            for name in files:
                with open(os.path.join(ROOT, component, name),
                          encoding="utf-8") as handle:
                    source += handle.read()
            with self.subTest(component=component):
                self.assertIn("atlas_store.prune(", source)
                self.assertIn("RETENTION_FILE", source)
        self.assertEqual(sorted(pruned), ["fleet", "livedata"])


if __name__ == "__main__":
    unittest.main()
