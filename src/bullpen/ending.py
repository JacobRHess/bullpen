"""Closes the program of an agent that the user put into the Memorizer. Nothing else in Bullpen ends an agent."""

import json
from collections.abc import Callable
from pathlib import Path

import psutil

from .collect import FILETIME_EPOCH, OPENCODE
from .files import open_shared, query
from .windows import may_touch, plain, shows, title_of, without

PATIENCE = 10


class StillOpen(Exception):
    """Why the agent was not closed, in words for the user."""


def close_claude(home: Path, worker: dict, unchanged: Callable[[], bool], process=psutil.Process) -> None:
    """Every check is made again right before the end, because saving takes a while and the user may have gone on."""
    session, pid = worker["id"].split(":")[1], (worker.get("detail") or {}).get("pid") or worker["id"].split(":")[2]
    if others := other_windows(home, session, int(pid), process):
        raise StillOpen(
            f"This conversation is open in {len(others) + 1} windows, so nothing was closed. Close the ones "
            "that you do not need yourself."
        )
    try:
        with open_shared(home / ".claude/sessions" / f"{int(pid)}.json") as f:
            now = json.load(f)
        found = process(int(pid))
        name, began = found.name().lower(), found.create_time()
    except (FileNotFoundError, psutil.NoSuchProcess):
        return
    started = int(now["procStart"]) / 1e7 - FILETIME_EPOCH if now.get("procStart") else now["startedAt"] / 1000
    if now["sessionId"] != session or now["pid"] != int(pid) or abs(began - started) > 5:
        raise StillOpen("Another session runs in its window now, so nothing was closed.")
    if name not in ("claude.exe", "node.exe"):
        raise StillOpen(f"Its program is {name}, which Bullpen does not close.")
    if now.get("status") != "idle" or not unchanged():
        raise StillOpen("It went on working while it was being saved, so it was not closed.")
    end(found)


def other_windows(home: Path, session: str, pid: int, process=psutil.Process) -> list[int]:
    """The other programs that have this conversation open now."""
    found = []
    for file in (home / ".claude/sessions").glob("*.json"):
        if not file.stem.isdecimal() or int(file.stem) == pid:
            continue
        try:
            with open_shared(file) as f:
                now = json.load(f)
            if now.get("sessionId") != session:
                continue
            started = int(now["procStart"]) / 1e7 - FILETIME_EPOCH if now.get("procStart") else now["startedAt"] / 1000
            if abs(process(int(file.stem)).create_time() - started) <= 5:
                found.append(int(file.stem))
        except (FileNotFoundError, psutil.NoSuchProcess):
            continue
        except (PermissionError, ValueError) as e:
            raise StillOpen("Bullpen could not tell whether another window has it open. Try again.") from e
    return found


def end(found: psutil.Process) -> None:
    if not may_touch(found.pid):
        raise StillOpen("This Bullpen may only touch the programs it was given, so nothing was closed.")
    try:
        found.terminate()
        found.wait(PATIENCE)
    except psutil.NoSuchProcess:
        return
    except (psutil.AccessDenied, psutil.TimeoutExpired) as e:
        raise StillOpen(f"Windows did not let Bullpen close it ({type(e).__name__}).") from e


def programs(names: set[str]) -> list[psutil.Process]:
    return [p for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() in names]


def window_of(
    worker: dict, found: list, title: Callable[[int], str], names: list[str]
) -> tuple[psutil.Process | None, list[str]]:
    """The one program in the agent's folder whose window carries the agent's name, and all titles in that folder.

    names are those of every chat of the tool. Nobody is certain if two windows fit, or two chats fit the window."""
    folder = worker["detail"].get("folder")
    here, titles = [], []
    for p in found:
        try:
            if not folder or not same_folder(p.cwd(), folder):
                continue
            said = title(p.pid)
        except (psutil.Error, OSError):
            continue
        titles.append(said)
        if shows(said, worker["name"]):
            here.append((p, said))
    if len(here) != 1 or sum(shows(here[0][1], n) for n in names) != 1:
        return None, titles
    return here[0][0], titles


def same_folder(a: str, b: str) -> bool:
    return Path(a.removeprefix("\\\\?\\")) == Path(b.removeprefix("\\\\?\\"))


def codex_names(home: Path) -> list[str]:
    """The names of the loaded chats, any of which a window could show."""
    base = home / ".codex"
    db = max(base.glob("state_*.sqlite"), key=lambda p: int(p.stem.split("_")[1]))
    loaded = {f.stem for f in (base / "thread-writer-locks").glob("[0-9]*.lock")}
    rows = query(db, "select * from threads")
    return [dict(r).get("name") or r["title"] or "" for r in rows if r["id"] in loaded]


def close_codex(home: Path, worker: dict, unchanged: Callable[[], bool], found=None, title=title_of) -> None:
    if found is None:
        found = [p for p in programs({"codex.exe"}) if "app-server" not in p.cmdline()]
    # Codex puts the folder into every title, and nothing else into that of a chat without a name.
    folders = set(Path(worker["detail"].get("folder") or "").parts)
    named = plain(worker["name"]) not in {plain(f) for f in folders}
    window = named and window_of(worker, found, lambda pid: without(title(pid), folders), codex_names(home))[0]
    if not window:
        raise StillOpen("Bullpen could not tell for certain which Codex window it is in, so close that one yourself.")
    if not unchanged():
        raise StillOpen("It went on working while it was being saved, so it was not closed.")
    end(window)


def close_opencode(home: Path, worker: dict, unchanged: Callable[[], bool], found=None, title=title_of) -> str | None:
    db, session = home / ".local/share/opencode/opencode.db", worker["id"].partition(":")[2]
    asks = "select id, title, directory, time_busy busy, coalesce(time_idle, 0) idle from session_v2"
    rows = {r["id"]: r for r in query(db, asks)}
    mine = rows.get(session)
    if not mine or not mine["idle"] or mine["idle"] != worker["since"] or mine["idle"] < (mine["busy"] or 0):
        raise StillOpen("It went on working while it was being saved, so it was not closed.")
    found = programs(OPENCODE) if found is None else found
    windows = [p for p in found if not {"--service", "serve"} & set(p.cmdline())]
    window, titles = window_of(worker, windows, title, [r["title"] or "" for r in rows.values()])
    if window:
        began = window.create_time() * 1000
        at_work = [r for r in rows.values() if (r["busy"] or 0) > r["idle"] and r["busy"] >= began]
        # One window can go on with a chat that it no longer shows.
        if any(
            same_folder(r["directory"], worker["detail"]["folder"])
            and not any(shows(t, r["title"] or "") for t in titles)
            for r in at_work
        ):
            raise StillOpen(
                "Another chat in its folder is still working and may be in the same window. Try again later."
            )
        return end(window)
    if len(windows) < len(found):
        return "It has left the office. The OpenCode app keeps all its chats in one program, so that stays open."
    raise StillOpen("Bullpen could not tell for certain which OpenCode window it is in, so close that one yourself.")


CLOSERS = {"claude": close_claude, "codex": close_codex, "opencode": close_opencode}


def close(home: Path, worker: dict, unchanged: Callable[[], bool]) -> str | None:
    """Raises StillOpen if it stays. Gives the words for the user if it did not end like the others."""
    return CLOSERS[worker["kind"]](home, worker, unchanged)
