"""Read the visible screen of a running console program and type into it (Windows only).

`created` is the process start time in seconds as psutil's create_time() reports it.
Sending never retries. When a ConsoleError has may_have_sent set, the keys may have arrived.

A guard says what must still be true when keys are written. The process that writes them checks it
in the same turn. `rows` are the last rows of the screen, `ignore` the blinking characters in them,
and `file` is None or a JSON file (`path`) with the `fields` it must hold. Without a guard the keys
go to whatever the terminal shows by then.
"""

import json
import os
import subprocess
import sys
import unicodedata
from pathlib import Path

HELPER = Path(__file__).with_name("_console_helper.py")
ALLOWLIST = "BULLPEN_ONLY_PIDS"
TURN_SECONDS = 5.0
CALL_SECONDS = 5.0
MAX_TEXT = 16000

SHIFT, LEFT_CTRL, ENHANCED = 0x10, 0x08, 0x100
CTRL_J = (ord("J"), 0x0A, LEFT_CTRL)
NAMED_KEYS = {
    "enter": (0x0D, 0x0D, 0),
    "escape": (0x1B, 0x1B, 0),
    "tab": (0x09, 0x09, 0),
    "shift+tab": (0x09, 0x09, SHIFT),
    "backspace": (0x08, 0x08, 0),
    "space": (0x20, 0x20, 0),
    "newline": CTRL_J,
    "pageup": (0x21, 0, ENHANCED),
    "pagedown": (0x22, 0, ENHANCED),
    "end": (0x23, 0, ENHANCED),
    "home": (0x24, 0, ENHANCED),
    "left": (0x25, 0, ENHANCED),
    "up": (0x26, 0, ENHANCED),
    "right": (0x27, 0, ENHANCED),
    "down": (0x28, 0, ENHANCED),
    "delete": (0x2E, 0, ENHANCED),
}


class ConsoleError(Exception):
    """code: not_allowed, gone, replaced, access_denied, no_console, scrolled, unstable, busy,
    changed, pending, timeout, partial, windows_error or helper_failed."""

    def __init__(self, code: str, detail: str, may_have_sent: bool = False):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail
        self.may_have_sent = may_have_sent


def read_screen(pid: int, created: float, idle: bool = False) -> list[str]:
    """The visible rows, top to bottom, without trailing spaces. Windows reports emoji as U+FFFD.

    With idle, it is an error ("pending") if the program has not yet read earlier key presses.
    """
    return _call({"op": "read", "idle": idle}, pid, created)["rows"]


def send_text(pid: int, created: float, text: str, guard: dict | None = None) -> None:
    """Type text without submitting it. A line break is typed as Ctrl+J, never as Enter."""
    _call({"op": "send", "keys": _text_keys(text), "guard": guard}, pid, created)


def send_key(pid: int, created: float, name: str, guard: dict | None = None) -> None:
    """Press one key: a name from NAMED_KEYS, or one ASCII letter or digit."""
    _call({"op": "send", "keys": [_key(name)], "guard": guard}, pid, created)


def _key(name: str) -> tuple[int, int, int]:
    if name in NAMED_KEYS:
        return NAMED_KEYS[name]
    if len(name) == 1 and name.isascii() and name.isalnum():
        return ord(name.upper()), ord(name), SHIFT if name.isupper() else 0
    raise ValueError(f"unknown key {name!r}")


def _text_keys(text: str) -> list[tuple[int, int, int]]:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text:
        raise ValueError("there is no text to send")
    if len(text) > MAX_TEXT:
        raise ValueError(f"the text is longer than {MAX_TEXT} characters")
    for char in text:
        if char != "\n" and unicodedata.category(char) in ("Cc", "Cs"):
            raise ValueError(f"the text contains the control character U+{ord(char):04X}")
    keys = []
    for char in text:
        if char == "\n":
            keys.append(CTRL_J)
            continue
        units = char.encode("utf-16-le")
        keys += [(0, int.from_bytes(units[i : i + 2], "little"), 0) for i in range(0, len(units), 2)]
    return keys


def _require_allowed(pid: int) -> None:
    listed = os.environ.get(ALLOWLIST)
    if listed is not None and pid not in {int(p) for p in listed.split(",") if p.strip()}:
        raise ConsoleError("not_allowed", f"process {pid} is not in {ALLOWLIST}")


def _call(request: dict, pid: int, created: float) -> dict:
    _require_allowed(pid)
    sending = request["op"] == "send"
    request = {**request, "pid": pid, "created": created, "wait": TURN_SECONDS}
    helper = subprocess.Popen(
        [sys.executable, "-I", "-S", str(HELPER)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    try:
        out, err = helper.communicate(json.dumps(request).encode(), TURN_SECONDS + CALL_SECONDS)
    except subprocess.TimeoutExpired:
        helper.kill()
        raise ConsoleError("timeout", f"process {pid} did not respond", sending) from None
    if helper.returncode != 0:
        last_line = (err.decode(errors="replace").strip().splitlines() or ["no message"])[-1]
        detail = f"the helper ended with code {helper.returncode}: {last_line}"
        raise ConsoleError("helper_failed", detail, sending)
    reply = json.loads(out)
    if "error" in reply:
        raise ConsoleError(reply["error"], reply["detail"], reply["may_have_sent"])
    return reply
