"""The AI programs of this PC: what runs, and the fixed ways in which they are started and ended.

Each way is the one by which this user already has the program started: its own app, a task of Windows, a script in the
Startup folder. Two of them have a script that starts the program again whenever it ends. That one is ended first, or
"Stop" would last 15 seconds.
"""

import logging
import os
import re
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import psutil

from bullpen.collect import listing
from bullpen.hire import NAMES, CannotStart, environment, program
from bullpen.windows import NO_WINDOW, may_touch

from . import _hands as hands

log = logging.getLogger("bullpen")

OLLAMA = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Ollama"
COMFY = Path("D:/tools/ComfyUI_windows_portable")
COMFY_TASK = "ComfyUI"
STARTUP = Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup"
REMOTE = STARTUP / "Claude remote (MAIN).vbs"
OPENCODE = Path(os.environ.get("APPDATA", "")) / "ai.opencode.desktop/cli"
DETACHED = 0x00000008 | 0x00000200  # no console, and no Ctrl+C from the one of Bullpen
UP_SECONDS = {"ollama": 40, "comfyui": 240, "claude-remote": 40, "opencode": 40}
STEADY_SECONDS, DOWN_SECONDS, END_SECONDS = 5, 3, 15


class CannotDo(Exception):
    """Nothing was changed, or not all of it, and the text says why."""


@dataclass(frozen=True)
class Seen:
    pid: int
    name: str
    created: float
    parent: int
    cmdline: tuple[str, ...]

    def says(self, *words: str) -> bool:
        return set(words) <= set(self.cmdline)

    def line(self) -> str:
        return " ".join(self.cmdline).replace("\\", "/").lower()


NAMED = {
    "ollama.exe",
    "ollama app.exe",
    "python.exe",
    "claude.exe",
    "powershell.exe",
    "opencode-cli.exe",
    "codex.exe",
}


def processes() -> list[Seen]:
    found = []
    for pid, (name, created, parent) in listing.renew().items():
        if name not in NAMED:
            continue
        try:
            found.append(Seen(pid, name, created, parent, tuple(psutil.Process(pid).cmdline())))
        except psutil.Error:  # it has ended, or belongs to somebody else
            continue
    return found


def of(key: str, all: list[Seen]) -> tuple[list[Seen], list[Seen]]:
    """The program itself, and whatever would start it again."""
    root = str(COMFY).replace("\\", "/").lower()

    def keeper(script: str) -> list[Seen]:
        return [p for p in all if p.name == "powershell.exe" and p.line().rstrip('" ').endswith(script)]

    if key == "ollama":
        serves = [p for p in all if p.name == "ollama.exe" and p.cmdline[1:2] == ("serve",)]
        return serves, [p for p in all if p.name == "ollama app.exe"]
    if key == "comfyui":
        runs = [p for p in all if p.name == "python.exe" and re.search(r"comfyui/main\.py(?: |$)", p.line())]
        return [p for p in runs if p.line().startswith(root)], keeper(f"{root}/start-comfyui.ps1")
    if key == "claude-remote":
        runs = [p for p in all if p.name == "claude.exe" and p.cmdline[1:2] == ("remote-control",)]
        return runs, keeper("/claude-remote.ps1")
    if key == "opencode":
        return [p for p in all if p.name == "opencode-cli.exe" and p.says("serve", "--service")], []
    raise ValueError("not on the list")


def installed(key: str) -> bool:
    return {
        "ollama": (OLLAMA / "ollama app.exe").is_file,
        "comfyui": (COMFY / "ComfyUI/main.py").is_file,
        "claude-remote": REMOTE.is_file,
        "opencode": lambda: newest_opencode() is not None,
    }[key]()


def newest_opencode() -> Path | None:
    found = list(OPENCODE.glob("*/opencode-cli.exe"))
    return max(found, key=lambda p: p.stat().st_mtime, default=None)


def launch(argv: list[str], folder: Path | None = None) -> None:
    pipes = dict.fromkeys(("stdin", "stdout", "stderr"), subprocess.DEVNULL)
    subprocess.Popen(argv, cwd=folder, env=environment(dict(os.environ), "ollama"), creationflags=DETACHED, **pipes)


def run(argv: list[str]) -> None:
    done = subprocess.run(argv, capture_output=True, timeout=60, creationflags=NO_WINDOW)
    if done.returncode:
        said = " ".join((done.stderr or done.stdout).decode("utf-8", "replace").split())[-200:]
        raise CannotDo(f"{Path(argv[0]).stem} refused: {said or f'code {done.returncode}'}")


def end(seen: Seen) -> None:
    """Ends one program and whatever it started. The time of its start makes sure that it is still the same one."""
    if not may_touch(seen.pid):
        raise CannotDo("This Bullpen may only touch the programs it was given, so nothing was ended.")
    try:
        found = psutil.Process(seen.pid)
        if abs(found.create_time() - seen.created) > 1:
            return
        family = [*found.children(recursive=True), found]
    except psutil.NoSuchProcess:
        return
    except psutil.AccessDenied as e:
        raise CannotDo("Windows did not let Bullpen end it.") from e
    for p in family:
        try:
            p.kill()
        except psutil.NoSuchProcess:
            continue
        except psutil.AccessDenied as e:
            raise CannotDo("Windows did not let Bullpen end all of it.") from e
    psutil.wait_procs(family, END_SECONDS)


def memory_of(seen: list[Seen]) -> int | None:
    total = 0
    for p in seen:
        try:
            found = psutil.Process(p.pid)
            total += sum(x.memory_info().rss for x in [found, *found.children(recursive=True)])
        except psutil.Error:
            return None
    return total


class Here:
    """This PC. Everything that acts goes through launch, run and end, which the tests replace."""

    slug, name, ram_too = "pc", "This PC", False

    def __init__(self, card: Callable[[], dict | None], ollama: int = hands.OLLAMA, comfy: int = hands.COMFY):
        self.card, self.ollama, self.comfy = card, ollama, comfy
        self.processes, self.launch, self.run, self.end = processes, launch, run, end
        self.began = time.time()

    # What there is ----------------------------------------------------------------------------------------------

    def look(self) -> dict:
        all, now = self.processes(), time.time()
        units = {key: self._unit(key, all, now) for key in UP_SECONDS}
        errors = {}
        found = {"units": units, "system": self._watched(all, now), "most": None, "agents": {}, "busy": {}}
        found |= {"turns": None, "folders": [], "tools": self._tools(), "models": None, "comfy": None}
        doors = {"models": ("ollama", hands.models, self.ollama), "comfy": ("comfyui", hands.comfy, self.comfy)}
        for what, (key, look, port) in doors.items():
            if units[key]["state"] != "active":
                continue
            found[what], error = hands.tried(look, port)
            errors |= {what: error} if error else {}
        card, error = hands.tried(self.card)
        errors |= {"chip": error} if error else {}
        found["chip"] = card and {"busy": card["util"], "used": card["used"] << 20, "total": card["total"] << 20}
        ram = psutil.virtual_memory()
        found["memory"] = {"used": ram.total - ram.available, "total": ram.total}
        return found | {"errors": errors}

    @staticmethod
    def _unit(key: str, all: list[Seen], now: float) -> dict:
        runs, keepers = of(key, all)
        first = min((p.created for p in runs), default=None)
        return {
            "there": bool(runs) or installed(key),
            "state": "active" if runs else "waiting" if keepers else "inactive",
            "memory": memory_of(runs) if runs else None,
            "for": now - first if first else None,
            "kept": bool(keepers) and key != "ollama",
        }

    def _watched(self, all: list[Seen], now: float) -> dict:
        codex = [p for p in all if p.name == "codex.exe" and "--managed-daemon" in p.cmdline]
        first = min((p.created for p in codex), default=None)
        return {
            "codex": {"state": "active" if codex else "inactive", "for": now - first if first else None}
            | {"memory": memory_of(codex) if codex else None},
            "bullpen": {"state": "active", "for": now - self.began, "memory": psutil.Process().memory_info().rss},
        }

    @staticmethod
    def _tools() -> dict:
        found = {}
        for kind in NAMES:
            try:
                program(kind)
                found[kind] = "yes"
            except CannotStart:
                found[kind] = "no"
        return found

    # What can be done -------------------------------------------------------------------------------------------

    def act(self, order: dict) -> dict:
        do, act = order["do"], order["act"]
        if do == "model":
            return hands.model(self.ollama, act, order["what"], order.get("reads"))
        if do == "comfyui":
            return hands.comfyui(self.comfy, act, order.get("job"))
        if do != "unit" or act not in ("start", "stop", "restart"):
            raise ValueError("not on the list")
        try:
            return self._change(order["what"], act)
        except CannotDo as e:
            return {"state": "failed", "why": str(e)}
        except (OSError, subprocess.SubprocessError) as e:
            return {"state": "failed", "why": f"Windows refused: {type(e).__name__}"}

    def _change(self, key: str, act: str) -> dict:
        began = time.monotonic()
        runs, keepers = of(key, self.processes())
        old = {(p.pid, p.created) for p in runs}
        kept = bool(keepers) and key != "ollama"
        if act == "stop" or (act == "restart" and not kept):
            for p in keepers:
                self.end(p)
        if act != "start":
            if key == "opencode":
                self.run([str(newest_opencode()), "service", act])
            else:
                for p in runs:
                    self.end(p)
        if act == "stop":
            time.sleep(DOWN_SECONDS)
            if of(key, self.processes())[0]:
                return {"state": "failed", "why": "It runs again. Something that Bullpen does not know starts it."}
            return {"state": "done", "seconds": time.monotonic() - began}
        # A keeper that is still there brings it back by itself. A second one would only be in its way.
        if not kept and not (key == "opencode" and act == "restart"):
            self._start(key)

        def up() -> bool:
            now = {(p.pid, p.created) for p in of(key, self.processes())[0]}
            return bool(now - old) and self.answers(key)

        if not hands.wait(up, UP_SECONDS[key]):
            if of(key, self.processes())[0]:
                return {"state": "unsure", "why": f"It runs, but did not answer within {UP_SECONDS[key]} seconds."}
            return {"state": "failed", "why": f"It is not there after {UP_SECONDS[key]} seconds."}
        seconds = time.monotonic() - began
        if key == "claude-remote":
            time.sleep(STEADY_SECONDS)
            if not up():
                return {"state": "failed", "why": "It ended again right away."}
        return {"state": "done", "seconds": seconds, "answers": key in ("ollama", "comfyui")}

    def _start(self, key: str) -> None:
        if not installed(key):
            raise CannotDo("It is not where Bullpen looks for it on this PC.")
        if key == "ollama":
            self.launch([str(OLLAMA / "ollama app.exe")], OLLAMA)
        elif key == "comfyui":
            self.run(["schtasks.exe", "/run", "/tn", COMFY_TASK])
        elif key == "claude-remote":
            self.launch(["wscript.exe", str(REMOTE)], STARTUP)
        elif key == "opencode":
            self.run([str(newest_opencode()), "service", "start"])

    def answers(self, key: str) -> bool:
        if key not in ("ollama", "comfyui"):
            return True
        port, path = (self.ollama, "/api/version") if key == "ollama" else (self.comfy, "/system_stats")
        try:
            hands.web(port, path)
            return True
        except (OSError, ValueError):
            return False

    def close(self) -> None:
        pass
