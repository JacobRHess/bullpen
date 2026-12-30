"""Which terminal window an agent is in, judged by the title that its own program gives the window.

Only titles are read, never what a window shows. A process can look at one console at a time, and Bullpen must
not let go of its own, so a small separate process does the looking.
"""

import ctypes
import os
import re
import subprocess
import sys

NO_WINDOW = 0x08000000
ALLOWLIST = "BULLPEN_ONLY_PIDS"
LONGEST_TITLE = 1024
# A cut name must still show this much, or it says too little about who it is.
ENOUGH = 20
BETWEEN = " | "
CUT = re.compile(r"\s*(?:\.{3}|\u2026)$")


def plain(text: str) -> str:
    return " ".join(text.lower().split())


def may_touch(pid: int) -> bool:
    """Whether this Bullpen may look into the window of a program and end it. Without a list it may."""
    only = os.environ.get(ALLOWLIST)
    return only is None or str(pid) in [allowed.strip() for allowed in only.split(",")]


def title_of(pid: int) -> str:
    """The title of the console that a program runs in, or '' if it has none that can be read."""
    if not may_touch(pid):
        return ""
    told = subprocess.run(
        [sys.executable, "-I", __file__, str(pid)], capture_output=True, timeout=10, creationflags=NO_WINDOW
    )
    return told.stdout.decode("utf-8", "replace")


def shows(title: str, name: str) -> bool:
    """Whether the title may stand for this name: all of it, or the beginning if the title says that it is cut.

    Programs write other things beside it, as in "OC | Fix the login" or "* shop | Fix the login"."""
    title, name = plain(title), plain(name)
    if len(name) < 3:
        return False
    whole = [title, re.sub(r"^\W ", "", title)]
    for parts in (t.split(BETWEEN) for t in whole):
        for start in range(len(parts)):
            for end in range(start + 1, len(parts) + 1):
                said = BETWEEN.join(parts[start:end])
                begun = CUT.sub("", said)
                if said == name or (begun != said and len(begun) >= ENOUGH and name.startswith(begun)):
                    return True
    return False


def without(title: str, folders: set[str]) -> str:
    """The title without the parts that only say which folder the program is in, whole or cut."""
    folders = {plain(f) for f in folders}

    def is_folder(part: str) -> bool:
        said = plain(re.sub(r"^\W ", "", part.strip()))
        begun = CUT.sub("", said)
        return said in folders or (begun != said and any(f.startswith(begun) for f in folders))

    return BETWEEN.join(part for part in title.split(BETWEEN) if not is_folder(part))


def _look(pid: int) -> str:
    kernel = ctypes.WinDLL("kernel32")
    kernel.FreeConsole()
    if not kernel.AttachConsole(pid):
        return ""
    title = ctypes.create_unicode_buffer(LONGEST_TITLE)
    kernel.GetConsoleTitleW(title, LONGEST_TITLE)
    kernel.FreeConsole()
    return title.value


if __name__ == "__main__":
    sys.stdout.buffer.write(_look(int(sys.argv[1])).encode())
