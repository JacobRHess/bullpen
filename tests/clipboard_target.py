"""Runs the clipboard part of _app_window.py in a window station of its own, so the user's clipboard stays as it is."""

import ctypes
import sys
from ctypes import wintypes
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src/bullpen/crew"))
user = ctypes.WinDLL("user32", use_last_error=True)
user.CreateWindowStationW.restype = user.CreateDesktopW.restype = wintypes.HANDLE
user.CreateDesktopW.argtypes = [wintypes.LPCWSTR, *[wintypes.LPVOID] * 2, *[wintypes.DWORD] * 2, wintypes.LPVOID]
user.SetProcessWindowStation.argtypes = user.SetThreadDesktop.argtypes = [wintypes.HANDLE]
station = user.CreateWindowStationW(None, 0, 0x37F, None)
if not station or not user.SetProcessWindowStation(station):
    sys.exit("no window station")
desk = user.CreateDesktopW("bullpen-test", None, None, 0, 0x1FF, None)
if not desk or not user.SetThreadDesktop(desk):
    sys.exit("no desktop")

import _app_window as app  # noqa: E402

user.GetClipboardData.restype = wintypes.HANDLE
for text in ("first", sys.stdin.buffer.read().decode()):
    if not app.copy(text):
        sys.exit("not copied")
user.OpenClipboard(None)
found = ctypes.wstring_at(app.kernel.GlobalLock(user.GetClipboardData(13)))
user.CloseClipboard()
sys.stdout.buffer.write(found.encode())
