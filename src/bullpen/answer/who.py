"""Who is at the other end of a connection on this PC.

The key of the link stands in the browser's command line for a moment, where every program of the user can read it.
So a key is only worth something in the hands of a browser. A program that makes a browser do its work, or that
reads the browser's memory, still gets through: it runs as the user and could use the terminals without Bullpen.
"""

import logging
import re
import sys
from pathlib import Path

import psutil

log = logging.getLogger("bullpen")

BROWSERS = {"arc", "brave", "chrome", "chromium", "duckduckgo", "firefox", "librewolf", "msedge", "opera", "vivaldi"}
BROWSERS |= {"zen", "waterfox", "floorp", "thorium", "firefox-bin", "google chrome", "safari"}
CHOICE = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice"


def is_browser(request) -> bool:
    """Whether the program that holds the other end of this request is a browser."""
    return _program(request) in BROWSERS | {usual_browser()} - {""}


def is_program(request, name: str) -> bool:
    return _program(request) == name


def _program(request) -> str:
    client, here = request.client_address[:2], request.connection.getsockname()[:2]
    try:
        pid = next((c.pid for c in psutil.net_connections("tcp4") if c.laddr == client and c.raddr == here), None)
        name = psutil.Process(pid).name() if pid else ""
    except psutil.Error as e:
        log.warning("Bullpen could not see which program asked for its page: %s", type(e).__name__)
        return ""
    return _stem(name)


def _stem(name: str) -> str:
    return name.lower().removesuffix(".exe")


def usual_browser() -> str:
    """The one that Windows opens links with, so that a browser nobody listed here works too. '' if unknown."""
    if sys.platform != "win32":
        return ""
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CHOICE) as key:
            kind = winreg.QueryValueEx(key, "ProgId")[0]
        command = winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, rf"{kind}\shell\open\command")
    except OSError:
        return ""
    found = re.match(r'"([^"]+)"|(\S+)', command)
    return _stem(Path(found[1] or found[2]).name) if found else ""
