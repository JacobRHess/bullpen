"""Usage and spending, only as each tool reports it itself. No key is read, and nothing is estimated.

Claude Code keeps its limits out of its files, so they come from its own `/usage` command, which costs nothing.
If a version ever ran that as a real prompt, the answer says so and it is not asked again until a restart.
"""

import json
import logging
import re
import shutil
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path

from .files import query
from .transcripts import lines_backwards

REFRESH_SECONDS = 300
CODEX_FILES = 8
LIMIT = re.compile(r"^Current (.+?): (\d+(?:\.\d+)?)% used(?: · (.+))?$", re.M)
ACTIVITY = re.compile(r"^Last 24h · (.+)$", re.M)
PAID = "this version of Claude Code treats /usage as a normal prompt, so it is not asked again"
log = logging.getLogger("bullpen")


class CostsMoney(Exception):
    """The usage command ran as a real prompt, so it must not run again."""


def ask_claude() -> dict:
    exe = shutil.which("claude")
    if not exe:
        raise FileNotFoundError("the claude command was not found")
    done = subprocess.run(
        [exe, "-p", "/usage", "--output-format", "json", "--no-session-persistence", "--strict-mcp-config"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        timeout=60,
        cwd=tempfile.gettempdir(),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if done.returncode:
        if spent(done.stdout):
            raise CostsMoney(PAID)
        raise RuntimeError(f"claude stopped with code {done.returncode}")
    return json.loads(done.stdout)


def spent(out: str) -> bool:
    """Whether a call that failed was a paid prompt all the same."""
    try:
        answer = json.loads(out)
    except ValueError:
        return False
    return isinstance(answer, dict) and bool(answer.get("total_cost_usd"))


def claude_usage(answer: dict) -> list[dict]:
    if answer["num_turns"] or answer["total_cost_usd"]:
        raise CostsMoney(PAID)
    text = answer["result"]
    out = []
    for name, percent, note in LIMIT.findall(text):
        scope = re.search(r"\((.+)\)", name)
        which = "" if not scope or scope[1] == "all models" else f" {scope[1]}"
        period = "week" if "week" in name else "session" if "session" in name else name
        out.append({"name": f"Claude{which}, {period}", "percent": float(percent), "note": note})
    if not out:
        raise ValueError("Claude's usage report has no limits in it")
    if active := ACTIVITY.search(text):
        day = f"Last 24 hours on this PC: {active[1].replace(' · ', ', ')}"
        out[0]["note"] = ". ".join(filter(None, (out[0]["note"], day)))
    return out


def period(minutes: int) -> str:
    if minutes == 10080:
        return "week"
    return f"{minutes // 1440} days" if minutes >= 1440 else f"{minutes // 60} hours"


def last_limits(path: Path) -> tuple[str, dict] | None:
    for d in lines_backwards(path):
        payload = d.get("payload") or {}
        if payload.get("type") == "token_count" and payload.get("rate_limits"):
            return d["timestamp"], payload["rate_limits"]
    return None


def codex_usage(home: Path) -> list[dict]:
    files = sorted((home / ".codex/sessions").glob("**/*.jsonl"), key=lambda f: f.stat().st_mtime, reverse=True)
    if not files:
        return []
    reports = [r for r in map(last_limits, files[:CODEX_FILES]) if r]
    if not reports:
        raise ValueError("no usage in Codex's latest sessions")
    at, limits = max(reports, key=lambda r: r[0])
    out = []
    for limit in filter(None, (limits.get("primary"), limits.get("secondary"))):
        item = {"name": f"Codex, {period(limit['window_minutes'])}", "at": at}
        if limit["resets_at"] < time.time():
            out.append(item | {"note": "Has reset since Codex last reported"})
        else:
            out.append(item | {"percent": limit["used_percent"], "resets": limit["resets_at"] * 1000})
    credits = limits.get("credits") or {}
    if credits.get("has_credits"):
        out.append({"name": "Codex credits left", "amount": str(credits["balance"]), "at": at})
    return out


def opencode_usage(home: Path) -> list[dict]:
    path = home / ".local/share/opencode/opencode.db"
    if not path.exists():
        return []
    row = query(path, "select sum(cost) cost, max(time_updated) last from session_v2")[0]
    note = "All time, by its own count"
    return [{"name": "OpenCode spent", "amount": f"${row['cost'] or 0:.2f}", "note": note, "used": row["last"]}]


class Usage:
    def __init__(self, home: Path, ask: Callable[[], dict] | None = None):
        self.readers = {"Codex": lambda: codex_usage(home), "OpenCode": lambda: opencode_usage(home)}
        if ask:
            self.readers = {"Claude": lambda: claude_usage(ask())} | self.readers
        self.found: dict[str, list[dict]] = {}
        self.asked = None
        self.busy = threading.Lock()

    def refresh(self):
        for name, read in list(self.readers.items()):
            try:
                self.found[name] = read()
            except Exception as e:  # one unreadable tool must not hide the others, and the board names it
                log.warning("Usage of %s: %s: %s", name, type(e).__name__, e)
                self.found[name] = [{"name": name, "problem": f"{type(e).__name__}: {e}"}]
                if isinstance(e, CostsMoney):
                    del self.readers[name]

    def _refresh_and_release(self):
        try:
            self.refresh()
        finally:
            self.busy.release()

    def items(self) -> list[dict] | None:
        """The latest figures at once, or None before the first ones. New ones are read beside it."""
        due = self.asked is None or time.monotonic() - self.asked > REFRESH_SECONDS
        if due and self.busy.acquire(blocking=False):
            self.asked = time.monotonic()
            threading.Thread(target=self._refresh_and_release, daemon=True).start()
        return [i for items in list(self.found.values()) for i in items] if self.found else None
