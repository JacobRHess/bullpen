"""Desktop apps that no other program can send to. Bullpen copies the message and shows the app, the user pastes it.

Bullpen presses no key there: it cannot see where the cursor is, so it could type into the wrong chat or window.
"""

import json
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

import psutil

from bullpen.windows import may_touch

HELPER = Path(__file__).with_name("_app_window.py")
HELPER_SECONDS = 30
PASTE_SECONDS = 30
KINDS = {"claude-desktop": "claude.exe", "copilot": "copilotapp.exe"}
SOURCES = ("claude-desktop", "app")


class NotHanded(Exception):
    """Nothing was copied, and the text says why."""


def is_app(worker: dict) -> bool:
    """Copilot's command line tool has the same kind, but it is no app with a window of its own."""
    return worker["kind"] in KINDS and worker["id"].partition(":")[0] in SOURCES


class Apps:
    """run is replaceable for tests: the real one takes the clipboard and the front of the screen."""

    def __init__(self, run: Callable = subprocess.run):
        self.run = run
        self._last: tuple[float, str, str, str] | None = None
        self._guard = threading.Lock()

    def look(self, worker: dict) -> str:
        """The program of this app."""
        pid = worker["detail"]["pid"]
        if not may_touch(pid):
            raise NotHanded("This app is not on the list Bullpen may touch.")
        try:
            exe = psutil.Process(pid).exe()
        except psutil.Error:
            raise NotHanded(f"{worker['name']} has closed. Open it first.") from None
        if Path(exe).name.lower() != KINDS[worker["kind"]]:
            raise NotHanded(f"{worker['name']} has closed. Open it first.")
        return exe

    def hand(self, worker: dict, text: str) -> str:
        """What the user has to do now."""
        name = worker["name"]
        with self._guard:
            exe = self.look(worker)
            if self._last:
                at, id, before, app = self._last
                if id != worker["id"] and before != text and time.monotonic() - at < PASTE_SECONDS:
                    raise NotHanded(
                        f"The message for {app} is still on the clipboard. Paste that first, then ask again."
                    )
            request = json.dumps({"text": text, "exe": exe, "pid": worker["detail"]["pid"]})
            try:
                done = self.run(
                    [sys.executable, "-I", "-S", str(HELPER)],
                    input=request.encode(),
                    capture_output=True,
                    timeout=HELPER_SECONDS,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                told = json.loads(done.stdout)
            except (subprocess.TimeoutExpired, ValueError):
                raise NotHanded(
                    f"Bullpen could not hand it over. Copy it from here and paste it into {name} yourself."
                ) from None
            if not told["copied"]:
                raise NotHanded("Another program is using the clipboard. Try again in a moment.")
            self._last = time.monotonic(), worker["id"], text, name
        if told["front"]:
            return (
                f"Your turn: {name} is in front, the message is copied. Click its text box, press Ctrl+V, then Enter."
            )
        return f"Your turn: the message is copied, but {name} is not in front. Open it, press Ctrl+V, then Enter."
