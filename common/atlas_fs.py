"""File writes that a reader never sees half done."""

from __future__ import annotations

import os
from typing import Optional


def atomic_write(path: str, text: str, *, private: bool = False,
                 newline: Optional[str] = None) -> None:
    """Write `text` to `path` through `<path>.tmp` and a rename, so a
    reader gets the old file or the new one. `private` creates the file
    readable by its owner only. The directory is created when missing."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    if private:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        handle = os.fdopen(fd, "w", encoding="utf-8", newline=newline)
    else:
        handle = open(tmp, "w", encoding="utf-8", newline=newline)
    with handle:
        handle.write(text)
    os.replace(tmp, path)
