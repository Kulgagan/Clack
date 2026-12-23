"""Reading and writing Clack's own files so that a damaged one, a full disk or a crash in the middle never stops it.

A settings file with one bad byte used to keep the brain from starting, on every launch, until somebody deleted it. So:
  - reading never raises: bad bytes become a mark, a missing or unreadable file is the default;
  - writing goes to a new file that then takes the old one's place: a crash leaves the old or the new one, never half of one;
  - a file that could not be understood is kept beside it (".damaged") before anything takes its place;
  - logs are appended line by line, have a size they never pass (the oldest lines go), and losing a line is not an error.
Everything is readable for the user only.

Calls: json, os. Needs: nothing from other Clack files.
Used by: settings.py, memory/store.py, dictation/vocab.py, __main__.py (private).
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

LOG_CAP = 2_000_000  # bytes a growing file may have
_told: set[str] = set()  # files a failed write was logged for: once is enough


def private(folder: Path) -> None:
    """Make a folder and what is written from now on readable for this user only. Calls: os.umask, chmod."""
    os.umask(0o077)
    try:
        folder.chmod(0o700)
    except OSError:
        pass


def read_text(path: Path, default: str = "") -> str:
    """A text file, whatever is in it; `default` when there is none or it cannot be read. Calls: nothing."""
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return default


def write_text(path: Path, text: str) -> None:
    """Replace a file as one step. Raises OSError when it cannot (disk full, no permission); the old one is then still whole.
    Calls: os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with tmp.open("w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def set_aside(path: Path) -> None:
    """Keep a file nobody could understand as "<name>.damaged", so nothing the user wrote is lost. Calls: os.replace."""
    try:
        os.replace(path, path.with_name(path.name + ".damaged"))
        log.warning("%s was damaged; it is kept as %s.damaged", path.name, path.name)
    except OSError:
        pass


def append_json(path: Path, rec: dict[str, Any], cap: int = LOG_CAP) -> bool:
    """Add a line to a log. Past `cap` bytes the older half goes. False when it could not be written: a log is never worth an error.
    Calls: write_text."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a+b") as f:
            if f.tell() and (f.seek(-1, os.SEEK_END), f.read(1))[1] != b"\n":
                f.write(b"\n")  # the last line was cut off by a crash: this one starts on its own
            f.write((json.dumps(rec, ensure_ascii=False, default=str) + "\n").encode("utf-8", "replace"))
            size = f.tell()
        if size > cap:
            lines = path.read_bytes().splitlines(keepends=True)
            keep, n = [], 0
            for line in reversed(lines):
                n += len(line)
                if n > cap // 2:
                    break
                keep.append(line)
            write_text(path, b"".join(reversed(keep)).decode("utf-8", "replace"))
        return True
    except OSError as exc:
        if str(path) not in _told:
            _told.add(str(path))
            log.warning("could not write %s (%s)", path.name, exc.strerror)
        return False


def read_json_lines(path: Path) -> list[dict[str, Any]]:
    """The records of a log, without lines that were cut off or damaged. Calls: read_text."""
    out = []
    for line in read_text(path).splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict):
            out.append(rec)
    return out
