"""One reader for `KEY=VALUE` credential files and one order of lookup.

The order: the first listed file that holds the name, then the process
environment. A file is the operator's deliberate setting on the device;
the environment is the fallback for tests and runs by hand.
"""

from __future__ import annotations

import os
from typing import Dict, Mapping, Optional, Sequence


def read_env_file(path: str) -> Dict[str, str]:
    """The names and values of one file. Blank lines, `#` comments, an
    `export ` prefix and one pair of quotes around a value are accepted;
    a name with an empty value is left out.

    Only a regular file is read: a missing path, a device or a FIFO (a
    sandbox mask) gives no values. An error while reading a real file is
    raised, so a permission problem stays visible."""
    values: Dict[str, str] = {}
    if not os.path.isfile(path):
        return values
    with open(path, "r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            if key.startswith("export "):
                key = key[len("export "):].strip()
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            if key and value:
                values[key] = value
    return values


def merged(files: Sequence[str],
           environ: Optional[Mapping[str, str]] = None) -> Dict[str, str]:
    """Every name from the files (the first file that holds a name wins),
    then the names only the process environment has."""
    out: Dict[str, str] = {}
    for path in files:
        for key, value in read_env_file(path).items():
            out.setdefault(key, value)
    for key, value in (os.environ if environ is None else environ).items():
        out.setdefault(key, value)
    return out


def lookup(name: str, files: Sequence[str],
           environ: Optional[Mapping[str, str]] = None) -> str:
    """The value of one name in the same order, stripped; "" when no file
    and no environment holds it."""
    for path in files:
        value = read_env_file(path).get(name, "").strip()
        if value:
            return value
    source = os.environ if environ is None else environ
    return (source.get(name) or "").strip()
