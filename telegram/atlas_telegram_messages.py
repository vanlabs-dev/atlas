"""Message builders: the text of each alert class from rows the adapters
have read. They query only a connection they are given. No network.

Split out of atlas_telegram.py unchanged (change: split-large-modules).
`atlas_telegram` imports every name back; import from there."""

from __future__ import annotations

import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from atlas_telegram_base import (
    DEFAULT_PROTOCOL_DIRS, DEFAULT_CHURN_DIRS, DEFAULT_DIGEST_BACKSTOP_HOURS,
    SIGNIFICANT, CHURN, CORE, NODE, NOISE, UNKNOWN, _ROOT_AREA,
    DEFAULT_AREA_MAP, DEFAULT_PALLET_MAP, DEFAULT_LIGHT_TOUCH_RATIO,
    _CHURN_AREA_WORDS, _CORE_AREA_WORDS, _CONV_PREFIX_RE,
    _COMMIT_NOISE_PREFIXES, _COMMIT_HIGH_PREFIXES, _RELEASE_KEYWORDS,
    _PROTOCOL_KEYWORDS, redact,
)
from atlas_chain import BLOCKS_PER_DAY
from atlas_time import utc_now as _utc_now

from atlas_telegram_render import (
    rec, mono, bold, italic, Message, _clip_words, render_html, render_plain,
    MINUS, plural, fmt_int, fmt_pct, fmt_change, fmt_tao, fmt_time, fmt_date,
    subnet_label, subnet_tag, repo_slug, button, severity_for, message_event,
)

def _repo_policy(ctx: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    policy = ((ctx or {}).get("config") or {}).get("repository_update", {})
    area_map = dict(DEFAULT_AREA_MAP)
    area_map.update(policy.get("area_map") or {})
    pallet_map = dict(DEFAULT_PALLET_MAP)
    pallet_map.update(policy.get("pallet_map") or {})
    return {
        "protocol_dirs": set(policy.get("protocol_dirs",
                                        DEFAULT_PROTOCOL_DIRS)),
        "churn_dirs": set(policy.get("churn_dirs", DEFAULT_CHURN_DIRS)),
        "digest_backstop_hours": float(policy.get(
            "digest_backstop_hours", DEFAULT_DIGEST_BACKSTOP_HOURS)),
        "area_map": area_map,
        "pallet_map": pallet_map,
        "light_touch_ratio": float(policy.get(
            "light_touch_ratio", DEFAULT_LIGHT_TOUCH_RATIO)),
    }


def classify_range(rng: Dict[str, Any], policy: Dict[str, Any]) -> str:
    """Deny-by-default significance: churn only when the recorded file
    list is complete, trustworthy, and provably a subset of the churn
    allowlist with no spec_version change. Everything else pages."""
    if rng["files_truncated"] or rng["non_fast_forward"]:
        return SIGNIFICANT  # file list known-incomplete: cannot prove churn
    prev_spec, new_spec = rng["prev_spec"], rng["new_spec"]
    if (prev_spec is not None and new_spec is not None
            and prev_spec != new_spec):
        return SIGNIFICANT  # runtime spec bump: the strongest signal
    dirs = {path.split("/", 1)[0] for path in rng["files"]}
    if dirs & policy["protocol_dirs"]:
        return SIGNIFICANT
    if dirs and dirs <= policy["churn_dirs"]:
        return CHURN
    return SIGNIFICANT  # unknown/new top-level dir (or empty) → escalate


def _dominant_area(files: List[str]) -> str:
    counts: Dict[str, int] = {}
    for path in files:
        top = path.split("/", 1)[0]
        counts[top] = counts.get(top, 0) + 1
    if not counts:
        return "unknown"
    return sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[0][0]
def _both_clocks_line(new_spec: Optional[int],
                      live: Optional[Dict[str, Any]]) -> str:
    """The repo-vs-live-chain distinction, stated on every repo alert as
    one plain sentence: is this code live yet?"""
    if live is None:
        return ("The live version is n/a, so Atlas cannot compare. This is a "
                "repo (source code) event only.")
    live_spec = live["spec_version"]
    if new_spec is None:
        return ("The live chain runs version %d. This repo range records no "
                "version, so it is not live on chain." % live_spec)
    if new_spec > live_spec:
        return ("The live chain runs version %d. These repo changes go live "
                "only when the chain upgrades." % live_spec)
    if new_spec == live_spec:
        return ("The live chain already runs spec %d. This repo range is "
                "not a new upgrade." % live_spec)
    return ("The live chain already runs spec %d, ahead of this repo "
            "range." % live_spec)


def _pending_churn_rows(store: sqlite3.Connection
                        ) -> List[Tuple[int, str, str, str]]:
    return store.execute(
        "SELECT range_id, new_sha, dominant_area, detected_at "
        "FROM pending_churn ORDER BY range_id ASC").fetchall()


def _digest_line(pending: List[Tuple[int, str, str, str]]) -> str:
    return ("Held housekeeping: %s, no protocol or runtime spec change"
            % plural(len(pending), "update"))


def _area_class(top: str, area_map: Dict[str, str]) -> str:
    """Display class for a top-level dir. Absent => UNKNOWN (surfaced,
    never hidden), mirroring the classifier's deny-by-default posture."""
    return area_map.get(top, UNKNOWN)


def _aggregate_areas(file_entries: List[Any], files_truncated: bool,
                     area_map: Dict[str, str]) -> List[Dict[str, Any]]:
    """Per-top-level-dir aggregation from recorded file entries. Repo-root
    files (no '/') group under (root). Absent additions/deletions count as 0
    for churn but still count the file. Sorted by line churn desc. When the
    file list is truncated every count is a lower bound (partial=True)."""
    agg: Dict[str, Dict[str, Any]] = {}
    for entry in file_entries:
        path = entry["path"] if isinstance(entry, dict) else entry
        top = path.split("/", 1)[0] if "/" in path else _ROOT_AREA
        area = agg.setdefault(top, {"area": top,
                                    "cls": _area_class(top, area_map),
                                    "files": 0, "adds": 0, "dels": 0,
                                    "partial": files_truncated})
        area["files"] += 1
        if isinstance(entry, dict):
            area["adds"] += entry.get("additions") or 0
            area["dels"] += entry.get("deletions") or 0
    return sorted(agg.values(),
                  key=lambda a: (-(a["adds"] + a["dels"]), -a["files"],
                                 a["area"]))


def _compact(n: int) -> str:
    """Compact line-count: 3162 -> 3.2k, 1_240_000 -> 1.2m."""
    if n < 1000:
        return str(n)
    if n < 1_000_000:
        return ("%.1fk" % (n / 1000)).replace(".0k", "k")
    return ("%.1fm" % (n / 1_000_000)).replace(".0m", "m")


def _area_churn(area: Dict[str, Any]) -> str:
    tail = " (partial)" if area["partial"] else ""
    files = plural(area["files"], "file")
    if area["adds"] or area["dels"]:
        return "%s %s +%s/-%s%s" % (
            area["area"], files, _compact(area["adds"]),
            _compact(area["dels"]), tail)
    return "%s %s%s" % (area["area"], files, tail)


def _pallet_domains(file_entries: List[Any],
                    pallet_map: Dict[str, str]) -> List[str]:
    """Pallets touched, labelled with the domain each governs, from the
    second segment of recorded `pallets/<name>/...` paths. Order-stable,
    de-duplicated."""
    domains: List[str] = []
    seen = set()
    for entry in file_entries:
        path = entry["path"] if isinstance(entry, dict) else entry
        parts = path.split("/")
        if len(parts) >= 2 and parts[0] == "pallets" and parts[1] not in seen:
            seen.add(parts[1])
            label = pallet_map.get(parts[1])
            domains.append("%s (%s)" % (parts[1], label) if label
                           else parts[1])
    return domains


def _conv_prefix(subject: str) -> str:
    match = _CONV_PREFIX_RE.match(subject)
    return match.group(1) if match else ""


def _filter_commits(commits: List[Dict[str, Any]]) -> List[str]:
    """Rank commit SUBJECTS (no commit->file map exists, so this is a
    subject heuristic, not 'the commits that changed area X'). Drop merges
    and ci/test/docs/build/style; drop chore unless it names a release;
    drop a subject that repeats an earlier one; rank feat/fix/refactor/perf
    and protocol-keyword subjects first."""
    kept: List[str] = []
    seen = set()
    for commit in commits:
        subject = (commit.get("subject") or "").strip()
        if not subject or subject.startswith("Merge "):
            continue
        prefix = _conv_prefix(subject)
        if prefix in _COMMIT_NOISE_PREFIXES:
            continue
        if prefix == "chore" and not any(
                kw in subject.lower() for kw in _RELEASE_KEYWORDS):
            continue
        key = " ".join(subject.lower().split())
        if key in seen:
            continue
        seen.add(key)
        kept.append(subject)

    def rank(subject: str) -> int:
        if _conv_prefix(subject) in _COMMIT_HIGH_PREFIXES:
            return 0
        if any(kw in subject.lower() for kw in _PROTOCOL_KEYWORDS):
            return 1
        return 2

    return sorted(kept, key=rank)  # stable: original order within a rank


def _repo_verdict(rng: Dict[str, Any], live: Optional[Dict[str, Any]],
                  areas: List[Dict[str, Any]], policy: Dict[str, Any]) -> str:
    """Ordered, deterministic verdict over recorded facts only. Each rule
    assumes the earlier ones did not fire; ordering keeps it from ever
    claiming a signal the data does not support."""
    prev_spec, new_spec = rng["prev_spec"], rng["new_spec"]
    spec_changed = (prev_spec is not None and new_spec is not None
                    and prev_spec != new_spec)
    # (1) Incomplete record: a truncated file list makes any ratio a lie,
    #     and a rewritten history means the commit set is unknown.
    if rng["non_fast_forward"] or (rng["files_truncated"] and not spec_changed):
        return "large or incomplete range · review"
    # (2) Runtime spec bump: the strongest signal, outranks file-count mix.
    if spec_changed:
        return "runtime spec bump %d → %d" % (prev_spec, new_spec)
    core = [a for a in areas if a["cls"] == CORE]
    unknown = [a for a in areas if a["cls"] == UNKNOWN]
    node = [a for a in areas if a["cls"] == NODE]
    # (3) Unknown area: exactly what the classifier escalated for — surface.
    if unknown:
        return "new unmapped area: %s" % " · ".join(
            a["area"] for a in unknown[:4])
    core_churn = sum(a["adds"] + a["dels"] for a in core)
    # (4) Light touch: core exists but is a small share of LINE churn (not
    #     file count). Guarded by core_churn > 0 so it never claims a
    #     protocol touch that did not happen.
    if core_churn > 0:
        total_churn = sum(a["adds"] + a["dels"] for a in areas)
        share = core_churn / total_churn if total_churn else 1.0
        if share < policy["light_touch_ratio"]:
            return "large sync · light protocol touch"
    elif core:
        # Core files changed but no line churn recorded: fall back to file
        # share so a light touch is still recognised.
        core_files = sum(a["files"] for a in core)
        total_files = sum(a["files"] for a in areas) or 1
        if core_files / total_files < policy["light_touch_ratio"]:
            return "large sync · light protocol touch"
    # (5) Core change. The headline stays the short category only; the
    #     pallets touched and their domains are already enumerated in the
    #     body's "pallets ·" line, so repeating them here just makes the
    #     bold title wrap (operator feedback 2026-07-14: fix layout, keep
    #     the information).
    if core:
        return "core protocol change"
    # (6) Node/network only.
    if node:
        return "node / network change"
    # (7) Neutral fallback.
    return "repo change"


def _digest_details(pending: List[Tuple[int, str, str, str]]) -> List[str]:
    return ["%s · %s" % (_CHURN_AREA_WORDS.get(row[2], rec(row[2])),
                         mono(row[1][:8])) for row in pending]


def _sentence_case(text: str) -> str:
    """First letter up, the rest untouched (keeps acronyms like CI)."""
    return text[:1].upper() + text[1:]


def _tidy_subject(subject: str) -> str:
    """Display form of a commit subject: conventional prefix removed, its
    scope kept in parentheses at the end, first letter capitalized."""
    match = _CONV_PREFIX_RE.match(subject)
    scope = ""
    if match:
        scope = (match.group(2) or "").strip("()")
        subject = subject[match.end():].strip()
    subject = subject[:1].upper() + subject[1:]
    if scope:
        subject = "%s (%s)" % (subject, scope)
    return _clip_words(subject, 100)


def _repo_headline(rng: Dict[str, Any], live: Optional[Dict[str, Any]],
                   verdict: str, areas: List[Dict[str, Any]]) -> str:
    prev_spec, new_spec = rng["prev_spec"], rng["new_spec"]
    if (prev_spec is not None and new_spec is not None
            and prev_spec != new_spec):
        if live is None:
            return "Subtensor code moved to version %d" % new_spec
        if new_spec > live["spec_version"]:
            return ("Subtensor code for version %d is ready. Not live "
                    "yet." % new_spec)
        return ("Subtensor code moved to version %d (live chain: %d)"
                % (new_spec, live["spec_version"]))
    if verdict.startswith("large or incomplete"):
        return "Large or incomplete subtensor update: review it"
    if verdict.startswith("new unmapped area"):
        unknown = [a["area"] for a in areas if a["cls"] == UNKNOWN][:3]
        return "Subtensor code touches a new area: %s" % ", ".join(unknown)
    if verdict.startswith("large sync"):
        return "Large subtensor sync with a light protocol touch"
    if verdict == "core protocol change":
        return "Subtensor protocol code changed"
    if verdict.startswith("node"):
        return "Subtensor node code changed"
    return "Subtensor code changed"


def _fold_extra_facts(facts: List[Tuple[str, str]], details: List[str],
                      keep: int = 2) -> Tuple[List[Tuple[str, str]],
                                              List[str]]:
    """At most `keep` key figures stay outside the fold; the rest lead the
    details fold as `Label: value` lines (change: plain-english-alerts)."""
    extra = ["%s: %s" % (label, value) for label, value in facts[keep:]]
    return list(facts[:keep]), extra + list(details)


def _build_repo_event(rng: Dict[str, Any], live: Optional[Dict[str, Any]],
                      pending: List[Tuple[int, str, str, str]],
                      max_chars: int,
                      policy: Dict[str, Any],
                      glosses: Dict[str, str],
                      config: Optional[Dict[str, Any]] = None
                      ) -> Dict[str, Any]:
    """A significant range in the house layout: headline answers "is it
    live?", the size and protocol churn are key figures, the most
    substantive commit subjects sit in the body, and the per-area counts,
    pallets, housekeeping, and provenance sit in the details fold."""
    areas = _aggregate_areas(rng["file_entries"], rng["files_truncated"],
                             policy["area_map"])
    verdict = _repo_verdict(rng, live, areas, policy)
    core = [a for a in areas if a["cls"] == CORE]
    unknown = [a for a in areas if a["cls"] == UNKNOWN]
    node = [a for a in areas if a["cls"] == NODE]
    noise = [a for a in areas if a["cls"] == NOISE]
    lower = rng["files_truncated"] or rng["non_fast_forward"]
    at_least = "at least " if lower else ""

    facts = [("Size", "%s%s, %s%s" % (
        "at least " if rng["commits_truncated"] else "",
        plural(len(rng["commits"]), "commit"),
        at_least, plural(len(rng["files"]), "file")))]
    protocol_fact: Optional[Tuple[str, str]] = None
    if core:
        adds = sum(a["adds"] for a in core)
        dels = sum(a["dels"] for a in core)
        protocol_fact = ("Protocol code", "%s+%s / %s%s lines" % (
            at_least, _compact(adds), MINUS, _compact(dels))
            if adds or dels else "%s%s" % (
                at_least, plural(sum(a["files"] for a in core), "file")))
        words: List[str] = []
        for entry in _pallet_domains(rng["file_entries"],
                                     policy["pallet_map"]):
            name, _sep, label = entry.partition(" (")
            word = label.rstrip(")") if label else name
            word = word.replace("/", ", ")
            if word not in words:
                words.append(word)
        for area in core:
            if area["area"] != "pallets":
                word = _CORE_AREA_WORDS.get(area["area"], area["area"])
                if word not in words:
                    words.append(word)
        if words:
            facts.append(("Areas", " · ".join(rec(w) for w in words[:5])))
    if protocol_fact:
        facts.append(protocol_fact)
    if unknown:
        facts.append(("New area", " · ".join(
            rec(a["area"]) for a in unknown[:4])))

    body: List[str] = []
    commits = _filter_commits(rng["commits"])
    if commits:
        body.append(bold("Main changes"))
        body.extend("• " + rec(_tidy_subject(s)) for s in commits[:4])
    else:
        body.append("• No feature or fix commits in this range (tooling "
                    "only)")

    details = ["Range %s → %s" % (mono(rng["prev_sha"][:8]),
                                  mono(rng["new_sha"][:8])),
               "Repo spec %s · live spec %s" % (
                   ("%s → %s" % (rng["prev_spec"], rng["new_spec"])
                    if rng["prev_spec"] is not None
                    and rng["new_spec"] is not None
                    and rng["prev_spec"] != rng["new_spec"]
                    else rng["new_spec"] if rng["new_spec"] is not None
                    else "n/a"),
                   live["spec_version"] if live else "n/a")]
    details.extend(rec(_area_churn(a)) for a in core[:6])
    pallets = [entry.partition(" (")[0] for entry in _pallet_domains(
        rng["file_entries"], policy["pallet_map"])]
    if pallets:
        details.append("pallets: %s" % ", ".join(rec(p) for p in pallets[:6]))
    details.extend("new area " + rec(_area_churn(a)) for a in unknown[:6])
    if node:
        details.append("node %s (%s)" % (
            plural(sum(a["files"] for a in node), "file"),
            ", ".join("%s %d" % (rec(a["area"]), a["files"])
                      for a in node[:6])))
    if noise:
        details.append("housekeeping %s (%s)" % (
            plural(sum(a["files"] for a in noise), "file"),
            ", ".join("%s %d" % (rec(a["area"]), a["files"])
                      for a in sorted(noise, key=lambda a: -a["files"])[:6])))
    if rng["tags"]:
        details.append("tags: %s" % ", ".join(rec(t) for t in rng["tags"][:6]))
    if rng["commits_truncated"]:
        details.append("Commit list truncated at the recorder cap")
    if lower:
        details.append("Counts are a lower bound: change record incomplete")
    if pending:
        details.append(_digest_line(pending))
        details.extend(_digest_details(pending))
    details.append("Built from recorded change data. Effects not verified.")

    facts, details = _fold_extra_facts(facts, details)
    msg = Message(severity="watch",
                  headline=_repo_headline(rng, live, verdict, areas),
                  meaning=_both_clocks_line(rng["new_spec"], live),
                  facts=facts, body=body,
                  details=[redact(line) for line in details],
                  buttons=button(config, "View diff on GitHub",
                                 "subtensor_compare",
                                 prev=rng["prev_sha"], new=rng["new_sha"]))
    return message_event(msg, "repository-update:range:%d" % rng["id"],
                         "repository-update", _utc_now(), max_chars, glosses,
                         digest_range_ids=[row[0] for row in pending])


def _build_digest_event(pending: List[Tuple[int, str, str, str]],
                        max_chars: int,
                        glosses: Dict[str, str]) -> Dict[str, Any]:
    words: List[str] = []
    for row in pending:
        word = _CHURN_AREA_WORDS.get(row[2], rec(row[2]))
        if word not in words:
            words.append(word)
    msg = Message(severity="info",
                  headline="Subtensor: %d housekeeping update%s" % (
                      len(pending), "" if len(pending) == 1 else "s"),
                  meaning="%s only. No protocol or runtime spec change. "
                          "Repo (source code) only, not the live chain."
                          % _sentence_case(", ".join(words[:5])),
                  details=_digest_details(pending))
    return message_event(msg, "repository-churn-digest:%d" % pending[-1][0],
                         "repository-update", _utc_now(), max_chars, glosses,
                         digest_range_ids=[row[0] for row in pending])
def _ordinal(value: Any) -> str:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return rec(value)
    suffix = ("th" if 10 <= number % 100 <= 20
              else {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th"))
    return "%d%s" % (number, suffix)


def _gate_crossing_event(event_id: str, observed_at: str, netuid: int,
                         direction: str, share: float, theta: float,
                         emission_enabled: Any, block_number: Any,
                         prev_theta: Optional[float], bar_mode: Any,
                         bar_rank: Any, bar_q: Any, price: Optional[float],
                         names: Dict[int, str], config: Dict[str, Any],
                         max_chars: int, glosses: Dict[str, str]
                         ) -> Dict[str, Any]:
    """One confirmed crossing in the house layout. Every figure comes from
    the recorded event, its gate observation, or the panel snapshot at
    the event's block."""
    fell = direction == "fell-below"
    label = subnet_label(netuid, names)
    verb = "fell below" if fell else "rose above"
    margin_pct = ((share - theta) / theta * 100.0) if theta else 0.0
    details: List[str] = []
    # A rank-pinned bar is itself a demand share, so it moves on its own.
    # Without this a subnet the bar descended onto reads as a subnet whose
    # demand rose, which is what the 2026-08-03 reset produced.
    cause = None
    if prev_theta is not None and prev_theta > 0:
        bar_move = (theta - prev_theta) / prev_theta * 100.0
        crossed_by_bar = ((prev_theta > share >= theta) if not fell
                          else (prev_theta < share <= theta))
        cause = ("the reward cutoff moved onto this subnet, its demand did "
                 "not cross on its own" if crossed_by_bar else
                 "the subnet's own demand moved across the reward cutoff")
        details.append("Cutoff moved %s this poll (%s → %s)" % (
            fmt_change(bar_move), fmt_pct(prev_theta), fmt_pct(theta)))
    details.append("Demand and cutoff (the emission bar): chain RPC.")
    details.append("Block %s · %s" % (fmt_int(block_number),
                                      fmt_time(observed_at)))
    buttons = button(config, "Subnet %d on taostats" % netuid,
                     "taostats_subnet", netuid=netuid)
    above_below = "%s %s the cutoff" % (fmt_change(abs(margin_pct)).lstrip("+"),
                                     "below" if margin_pct < 0 else "above")
    if emission_enabled == 0:
        msg = Message(
            severity=severity_for("gate-crossing", emission_enabled=0,
                                  direction=direction),
            headline="%s %s the reward cutoff, no effect" % (label, verb),
            meaning="Emission is switched off for this subnet, so it earns "
                    "zero either way.",
            details=["Demand share %s, emission bar %s (%s)" % (
                fmt_pct(share), fmt_pct(theta), above_below)] + details,
            buttons=buttons)
        # Own delivery-only class (change: plain-english-alerts): a subnet
        # that earns zero either way pages nobody. The class is registered
        # at the shadow tier, so flipping it restores the page. The
        # cooldown reads class `gate-crossing` only, so these events
        # neither start nor extend it.
        return message_event(msg, event_id, "gate-crossing-no-effect",
                             _utc_now(), max_chars, glosses)
    meaning = ("Demand for this subnet dropped under the reward cutoff, "
               "so its rewards shrink toward zero." if fell else
               "Demand for this subnet rose past the reward cutoff. "
               "Subnets above it get boosted rewards. Subnets below it get "
               "shrinking rewards.")
    # The bar's selection rule (change: network-drift-443). Never infer it:
    # a q recorded while rank mode is active is inert.
    if bar_mode == "rank":
        bar_value = "%s (the %s largest demand)" % (
            fmt_pct(theta), _ordinal(bar_rank))
    elif bar_mode == "q-mass":
        bar_value = ("%s (a quantile of the demand-share distribution, "
                     "q %s)" % (fmt_pct(theta), rec(bar_q)))
    else:
        bar_value = fmt_pct(theta)
    facts = [("Its demand", fmt_pct(share)),
             ("Reward cutoff", bar_value)]
    details.insert(0, "Demand share is %s" % above_below.replace(
        "the cutoff", "the emission bar"))
    if cause:
        facts.append(("Cause", cause))
    if price is not None:
        facts.append(("Price", fmt_tao(price)))
    facts, details = _fold_extra_facts(facts, details)
    msg = Message(
        severity=severity_for("gate-crossing", emission_enabled=1,
                              direction=direction),
        headline="%s %s the reward cutoff" % (label, verb),
        meaning=meaning, facts=facts, details=details,
        next_action=("review your subnet %d position." % netuid
                     if fell else None),
        buttons=buttons)
    return message_event(msg, event_id, "gate-crossing", _utc_now(),
                         max_chars, glosses)


# ---------------------------------------------------------------------------
# Fleet-signal adapter (change: fleet-signals) — narrative-cluster /
# watchlist / econ-code instant alerts + durable signal digest lines,
# from the fleet store's signal_events queue. The fleet store is opened
# STRICTLY read-only; this class's delivery watermark lives in this
# module's own ledger like every other source.
# ---------------------------------------------------------------------------

DEFAULT_SIGNAL_BACKSTOP_HOURS = 24
_SN_LINE_RE = re.compile(r"^SN(\d+)\s+(.*)$")
_SHA12_RE = re.compile(r"\b[0-9a-f]{12}\b")
_ECON_IMPACT_LABEL = {"high": "high", "med": "medium"}
_ECON_DIRECTION_LABEL = {
    "emissions_up": "emissions ↑", "emissions_down": "emissions ↓",
    "reshuffle": "winners and losers reshuffle", "neutral": "no net effect",
    "unknown": "direction unclear"}


def _pending_signal_rows(store: sqlite3.Connection
                         ) -> List[Tuple[int, str, str]]:
    return store.execute(
        "SELECT event_row_id, line, detected_at FROM pending_signal "
        "ORDER BY event_row_id ASC").fetchall()


def _riding_digest(pending: List[Tuple[int, str, str]],
                   names: Dict[int, str]) -> List[str]:
    """Pending minor signals carried in an instant alert's fold. They are
    cleared once this alert is delivered, so the items themselves ride
    here, never a pointer to a later digest."""
    if not pending:
        return []
    body, shas = _digest_items(pending, names)
    return (["Also pending, %s:" % plural(len(pending), "minor signal")]
            + body + shas)


def _subnet_label(conn: sqlite3.Connection, netuid: Optional[int],
                  names: Optional[Dict[int, str]] = None) -> str:
    """`Subnet <netuid> (Name)` from the recorded panel name; the number
    alone when none is recorded."""
    if netuid is None:
        return "Fleet"
    return subnet_label(netuid, names or {})


def _digest_items(pending: List[Tuple[int, str, str]],
                  names: Dict[int, str]
                  ) -> Tuple[List[str], List[str]]:
    """Pending fleet digest lines as (body lines, detail lines). Each item
    gets its own line, named by subnet; items of one subnet and one kind
    merge into one line with a count, their SHAs moving to the details.
    The lines are recorded fleet text: escaped data, never glossed."""
    order: List[Tuple[Any, str]] = []
    groups: Dict[Tuple[Any, str], Dict[str, Any]] = {}
    for _row_id, line, _detected in pending:
        text = rec(line)
        match = _SN_LINE_RE.match(text)
        netuid = int(match.group(1)) if match else None
        rest = match.group(2) if match else text
        shas = _SHA12_RE.findall(rest)
        kind = " ".join(_SHA12_RE.sub("", rest).split())
        kind = re.sub(r"\s+·\s+·\s+", " · ", kind).strip(" ·")
        key = (netuid, kind)
        if key not in groups:
            order.append(key)
            groups[key] = {"count": 0, "shas": []}
        groups[key]["count"] += 1
        groups[key]["shas"].extend(shas)
    body: List[str] = []
    details: List[str] = []
    for key in order:
        netuid, kind = key
        group = groups[key]
        who = subnet_tag(netuid, names) if netuid is not None else "Fleet"
        count = " (%d×)" % group["count"] if group["count"] > 1 else ""
        body.append("• %s: %s%s" % (bold(who), _clip_words(kind, 120), count))
        if group["shas"]:
            details.append("%s: %s" % (who, ", ".join(
                mono(sha[:8]) for sha in group["shas"][:6])))
    return body, details


def _slot_repo(conn: sqlite3.Connection, netuid: Any) -> Optional[str]:
    """owner/repo of a subnet's tracked repository, or None."""
    if netuid is None:
        return None
    try:
        row = conn.execute("SELECT github_repo FROM slots WHERE netuid = ?",
                           (netuid,)).fetchone()
    except sqlite3.Error:
        return None
    return repo_slug(row[0]) if row and row[0] else None


def _entry_prices(conn: sqlite3.Connection,
                  event_row_id: int) -> List[Tuple[int, float]]:
    """(netuid, alpha price) snapshots recorded for one event; empty while
    pending (the line is omitted, delivery is never delayed)."""
    try:
        rows = conn.execute(
            "SELECT netuid, price_tao, status FROM signal_entries "
            "WHERE event_id = ? ORDER BY netuid ASC",
            (event_row_id,)).fetchall()
    except sqlite3.Error:
        return []
    return [(int(n), float(p)) for n, p, status in rows
            if status in ("recorded", "late") and p is not None]


def _build_cluster_event(conn: sqlite3.Connection, row_id: int,
                         payload: Dict[str, Any], created_at: str,
                         dedup_key: str, pending: List[Tuple[int, str, str]],
                         max_chars: int,
                         glosses: Dict[str, str],
                         names: Optional[Dict[int, str]] = None,
                         config: Optional[Dict[str, Any]] = None
                         ) -> Dict[str, Any]:
    names = names or {}
    term = rec(payload.get("term") or "?")[:120]
    members = payload.get("members") or []
    first = payload.get("first_mover") or {}
    prevalence = payload.get("prevalence") or {}
    first_n = first.get("netuid")
    facts: List[Tuple[str, str]] = []
    if first:
        facts.append(("First", "%s, %s" % (
            subnet_label(first_n, names, capital=False),
            fmt_date(first.get("adopted_at")))))
    others = [m.get("netuid") for m in members if m.get("netuid") != first_n]
    if others:
        facts.append(("Then", ", ".join(
            subnet_label(n, names, capital=False) for n in others[:8])))
    prices = _entry_prices(conn, row_id)
    body = []
    if prices:
        body = [bold("Prices at detection"), " · ".join(
            "%s %s" % (subnet_tag(n, names), fmt_tao(p))
            for n, p in prices[:8])]
    details = []
    if first.get("commit_sha"):
        details.append("First commit %s in subnet %s" % (
            mono(str(first["commit_sha"])[:8]), rec(first_n)))
    details.append("Source: fleet repos (code), not the live chain")
    details.extend(_riding_digest(pending, names))
    meaning = "A shared model choice across subnets can signal a trend."
    if prevalence:
        meaning += " %s of %s active subnets now use it." % (
            rec(prevalence.get("adopters", "?")),
            rec(prevalence.get("active_slots", "?")))
    msg = Message(
        severity="watch",
        headline="%d subnets adopted %s within %s days" % (
            len(members), term, rec(payload.get("window_days", "?"))),
        meaning=meaning, facts=facts, body=body, details=details,
        buttons=button(config, "First commit", "github_commit",
                       repo=_slot_repo(conn, first_n),
                       sha=first.get("commit_sha")))
    return message_event(msg, "fleet-signal:%s" % dedup_key,
                         "narrative-cluster", created_at, max_chars, glosses,
                         digest_signal_ids=[row[0] for row in pending])


def _build_watchlist_event(conn: sqlite3.Connection, row_id: int,
                           payload: Dict[str, Any], created_at: str,
                           dedup_key: str,
                           pending: List[Tuple[int, str, str]],
                           max_chars: int,
                           glosses: Dict[str, str],
                           names: Optional[Dict[int, str]] = None,
                           config: Optional[Dict[str, Any]] = None
                           ) -> Dict[str, Any]:
    names = names or {}
    term = rec(payload.get("term") or "?")[:120]
    netuid = payload.get("netuid")
    commit = str(payload.get("commit_sha") or "")[:12] or None
    facts = []
    prices = _entry_prices(conn, row_id)
    if prices:
        facts.append(("Price at detection", fmt_tao(prices[0][1])))
    details = []
    if payload.get("source_file"):
        details.append("File %s" % mono(str(payload["source_file"])[:120]))
    if commit:
        details.append("Commit %s" % mono(commit[:8]))
    repo = _slot_repo(conn, netuid)
    if repo:
        details.append("Repo %s" % rec(repo))
    details.append("Source: fleet repos (code), not the live chain")
    details.extend(_riding_digest(pending, names))
    msg = Message(
        severity="watch",
        headline="Watchlist: %s now uses %s" % (
            _subnet_label(conn, netuid, names), term),
        meaning="A term on your watchlist appeared in this subnet's code.",
        facts=facts, details=details,
        next_action="review the commit." if commit else None,
        buttons=button(config, "Open commit", "github_commit",
                       repo=_slot_repo(conn, netuid), sha=commit))
    return message_event(msg, "fleet-signal:%s" % dedup_key, "watchlist",
                         created_at, max_chars, glosses,
                         digest_signal_ids=[row[0] for row in pending])


# Verdict free-text bounds (repo/model-derived; escaped at render). Clipped
# at a word boundary so a card never cuts mid-word.
_WHAT_MAX = 160
_WHY_MAX = 160
_EVIDENCE_MAX = 220



def _clip(text: Any, limit: int) -> Optional[str]:
    """Trim to `limit` chars on a word boundary, appending … when cut.
    None/blank in → None out."""
    if text is None:
        return None
    value = " ".join(str(text).split())  # collapse whitespace/newlines
    if not value:
        return None
    if len(value) <= limit:
        return value
    return value[:limit].rsplit(" ", 1)[0].rstrip(" ,.;:—-") + "…"


def _build_econ_event(conn: sqlite3.Connection, row_id: int,
                      payload: Dict[str, Any], created_at: str,
                      dedup_key: str, pending: List[Tuple[int, str, str]],
                      max_chars: int,
                      glosses: Dict[str, str],
                      names: Optional[Dict[int, str]] = None,
                      config: Optional[Dict[str, Any]] = None
                      ) -> Dict[str, Any]:
    """Meaning-first card: what changed leads, why it matters and the
    impact are key figures, evidence and provenance sit in the fold.
    Verdict text is model output over untrusted repos: escaped data."""
    names = names or {}
    netuid = payload.get("netuid")
    label = _subnet_label(conn, netuid, names)
    significance = payload.get("significance")
    unjudged = bool(payload.get("unjudged"))
    prices = _entry_prices(conn, row_id)
    repo = _slot_repo(conn, netuid)

    facts: List[Tuple[str, str]] = []
    body: List[str] = []
    details: List[str] = []
    meaning = None
    if unjudged:
        headline = "%s changed its incentive code (unjudged)" % label
        meaning = "Verdict unavailable: the judge could not read this change."
    elif significance:
        headline = "%s changed how miners get paid" % label
        meaning = rec(_clip(payload.get("what_changed"), _WHAT_MAX) or "")
        why = _clip(payload.get("why_it_matters"), _WHY_MAX)
        if why:
            facts.append(("Why it matters", rec(why)))
        facts.append(("Impact", "%s · %s" % (
            _ECON_IMPACT_LABEL.get(significance, rec(significance)),
            _ECON_DIRECTION_LABEL.get(payload.get("direction"),
                                      "direction unclear"))))
        if payload.get("partial_view"):
            body.append(italic("The judge saw only part of this change."))
        evidence = _clip(payload.get("evidence"), _EVIDENCE_MAX)
        if evidence:
            details.append("Evidence: %s" % rec(evidence))
    else:
        # Legacy / gate-off event (no verdict in payload).
        headline = "%s changed its incentive code" % label
    if prices:
        facts.append(("Price at detection", fmt_tao(prices[0][1])))
    details.append("%s%s · %s → %s" % (
        plural(payload.get("commit_count", "?"), "commit"),
        "+" if payload.get("commits_truncated") else "",
        mono(str(payload.get("prev_sha") or "-")[:8]),
        mono(str(payload.get("new_sha") or "-")[:8])))
    files = [str(path) for path in (payload.get("files") or [])]
    if files:
        shown = [f.rstrip("/").rsplit("/", 1)[-1][:48] for f in files[:3]]
        details.append(", ".join(rec(f) for f in shown)
                       + (", +%d more" % (len(files) - 3)
                          if len(files) > 3 else ""))
    if repo:
        details.append("Repo %s" % rec(repo))
    details.extend(_riding_digest(pending, names))
    buttons = button(config, "View commits", "github_compare", repo=repo,
                     prev=payload.get("prev_sha"), new=payload.get("new_sha"))
    if netuid is not None:
        buttons += button(config, "Subnet %s" % rec(netuid),
                          "taostats_subnet", netuid=netuid)
    msg = Message(severity="watch", headline=headline, meaning=meaning,
                  facts=facts, body=body, details=details, buttons=buttons)
    # Only a high verdict is emitted as `econ-code` (change:
    # alert-tier-trim). Medium, unjudged and verdict-less events go to the
    # sibling class `econ-code-minor`, which the registry shadows.
    event_class = ("econ-code" if significance == "high" and not unjudged
                   else "econ-code-minor")
    return message_event(msg, "fleet-signal:%s" % dedup_key, event_class,
                         created_at, max_chars, None,
                         digest_signal_ids=[row[0] for row in pending])


def _build_signal_digest_event(pending: List[Tuple[int, str, str]],
                               max_chars: int,
                               glosses: Dict[str, str],
                               names: Optional[Dict[int, str]] = None
                               ) -> Dict[str, Any]:
    body, details = _digest_items(pending, names or {})
    details.append("Source: fleet repos (code), not the live chain")
    msg = Message(
        severity=severity_for("signal-digest"),
        headline="%d minor code signal%s since the last alert" % (
            len(pending), "" if len(pending) == 1 else "s"),
        meaning="None was strong enough to page on its own.",
        body=body, details=details)
    return message_event(msg, "fleet-signal-digest:%d" % pending[-1][0],
                         "signal-digest", _utc_now(), max_chars, glosses,
                         digest_signal_ids=[row[0] for row in pending])
# Fleet digest rows carry only their line; the dedup-key prefix names the
# producer (fleet/atlas_fleet_signals.py queue_digest_line callers).
_DIGEST_SOURCE_CLASS = {
    "cluster-follow": "narrative-cluster",
    "term-overflow": "narrative-cluster",
    "range-capped": "narrative-cluster",
    "econ-digest": "econ-code-minor",
    "econ-cooldown": "econ-code-minor",
}


def digest_line_class(dedup_key: Optional[str]) -> Optional[str]:
    """The registered class a fleet digest line belongs to, or None."""
    prefix = str(dedup_key or "").split(":", 1)[0]
    return _DIGEST_SOURCE_CLASS.get(prefix)
_PROVENANCE_WORDS = {"explicit": "stored value",
                     "assumed-default": "chain default, not stored"}

_NETUID_ITEM_RE = re.compile(r"^(?P<item>[A-Za-z0-9_]+)\[(?P<netuid>\d+)\]$")
_PARAM_FETCH_LIMIT = 256
_NETUID_LIST_CAP = 40


def parse_netuid_item(name: str) -> Tuple[str, Optional[int]]:
    """Split a composite watched-item name; netuid is None for a global."""
    match = _NETUID_ITEM_RE.match(name or "")
    if match is None:
        return name, None
    return match.group("item"), int(match.group("netuid"))


def _param_event_id(row_id: int) -> str:
    return "chain-parameter-change:%s" % row_id


def _switch_body_line(base_item: str, new_value: str) -> Optional[str]:
    """The pool-side emission switch named as a switch: alpha distribution
    continues while TAO injection stops (or resumes)."""
    if base_item != "SubnetEmissionEnabled":
        return None
    if str(new_value).lower() == "true":
        return ("Root turned TAO injection back on for this subnet. Alpha "
                "distribution was never interrupted.")
    return ("Root switched off TAO injection for this subnet. Its alpha "
            "distribution continues. Its TAO share goes to the other "
            "subnets.")


U16_MAX = 65535


def _u16_share(value: Any) -> Optional[str]:
    """`95%` for a u16 fixed-point fraction of 65,535, or None when the
    value is not one. Two decimals at most, trailing zeros dropped."""
    text = rec(value)
    if not text.isdigit() or int(text) > U16_MAX:
        return None
    share = ("%.2f" % (int(text) * 100.0 / U16_MAX)).rstrip("0").rstrip(".")
    return share + "%"


def _sentence(text: Any) -> str:
    """A recorded description opened with a capital letter."""
    text = rec(text).strip()
    return text[:1].upper() + text[1:]


def _block_days(value: Any) -> Optional[str]:
    """`60 days` for a block count, or None when the value is not one."""
    text = rec(value)
    if not text.isdigit():
        return None
    days = int(text) / BLOCKS_PER_DAY
    return "%s day%s" % (("%d" % days) if days == int(days)
                         else ("%.1f" % days), "" if days == 1 else "s")


def _param_value(value: Any) -> str:
    text = rec(value)
    if text.lower() in ("true", "false"):
        return "on" if text.lower() == "true" else "off"
    return fmt_int(text) if text.isdigit() else text


def _render_param_event(item: str, prev_value: str, new_value: str,
                        prev_prov: str, new_prov: str, observed_at: str,
                        block_number: Any, governs: Dict[str, str],
                        max_chars: int, glosses: Dict[str, str],
                        netuids: Optional[List[int]] = None,
                        names: Optional[Dict[int, str]] = None,
                        config: Optional[Dict[str, Any]] = None,
                        display: Optional[Dict[str, Any]] = None
                        ) -> Tuple[str, str, Optional[str],
                                   List[Tuple[str, str]], "Message"]:
    """Return (plain, html, next_action, buttons, message) for one page,
    single or collapsed. A netuid-keyed item always names its subnet."""
    names = names or {}
    base_item, item_netuid = parse_netuid_item(item)
    if netuids is None and item_netuid is not None:
        netuids = [item_netuid]
    count = len(netuids) if netuids else 0
    collapsed = count > 1
    single = netuids[0] if count == 1 else None
    where = (subnet_label(single, names) if single is not None else None)
    change = "%s → %s" % (_param_value(prev_value), _param_value(new_value))
    description = governs.get(base_item)
    # A configured label and block unit (change: registration-knob-watch)
    # name the setting in words and state block counts as days.
    shown = (display or {}).get(base_item) or {}
    label = shown.get("label") if isinstance(shown, dict) else None
    in_days = None
    as_share = None
    raw_change = change
    if label and shown.get("unit") == "blocks":
        prev_days, new_days = _block_days(prev_value), _block_days(new_value)
        if prev_days and new_days:
            in_days = (prev_days, new_days)
            raw_change = "%s blocks (%s) → %s blocks (%s)" % (
                _param_value(prev_value), prev_days,
                _param_value(new_value), new_days)
            change = "%s → %s" % in_days
    elif label and shown.get("unit") == "u16-fraction":
        prev_share, new_share = _u16_share(prev_value), _u16_share(new_value)
        if prev_share and new_share:
            as_share = (prev_share, new_share)
            raw_change = "%s → %s (of %s)" % (
                _param_value(prev_value), _param_value(new_value),
                fmt_int(U16_MAX))
            change = "%s → %s" % as_share

    meaning: Optional[str] = None
    next_action: Optional[str] = None
    if base_item == "SubnetEmissionEnabled":
        on = str(new_value).lower() == "true"
        if collapsed:
            headline = "TAO emission %s on %d subnets" % (
                "restored" if on else "switched off", count)
        else:
            headline = "%s %s TAO emission%s" % (
                where or "A subnet", "receives" if on else
                "stopped receiving", " again" if on else "")
        meaning = _switch_body_line(base_item, new_value)
        if collapsed and meaning:
            meaning = meaning.replace("this subnet", "these subnets").replace(
                "Its ", "Their ")
    elif base_item in ("EmissionBarRank", "EmissionBarQuantile",
                       "EmissionGateExponent"):
        headline = "Reward cutoff rule changed: %s" % change
        parts = []
        if base_item == "EmissionBarRank":
            if str(new_value) == "0":
                parts.append("The cutoff has fallen back to q-mass selection.")
            elif str(prev_value) == "0":
                parts.append("The cutoff is now rank-pinned; q is inert.")
        parts.append("The cutoff was re-priced for every subnet. Per-subnet "
                     "crossing alerts were withheld for that pass by "
                     "design.")
        meaning = " ".join(parts)
        next_action = "review your subnet positions against the new gate terms."
    elif in_days and not collapsed and single is None:
        headline = "%s changed: %s" % (label, change)
    elif as_share and not collapsed:
        headline = "%s%s changed: %s" % (
            (where + ": ") if where else "", label, change)
    elif collapsed:
        headline = "%s changed on %d subnets" % (base_item, count)
    elif where:
        headline = "%s: %s changed" % (where, base_item)
    else:
        headline = "Chain setting changed: %s" % base_item
    if base_item == "BasketConcentrationCap":
        next_action = "review your basket positions."
    elif base_item == "SubnetEmissionEnabled":
        next_action = ("if you hold %s alpha, review that position."
                       % (("subnet %d" % single) if single is not None
                          else "an affected subnet's"))
    if meaning is None:
        meaning = (_sentence(description) if description else
                   "Atlas has no plain description of this setting yet.")
    if not description and next_action is None:
        next_action = ("add %s to %s in telegram/config.json."
                       % (base_item, mono("classes.chain-parameter-change"
                                          ".governs")))

    # At most two key figures; the setting name, block and raw values sit
    # in the fold (change: plain-english-alerts).
    facts = []
    if as_share or in_days:
        facts.append((label, change))
    elif base_item != "SubnetEmissionEnabled":
        facts.append(("Change", change))
    if collapsed:
        facts.append(("Subnets", fmt_int(count)))
    if len(facts) < 2:
        facts.append(("When", fmt_time(observed_at)))
    details = ["Setting: %s, %s%s" % (
        base_item, raw_change,
        " (pool-side emission switch)"
        if base_item == "SubnetEmissionEnabled" else ""),
               "Block %s" % fmt_int(block_number)]
    if len(facts) == 2 and facts[-1][0] != "When":
        details.append("Changed: %s" % fmt_time(observed_at))
    if (description and _sentence(description) != meaning
            and base_item in ("SubnetEmissionEnabled",
                              "EmissionBarRank",
                              "EmissionBarQuantile",
                              "EmissionGateExponent",
                              "BasketConcentrationCap")):
        details.append(_sentence(description))
    if collapsed and netuids:
        shown = netuids[:_NETUID_LIST_CAP]
        listing = ", ".join(subnet_tag(n, names) for n in shown)
        if len(netuids) > _NETUID_LIST_CAP:
            listing += " … and %d more (truncated)" % (
                len(netuids) - _NETUID_LIST_CAP)
        details.append("Subnets: %s" % listing)
    buttons = (button(config, "Subnet %d on taostats" % single,
                      "taostats_subnet", netuid=single)
               if single is not None else [])
    msg = Message(severity=severity_for("chain-parameter-change",
                                        item=base_item),
                  headline=headline, meaning=meaning, facts=facts,
                  details=details, next_action=next_action, buttons=buttons)
    return (render_plain(msg, max_chars, glosses),
            render_html(msg, max_chars, glosses), next_action, buttons, msg)
