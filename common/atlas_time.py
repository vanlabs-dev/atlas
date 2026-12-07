"""The one clock format Atlas stores: UTC, ISO 8601, with its offset."""

from __future__ import annotations

import datetime


def utc_now() -> str:
    return datetime.datetime.now(tz=datetime.timezone.utc).isoformat()
