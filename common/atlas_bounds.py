"""Reads with a size limit: an HTTP body, a text file, a command's output.

Each function holds at most `max_bytes` plus one read chunk in memory and
raises `TooLarge` when the source has more. Nothing is cut silently: the
caller decides what an oversized source means."""

from __future__ import annotations

import subprocess
import threading
from typing import Any, Dict, List, Optional, Sequence, Tuple

_CHUNK = 65536
_JOIN_SECONDS = 5


class TooLarge(ValueError):
    """The source holds more than `limit` bytes."""

    def __init__(self, what: str, limit: int) -> None:
        super().__init__("%s is over %d bytes" % (what, limit))
        self.limit = limit


def read_body(response: Any, max_bytes: int) -> bytes:
    """The whole body of an open HTTP response. Raises TooLarge when the
    body is longer than `max_bytes`."""
    body: bytes = response.read(max_bytes + 1)
    if len(body) > max_bytes:
        raise TooLarge("response body", max_bytes)
    return body


def read_text(path: str, max_bytes: int) -> str:
    """The whole text of a file, as a text-mode read gives it: UTF-8 with
    replacement, every line end a line feed. Raises TooLarge when the file is
    longer than `max_bytes`, and OSError as `open` does."""
    with open(path, "rb") as handle:
        data = handle.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise TooLarge("file", max_bytes)
    return (data.decode("utf-8", errors="replace")
            .replace("\r\n", "\n").replace("\r", "\n"))


def run_capped(command: Sequence[str], *, max_bytes: int,
               timeout: Optional[float] = None,
               env: Optional[Dict[str, str]] = None,
               stdin: Optional[bytes] = None) -> Tuple[int, bytes, bytes]:
    """Run `command` (no shell) and return (exit code, stdout, stderr).

    When stdout or stderr passes `max_bytes` the process is killed and
    TooLarge is raised. When `timeout` seconds pass the process is killed
    and subprocess.TimeoutExpired is raised. Raises FileNotFoundError as
    `subprocess.Popen` does."""
    proc = subprocess.Popen(
        list(command), env=env,
        stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    over = threading.Event()
    kept: Tuple[List[bytes], List[bytes]] = ([], [])

    def drain(pipe: Any, sink: List[bytes]) -> None:
        total = 0
        try:
            while True:
                chunk = pipe.read1(_CHUNK)
                if not chunk:
                    return
                total += len(chunk)
                if total > max_bytes:
                    over.set()
                    proc.kill()
                    return
                sink.append(chunk)
        except (OSError, ValueError):
            return  # the pipe closed under the reader
        finally:
            pipe.close()

    def feed(pipe: Any, data: bytes) -> None:
        try:
            pipe.write(data)
        except (OSError, ValueError):
            pass  # the command ended before it read its input
        finally:
            try:
                pipe.close()
            except OSError:
                pass

    threads = [threading.Thread(target=drain, args=(proc.stdout, kept[0]),
                                daemon=True),
               threading.Thread(target=drain, args=(proc.stderr, kept[1]),
                                daemon=True)]
    if stdin is not None:
        threads.append(threading.Thread(target=feed, args=(proc.stdin, stdin),
                                        daemon=True))
    for thread in threads:
        thread.start()
    timed_out = False
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        proc.kill()
        proc.wait()
    for thread in threads:
        thread.join(_JOIN_SECONDS)
    if over.is_set():
        raise TooLarge("output of %s" % command[0], max_bytes)
    if timed_out:
        raise subprocess.TimeoutExpired(list(command), timeout or 0)
    return proc.returncode, b"".join(kept[0]), b"".join(kept[1])
