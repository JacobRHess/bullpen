"""One conversation is one worker, however many windows of Claude Code have it open.

The worker keeps the id it got from the first of its windows for as long as one of them is open, so the pid in an id
says nothing about where to type. `windows` is only there with more than one, each as {pid, state, activity, started,
used, picked}. detail.pid is the window that messages go to: the one that the user picked, else the one used last.
"""

import threading
from datetime import datetime

from .clock import time_of_day

RANK = {"waiting": 0, "working": 1}


def conversation(id: str) -> str:
    """What stays of an id when a conversation is closed and opened again in another window."""
    head, _, pid = id.rpartition(":")
    return head if pid.isdecimal() and (head.startswith("claude:") or ":claude:" in head) else id


def door(worker: dict) -> dict:
    """The window that a message goes to, or the worker itself if it has only one."""
    pid = worker.get("detail", {}).get("pid")
    return next((w for w in worker.get("windows", ()) if w["pid"] == pid), worker)


def asking(worker: dict) -> int | None:
    """The window that shows a question for the user, else the one for messages."""
    return next((w["pid"] for w in worker.get("windows", ()) if w["state"] == "waiting"), worker["detail"].get("pid"))


class Desks:
    def __init__(self):
        self._ids: dict[str, str] = {}
        self._picked: dict[str, int] = {}
        self._guard = threading.Lock()

    def pick(self, id: str, pid: int) -> None:
        with self._guard:
            self._picked[conversation(id)] = pid

    def join(self, leads: list[dict]) -> tuple[list[dict], dict[str, dict]]:
        """The workers, and {id of each window: the worker it belongs to}. Each lead has its `window` so far."""
        groups: dict[str, list[dict]] = {}
        for w in leads:
            groups.setdefault(conversation(w["id"]), []).append(w)
        with self._guard:
            first = {k: min(g, key=lambda w: w["window"]["started"])["id"] for k, g in groups.items()}
            self._ids = {k: self._ids.get(k, id) for k, id in first.items()}
            here = {k: {w["window"]["pid"] for w in g} for k, g in groups.items()}
            self._picked = {k: pid for k, pid in self._picked.items() if pid in here.get(k, ())}
            picked, ids = dict(self._picked), dict(self._ids)
        out, belongs = [], {}
        for key, group in groups.items():
            one = self._one(group, picked.get(key)) | {"id": ids[key]}
            out.append(one)
            belongs |= {w["id"]: one for w in group}
        return out, belongs

    @staticmethod
    def _one(group: list[dict], picked: int | None) -> dict:
        windows = sorted((w["window"] for w in group), key=lambda w: w["started"])
        # The busiest speaks for all. Among equals it is the one in which something happened last.
        first = min(group, key=lambda w: (RANK.get(w["state"], 2), -(w["since"] or 0)))
        one = {k: v for k, v in first.items() if k != "window"}
        if len(windows) == 1:
            return one
        goes = next((w for w in windows if w["pid"] == picked), None) or max(windows, key=lambda w: w["used"] or 0)
        told = {"pid": goes["pid"], "started": windows[0]["started"], "windows": in_words(windows, goes)}
        return one | {"windows": [w | {"picked": w["pid"] == picked} for w in windows], "detail": one["detail"] | told}


def called(window: dict) -> str:
    began = datetime.fromtimestamp(window["started"] / 1000)
    day = "" if began.date() == datetime.now().date() else f"{began:%b} {began.day}, "
    return f"opened {day}{time_of_day(began)}"


def in_state(window: dict) -> str:
    return {"waiting": "needs you", "working": "working", "idle": "idle"}.get(window["state"], "open")


def in_words(windows: list[dict], goes: dict) -> str:
    said = [", ".join([called(w), in_state(w), *(["gets your messages"] if w is goes else [])]) for w in windows]
    return f"{len(windows)}: {'; '.join(said)}"
