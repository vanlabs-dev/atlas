#!/usr/bin/env python3
"""Atlas fleet MCP server — read-only subnet-repo-fleet code search for Hermes.

Three READ-ONLY tools over the shared fleet FTS index and the maintained
clones (change: fleet-search), the direct analogue of the accepted atlas-repo
server, generalized across the ~104-clone fleet:

- fleet_search(query, netuid?, max_results?)      — indexed files w/ provenance
- fleet_file(netuid, path, start_line?, end_line?) — bounded read, SHA-guarded
- fleet_status(netuid?)                            — fleet + index freshness

Guarantees (mirroring atlas-repo):
- The store opens `mode=ro` per request; the server has no mutating git path,
  and the clones' push URLs are disabled at setup anyway.
- Missing store or an unbuilt index fails closed as `fleet-search-unavailable`
  — the server never claims currency it cannot prove.
- `fleet_file` serves content only while the slot is active, its tree is clean,
  and the recorded indexed SHA equals the clone's live local SHA — otherwise a
  structured staleness refusal, never mixed state.
- Search never executes subnet code; results cite netuid, repository, path, and
  the commit SHA each file was indexed at. Zero hits return `no-fleet-evidence`.
- Every error is structured; the only write is an append-only redacted,
  size-capped audit line beside the store.

Hermes registration (stdio MCP server, alongside atlas-repo):
    command: python3
    args:    [<repo>/fleet/atlas_fleet_server.py]
"""

from __future__ import annotations

import datetime
import json
import os
import sqlite3
import sys
import secrets as secretsmod
from typing import Any, Dict, List, Optional

_MODULE_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_MODULE_DIR)
sys.path.insert(0, _MODULE_DIR)
sys.path.insert(0, os.path.join(_REPO_ROOT, "repotrack"))

import atlas_fleet as flt  # noqa: E402  (stdlib-pure at import time)
import atlas_fleet_index as fidx  # noqa: E402
import atlas_fleet_mining as fmine  # noqa: E402  (pure read helpers)
import atlas_repo as arp  # noqa: E402  (pure helpers: local_sha, tree-dirty)
sys.path.insert(0, os.path.join(_REPO_ROOT, "inventory"))
import atlas_redact  # noqa: E402  (shared redaction rules; re/typing only)


def _mining() -> Any:
    """The mining module's read-only view helpers. Imported directly: it is
    stdlib-pure at import time and opens nothing."""
    return fmine

SERVER_NAME = "atlas-fleet"
SERVER_VERSION = "0.1.0"
PROTOCOL_VERSION = "2025-06-18"
SUPPORTED_PROTOCOL_VERSIONS = ("2024-11-05", "2025-03-26", "2025-06-18")

PARSE_ERROR = -32700
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602

AUDIT_FILE_NAME = "tool-audit.jsonl"
AUDIT_MAX_BYTES = 5 * 1024 * 1024
DEFAULT_MAX_RESULTS = 3
MAX_MAX_RESULTS = 10
MAX_FILE_LINES = 400

# Mining triage (change: mining-triage). Bounded like every other surface.
DEFAULT_BOARD_LIMIT = 10
MAX_BOARD_LIMIT = 30
DEFAULT_HISTORY_ROWS = 20
MAX_HISTORY_ROWS = 100
MAX_CUT_ROWS = 30
MINING_UNAVAILABLE = "mining-screen-unavailable"

TOOLS: List[Dict[str, Any]] = [
    {
        "name": "fleet_search",
        "description": (
            "Full-text search over the tracked SUBNET code repositories "
            "(the maintained fleet of subnet github repos), across all subnets "
            "or scoped to one netuid. USE THIS for questions about a subnet's "
            "source code, miner/validator implementation, or parameters. "
            "Returns netuid, repository, file path, the commit SHA each file "
            "was indexed at, and matching snippets — cite them. This is the "
            "local tracked clones, NOT live chain state. For the subtensor "
            "chain runtime itself, use the atlas-repo tools instead."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "search terms"},
                "netuid": {"type": "integer", "minimum": 0,
                           "description": "restrict to one subnet"},
                "max_results": {"type": "integer", "minimum": 1,
                                "maximum": MAX_MAX_RESULTS},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "fleet_file",
        "description": (
            "Read a bounded slice of one file from a subnet's tracked clone at "
            "its current local commit (netuid + path from a fleet_search "
            "result). Refuses with a staleness error if the clone and index "
            "disagree — never serves mixed state."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "netuid": {"type": "integer", "minimum": 0},
                "path": {"type": "string"},
                "start_line": {"type": "integer", "minimum": 1},
                "end_line": {"type": "integer", "minimum": 1},
            },
            "required": ["netuid", "path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "fleet_status",
        "description": (
            "Fleet and index freshness: overall slot counts by status, total "
            "clone bytes, and index coverage (indexed / stale slot counts, "
            "total indexed files); with a netuid, that slot's status, local "
            "and indexed SHAs, staleness, and file count. ALWAYS check/report "
            "staleness before presenting subnet-repo facts as current."),
        "inputSchema": {
            "type": "object",
            "properties": {"netuid": {"type": "integer", "minimum": 0}},
            "additionalProperties": False,
        },
    },
    {
        "name": "mining_board",
        "description": (
            "Ranked mining triage: which subnets a NEW INDEPENDENT MINER "
            "could earn on, exactly as the last complete pass stored it, as "
            "compact rows. Every figure is chain state at one block. The "
            "entrant figure is a MODEL (stated in `model`): the lower of "
            "the parity share and the 25th-percentile earner, in alpha per "
            "day and as net TAO per month AT TODAY'S SPOT PRICE after a "
            "subnet-wide sale haircut and the hardware band's rent. Each "
            "row also carries the parity, p25 and median earner figures, "
            "earning and total UID counts, UIDs that joined and axons "
            "served in the last 7 days, validator-weighted UIDs and the "
            "widest "
            "weight row (each defined in `definitions`; none says a UID is "
            "active or idle), consensus mode (Yuma or Null) with flags, "
            "top-1 share, pool depth in days, payback days, hardware band, "
            "entry context and the hardware evidence path. A band marked "
            "assumed is a costing guess: `cpu` means no GPU code was found, "
            "never that a CPU miner is enough. `consensus` "
            "lists the Null subnets and the switches Atlas recorded. "
            "Unrated subnets are listed apart, never ranked last. With "
            "include_cut, excluded subnets with the stored rung and reason. "
            "Use mining_subnet for every stored field. Always report the "
            "economics time and block and the feasibility scan time."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "minimum": 1,
                          "maximum": MAX_BOARD_LIMIT},
                "include_cut": {"type": "boolean",
                                "description": "also return excluded "
                                               "subnets with their reasons"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "mining_subnet",
        "description": (
            "One subnet's full mining picture from its latest classified "
            "observation, stamped with that observation's own time and "
            "block: every economics field, the per-mechanism figures, the "
            "stored outcome (cut rung and reason, or rank and the mechanism "
            "it is based on, or the unrated reason), and every current "
            "feasibility finding with its evidence path and the commit it "
            "was scanned at. Reports `unscanned` distinctly from infeasible, "
            "and states the parity model behind the entrant figure."),
        "inputSchema": {
            "type": "object",
            "properties": {"netuid": {"type": "integer", "minimum": 0}},
            "required": ["netuid"],
            "additionalProperties": False,
        },
    },
    {
        "name": "mining_history",
        "description": (
            "Recorded mining observations for one subnet over time, each "
            "with its stored outcome (cut rung and reason, or rank and "
            "ranking mechanism, or unrated reason) and its per-mechanism "
            "figures, so 'what changed' is answered from stored passes "
            "rather than inferred. Reports insufficient-history until at "
            "least two observations exist; never presents a single "
            "observation as a trend."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "netuid": {"type": "integer", "minimum": 0},
                "field": {"type": "string",
                          "description": "restrict to one economics field"},
                "limit": {"type": "integer", "minimum": 2,
                          "maximum": MAX_HISTORY_ROWS},
            },
            "required": ["netuid"],
            "additionalProperties": False,
        },
    },
]


def _correlation_id() -> str:
    return secretsmod.token_hex(6)


def _utc_now() -> str:
    return datetime.datetime.now(tz=datetime.timezone.utc).isoformat()


def structured_error(category: str, message: str,
                     retry_safe: bool) -> Dict[str, Any]:
    return {
        "error": {
            "category": category,
            "component": SERVER_NAME,
            "retry_safe": retry_safe,
            "message": message,
            "correlation_id": _correlation_id(),
        }
    }


def _model_boundary(observations: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Mark observations stored under a different economics model than the
    newest one, so a model change is never read as a market move. Rows
    with no recorded version predate per-row versions (model 2 or older)."""
    if not observations:
        return {}
    latest = observations[0].get("model_version")
    crossed = False
    for observation in observations:
        same = observation.get("model_version") == latest
        observation["same_model_as_latest"] = same
        crossed = crossed or not same
    if not crossed:
        return {"model_boundary": False}
    return {"model_boundary": True,
            "model_note": "some observations were stored under an earlier "
                          "economics model; do not compare their figures "
                          "with later ones as a change in the subnet"}


class FleetStore:
    """Read-only view over the fleet store + clones."""

    def __init__(self, config_path: str):
        self.config_path = config_path

    def _load(self) -> Dict[str, Any]:
        config = flt.load_config(self.config_path)
        return {"config": config, "db": config["db"],
                "clone_root": config["clone_root"]}

    def _connect(self, db_path: str) -> sqlite3.Connection:
        uri = "file:%s?mode=ro" % db_path.replace("\\", "/")
        return sqlite3.connect(uri, uri=True, timeout=5)

    def _guarded(self) -> Any:
        """Return context or a structured fail-closed error."""
        try:
            context = self._load()
        except flt.FleetError as exc:
            return structured_error("fleet-search-unavailable", str(exc),
                                    retry_safe=False)
        if not os.path.exists(context["db"]):
            return structured_error(
                "fleet-search-unavailable",
                "fleet store not found — run atlas_fleet.py reconcile + index "
                "first", retry_safe=False)
        try:
            connection = self._connect(context["db"])
            try:
                has_index = connection.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND "
                    "name='fleet_files'").fetchone() is not None
            finally:
                connection.close()
        except sqlite3.Error as exc:
            return structured_error("fleet-search-unavailable", str(exc),
                                    retry_safe=True)
        if not has_index:
            return structured_error(
                "fleet-search-unavailable",
                "fleet index not built — run atlas_fleet.py index first",
                retry_safe=False)
        return context

    # -- mining triage (change: mining-triage) ----------------------------

    def _mining_guarded(self) -> Any:
        """Context for the mining tools, or a structured fail-closed error.

        A missing or never-populated store is an explicit named error, never
        an empty successful result that reads like an answer.
        """
        try:
            context = self._load()
        except flt.FleetError as exc:
            return structured_error(MINING_UNAVAILABLE, str(exc),
                                    retry_safe=False)
        if not os.path.exists(context["db"]):
            return structured_error(
                MINING_UNAVAILABLE,
                "fleet store not found — run atlas_fleet_mining.py pass "
                "first", retry_safe=False)
        try:
            connection = self._connect(context["db"])
        except sqlite3.Error as exc:
            return structured_error(MINING_UNAVAILABLE, str(exc),
                                    retry_safe=True)
        try:
            present = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND "
                "name='mine_econ'").fetchone() is not None
            populated = present and connection.execute(
                "SELECT 1 FROM mine_econ LIMIT 1").fetchone() is not None
        except sqlite3.Error as exc:
            connection.close()
            return structured_error(MINING_UNAVAILABLE, str(exc),
                                    retry_safe=True)
        if not populated:
            connection.close()
            return structured_error(
                MINING_UNAVAILABLE,
                "mining screen has never been populated — run "
                "atlas_fleet_mining.py pass first", retry_safe=False)
        context["connection"] = connection
        return context

    @staticmethod
    def _stamps(econ_ts: Optional[str], block: Optional[int],
                feasibility_ts: Optional[str]) -> Dict[str, Any]:
        """Both clocks travel with every answer, each describing the rows
        actually returned: economics move each pass, feasibility only when
        a clone moves."""
        return {"econ_observed_at": econ_ts, "econ_block": block,
                "feasibility_scanned_at": feasibility_ts}

    @staticmethod
    def _outcome(row: Dict[str, Any]) -> Dict[str, Any]:
        """The stored ladder result: exactly one of cut, rank or unrated."""
        if row.get("cut_reason"):
            return {"cut_reason": row["cut_reason"],
                    "cut_detail": row.get("cut_detail")}
        if row.get("rank") is not None:
            return {"rank": row["rank"], "rank_mecid": row.get("rank_mecid")}
        return {"unrated_reason": row.get("unrated_reason")}

    def mining_board(self, limit: Optional[int],
                     include_cut: bool) -> Dict[str, Any]:
        context = self._mining_guarded()
        if "connection" not in context:
            return context
        connection = context["connection"]
        try:
            view = _mining().report(connection, context["config"],
                                    limit=limit, include_cut=include_cut,
                                    cut_limit=MAX_CUT_ROWS)
        except sqlite3.Error as exc:
            return structured_error(MINING_UNAVAILABLE, str(exc),
                                    retry_safe=True)
        finally:
            connection.close()
        compact = _mining().compact_view(view)
        compact.update(self._stamps(view.get("econ_ts"),
                                    view.get("econ_block"),
                                    view.get("feasibility_ts")))
        return compact

    def mining_subnet(self, netuid: int) -> Dict[str, Any]:
        context = self._mining_guarded()
        if "connection" not in context:
            return context
        connection = context["connection"]
        mining = _mining()
        try:
            classified = mining.classified_ts(connection) or ""
            cursor = connection.execute(
                "SELECT * FROM mine_econ WHERE netuid = ? AND ts <= ? "
                "ORDER BY ts DESC LIMIT 1", (netuid, classified))
            columns = [d[0] for d in cursor.description]
            row = cursor.fetchone()
            if row is None:
                return dict(structured_error(
                    "no-mining-evidence",
                    "no classified mining observation recorded for netuid "
                    "%s" % netuid, retry_safe=False),
                    **self._stamps(None, None, None))
            econ = dict(zip(columns, row))
            mechanisms = mining._mechanism_rows(
                connection, econ["ts"], netuid).get(netuid, [])
            feature = mining.latest_feasibility(connection).get(int(netuid))
        finally:
            connection.close()
        return {"status": "ok", "netuid": netuid, "economics": econ,
                "outcome": self._outcome(econ), "mechanisms": mechanisms,
                "parity_model": mining.PARITY_MODEL,
                "feasibility": feature or {"verdict": "unknown",
                                           "unscanned": True},
                **self._stamps(econ["ts"], econ.get("block_ref"),
                               (feature or {}).get("scanned_at"))}

    def mining_history(self, netuid: int, field: Optional[str],
                       limit: int) -> Dict[str, Any]:
        context = self._mining_guarded()
        if "connection" not in context:
            return context
        connection = context["connection"]
        mining = _mining()
        try:
            columns = [d[1] for d in connection.execute(
                "PRAGMA table_info(mine_econ)")]
            if field is not None and field not in columns:
                return dict(structured_error(
                    "invalid", "unknown field %r (available: %s)"
                    % (field, ", ".join(sorted(columns))), retry_safe=False),
                    **self._stamps(None, None, None))
            wanted = ["ts", "block_ref", "confidence", "cut_reason",
                      "cut_detail", "rank", "rank_mecid", "unrated_reason"]
            if "model_version" in columns:
                wanted.append("model_version")
            if field and field not in wanted:
                wanted.append(field)
            elif not field:
                wanted += ["entrant_alpha_day", "net_tao_month",
                           "gross_tao_month", "price_tao", "miner_burn_pct",
                           "owner_share_pct", "earner_count",
                           "top1_share_pct"]
            classified = mining.classified_ts(connection) or ""
            rows = connection.execute(
                "SELECT %s FROM mine_econ WHERE netuid = ? AND ts <= ? "
                "ORDER BY ts DESC LIMIT ?" % ", ".join(wanted),
                (netuid, classified, limit)).fetchall()
            observations = [dict(zip(wanted, row)) for row in rows]
            for observation in observations:
                observation["mechanisms"] = mining._mechanism_rows(
                    connection, observation["ts"], netuid).get(netuid, [])
            feature = mining.latest_feasibility(connection).get(int(netuid))
        except sqlite3.Error as exc:
            connection.close()
            return structured_error(MINING_UNAVAILABLE, str(exc),
                                    retry_safe=True)
        finally:
            try:
                connection.close()
            except sqlite3.Error:
                pass
        stamps = self._stamps(
            observations[0]["ts"] if observations else None,
            observations[0]["block_ref"] if observations else None,
            (feature or {}).get("scanned_at"))
        stamps.update(_model_boundary(observations))
        if len(observations) < 2:
            return dict(structured_error(
                "insufficient-history",
                "netuid %s has %d recorded observation(s); at least two are "
                "needed before any change can be reported"
                % (netuid, len(observations)), retry_safe=True),
                observations=observations,
                parity_model=mining.PARITY_MODEL, **stamps)
        return {"status": "ok", "netuid": netuid,
                "observations": observations,
                "parity_model": mining.PARITY_MODEL, **stamps}

    def _repos_for(self, connection: sqlite3.Connection,
                   netuids: List[int]) -> Dict[int, Optional[str]]:
        if not netuids:
            return {}
        marks = ",".join("?" for _ in netuids)
        return {row[0]: row[1] for row in connection.execute(
            "SELECT netuid, github_repo FROM slots WHERE netuid IN (%s)"
            % marks, netuids)}

    # -- tools ------------------------------------------------------------

    def search(self, query: str, netuid: Optional[int],
               max_results: int) -> Dict[str, Any]:
        context = self._guarded()
        if "error" in context:
            return context
        if netuid is not None and (not isinstance(netuid, int) or netuid < 0):
            return structured_error("invalid", "netuid must be a non-negative "
                                    "integer", retry_safe=False)
        if not fidx.tokenize(query):
            return structured_error("invalid", "query has no searchable terms",
                                    retry_safe=False)
        try:
            connection = self._connect(context["db"])
            try:
                hits = fidx.search(connection, query, netuid=netuid,
                                   max_results=max_results)
                repos = self._repos_for(
                    connection, sorted({hit["netuid"] for hit in hits}))
            finally:
                connection.close()
        except sqlite3.Error as exc:
            return structured_error("store-error", str(exc), retry_safe=True)
        if not hits:
            return {
                "status": "no-fleet-evidence",
                "query": query,
                "message": "No indexed subnet-repo file matches this query. "
                           "The tracked fleet cannot support an answer — say "
                           "so rather than filling the gap.",
            }
        return {
            "status": "ok",
            "query": query,
            "results": [{"netuid": hit["netuid"],
                         "github_repo": repos.get(hit["netuid"]),
                         "path": hit["path"],
                         "indexed_sha": hit["indexed_sha"],
                         "snippet": hit["snippet"]} for hit in hits],
            "note": "Content as of each file's indexed commit SHA — cite "
                    "netuid, repository, path, and SHA. This is the tracked "
                    "clones, not live chain state; check fleet_status for "
                    "staleness.",
        }

    def file(self, netuid: int, path: str, start_line: Optional[int],
             end_line: Optional[int]) -> Dict[str, Any]:
        context = self._guarded()
        if "error" in context:
            return context
        if not isinstance(netuid, int) or netuid < 0:
            return structured_error("invalid", "netuid must be a non-negative "
                                    "integer", retry_safe=False)
        clone = os.path.join(context["clone_root"], str(netuid))
        rel = path.replace("\\", "/").strip().lstrip("/")
        parts = rel.split("/")
        if not rel or ".." in parts or parts[0] == ".git":
            return structured_error("invalid", "path must be a relative "
                                    "repository path", retry_safe=False)
        try:
            connection = self._connect(context["db"])
            try:
                slot = flt.get_slot(connection, netuid)
                indexed_sha = self._indexed_sha(connection, netuid)
            finally:
                connection.close()
        except sqlite3.Error as exc:
            return structured_error("store-error", str(exc), retry_safe=True)
        if not slot or slot.get("status") != "active" or not os.path.isdir(
                os.path.join(clone, ".git")):
            return structured_error(
                "fleet-search-unavailable",
                "no active tracked clone for netuid %s" % netuid,
                retry_safe=False)
        abs_path = arp.contained_file(clone, rel)
        if abs_path is None:
            return structured_error("invalid", "path escapes the tracked "
                                    "clone or passes through a symlink",
                                    retry_safe=False)
        try:
            sha = arp.local_sha(clone)
            dirty = arp.working_tree_dirty(clone)
        except arp.FatalRepoError as exc:
            return structured_error("store-error", str(exc), retry_safe=True)
        if dirty or indexed_sha != sha:
            return structured_error(
                "stale-state",
                "clone/index state is inconsistent for netuid %s (tree %s, "
                "indexed SHA %s vs local %s) — run atlas_fleet.py index; "
                "refusing to serve mixed state"
                % (netuid, "dirty" if dirty else "clean",
                   (indexed_sha or "none")[:12], sha[:12]),
                retry_safe=True)
        if not os.path.isfile(abs_path):
            return structured_error(
                "not-found", "no file %r at the tracked commit — use a path "
                "from a fleet_search result" % rel, retry_safe=False)
        try:
            with open(abs_path, "r", encoding="utf-8",
                      errors="replace") as handle:
                lines = handle.read().splitlines()
        except OSError as exc:
            return structured_error("store-error", str(exc), retry_safe=True)
        total = len(lines)
        start = max(1, start_line or 1)
        end = min(total, end_line or (start + MAX_FILE_LINES - 1))
        end = min(end, start + MAX_FILE_LINES - 1)
        return {
            "status": "ok",
            "netuid": netuid,
            "github_repo": slot.get("github_repo"),
            "path": rel,
            "commit_sha": sha,
            "total_lines": total,
            "lines": [start, end],
            "content": "\n".join(lines[start - 1:end]),
            "note": "Content at the subnet clone's local commit — cite netuid, "
                    "repository, path, and commit_sha.",
        }

    def _indexed_sha(self, connection: sqlite3.Connection,
                     netuid: int) -> Optional[str]:
        row = connection.execute(
            "SELECT indexed_sha FROM index_state WHERE netuid=?",
            (netuid,)).fetchone()
        return row[0] if row else None

    def status(self, netuid: Optional[int]) -> Dict[str, Any]:
        context = self._guarded()
        if "error" in context:
            return context
        try:
            connection = self._connect(context["db"])
            try:
                if netuid is not None:
                    info = fidx.index_freshness(connection, netuid=netuid)
                    info["status_note"] = (
                        "stale=true means the clone advanced past its indexed "
                        "SHA — do NOT present its indexed contents as current.")
                    return info
                overall = flt.fleet_status(connection)
                overall["index"] = fidx.index_freshness(connection)
                overall["note"] = (
                    "index.stale_slots counts slots whose clone advanced past "
                    "their indexed SHA — those are not searchable as current.")
                return overall
            finally:
                connection.close()
        except sqlite3.Error as exc:
            return structured_error("fleet-search-unavailable", str(exc),
                                    retry_safe=True)


def audit_params(params: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """Tool arguments as the audit line stores them: redacted by the shared
    oracle first, then capped, so a cap can never cut a secret in half and
    hide it from the redactor (audit WP14, B10)."""
    return {key: atlas_redact.redact(str(value))[:120]
            for key, value in (params or {}).items()}


class AuditLog:
    """Append-only, size-capped, redacted call log."""

    def __init__(self, path: str):
        self.path = path

    def record(self, tool: str, params: Dict[str, Any], outcome: str) -> None:
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            if (os.path.exists(self.path)
                    and os.path.getsize(self.path) > AUDIT_MAX_BYTES):
                os.replace(self.path, self.path + ".1")
            with open(self.path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps({
                    "timestamp": _utc_now(),
                    "tool": tool,
                    "params": audit_params(params),
                    "outcome": outcome,
                }) + "\n")
        except OSError:
            pass  # auditing must never break the tool path


def handle_tool_call(store: FleetStore, audit: AuditLog, name: str,
                     arguments: Dict[str, Any]) -> Dict[str, Any]:
    if name == "fleet_search":
        query = arguments.get("query")
        if not isinstance(query, str) or not query.strip():
            payload: Dict[str, Any] = structured_error(
                "invalid", "query must be a non-empty string",
                retry_safe=False)
        else:
            netuid = arguments.get("netuid")
            max_results = arguments.get("max_results", DEFAULT_MAX_RESULTS)
            if not isinstance(max_results, int) \
                    or not 1 <= max_results <= MAX_MAX_RESULTS:
                max_results = DEFAULT_MAX_RESULTS
            payload = store.search(query.strip(), netuid, max_results)
    elif name == "fleet_file":
        netuid = arguments.get("netuid")
        path = arguments.get("path")
        start_line = arguments.get("start_line")
        end_line = arguments.get("end_line")
        if not isinstance(path, str) or not path.strip():
            payload = structured_error(
                "invalid", "path must be a non-empty string", retry_safe=False)
        elif any(value is not None and (not isinstance(value, int) or value < 1)
                 for value in (start_line, end_line)):
            payload = structured_error(
                "invalid", "start_line/end_line must be positive integers",
                retry_safe=False)
        else:
            payload = store.file(netuid, path, start_line, end_line)
    elif name == "fleet_status":
        payload = store.status(arguments.get("netuid"))
    elif name == "mining_board":
        limit = arguments.get("limit", DEFAULT_BOARD_LIMIT)
        if not isinstance(limit, int) or not 1 <= limit <= MAX_BOARD_LIMIT:
            limit = DEFAULT_BOARD_LIMIT
        payload = store.mining_board(limit,
                                     bool(arguments.get("include_cut")))
    elif name in ("mining_subnet", "mining_history"):
        netuid = arguments.get("netuid")
        if not isinstance(netuid, int) or netuid < 0:
            payload = structured_error(
                "invalid", "netuid must be a non-negative integer",
                retry_safe=False)
        elif name == "mining_subnet":
            payload = store.mining_subnet(netuid)
        else:
            rows = arguments.get("limit", DEFAULT_HISTORY_ROWS)
            if not isinstance(rows, int) or not 2 <= rows <= MAX_HISTORY_ROWS:
                rows = DEFAULT_HISTORY_ROWS
            field = arguments.get("field")
            payload = store.mining_history(
                netuid, field if isinstance(field, str) else None, rows)
    else:
        payload = structured_error(
            "invalid", "unknown tool: %r (available: %s)"
            % (name, ", ".join(tool["name"] for tool in TOOLS)),
            retry_safe=False)
    audit.record(name, arguments,
                 payload.get("status", "error")
                 if "error" not in payload else payload["error"]["category"])
    return payload


def handle_message(store: FleetStore, audit: AuditLog,
                   message: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    method = message.get("method")
    request_id = message.get("id")
    if not isinstance(method, str):
        return None
    if method.startswith("notifications/"):
        return None
    if method == "initialize":
        params = message.get("params") or {}
        requested = params.get("protocolVersion")
        version = (requested if requested in SUPPORTED_PROTOCOL_VERSIONS
                   else PROTOCOL_VERSION)
        return _result(request_id, {
            "protocolVersion": version,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        })
    if method == "ping":
        return _result(request_id, {})
    if method == "tools/list":
        return _result(request_id, {"tools": TOOLS})
    if method == "tools/call":
        params = message.get("params") or {}
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if not isinstance(name, str) or not isinstance(arguments, dict):
            return _error(request_id, INVALID_PARAMS,
                          "tools/call needs a name and an arguments object")
        payload = handle_tool_call(store, audit, name, arguments)
        return _result(request_id, {
            "content": [{"type": "text", "text": json.dumps(payload)}],
            "isError": "error" in payload,
        })
    if request_id is not None:
        return _error(request_id, METHOD_NOT_FOUND,
                      "method not supported: %s" % method)
    return None


def _result(request_id: Any, result: Dict[str, Any]) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _error(request_id: Any, code: int, message: str) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id,
            "error": {"code": code, "message": message}}


def _audit_path(config_path: str) -> str:
    try:
        config = flt.load_config(config_path)
        base = os.path.dirname(config["db"])
    except flt.FleetError:
        base = os.path.join(_REPO_ROOT, "var", "fleet")
    return os.path.join(base, AUDIT_FILE_NAME)


def serve(config_path: str = flt.CONFIG_FILE, stdin: Any = None,
          stdout: Any = None) -> None:
    stdin = stdin if stdin is not None else sys.stdin
    stdout = stdout if stdout is not None else sys.stdout
    store = FleetStore(config_path)
    audit = AuditLog(_audit_path(config_path))
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            response: Optional[Dict[str, Any]] = _error(
                None, PARSE_ERROR, "invalid JSON")
        else:
            response = (handle_message(store, audit, message)
                        if isinstance(message, dict) else
                        _error(None, PARSE_ERROR, "expected a JSON-RPC object"))
        if response is not None:
            stdout.write(json.dumps(response) + "\n")
            stdout.flush()


if __name__ == "__main__":
    config_file = sys.argv[sys.argv.index("--config") + 1] \
        if "--config" in sys.argv else flt.CONFIG_FILE
    serve(config_file)
