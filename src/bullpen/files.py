"""Open other tools' files without ever getting in their way. Strictly read-only."""

import ctypes
import json
import msvcrt
import os
import sqlite3
import time
from contextlib import closing
from ctypes import wintypes
from pathlib import Path
from typing import BinaryIO

GENERIC_READ = 0x80000000
SHARE_ALL = 0x1 | 0x2 | 0x4  # read, write, delete
OPEN_EXISTING = 3
INVALID_HANDLE = ctypes.c_void_p(-1).value

_create_file = ctypes.WinDLL("kernel32", use_last_error=True).CreateFileW
_create_file.restype = wintypes.HANDLE
_create_file.argtypes = [
    wintypes.LPCWSTR,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.LPVOID,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.HANDLE,
]


def _share(path: str, _flags: int) -> int:
    handle = _create_file(path, GENERIC_READ, SHARE_ALL, None, OPEN_EXISTING, 0, None)
    if handle == INVALID_HANDLE:
        code = ctypes.get_last_error()
        raise OSError(None, ctypes.FormatError(code), path, code)
    return msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY | os.O_NOINHERIT)


def open_shared(path: Path) -> BinaryIO:
    """Python's own open() stops the file's owner from deleting it until it is closed.

    Most programs still cannot replace a file while anyone has it open, so read quickly and only what changed.
    """
    return open(path, "rb", opener=_share)


def read_json(path: Path) -> dict:
    with open_shared(path) as f:
        return json.loads(f.read())


def read_changing_json(path: Path, tries: int = 10) -> dict:
    """For a file its owner keeps replacing. Windows refuses to open it in the instant that happens."""
    while True:
        try:
            return read_json(path)
        except PermissionError:
            if (tries := tries - 1) <= 0:
                raise
            time.sleep(0.02)


def query(path: Path, sql: str, args=()) -> list[sqlite3.Row]:
    """SQLite creates missing -wal and -shm files even to read. Told the file cannot change, it creates nothing."""
    wal, shm = Path(f"{path}-wal"), Path(f"{path}-shm")
    pending = wal.exists() and wal.stat().st_size > 0
    if pending and not shm.exists():
        raise FileNotFoundError(f"{shm.name} is missing, and reading {path.name} would create it")
    mode = "mode=ro" if wal.exists() and shm.exists() else "mode=ro&immutable=1"
    with closing(sqlite3.connect(f"{path.as_uri()}?{mode}", uri=True, timeout=2)) as db:
        db.row_factory = sqlite3.Row
        return db.execute(sql, args).fetchall()


def opencode_messages(db: Path, session: str, limit: int, kind: str | None = None) -> list[tuple[sqlite3.Row, dict]]:
    """The newest messages of a session, newest first. A part can be stored in its message or in its own table.

    One from another computer is a file of its own, with everything in place."""
    if db.suffix == ".json":
        messages = [m for m in json.loads(db.read_bytes()) if kind in (None, m["type"])]
        return [(m, m["data"]) for m in messages[:limit]]
    rows = query(
        db,
        "select * from session_message where session_id = ? and type = coalesce(?, type) order by seq desc limit ?",
        (session, kind, limit),
    )
    out = [(r, json.loads(r["data"])) for r in rows]
    apart: dict[str, list[dict]] = {}
    for p in query(
        db,
        f"select message_id, data from session_part where message_id in ({','.join('?' * len(rows))}) order by ordinal",
        [r["id"] for r in rows],
    ):
        apart.setdefault(p["message_id"], []).append(json.loads(p["data"]))
    for r, data in out:
        if r["id"] in apart:
            data["content"] = (data.get("content") or []) + apart[r["id"]]
    return out


def room(home: Path) -> Path:
    """The empty folder that the manager's own claude runs in. While it runs, Claude Code lists a session here."""
    return home / ".bullpen" / "manager-room"
