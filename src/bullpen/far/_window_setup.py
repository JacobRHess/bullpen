"""Puts the go-between for Claude windows on another computer or takes it off, and says exactly what it changes.

It runs on the computer that is changed, sent over SSH into memory. Plain ASCII, Python 3.9. run() gets an order: act
(install or uninstall), program (the text of _window.py) and really. Without really it only says what it would do.

~/.bashrc gets one block, and uninstall takes out exactly that, so the file is byte for byte what it was.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

BEGIN, END = b"# >>> Bullpen: Claude windows >>>", b"# <<< Bullpen: Claude windows <<<"
# Said in the first line of the block, for uninstall: what had to be there before it.
NO_NEWLINE, NO_FILE = b" (the line before had no end)", b" (there was no such file)"
BLOCK = b"""
# Lets Bullpen on your PC write into the Claude windows that you open here. It was put here by, and goes with:
#   uv run python -m bullpen.far.window_setup uninstall --on <this computer> --yes
case $- in *i*)
function claude {
  local go="$HOME/.bullpen/claude-window.py"
  if [ -t 0 ] && [ -t 1 ] && [ -t 2 ]; then
    /usr/bin/python3 -I -S "$go" --check "$@" 2>/dev/null
  else
    (exit 3)
  fi
  case $? in
    0) /usr/bin/python3 -I -S "$go" "$@" ;;
    3) command claude "$@" ;;
    *) echo "Bullpen's go-between does not work, so Bullpen cannot write into this window. Claude starts as usual." >&2
       command claude "$@" ;;
  esac
}
;; esac
"""
FOUND = re.compile(rb"\n?" + re.escape(BEGIN) + rb"(?P<how>[^\n]*)\n.*?" + re.escape(END) + rb"\n", re.S)
OWN = re.compile(rb"^[ \t]*(?:alias[ \t]+(?:-\S+[ \t]+)*claude=|function[ \t]+claude\b|claude[ \t]*\(\))", re.M)


class Stop(Exception):
    """Nothing more is changed, and the text says why."""


def without(text):
    """The file as it was before, and whether there was one. The block may be missing."""
    found = FOUND.search(text)
    if (BEGIN in text or END in text) and (not found or len(FOUND.findall(text)) > 1 or text.count(BEGIN) > 1):
        raise Stop("The block of Bullpen in ~/.bashrc was changed by hand and has no clear end. Take it out yourself.")
    if not found:
        return text, True
    start = found.start()
    if text[start : start + 1] == b"\n" and (found["how"] != NO_NEWLINE or text[found.end() :]):
        start += 1
    rest = text[:start] + text[found.end() :]
    return rest, bool(rest) or found["how"] != NO_FILE


def with_block(text, exists):
    how = NO_FILE if not exists else NO_NEWLINE if text and not text.endswith(b"\n") else b""
    return text + (b"\n" if how == NO_NEWLINE else b"") + BEGIN + how + BLOCK + END + b"\n"


def run(order, home, say=print):
    if not sys.platform.startswith("linux") or not os.access("/usr/bin/python3", os.X_OK):
        raise Stop("This needs Linux with Python at /usr/bin/python3.")
    installs, program = order["act"] == "install", home / ".bullpen" / "claude-window.py"
    # A link, as many keep their settings in, stays one.
    rc = Path(os.path.realpath(home / ".bashrc"))
    exists = rc.exists()
    now = rc.read_bytes() if exists else b""
    before, was_there = without(now)
    steps = []
    if installs:
        if OWN.search(before):
            raise Stop(f"{rc} already says what `claude` does, as an alias or a function. Nothing was changed.")
        if program.exists() and not program.read_text(encoding="utf-8").startswith('"""Starts Claude Code in'):
            raise Stop(f"{program} is there already and is not from Bullpen, so nothing was changed.")
        if not program.exists() or program.read_text(encoding="utf-8") != order["program"]:
            what = "Changes" if program.exists() else "Writes"
            steps.append((f"{what} {program}", lambda: write(program, order["program"].encode(), 0o600)))
        after = with_block(before, exists and was_there)
        if after != now:
            check(after, before)
            shown = "\n".join("    " + line for line in after[len(before) :].decode().strip().splitlines())
            steps.append((f"Adds this at the end of {rc}:\n{shown}", lambda: write(rc, after)))
    else:
        if before != now:
            what = "Takes the block of Bullpen out of" if was_there else "Deletes the file that Bullpen made,"
            steps.append((f"{what} {rc}", (lambda: write(rc, before)) if was_there else rc.unlink))
        if program.exists():
            steps.append((f"Deletes {program}", program.unlink))
        if (home / ".bullpen" / "windows").exists():
            place = home / ".bullpen" / "windows"
            steps.append((f"Deletes the folder {place}", lambda: shutil.rmtree(place)))
    if not steps:
        say("Nothing has to change.")
    for text, do in steps:
        say(text)
        if order["really"]:
            do()
    if steps:
        say("Done." if order["really"] else "This was only a look. Nothing was changed.")
    if installs:
        say(
            "It counts in terminals that you open from now on. A Claude that is open already stays as it is, until you "
            "close it and run claude --resume in a new terminal."
        )
    else:
        say("Terminals that are open now still know the old command and start Claude without Bullpen, with one line.")


def check(after, before):
    """A mistake in this file would greet the user in every terminal."""
    for text, wrong in ((before, "has a mistake already"), (after, "would have a mistake")):
        done = subprocess.run(["bash", "-n"], input=text, capture_output=True)
        if done.returncode:
            raise Stop(f"~/.bashrc {wrong}, so nothing was changed.")


def write(path, data, mode=None):
    if mode is None:
        mode = path.stat().st_mode & 0o7777 if path.exists() else 0o644
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".bullpen-part")
    part.write_bytes(data)
    os.chmod(part, mode)
    os.replace(part, path)


def _from_far():
    order = json.loads(sys.stdin.readline())
    try:
        run(order, Path.home())
    except Stop as e:
        sys.exit(str(e))


if __name__ == "__main__":
    _from_far()
