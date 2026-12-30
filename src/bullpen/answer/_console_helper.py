"""Runs as a short-lived process: attaches to one console, does one thing, exits. Stdlib only."""

import ctypes as C
import json
import sys
import time
from ctypes import wintypes as W

QUERY_LIMITED = 0x1000
GENERIC_READ_WRITE = 0xC0000000
SHARE_READ_WRITE = 3
OPEN_EXISTING = 3
KEY_EVENT = 1
WAIT_OBJECT_0, WAIT_ABANDONED = 0, 0x80
ERROR_ACCESS_DENIED, ERROR_INVALID_HANDLE, ERROR_INVALID_PARAMETER = 5, 6, 87
EPOCH_OFFSET = 11644473600
CREATED_TOLERANCE = 0.001
STABLE_READS = 25
# A program that has just taken a key still shows the old screen for a moment, so the guard must
# hold for this long, not only once.
STEADY_SECONDS = 0.15
GUARD_SECONDS = 1.5
READ_KEYS_SECONDS = 0.3


class Coord(C.Structure):
    _fields_ = [("x", W.SHORT), ("y", W.SHORT)]


class SmallRect(C.Structure):
    _fields_ = [("left", W.SHORT), ("top", W.SHORT), ("right", W.SHORT), ("bottom", W.SHORT)]


class BufferInfo(C.Structure):
    _fields_ = [
        ("size", Coord),
        ("cursor", Coord),
        ("attributes", W.WORD),
        ("window", SmallRect),
        ("max_window", Coord),
    ]


class KeyEvent(C.Structure):
    _fields_ = [
        ("down", W.BOOL),
        ("repeat", W.WORD),
        ("vk", W.WORD),
        ("scan", W.WORD),
        ("char", W.WORD),
        ("control", W.DWORD),
    ]


class Event(C.Union):
    _fields_ = [("key", KeyEvent), ("mouse", C.c_byte * 16)]


class InputRecord(C.Structure):
    _fields_ = [("type", W.WORD), ("event", Event)]


class Refused(Exception):
    def __init__(self, code, detail="", may_have_sent=False):
        super().__init__(code, detail)
        self.reply = {"error": code, "detail": detail, "may_have_sent": may_have_sent}


k32 = C.WinDLL("kernel32", use_last_error=True)
user32 = C.WinDLL("user32", use_last_error=True)
for name, restype, argtypes in [
    ("OpenProcess", W.HANDLE, [W.DWORD, W.BOOL, W.DWORD]),
    ("GetProcessTimes", W.BOOL, [W.HANDLE] + [C.POINTER(W.FILETIME)] * 4),
    ("CreateMutexW", W.HANDLE, [C.c_void_p, W.BOOL, W.LPCWSTR]),
    ("WaitForSingleObject", W.DWORD, [W.HANDLE, W.DWORD]),
    ("AttachConsole", W.BOOL, [W.DWORD]),
    ("FreeConsole", W.BOOL, []),
    ("SetConsoleCtrlHandler", W.BOOL, [C.c_void_p, W.BOOL]),
    (
        "CreateFileW",
        W.HANDLE,
        [W.LPCWSTR, W.DWORD, W.DWORD, C.c_void_p, W.DWORD, W.DWORD, W.HANDLE],
    ),
    ("GetConsoleScreenBufferInfo", W.BOOL, [W.HANDLE, C.POINTER(BufferInfo)]),
    (
        "ReadConsoleOutputCharacterW",
        W.BOOL,
        [W.HANDLE, C.c_void_p, W.DWORD, Coord, C.POINTER(W.DWORD)],
    ),
    (
        "WriteConsoleInputW",
        W.BOOL,
        [W.HANDLE, C.POINTER(InputRecord), W.DWORD, C.POINTER(W.DWORD)],
    ),
    (
        "PeekConsoleInputW",
        W.BOOL,
        [W.HANDLE, C.POINTER(InputRecord), W.DWORD, C.POINTER(W.DWORD)],
    ),
    ("GetNumberOfConsoleInputEvents", W.BOOL, [W.HANDLE, C.POINTER(W.DWORD)]),
]:
    function = getattr(k32, name)
    function.restype, function.argtypes = restype, argtypes
user32.MapVirtualKeyW.restype, user32.MapVirtualKeyW.argtypes = W.UINT, [W.UINT, W.UINT]


def windows_error():
    return str(C.WinError(C.get_last_error()))


def process_times(process):
    created, exited, kernel, user = (W.FILETIME() for _ in range(4))
    if not k32.GetProcessTimes(process, *map(C.byref, (created, exited, kernel, user))):
        raise Refused("windows_error", windows_error())
    ticks = [(t.dwHighDateTime << 32) + t.dwLowDateTime for t in (created, exited)]
    return ticks[0] / 1e7 - EPOCH_OFFSET, bool(ticks[1])


def open_process(pid, created):
    """The returned handle must stay open: Windows cannot recycle the pid while it is."""
    process = k32.OpenProcess(QUERY_LIMITED, False, pid)
    if not process:
        error = C.get_last_error()
        if error == ERROR_ACCESS_DENIED:
            raise Refused("access_denied", f"Windows does not let us open process {pid}")
        if error == ERROR_INVALID_PARAMETER:
            raise Refused("gone", f"process {pid} does not exist")
        raise Refused("windows_error", windows_error())
    actual, exited = process_times(process)
    if abs(actual - created) > CREATED_TOLERANCE:
        raise Refused("replaced", f"process {pid} is not the one that was asked for")
    if exited:
        raise Refused("gone", f"process {pid} has exited")
    return process


def require_alive(process, may_have_sent=False):
    if process_times(process)[1]:
        raise Refused("gone", "the process exited during the call", may_have_sent)


def take_turn(pid, seconds):
    mutex = k32.CreateMutexW(None, False, f"Local\\bullpen-answer-{pid}")
    if not mutex:
        raise Refused("windows_error", windows_error())
    if k32.WaitForSingleObject(mutex, int(seconds * 1000)) not in (WAIT_OBJECT_0, WAIT_ABANDONED):
        raise Refused("busy", f"another call to process {pid} did not finish in time")


def attach(pid, process):
    k32.FreeConsole()
    if not k32.AttachConsole(pid):
        error = C.get_last_error()
        require_alive(process)
        if error == ERROR_ACCESS_DENIED:
            raise Refused("access_denied", f"Windows does not let us attach to process {pid}")
        if error == ERROR_INVALID_HANDLE:
            raise Refused("no_console", f"process {pid} has no console")
        raise Refused("windows_error", str(C.WinError(error)))
    # A Ctrl+C the user presses in that console would otherwise end this helper halfway.
    k32.SetConsoleCtrlHandler(None, True)


def open_console(name):
    handle = k32.CreateFileW(name, GENERIC_READ_WRITE, SHARE_READ_WRITE, None, OPEN_EXISTING, 0, None)
    if handle in (None, W.HANDLE(-1).value):
        raise Refused("windows_error", windows_error())
    return handle


def read_once(out):
    info = BufferInfo()
    if not k32.GetConsoleScreenBufferInfo(out, C.byref(info)):
        raise Refused("windows_error", windows_error())
    width, window, rows = info.size.x, info.window, []
    if not window.top <= info.cursor.y <= window.bottom:
        raise Refused("scrolled", "the terminal is scrolled away from its live area")
    buffer = (W.WORD * width)()
    for y in range(window.top, window.bottom + 1):
        count = W.DWORD()
        if not k32.ReadConsoleOutputCharacterW(out, buffer, width, Coord(0, y), C.byref(count)):
            raise Refused("windows_error", windows_error())
        raw = bytes(buffer)[: count.value * 2]
        rows.append(raw.decode("utf-16-le", "replace").replace("\0", " ").rstrip())
    return rows


def read_screen(process):
    """Rows are read one by one, so a redraw can tear them: accept only two equal reads in a row."""
    out = open_console("CONOUT$")
    previous = read_once(out)
    for _ in range(STABLE_READS):
        time.sleep(0.01)
        current = read_once(out)
        if current == previous:
            require_alive(process)
            return current
        previous = current
    raise Refused("unstable", "the screen kept changing while it was read")


def keys_waiting(source):
    """Whether key presses lie in the input buffer that the program has not read yet."""
    count = W.DWORD()
    if not k32.GetNumberOfConsoleInputEvents(source, C.byref(count)):
        raise Refused("windows_error", windows_error())
    if not count.value:
        return False
    records = (InputRecord * count.value)()
    if not k32.PeekConsoleInputW(source, records, len(records), C.byref(count)):
        raise Refused("windows_error", windows_error())
    return any(r.type == KEY_EVENT and r.event.key.down for r in records[: count.value])


def require_keys_read():
    source, deadline = open_console("CONIN$"), time.monotonic() + READ_KEYS_SECONDS
    while keys_waiting(source):
        if time.monotonic() > deadline:
            raise Refused("pending", "earlier key presses have not been read yet")
        time.sleep(0.01)


def file_agrees(expected):
    if expected is None:
        return True
    try:
        with open(expected["path"], encoding="utf-8") as f:
            found = json.load(f)
    except (FileNotFoundError, PermissionError, json.JSONDecodeError):
        return False
    return all(found.get(name) == value for name, value in expected["fields"].items())


def hold_guard(source, guard):
    """Return only if the screen steadily shows what the caller judged and no key is waiting."""
    out = open_console("CONOUT$")
    blank = str.maketrans(dict.fromkeys(guard["ignore"], " "))
    expected = [row.translate(blank) for row in guard["rows"]]
    if not expected:
        raise ValueError("a guard needs rows")
    now = time.monotonic()
    deadline, since = now + GUARD_SECONDS, None
    while True:
        # The order matters: the screen is the last thing looked at before the keys are written.
        waiting = keys_waiting(source)
        agrees = not waiting and file_agrees(guard["file"])
        rows = read_once(out)
        while rows and not rows[-1]:
            rows.pop()
        shown = [row.translate(blank) for row in rows[-len(expected) :]]
        now = time.monotonic()
        if agrees and shown == expected:
            since = now if since is None else since
            if now - since >= STEADY_SECONDS:
                return
        else:
            since = None
        if now > deadline:
            if waiting:
                raise Refused("pending", "earlier key presses have not been read yet")
            raise Refused("changed", "the terminal no longer shows what was answered")
        time.sleep(0.01)


def send_keys(process, keys, guard):
    source = open_console("CONIN$")
    records = (InputRecord * (len(keys) * 2))()
    for i, (vk, char, control) in enumerate(keys):
        scan = user32.MapVirtualKeyW(vk, 0) if vk else 0
        for j, down in enumerate((1, 0)):
            records[i * 2 + j].type = KEY_EVENT
            records[i * 2 + j].event.key = KeyEvent(down, 1, vk, scan, char, control)
    if guard is not None:
        hold_guard(source, guard)
    # If the target died its console may now belong to a shell, which would run what we type.
    require_alive(process)
    written = W.DWORD()
    if not k32.WriteConsoleInputW(source, records, len(records), C.byref(written)):
        raise Refused("windows_error", windows_error(), may_have_sent=True)
    if written.value != len(records):
        detail = f"only {written.value} of {len(records)} key events were accepted"
        raise Refused("partial", detail, may_have_sent=True)
    require_alive(process, may_have_sent=True)


def run(request):
    pid = request["pid"]
    process = open_process(pid, request["created"])
    take_turn(pid, request["wait"])
    require_alive(process)
    attach(pid, process)
    if request["op"] == "read":
        if request["idle"]:
            require_keys_read()
        return {"rows": read_screen(process)}
    if request["op"] == "send":
        send_keys(process, request["keys"], request["guard"])
        return {"sent": len(request["keys"])}
    raise ValueError(f"unknown operation {request['op']!r}")


if __name__ == "__main__":
    try:
        reply = run(json.loads(sys.stdin.buffer.read()))
    except Refused as error:
        reply = error.reply
    sys.stdout.buffer.write(json.dumps(reply).encode("ascii"))
