"""A stand-in for Claude Code with several prompts in a row: queue_target.py HOME SID LOG MODE.

MODE is commands or questions. LOG gets every key or answer, with the prompt that took it.
"""

import json
import msvcrt
import os
import sys
import time
from pathlib import Path

home, sid, log, mode = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), sys.argv[4]
session_file = home / ".claude" / "sessions" / f"{os.getpid()}.json"
screens = Path(__file__).with_name("fixtures") / "claude"
started, status_at = time.time() * 1000, 0
os.system("mode con cols=120 lines=40")
sys.stdout.reconfigure(encoding="utf-8")


def rows(name):
    return (screens / f"{name}.txt").read_text("utf-8").splitlines()


def draw(lines):
    sys.stdout.write("\x1b[2J\x1b[H" + "\n".join(lines[-39:]))
    sys.stdout.flush()


def report(status, waiting_for=None):
    global status_at
    status_at += 1
    data = {"sessionId": sid, "pid": os.getpid(), "startedAt": started, "status": status}
    data |= {"waitingFor": waiting_for, "statusUpdatedAt": status_at}
    fresh = session_file.with_suffix(".new")
    fresh.write_text(json.dumps(data), "utf-8")
    while True:
        try:
            fresh.replace(session_file)
            return
        except PermissionError:
            time.sleep(0.002)


def record(*entry):
    with log.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def ask_command(command):
    draw([row.replace("echo hi > one.txt", command) for row in rows("perm-bash")])
    report("waiting", "permission prompt")
    record("asks", command)
    record(msvcrt.getwch(), command)


def ask_question(question):
    def show(text=None):
        lines = [row.replace("Which color?", question) for row in rows("q-single")]
        if text is not None:
            at = next(i for i, row in enumerate(lines) if row.strip().startswith("4. Type"))
            lines = [row.replace("❯ 1.", "  1.") for row in lines]
            lines[at] = f"  ❯ 4. {text or 'Type something else'}"
            end = max(i for i, row in enumerate(lines) if "↑/↓ to navigate" in row)
            lines[end] = "  ↑/↓ to navigate · enter to submit · ctrl+g to edit in Notepad · esc to cancel"
        draw(lines)

    show()
    report("waiting", "input needed")
    record("asks", question)
    key, text = msvcrt.getwch(), ""
    if key != "4":
        return record(key, question)
    while True:
        show(text)
        key = msvcrt.getwch()
        if key == "\r":
            return record(text, question)
        text += key


prompts = {
    "commands": (ask_command, ["echo first", "echo second", "echo second"]),
    "questions": (ask_question, ["Which color?", "Which database should be wiped?"]),
}
ask, texts = prompts[mode]
for text in texts:
    ask(text)
    report("busy")
    draw(rows("busy"))
report("idle")
draw(rows("idle-new"))
time.sleep(60)
