"""A stand-in for Claude Code: draws its recorded screens and writes its session and transcript.

Arguments: home, session id, folder of recorded screens, and idle or prompt.
"""

import json
import msvcrt
import os
import sys
import textwrap
import time
import uuid
from pathlib import Path

home, sid, screens, mode = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), sys.argv[4]
session_file = home / f".claude/sessions/{os.getpid()}.json"
transcript = home / f".claude/projects/x/{sid}.jsonl"
started = time.time() * 1000
os.system("mode con cols=120 lines=40")
sys.stdout.reconfigure(encoding="utf-8")


def show(name, text=""):
    rows = (screens / f"{name}.txt").read_text("utf-8").splitlines()[-39:]
    if name == "draft":
        at = max(i for i, row in enumerate(rows) if row.startswith("❯"))
        rows[at + 2] += "" if text else " · ? for shortcuts"
        typed = textwrap.wrap(text, 114) or [""]
        rows[at : at + 1] = [f"❯ {typed[0]}", *(f"  {line}" for line in typed[1:])]
        rows = rows[-39:]
    sys.stdout.write("\x1b[2J\x1b[H" + "\n".join(rows))
    sys.stdout.flush()


def report(status, waiting_for=None):
    data = {"status": status, "waitingFor": waiting_for, "statusUpdatedAt": time.time() * 1000}
    data |= {"sessionId": sid, "pid": os.getpid(), "startedAt": started}
    session_file.write_text(json.dumps(data), "utf-8")


def write(kind, message, **more):
    entry = {"type": kind, "uuid": str(uuid.uuid4()), "message": message} | more
    with open(transcript, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


if mode == "prompt":
    show("perm-bash")
    report("waiting", "permission prompt")
    msvcrt.getwch()
    (home / "touched").touch()
text = ""
show("draft")
report("idle")
while True:
    key = msvcrt.getwch()
    if key != "\r":
        text += key
        # Drawing every letter of a long message takes too long on a busy PC.
        if len(text) < 200 or not msvcrt.kbhit():
            show("draft", text)
        continue
    report("busy")
    write("user", {"content": text}, origin={"kind": "human"})
    text = ""
    show("draft")
    time.sleep(0.5)
    reply = [{"type": "text", "text": f"Reply from {sid}"}]
    write("assistant", {"content": reply, "stop_reason": "end_turn"})
    report("idle")
