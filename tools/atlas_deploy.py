#!/usr/bin/env python3
"""Deliberate deploy of `main` to the Pi (change: pi-deploy-step).

    python3 tools/atlas_deploy.py plan    # read-only: what a deploy changes
    python3 tools/atlas_deploy.py apply   # pull, sync user units, restart

`plan` fetches, then lists the commits a pull would bring (code commits
marked), every repo unit whose installed copy is missing or differs, stale
installed units, masked units, and Hermes MCP entries that do not start a
repo server directly. It exits 0 only when nothing is pending.

`apply` holds the lock the upgrade and grounding jobs share, waits until no
Atlas service runs, pulls fast-forward only, installs changed and missing
user units, reloads the user manager once, restarts the Hermes gateway when
code changed and the gateway is idle, and sends one report. It never runs
`sudo`, never enables or disables a unit, and never forces anything:
system-unit and stale-unit steps are printed for the operator.
"""

from __future__ import annotations

import argparse
import fcntl
import glob
import os
import sys
import time
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
USER_DIR = os.path.expanduser("~/.config/systemd/user")
SYSTEM_DIR = "/etc/systemd/system"
HERMES_CONFIG = os.path.join(os.environ.get("HERMES_HOME")
                             or os.path.expanduser("~/.hermes"),
                             "config.yaml")
PYTHON = "/usr/bin/python3"
# The only repo units installed system-wide; every other one is a user unit.
SYSTEM_UNITS = frozenset(("atlas-dashboard.service",
                          "atlas-notify-failure-sys@.service"))
MCP_SERVERS = {"atlas-kb": "knowledge/atlas_kb_server.py",
               "atlas-repo": "repotrack/atlas_repo_server.py",
               "atlas-live": "livedata/atlas_live_server.py",
               "atlas-fleet": "fleet/atlas_fleet_server.py"}
LOCK_WAIT = 20 * 60
IDLE_WAIT = 15 * 60
POLL = 10
COMMITS_SHOWN = 8
GIT_TIMEOUT = 120


class Result(NamedTuple):
    rc: int
    out: str
    err: str


class Unit(NamedTuple):
    name: str
    source: str     # repo file
    placement: str  # "user" or "system"
    installed: str  # installed path for that placement
    state: str      # "equal", "differs", "missing", "masked"


class Stale(NamedTuple):
    path: str
    reason: str
    command: str


class Refused(Exception):
    """apply changed nothing; the message says why."""


# ---------------------------------------------------------------------------
# Units
# ---------------------------------------------------------------------------

def placement(name: str) -> str:
    return "system" if name in SYSTEM_UNITS else "user"


def repo_units(root: str) -> Dict[str, str]:
    """Unit file name -> repo path, from every `<component>/systemd/`."""
    found: Dict[str, str] = {}
    for path in sorted(glob.glob(os.path.join(root, "*", "systemd", "*"))):
        if path.endswith((".service", ".timer")) and os.path.isfile(path):
            found[os.path.basename(path)] = path
    return found


def _masked(path: str) -> bool:
    return os.path.islink(path) and os.readlink(path) == "/dev/null"


def _read(path: str) -> Optional[bytes]:
    try:
        with open(path, "rb") as handle:
            return handle.read()
    except OSError:
        return None


def unit_inventory(root: str, user_dir: str = USER_DIR,
                   system_dir: str = SYSTEM_DIR) -> List[Unit]:
    units: List[Unit] = []
    for name, source in repo_units(root).items():
        where = placement(name)
        installed = os.path.join(system_dir if where == "system"
                                 else user_dir, name)
        if _masked(installed):
            state = "masked"
        else:
            current = _read(installed)
            if current is None:
                state = "missing"
            else:
                state = "equal" if current == _read(source) else "differs"
        units.append(Unit(name, source, where, installed, state))
    return units


def drifted(units: List[Unit]) -> List[Unit]:
    return [u for u in units if u.state in ("missing", "differs")]


def drifted_units(root: str, user_dir: str = USER_DIR,
                  system_dir: str = SYSTEM_DIR) -> List[str]:
    """Names of repo units whose installed copy is missing or differs.
    Read-only; the upgrade job reports these after its pull."""
    return [u.name for u in drifted(unit_inventory(root, user_dir,
                                                   system_dir))]


def _installed_atlas(directory: str) -> List[str]:
    try:
        names = os.listdir(directory)
    except OSError:
        return []
    return sorted(n for n in names if n.startswith("atlas-")
                  and n.endswith((".service", ".timer"))
                  and not os.path.isdir(os.path.join(directory, n)))


def stale_units(root: str, user_dir: str = USER_DIR,
                system_dir: str = SYSTEM_DIR
                ) -> Tuple[List[Stale], List[str]]:
    """(stale installed units with the command that removes them, masked
    unit paths). Masked units are deliberate and never count as drift."""
    repo = repo_units(root)
    stale: List[Stale] = []
    masked: List[str] = []
    for directory, where in ((system_dir, "system"), (user_dir, "user")):
        for name in _installed_atlas(directory):
            path = os.path.join(directory, name)
            if _masked(path):
                masked.append(path)
                continue
            if name not in repo:
                reason = "not in the repo"
            elif placement(name) != where:
                reason = "the repo installs it as a %s unit" % placement(name)
            else:
                continue
            if where == "system":
                command = "sudo rm %s && sudo systemctl daemon-reload" % path
            else:
                command = "rm %s && systemctl --user daemon-reload" % path
            stale.append(Stale(path, reason, command))
    return stale, masked


def system_commands(units: List[Unit], root: str) -> List[str]:
    """Operator commands for system units that are missing or differ."""
    commands = []
    for unit in drifted(units):
        if unit.placement != "system":
            continue
        rel = os.path.relpath(unit.source, root)
        line = "sudo cp ~/atlas/%s %s/ && sudo systemctl daemon-reload" % (
            rel, os.path.dirname(unit.installed))
        if unit.name.endswith(".service") and "@" not in unit.name:
            line += " && sudo systemctl try-restart %s" % unit.name
        commands.append(line)
    return commands


# ---------------------------------------------------------------------------
# Hermes MCP registration
# ---------------------------------------------------------------------------

def _yaml_lite() -> Any:
    sys.path.insert(0, os.path.join(ROOT, "hermes", "memory"))
    import atlas_memory_verify as amv  # noqa: E402
    return amv


def mcp_findings(root: str, config_path: str = HERMES_CONFIG) -> List[str]:
    """One line per Atlas MCP entry that does not start its repo server
    directly with the system Python. Empty when all four are direct."""
    try:
        with open(config_path, "r", encoding="utf-8") as handle:
            text = handle.read()
    except OSError as exc:
        return ["cannot read %s: %s" % (config_path, exc.strerror)]
    amv = _yaml_lite()
    scalars = amv.parse_config_scalars(text)
    lists = amv.parse_config_lists(text)
    findings = []
    for name, script in MCP_SERVERS.items():
        want = [os.path.join(root, script)]
        key = "mcp_servers.%s" % name
        command = scalars.get(key + ".command")
        args = lists.get(key + ".args")
        if command is None and args is None:
            findings.append("%s: no entry; it should run %s %s"
                            % (name, PYTHON, want[0]))
        elif command != PYTHON or args != want:
            findings.append("%s: runs %s %s; it should run %s %s" % (
                name, command, " ".join(args or []), PYTHON, want[0]))
    return findings


# ---------------------------------------------------------------------------
# The deploy
# ---------------------------------------------------------------------------

class Deploy:
    """`run`, `sleep`, `now` and `send` are the seams the tests replace."""

    def __init__(self, root: str = ROOT, user_dir: str = USER_DIR,
                 system_dir: str = SYSTEM_DIR,
                 hermes_config: str = HERMES_CONFIG,
                 out: Callable[[str], None] = print) -> None:
        self.root = root
        self.user_dir = user_dir
        self.system_dir = system_dir
        self.hermes_config = hermes_config
        self.out = out
        self.lock_path = os.path.join(root, "var", "upgrade", "lock")

    # -- seams --------------------------------------------------------------

    def run(self, cmd: List[str], timeout: int = GIT_TIMEOUT) -> Result:
        import subprocess
        try:
            proc = subprocess.run(cmd, cwd=self.root, capture_output=True,
                                  text=True, errors="replace",
                                  timeout=timeout, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return Result(124, "", "timed out after %ds" % timeout)
        except OSError as exc:
            return Result(127, "", str(exc))
        return Result(proc.returncode, proc.stdout, proc.stderr)

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)

    def now(self) -> float:
        return time.monotonic()

    def send(self, msg: Any) -> bool:
        tg = self.tg()
        try:
            return tg.send_alert(msg, "deploy-applied")
        except tg.FatalTelegramError as exc:
            self.out("telegram: %s" % tg.redact(str(exc)))
            return False

    # -- helpers ------------------------------------------------------------

    def tg(self) -> Any:
        sys.path.insert(0, os.path.join(ROOT, "telegram"))
        import atlas_telegram as tg  # noqa: E402
        return tg

    def au(self) -> Any:
        sys.path.insert(0, os.path.join(ROOT, "upgrade"))
        import atlas_upgrade  # noqa: E402
        return atlas_upgrade

    def upgrade_job(self) -> Any:
        job = self.au().Job(root=self.root)
        job.run = lambda cmd, cwd, timeout, env=None: self.run(cmd, timeout)
        job.sleep = self.sleep
        return job

    def git(self, *args: str) -> str:
        result = self.run(["git"] + list(args))
        if result.rc != 0:
            raise Refused("git %s failed: %s" % (
                args[0], (result.err or result.out).strip()[:300]))
        return result.out

    def commits(self, old: str, new: str) -> Tuple[List[str], List[str]]:
        """(every commit, code commits) in old..new, by the upgrade job's
        rule for what counts as code."""
        every = self.git("log", "--format=%h %s",
                         "%s..%s" % (old, new)).splitlines()
        code = self.upgrade_job().code_commits(old, new) if every else []
        return every, code

    # -- plan ---------------------------------------------------------------

    def plan(self) -> int:
        pending = False
        self.git("fetch", "-q", "origin")
        every, code = self.commits("HEAD", "origin/main")
        self.out("Commits a pull would bring: %d" % len(every))
        codeset = set(code)
        for line in every:
            self.out("  %s %s" % ("code" if line in codeset else "    ", line))
        pending |= bool(every)

        units = unit_inventory(self.root, self.user_dir, self.system_dir)
        drift = drifted(units)
        self.out("Units missing or differing from the repo: %d" % len(drift))
        for unit in drift:
            self.out("  %-8s %-6s %s" % (unit.state, unit.placement,
                                         unit.installed))
        for command in system_commands(units, self.root):
            self.out("    operator: %s" % command)
        pending |= bool(drift)

        stale, masked = stale_units(self.root, self.user_dir,
                                    self.system_dir)
        self.out("Stale installed units: %d" % len(stale))
        for item in stale:
            self.out("  %s (%s)\n    operator: %s" % (item.path, item.reason,
                                                     item.command))
        pending |= bool(stale)
        for path in masked:
            self.out("Masked on purpose: %s" % path)

        findings = mcp_findings(self.root, self.hermes_config)
        self.out("Hermes MCP entries not direct: %d" % len(findings))
        for line in findings:
            self.out("  " + line)
        pending |= bool(findings)

        self.out("Pending: yes" if pending else "Nothing pending.")
        return 1 if pending else 0

    # -- apply --------------------------------------------------------------

    def acquire_lock(self) -> int:
        os.makedirs(os.path.dirname(self.lock_path), exist_ok=True)
        fd = os.open(self.lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        deadline = self.now() + LOCK_WAIT
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return fd
            except BlockingIOError:
                if self.now() >= deadline:
                    os.close(fd)
                    raise Refused("the upgrade or grounding job held the "
                                  "lock for %d minutes" % (LOCK_WAIT // 60))
                self.sleep(POLL)

    def running_services(self) -> List[str]:
        result = self.run(["systemctl", "--user", "list-units",
                           "atlas-*.service", "--state=active,activating",
                           "--no-legend", "--plain"])
        return [line.split()[0] for line in result.out.splitlines()
                if line.strip()]

    def wait_idle(self) -> None:
        deadline = self.now() + IDLE_WAIT
        while True:
            busy = self.running_services()
            if not busy:
                return
            if self.now() >= deadline:
                raise Refused("still running after %d minutes: %s"
                              % (IDLE_WAIT // 60, ", ".join(busy)))
            self.sleep(POLL)

    def check_tree(self) -> None:
        dirty = self.git("status", "--porcelain").splitlines()
        if dirty:
            raise Refused("the live tree has uncommitted changes: %s"
                          % ", ".join(line[3:] for line in dirty[:10]))
        self.git("fetch", "-q", "origin")
        if self.run(["git", "merge-base", "--is-ancestor", "HEAD",
                     "origin/main"]).rc != 0:
            raise Refused("the live tree has commits that origin/main "
                          "does not")

    def install_user_units(self, units: List[Unit]) -> List[str]:
        installed = []
        for unit in drifted(units):
            if unit.placement != "user":
                continue
            os.makedirs(os.path.dirname(unit.installed), exist_ok=True)
            data = _read(unit.source)
            if data is None:
                continue
            temporary = unit.installed + ".atlas-deploy.tmp"
            with open(temporary, "wb") as handle:
                handle.write(data)
            os.replace(temporary, unit.installed)
            installed.append(unit.name)
        if installed:
            self.run(["systemctl", "--user", "daemon-reload"])
        return installed

    def not_enabled(self, names: List[str]) -> List[str]:
        """Installed units with an [Install] section that are not enabled:
        a new timer runs only after the operator enables it."""
        result = []
        for name in names:
            source = repo_units(self.root).get(name)
            text = (_read(source) or b"").decode("utf-8", "replace") \
                if source else ""
            if "[Install]" not in text or "@" in name:
                continue
            state = self.run(["systemctl", "--user", "is-enabled",
                              name]).out.strip()
            if state not in ("enabled", "static", "masked", "linked"):
                result.append(name)
        return result

    def restart_gateway(self) -> Optional[str]:
        """None when the gateway restarted; otherwise why it did not."""
        au = self.au()
        why = self.upgrade_job().gateway_unsafe()
        if why is not None:
            return why
        if self.run(["systemctl", "--user", "restart",
                     au.GATEWAY_UNIT]).rc == 0:
            for _ in range(au.RESTART_CONFIRM_TRIES):
                if self.run(["systemctl", "--user", "is-active",
                             au.GATEWAY_UNIT]).out.strip() == "active":
                    return None
                self.sleep(au.RESTART_CONFIRM_PAUSE)
        return "the restart did not bring the gateway back"

    def apply(self) -> int:
        try:
            fd = self.acquire_lock()
        except Refused as exc:
            self.out("apply refused: %s" % exc)
            return 1
        try:
            return self._apply_locked()
        except Refused as exc:
            self.out("apply refused: %s" % exc)
            return 1
        finally:
            os.close(fd)

    def _apply_locked(self) -> int:
        self.wait_idle()
        self.check_tree()
        old = self.git("rev-parse", "HEAD").strip()
        self.git("pull", "-q", "--ff-only", "origin", "main")
        new = self.git("rev-parse", "HEAD").strip()
        every, code = self.commits(old, new) if old != new else ([], [])

        units = unit_inventory(self.root, self.user_dir, self.system_dir)
        installed = self.install_user_units(units)
        idle_new = self.not_enabled(installed)
        owed = system_commands(units, self.root)
        stale, _masked_paths = stale_units(self.root, self.user_dir,
                                           self.system_dir)
        owed += [item.command for item in stale]

        restart: Optional[str] = None
        if code:
            why = self.restart_gateway()
            restart = "restarted" if why is None else "needed: %s" % why

        self.out("Deployed %d commit(s), %s -> %s" % (len(every), old[:8],
                                                     new[:8]))
        for name in installed:
            self.out("Installed %s" % name)
        for name in idle_new:
            self.out("Not enabled (operator decides): %s" % name)
        if restart:
            self.out("Gateway: %s" % restart)
        for command in owed:
            self.out("Operator: %s" % command)
        if every or installed:
            self.send(self.report(new, every, code, installed, idle_new,
                                  restart, owed))
        return 0

    def report(self, new: str, every: List[str], code: List[str],
               installed: List[str], idle_new: List[str],
               restart: Optional[str], owed: List[str]) -> Any:
        tg = self.tg()
        details: List[str] = []
        if every:
            details.append("Commits deployed:")
            details += every[:COMMITS_SHOWN]
            if len(every) > COMMITS_SHOWN:
                details.append("and %d more" % (len(every) - COMMITS_SHOWN))
        if installed:
            details.append("Units installed: %s" % ", ".join(installed))
        if idle_new:
            details.append("Installed but not enabled: %s"
                           % ", ".join(idle_new))
        facts = [("Commits", str(len(every))), ("Now at", tg.mono(new[:8]))]
        if restart:
            facts.append(("Gateway", restart))
        meaning = "The Pi now runs main."
        next_action = None
        if owed:
            meaning += (" %d step(s) need sudo and were not run."
                        % len(owed))
            next_action = "run %s on the Pi for the commands" % tg.mono(
                "python3 tools/atlas_deploy.py plan")
        elif restart and restart != "restarted":
            next_action = "send /restart in Telegram"
        return tg.Message(
            severity=tg.severity_for("deploy-applied",
                                     owed=bool(owed) or (
                                         bool(restart)
                                         and restart != "restarted")),
            headline="Atlas deployed to the Pi",
            meaning=meaning, facts=facts, details=details,
            next_action=next_action)


def main(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("plan", "apply"))
    args = parser.parse_args(argv)
    deploy = Deploy()
    return deploy.plan() if args.command == "plan" else deploy.apply()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
