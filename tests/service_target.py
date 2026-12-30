"""A stand-in for Claude Code: draws its recorded screens and keeps the same session file."""

import json
import msvcrt
import os
import sys
import time
from pathlib import Path

session_file, status_at = Path(sys.argv[1]), 0
screens = Path(__file__).with_name("fixtures") / "claude"
os.system("mode con cols=120 lines=40")
sys.stdout.reconfigure(encoding="utf-8")


def show(name, text=""):
    rows = (screens / f"{name}.txt").read_text("utf-8").splitlines()[-39:]
    if name == "draft":
        at = max(i for i, row in enumerate(rows) if row.startswith("❯"))
        rows[at] = f"❯ {text}"
        rows[at + 2] += "" if text else " · ? for shortcuts"
    sys.stdout.write("\x1b[2J\x1b[H" + "\n".join(rows))
    sys.stdout.flush()


def report(status, waiting_for=None):
    global status_at
    status_at += 1
    data = json.loads(session_file.read_text("utf-8")) if session_file.exists() else {}
    data |= {"status": status, "waitingFor": waiting_for, "statusUpdatedAt": status_at}
    data |= {"sessionId": sys.argv[2], "pid": os.getpid(), "startedAt": time.time() * 1000}
    session_file.write_text(json.dumps(data), "utf-8")


show("perm-bash")
report("waiting", "permission prompt")
while msvcrt.getwch() != "1":
    pass
text = ""
report("idle")
while True:
    show("draft", text)
    key = msvcrt.getwch()
    if key == "\r":
        Path(sys.argv[3]).write_text(text, "utf-8")
        text = ""
        report("idle")
    else:
        text += key
