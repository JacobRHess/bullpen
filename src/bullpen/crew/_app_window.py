"""Puts a text on the clipboard and the window of a desktop app in front. Presses no key and reads no window.

A process of its own, because joining the input of another program can hang with it. Reads {text, exe, pid} as JSON
and prints {copied, front}. exe is the running program that the window has to belong to.
"""

import ctypes
import json
import os
import subprocess
import sys
import time
from ctypes import wintypes

UNICODE_TEXT, MOVABLE = 13, 0x0002
RESTORE, OWNER, FLASH_UNTIL_SEEN = 9, 4, 0x2 | 0xC
QUERY = 0x1000
MESSAGE_ONLY = -3
LONGEST = 1024
CLIPBOARD_SECONDS, OPEN_SECONDS, FRONT_SECONDS = 2.0, 10.0, 1.0

user = ctypes.WinDLL("user32", use_last_error=True)
kernel = ctypes.WinDLL("kernel32", use_last_error=True)
EachWindow = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

for function, result, arguments in (
    (kernel.GlobalAlloc, wintypes.HGLOBAL, [wintypes.UINT, ctypes.c_size_t]),
    (kernel.GlobalLock, wintypes.LPVOID, [wintypes.HGLOBAL]),
    (kernel.GlobalUnlock, wintypes.BOOL, [wintypes.HGLOBAL]),
    (kernel.GlobalFree, wintypes.HGLOBAL, [wintypes.HGLOBAL]),
    (kernel.OpenProcess, wintypes.HANDLE, [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]),
    (kernel.CloseHandle, wintypes.BOOL, [wintypes.HANDLE]),
    (
        kernel.QueryFullProcessImageNameW,
        wintypes.BOOL,
        [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)],
    ),
    (
        kernel.GetApplicationUserModelId,
        wintypes.LONG,
        [wintypes.HANDLE, ctypes.POINTER(wintypes.UINT), wintypes.LPWSTR],
    ),
    (
        user.CreateWindowExW,
        wintypes.HWND,
        [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, *([ctypes.c_int] * 4)]
        + [wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID],
    ),
    (user.DestroyWindow, wintypes.BOOL, [wintypes.HWND]),
    (user.OpenClipboard, wintypes.BOOL, [wintypes.HWND]),
    (user.SetClipboardData, wintypes.HANDLE, [wintypes.UINT, wintypes.HANDLE]),
    (user.EnumWindows, wintypes.BOOL, [EachWindow, wintypes.LPARAM]),
    (user.GetWindow, wintypes.HWND, [wintypes.HWND, wintypes.UINT]),
    (user.GetForegroundWindow, wintypes.HWND, []),
    (user.SetForegroundWindow, wintypes.BOOL, [wintypes.HWND]),
    (user.BringWindowToTop, wintypes.BOOL, [wintypes.HWND]),
    (user.ShowWindowAsync, wintypes.BOOL, [wintypes.HWND, ctypes.c_int]),
    (user.IsWindowVisible, wintypes.BOOL, [wintypes.HWND]),
    (user.IsIconic, wintypes.BOOL, [wintypes.HWND]),
    (user.GetWindowTextLengthW, ctypes.c_int, [wintypes.HWND]),
    (user.GetWindowThreadProcessId, wintypes.DWORD, [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]),
    (user.AttachThreadInput, wintypes.BOOL, [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]),
):
    function.restype, function.argtypes = result, arguments


class FlashInfo(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.UINT),
        ("window", wintypes.HWND),
        ("flags", wintypes.DWORD),
        ("count", wintypes.UINT),
        ("rate", wintypes.DWORD),
    ]


def copy(text: str) -> bool:
    data = text.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-16-le") + b"\0\0"
    # Windows takes nothing from a program that empties the clipboard without owning a window.
    owner = user.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, MESSAGE_ONLY, None, None, None)
    if not owner:
        return False
    try:
        deadline = time.monotonic() + CLIPBOARD_SECONDS
        while not user.OpenClipboard(owner):
            if time.monotonic() > deadline:
                return False
            time.sleep(0.05)
        try:
            memory = kernel.GlobalAlloc(MOVABLE, len(data))
            if not memory:
                return False
            ctypes.memmove(kernel.GlobalLock(memory), data, len(data))
            kernel.GlobalUnlock(memory)
            if user.EmptyClipboard() and user.SetClipboardData(UNICODE_TEXT, memory):
                return True
            kernel.GlobalFree(memory)
            return False
        finally:
            user.CloseClipboard()
    finally:
        user.DestroyWindow(owner)


def owner_of(window: int) -> tuple[int, int]:
    pid = wintypes.DWORD()
    return user.GetWindowThreadProcessId(window, ctypes.byref(pid)), pid.value


def _about(pid: int, ask) -> str:
    process = kernel.OpenProcess(QUERY, False, pid)
    if not process:
        return ""
    try:
        text = ctypes.create_unicode_buffer(LONGEST)
        return text.value if ask(process, text) else ""
    finally:
        kernel.CloseHandle(process)


def program_of(pid: int) -> str:
    size = wintypes.DWORD(LONGEST)
    return _about(pid, lambda p, text: kernel.QueryFullProcessImageNameW(p, 0, text, ctypes.byref(size)))


def store_name_of(pid: int) -> str:
    """What Windows starts a Store app by, or '' for any other program."""
    size = wintypes.UINT(LONGEST)
    return _about(pid, lambda p, text: kernel.GetApplicationUserModelId(p, ctypes.byref(size), text) == 0)


def is_of(window: int, exe: str) -> bool:
    return os.path.normcase(program_of(owner_of(window)[1])) == os.path.normcase(exe)


def window_of(exe: str) -> int | None:
    found = []

    @EachWindow
    def look(window, _):
        if user.IsWindowVisible(window) and not user.GetWindow(window, OWNER) and user.GetWindowTextLengthW(window):
            if is_of(window, exe):
                found.append(window)
        return True

    user.EnumWindows(look, 0)
    return found[0] if found else None


def open_again(exe: str, pid: int) -> None:
    """An app without a window sits in the tray. Started once more, it shows itself instead of running twice."""
    if name := store_name_of(pid):
        os.startfile(f"shell:AppsFolder\\{name}")
    else:
        subprocess.Popen([exe], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def bring(window: int, exe: str) -> bool:
    if user.IsIconic(window):
        user.ShowWindowAsync(window, RESTORE)
    # Windows lets only the program that the user works in hand the front to another one.
    mine, theirs = kernel.GetCurrentThreadId(), owner_of(user.GetForegroundWindow())[0]
    joined = theirs and theirs != mine and user.AttachThreadInput(mine, theirs, True)
    try:
        user.BringWindowToTop(window)
        user.SetForegroundWindow(window)
    finally:
        if joined:
            user.AttachThreadInput(mine, theirs, False)
    deadline = time.monotonic() + FRONT_SECONDS
    while time.monotonic() < deadline:
        front = user.GetForegroundWindow()
        if front and is_of(front, exe):
            return True
        time.sleep(0.05)
    flash = FlashInfo(ctypes.sizeof(FlashInfo), window, FLASH_UNTIL_SEEN, 0, 0)
    user.FlashWindowEx(ctypes.byref(flash))
    return False


def hand(text: str, exe: str, pid: int) -> dict:
    if not copy(text):
        return {"copied": False, "front": False}
    window = window_of(exe)
    if window is None:
        try:
            open_again(exe, pid)
        except OSError:
            return {"copied": True, "front": False}
        deadline = time.monotonic() + OPEN_SECONDS
        while window is None and time.monotonic() < deadline:
            time.sleep(0.2)
            window = window_of(exe)
    return {"copied": True, "front": window is not None and bring(window, exe)}


if __name__ == "__main__":
    print(json.dumps(hand(**json.loads(sys.stdin.buffer.read()))))
