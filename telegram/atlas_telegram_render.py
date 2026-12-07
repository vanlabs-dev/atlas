"""Telegram message rendering: the Message type, HTML and plain layout,
reading formats, subnet labels, links and severity. Pure: no store, no
network.

Split out of atlas_telegram.py unchanged (change: split-large-modules).
`atlas_telegram` imports every name back; import from there."""

from __future__ import annotations

import datetime
import re
import sqlite3
import urllib.parse
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# Telegram HTML rendering (change: telegram-alert-redesign)
# ---------------------------------------------------------------------------
# Every sender builds a Message: severity marker, plain headline, one
# meaning sentence, labelled facts, body lines, a details fold for
# provenance, an optional next action, and URL buttons. One renderer turns
# it into Telegram HTML and one into plain text. Only Bot-API tags are
# emitted (b, i, code, pre, blockquote expandable, tg-time). Every dynamic
# value passes html_escape(); a real commit subject contains `Vec<PerU16>`,
# which unescaped would 400 the send. Rendered HTML is NEVER truncated
# after rendering: the builder sheds content until the body fits, because
# a post-render slice can cut a tag and 400 every long message.


def html_escape(text: str) -> str:
    return (text.replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;"))


def _typography(text: str) -> str:
    """Operator style rule (2026-07-13): message bodies never contain em
    or en dashes. Anything imported from stored data is normalized here,
    the single choke point."""
    return text.replace("—", "-").replace("–", "-")


# Inline span sentinels. Composed strings wrap spans in these; the HTML
# renderer turns them into entities AFTER escaping (so the span text is
# still escaped), the plain renderer strips them. Recorded text passes
# through rec(), which removes every sentinel, so stored data can never
# open a tag.
_MONO_OPEN, _MONO_CLOSE = "\x01", "\x02"
_BOLD_OPEN, _BOLD_CLOSE = "\x03", "\x04"
_ITAL_OPEN, _ITAL_CLOSE = "\x0e", "\x0f"
# A time token: \x05<unix>;<format>;<fallback>\x06 (see fmt_time).
_TIME_OPEN, _TIME_CLOSE = "\x05", "\x06"
_SENTINELS = (_MONO_OPEN, _MONO_CLOSE, _BOLD_OPEN, _BOLD_CLOSE,
              _ITAL_OPEN, _ITAL_CLOSE, _TIME_OPEN, _TIME_CLOSE)
_TIME_RE = re.compile("\x05(\\d+);([rwdDtT]*);([^\x05\x06]*)\x06")


def rec(value: Any) -> str:
    """Recorded text as display data: stringified, sentinel-free, dashes
    normalized. Never glossed, never interpreted as markup."""
    text = "" if value is None else str(value)
    for mark in _SENTINELS:
        text = text.replace(mark, "")
    return _typography(text)


def mono(text: Any) -> str:
    return _MONO_OPEN + rec(text) + _MONO_CLOSE


def bold(text: Any) -> str:
    return _BOLD_OPEN + rec(text) + _BOLD_CLOSE


def italic(text: Any) -> str:
    return _ITAL_OPEN + rec(text) + _ITAL_CLOSE


def _strip_mono(text: str) -> str:
    """Plain rendering of a composed string: time tokens become their
    fallback text, every other sentinel is removed."""
    text = _TIME_RE.sub(lambda m: m.group(3), text)
    for mark in _SENTINELS:
        text = text.replace(mark, "")
    return text


def _html_spans(text: str) -> str:
    """Escape, then convert sentinels to entities (after escaping, so
    the span content is escaped too)."""
    out = html_escape(text)
    out = _TIME_RE.sub(lambda m: '<tg-time unix="%s" format="%s">%s</tg-time>'
                       % (m.group(1), m.group(2), m.group(3)), out)
    for mark, tag in ((_MONO_OPEN, "<code>"), (_MONO_CLOSE, "</code>"),
                      (_BOLD_OPEN, "<b>"), (_BOLD_CLOSE, "</b>"),
                      (_ITAL_OPEN, "<i>"), (_ITAL_CLOSE, "</i>"),
                      (_TIME_OPEN, ""), (_TIME_CLOSE, "")):
        out = out.replace(mark, tag)
    return out


# Severity markers (change: telegram-alert-redesign). The first character
# of every alert. Markers change no delivery behaviour.
SEVERITY_MARK = {"act": "🔴", "watch": "🟠", "good": "🟢", "info": "🔵",
                 "done": "✅"}


@dataclass
class Message:
    """One outbound message in the house layout. `severity` is a key of
    SEVERITY_MARK, a literal marker (the pulse editions pass their own
    edition emoji), or None for no marker."""
    severity: Optional[str]
    headline: str
    meaning: Optional[str] = None
    facts: List[Tuple[str, str]] = field(default_factory=list)
    body: List[str] = field(default_factory=list)
    details: List[str] = field(default_factory=list)
    next_action: Optional[str] = None
    buttons: List[Tuple[str, str]] = field(default_factory=list)

    def plain(self, max_chars: int = 3500,
              glosses: Optional[Dict[str, str]] = None) -> str:
        return render_plain(self, max_chars, glosses)

    def html(self, max_chars: int = 3500,
             glosses: Optional[Dict[str, str]] = None) -> str:
        return render_html(self, max_chars, glosses)

    def to_dict(self) -> Dict[str, Any]:
        return {"severity": self.severity, "headline": self.headline,
                "meaning": self.meaning,
                "facts": [list(f) for f in self.facts],
                "body": list(self.body), "details": list(self.details),
                "next_action": self.next_action,
                "buttons": [list(b) for b in self.buttons]}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Message":
        return cls(severity=data.get("severity"),
                   headline=data.get("headline") or "",
                   meaning=data.get("meaning"),
                   facts=[tuple(f) for f in data.get("facts") or []],
                   body=list(data.get("body") or []),
                   details=list(data.get("details") or []),
                   next_action=data.get("next_action"),
                   buttons=[tuple(b) for b in data.get("buttons") or []])


def _gloss_text(text: str, glosses: Dict[str, str]) -> str:
    """Attach ' (gloss)' to the first use of each glossed term in ONE
    composed prose sentence (voice canon section 2). Glossing is scoped to
    the meaning sentence so it can never reach a headline or recorded
    data. Word boundaries, case-insensitive, never inside a hyphenated
    compound; a term abutting a mono sentinel keeps the gloss outside the
    code span."""
    for term, gloss in glosses.items():
        pattern = re.compile(r"(?<![\w-])" + re.escape(term) + r"(?![\w-])",
                             re.IGNORECASE)
        match = pattern.search(text)
        if match is None:
            continue
        insert_at = match.end()
        if text[insert_at:insert_at + 1] == _MONO_CLOSE:
            insert_at += 1
        text = (text[:insert_at] + " (" + _typography(gloss) + ")"
                + text[insert_at:])
    return text


def _layout(msg: Message, html: bool,
            glosses: Optional[Dict[str, str]]) -> str:
    span = _html_spans if html else _strip_mono
    mark = SEVERITY_MARK.get(msg.severity or "", msg.severity or "")
    head = _typography(msg.headline)
    first = "<b>%s</b>" % _html_spans(head) if html else _strip_mono(head)
    lines = [(mark + " " if mark else "") + first]
    if msg.meaning:
        meaning = _typography(msg.meaning)
        if glosses:
            meaning = _gloss_text(meaning, glosses)
        lines.append(span(meaning))
    block: List[str] = []
    for label, value in msg.facts:
        label_t, value_t = _typography(label), _typography(value)
        block.append(("<b>%s:</b> %s" % (html_escape(label_t),
                                          _html_spans(value_t)))
                     if html else "%s: %s" % (label_t, _strip_mono(value_t)))
    if block:
        lines.append("")
        lines.extend(block)
    if msg.body:
        lines.append("")
        lines.extend(span(_typography(line)) for line in msg.body)
    if msg.details:
        detail = "\n".join(span(_typography(line)) for line in msg.details)
        if html:
            lines.append("<blockquote expandable>%s</blockquote>" % detail)
        else:
            lines.append("")
            lines.append(detail)
    if msg.next_action:
        action = span(_typography(msg.next_action))
        lines.append(("<b>Next:</b> %s" if html else "Next: %s") % action)
    return "\n".join(lines)


def _fit(msg: Message, max_chars: int, html: bool,
         glosses: Optional[Dict[str, str]]) -> str:
    """Shed content until the rendered body fits (design D3): the details
    fold first (whole lines from the end, then a clipped last line), then
    body lines from the end, then facts from the end, then the meaning.
    The headline and the next action are never dropped."""
    work = Message(**{**msg.__dict__, "facts": list(msg.facts),
                      "body": list(msg.body), "details": list(msg.details)})
    while True:
        body = _layout(work, html, glosses)
        if len(body) <= max_chars:
            return body
        over = len(body) - max_chars
        last = _strip_mono(work.details[-1]) if work.details else ""
        if work.details and len(last) > 80 and len(last) - over - 20 >= 40:
            # A long last line (a listing) is clipped, visibly, before
            # any whole line goes.
            work.details[-1] = _clip_words(last, len(last) - over - 20)
        elif len(work.details) > 1:
            work.details.pop()
        elif work.details and len(last) > 40:
            work.details[0] = _clip_words(last, max(20, len(last) - over - 20))
        elif work.details:
            work.details = []
        elif work.body:
            work.body.pop()
        elif work.facts:
            work.facts.pop()
        elif work.meaning:
            work.meaning = None
        else:
            break
    mark = SEVERITY_MARK.get(msg.severity or "", msg.severity or "")
    room = max_chars - len(mark) - 8
    head = _strip_mono(_typography(msg.headline))[:max(room, 1)]
    return ((mark + " " if mark else "")
            + ("<b>%s</b>" % html_escape(head) if html else head))


def _clip_words(text: str, limit: int) -> str:
    """Trim to `limit` chars on a word boundary, appending … when cut."""
    text = " ".join(str(text).split())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(" ,.;:-")
    return (cut or text[:limit]) + "…"


def render_html(msg: Message, max_chars: int = 3500,
                glosses: Optional[Dict[str, str]] = None) -> str:
    return _fit(msg, max_chars, True, glosses)


def render_plain(msg: Message, max_chars: int = 3500,
                 glosses: Optional[Dict[str, str]] = None) -> str:
    return _fit(msg, max_chars, False, glosses)


# ---------------------------------------------------------------------------
# Reading formats (design D4, D5)
# ---------------------------------------------------------------------------

MINUS = "−"  # minus sign in signed figures; not a dash


def plural(count: Any, word: str, many: Optional[str] = None) -> str:
    """`1 commit`, `2 commits`, with thousands separators."""
    try:
        number = int(count)
    except (TypeError, ValueError):
        return "%s %s" % (rec(count), many or word + "s")
    return "%s %s" % (fmt_int(number),
                      word if number == 1 else (many or word + "s"))


def fmt_int(value: Any) -> str:
    try:
        return "{:,}".format(int(value))
    except (TypeError, ValueError):
        return "n/a" if value is None else rec(value)


def fmt_pct(fraction: Optional[float], digits: int = 3) -> str:
    """A share stored as a fraction, shown as a percentage."""
    if fraction is None:
        return "n/a"
    return ("%%.%df%%%%" % digits) % (fraction * 100.0)


def fmt_change(pct: Optional[float], digits: int = 1) -> str:
    """A signed relative change already in percent."""
    if pct is None:
        return "n/a"
    sign = "+" if pct >= 0 else MINUS
    return ("%s%%.%df%%%%" % (sign, digits)) % abs(pct)


def fmt_tao(value: Optional[float]) -> str:
    """Three significant figures, never scientific notation."""
    if value is None:
        return "n/a"
    if value == 0:
        return "0 τ"
    import math
    places = max(0, 2 - int(math.floor(math.log10(abs(value)))))
    return ("%%.%df τ" % places) % value


def fmt_usd(value: Optional[float]) -> str:
    return "n/a" if value is None else "${:,.2f}".format(value)


def _parse_time(value: Any) -> Optional[datetime.datetime]:
    if value is None:
        return None
    try:
        if isinstance(value, (int, float)):
            return datetime.datetime.fromtimestamp(
                float(value), tz=datetime.timezone.utc)
        parsed = datetime.datetime.fromisoformat(str(value).replace(
            "Z", "+00:00"))
    except (ValueError, OverflowError, OSError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=datetime.timezone.utc)
    return parsed.astimezone(datetime.timezone.utc)


def time_fallback(moment: datetime.datetime) -> str:
    return "%s %d %s, %s UTC" % (moment.strftime("%a"), moment.day,
                                 moment.strftime("%b"),
                                 moment.strftime("%H:%M"))


def fmt_time(value: Any, fmt: str = "wDT") -> str:
    """A recorded instant as a Telegram tg-time token: the HTML body shows
    it in the reader's timezone, plain text shows the UTC fallback. A
    value that does not parse renders as recorded, marked dated."""
    moment = _parse_time(value)
    if moment is None:
        return "n/a" if value is None else "%s (dated)" % rec(value)
    return "%s%d;%s;%s%s" % (_TIME_OPEN, int(moment.timestamp()), fmt,
                             time_fallback(moment), _TIME_CLOSE)


def fmt_date(value: Any) -> str:
    moment = _parse_time(value)
    if moment is None:
        return "n/a" if value is None else rec(value)
    return "%d %s" % (moment.day, moment.strftime("%b"))


# ---------------------------------------------------------------------------
# Subnet names (design D6): the latest recorded panel-snapshot name
# ---------------------------------------------------------------------------

def subnet_names_from(conn: Optional[sqlite3.Connection]) -> Dict[int, str]:
    if conn is None:
        return {}
    try:
        present = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND "
            "name = 'panel_snapshot'").fetchone()
        if present is None:
            return {}
        rows = conn.execute(
            "SELECT netuid, name FROM panel_snapshot WHERE id IN "
            "(SELECT MAX(id) FROM panel_snapshot WHERE name IS NOT NULL "
            "AND name != '' GROUP BY netuid)").fetchall()
    except sqlite3.Error:
        return {}
    return {int(n): rec(name).strip()[:60] for n, name in rows
            if name and rec(name).strip()
            and rec(name).strip().lower() != "unknown"}
def live_db_path(config: Dict[str, Any]) -> str:
    return ((config.get("briefing") or {}).get("live_db")
            or "var/livedata/livedata.db")


def subnet_label(netuid: Any, names: Dict[int, str],
                 capital: bool = True) -> str:
    """`Subnet 49 (Nepher Robotics)` in alerts; the number alone when no
    name is recorded."""
    word = "Subnet" if capital else "subnet"
    try:
        number = int(netuid)
    except (TypeError, ValueError):
        return "%s %s" % (word, rec(netuid))
    name = names.get(number)
    return ("%s %d (%s)" % (word, number, name) if name
            else "%s %d" % (word, number))


def subnet_tag(netuid: Any, names: Dict[int, str]) -> str:
    """`Nepher Robotics (49)` in briefing lists."""
    try:
        number = int(netuid)
    except (TypeError, ValueError):
        return "Subnet %s" % rec(netuid)
    name = names.get(number)
    return "%s (%d)" % (name, number) if name else "Subnet %d" % number


# ---------------------------------------------------------------------------
# Links (design D7): URL buttons from configured templates
# ---------------------------------------------------------------------------

DEFAULT_LINKS = {
    "subtensor_compare":
        "https://github.com/RaoFoundation/subtensor/compare/{prev}...{new}",
    "subtensor_releases": "https://github.com/RaoFoundation/subtensor/releases",
    "github_commit": "https://github.com/{repo}/commit/{sha}",
    "github_compare": "https://github.com/{repo}/compare/{prev}...{new}",
    "atlas_commit": "https://github.com/vanlabs-dev/atlas/commit/{sha}",
    "taostats_subnet": "https://taostats.io/subnets/{netuid}",
}
_URL_VALUE_RE = re.compile(r"^[A-Za-z0-9._/-]+$")


def link(config: Optional[Dict[str, Any]], key: str,
         **values: Any) -> Optional[str]:
    """A URL from the configured template, or None when the template or a
    value is missing or unsafe. A None never blocks delivery: the button
    is just omitted."""
    links = dict(DEFAULT_LINKS)
    links.update(((config or {}).get("links") or {}))
    template = links.get(key)
    if not isinstance(template, str) or not template:
        return None
    clean = {}
    for name, value in values.items():
        text = "" if value is None else str(value).strip()
        if not text or not _URL_VALUE_RE.match(text) or ".." in text:
            return None
        clean[name] = text
    try:
        url = template.format(**clean)
    except (KeyError, IndexError, ValueError):
        return None
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        return None
    return url


def repo_slug(github_repo: Any) -> Optional[str]:
    """owner/repo from a recorded GitHub URL or slug."""
    if not github_repo:
        return None
    parts = str(github_repo).rstrip("/").removesuffix(".git").split("/")
    slug = "/".join(parts[-2:])
    return slug if len(parts) >= 2 and _URL_VALUE_RE.match(slug) else None


def button(config: Optional[Dict[str, Any]], text: str, key: str,
           **values: Any) -> List[Tuple[str, str]]:
    url = link(config, key, **values)
    return [(text, url)] if url else []


# ---------------------------------------------------------------------------
# Severity selection (design D8)
# ---------------------------------------------------------------------------

def severity_for(event_class: str, **fields: Any) -> str:
    """The marker for one event, from its class and recorded fields."""
    if event_class == "chain-runtime-upgrade":
        return "act" if fields.get("governance_crossed") else "watch"
    if event_class == "chain-parameter-change":
        return ("act" if fields.get("item") in _ACT_PARAMS else "watch")
    if event_class == "gate-crossing":
        if fields.get("emission_enabled") == 0:
            return "info"
        return "act" if fields.get("direction") == "fell-below" else "good"
    if event_class in ("fail-closed", "probe-drift", "upgrade-blocked"):
        return "act"
    if event_class == "knowledge-ingestion":
        return "watch" if fields.get("staged") else "info"
    if event_class in ("churn-digest", "signal-digest", "subnet-registry",
                       "upgrade-waiting"):
        return "info"
    if event_class == "deploy-applied":
        return "watch" if fields.get("owed") else "done"
    if event_class in ("upgrade-updated", "upgrade-dry-run", "probe-cleared",
                       "test"):
        return "done"
    return "watch"


_ACT_PARAMS = frozenset(("EmissionBarRank", "EmissionBarQuantile",
                         "EmissionGateExponent", "SubnetEmissionEnabled"))


def message_event(msg: Message, event_id: str, event_class: str,
                  created_at: str, max_chars: int,
                  glosses: Optional[Dict[str, str]],
                  **extra: Any) -> Dict[str, Any]:
    """The scan's event dict for one Message."""
    event = {"event_id": event_id, "event_class": event_class,
             "created_at": created_at,
             "text": render_plain(msg, max_chars, glosses),
             "html": render_html(msg, max_chars, glosses),
             "buttons": list(msg.buttons),
             "message": msg.to_dict()}
    event.update(extra)
    return event
