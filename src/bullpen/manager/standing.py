"""Where one agent stands, found out by code from its own steps. No model is asked and nothing is guessed.

standing(brain) reads the steps that read_brain() gives and returns
  asked     {"text", "at"} of the last request, or None
  said      {"text", "at"} of its last message, or None
  question  the last sentence of its last message if that is a question and nothing came after it, or None
  error     {"text", "at"} of the error that ended its last turn, or None
  tests     {"went": "passed" | "failed" | "unknown", "words", "at"} of its last finished test run, or None
  repeats   {"title", "times", "why", "at"} if its last steps are the same one failing the same way, or None
  todo      {"open": [text], "done": n, "at"} of its own list, or None if it keeps none that can be read
  changed   {file: when}, the files it changed with its editing tools, newest last. What a command changed is not seen
Every `at` is in ms or None. Texts are as the agent wrote them. told_to_read() makes of it what a model may see.
"""

import json
import re
from datetime import datetime

from bullpen.moods import COLOURS, FAILED, SHELLS, commands, mood, runs_tests

from . import digest

STOPPED = "Stopped: "  # how brain.py words an error that ended a turn
ENDS_IN_A_QUESTION = re.compile(r"\?[\s\"'*_)\]]*$")
SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
EDITS = {"Edit", "Write", "NotebookEdit", "MultiEdit"}
PATCHED = re.compile(r"\*\*\* (?:Update|Add|Delete) File: ([^\n\"'`]+?)(?=\\n|\n|[\"'`]|$)")
PLANNED = re.compile(r"\bstep\W{1,4}\"((?:\\.|[^\"\\])*)\"\s*,\s*[\"']?status\W{1,4}\"(\w+)\"")
COUNTS = re.compile(r"\b\d+ (?:tests? )?(?:passed|passing|failed|failing|failures?|errors?)\b", re.I)
FIELD = r"(?m)^{}: (.+)$"
SAME_AT_LEAST, AMONG = 3, 12
DONE = ("completed", "done", "cancelled", "deleted")


def ms(at) -> int | None:
    """`at` is an ISO time or milliseconds, as in the transcripts."""
    return int(datetime.fromisoformat(at).timestamp() * 1000) if isinstance(at, str) else at


# What Bullpen itself notes down about a model on another computer has only some of these.
BLANK = {"tool": "", "title": "", "text": "", "result": None, "failed": False, "outcome": None, "at": None}


def standing(brain: dict) -> dict:
    steps = [BLANK | s for s in brain.get("steps") or [] if s["kind"] != "thought"]
    last = steps[-1] if steps else {"kind": None}
    told = [s for s in steps if s["kind"] == "told"]
    said = [s for s in steps if s["kind"] == "said"]
    ended = last["kind"] == "note" and last["text"].startswith(STOPPED)
    asks = last["kind"] == "said" and ENDS_IN_A_QUESTION.search(last["text"])
    task = brain.get("task") or (told[-1]["text"] if told else None)
    return {
        "asked": {"text": task, "at": ms(told[-1]["at"]) if told and told[-1]["text"] == task else None}
        if task
        else None,
        "said": {"text": said[-1]["text"], "at": ms(said[-1]["at"])} if said else None,
        "question": SENTENCE.split(last["text"].strip())[-1] if asks else None,
        "error": {"text": last["text"].removeprefix(STOPPED), "at": ms(last["at"])} if ended else None,
        "tests": last_tests(steps),
        "repeats": repeated(steps),
        "todo": own_list(steps),
        "changed": changed(steps),
    }


def last_tests(steps: list[dict]) -> dict | None:
    for s in reversed(steps):
        if s["kind"] != "did" or s["result"] is None or s["tool"] not in SHELLS or s["outcome"] == "stopped":
            continue
        if any(runs_tests(c) for c in commands(s["tool"], s["text"])):
            result = COLOURS.sub("", s["result"])
            went = {"pass": "passed", "fail": "failed"}.get(mood(s), "unknown")
            words = ", ".join(COUNTS.findall(result)[-3:])
            return {"went": went, "words": words, "at": ms(s.get("ended") or s["at"])}
    return None


def went_wrong(step: dict) -> bool:
    """Codex notes the exit code of a command inside its result, and the script around it still completes."""
    return step["failed"] or bool(re.search(r"\"?exit_code\"?:\s*[1-9]", step["result"] or ""))


def repeated(steps: list[dict]) -> dict | None:
    done = [s for s in steps if s["kind"] == "did" and s["result"] is not None][-AMONG:]
    if not done or not went_wrong(done[-1]):
        return None

    def print_of(s: dict) -> tuple:
        # Times and other numbers differ from one run to the next.
        return s["tool"], s["text"], re.sub(r"\d+", "", s["result"])

    last = done[-1]
    times = sum(print_of(s) == print_of(last) for s in done)
    if times < SAME_AT_LEAST:
        return None
    return {"title": last["title"], "times": times, "why": why(last["result"]), "at": ms(last["at"])}


def why(result: str) -> str:
    """The line of a failed result that says most."""
    if found := re.search(r"\"output\":\s*(\"(?:\\.|[^\"\\])*\")", result):
        try:
            result = json.loads(found[1])
        except ValueError:
            pass  # cut in the middle of a character: the raw text still says it
    lines = [line.strip() for line in COLOURS.sub("", result).splitlines() if line.strip()]
    telling = [
        line for line in lines if FAILED.search(line) or re.search(r"error|refused|denied|not found", line, re.I)
    ]
    return (telling or lines or [""])[-1]


def own_list(steps: list[dict]) -> dict | None:
    """The newest state of the list that the agent keeps with the tool made for it."""
    made: dict[str, list] = {}
    at = whole = None
    for s in steps:
        if s["kind"] != "did" or s["failed"]:
            continue
        found = plan_in(s)
        if found is not None:
            whole, made, at = found, {}, ms(s["at"])
        elif s["tool"] == "TaskCreate" and (n := re.search(r"#(\d+)", s["result"] or "")):
            if title := re.search(FIELD.format("subject"), s["text"]):
                made[n[1]], at = [title[1], "pending"], ms(s["at"])
        elif s["tool"] == "TaskUpdate" and (n := re.search(FIELD.format("taskId"), s["text"])) and n[1] in made:
            if state := re.search(FIELD.format("status"), s["text"]):
                made[n[1]][1], at = state[1], ms(s["at"])
    items = [*(whole or []), *(tuple(m) for m in made.values())]
    if not items:
        return None
    left = [text for text, state in items if state not in DONE]
    return {"open": left, "done": len(items) - len(left), "at": at}


def plan_in(step: dict) -> list[tuple[str, str]] | None:
    """A list that replaces the one before, from TodoWrite of Claude Code and OpenCode or update_plan of Codex."""
    if step["tool"].lower() in ("todowrite", "update_plan"):
        field = re.search(r"(?m)^(?:todos|plan): (\[.*)$", step["text"])
        try:
            items = json.loads(field[1]) if field else None
            return [(str(i.get("content") or i["step"]), str(i["status"])) for i in items] if items else None
        except (ValueError, KeyError, TypeError, AttributeError):
            return None  # too long to be kept whole, so nobody knows what is on it
    if step["tool"] in SHELLS and "update_plan" in step["text"]:
        return PLANNED.findall(step["text"]) or None
    return None


def changed(steps: list[dict]) -> dict[str, int | None]:
    files: dict[str, int | None] = {}
    for s in steps:
        if s["kind"] != "did" or s["failed"] or s["result"] is None:
            continue
        found = []
        if s["tool"] in EDITS:
            found = [s["text"].split("\n", 1)[0].removeprefix("file_path: ")]
        elif s["tool"] in SHELLS or s["tool"] == "apply_patch":
            found = PATCHED.findall(s["text"])
        for file in found:
            path = re.sub(r"[\\/]+", "/", file.strip())
            files.pop(path, None)
            files[path] = ms(s["at"])
    return files


def told_to_read(s: dict, now: float, text: int) -> dict:
    """The same for READ: redacted, with ages, and short."""
    most = 5 if text >= 350 else 2
    limit = min(text, 200)

    def ago(at) -> str | None:
        return digest.ago(at, now)

    out = {}
    if s["asked"]:
        out["last_request_ago"] = ago(s["asked"]["at"])
    if s["question"]:
        out["its_last_message_asks"] = digest.short(s["question"], limit)
    if s["error"]:
        out["stopped_with_an_error"] = digest.short(s["error"]["text"], limit)
    if tests := s["tests"]:
        out["last_test_run"] = {
            "result": tests["went"] if tests["went"] != "unknown" else "it ran, but the result cannot be seen",
            "counts": digest.line(tests["words"], 100),
            "ago": ago(tests["at"]),
        }
    if same := s["repeats"]:
        out["same_step_failed_again_and_again"] = {
            "step": digest.line(same["title"], 100),
            "times": same["times"],
            "why": digest.line(same["why"], limit),
            "last_ago": ago(same["at"]),
        }
    if own := s["todo"]:
        out["its_own_list"] = {
            "done": own["done"],
            "open": len(own["open"]),
            "open_items": [digest.line(t, 100) for t in own["open"][:most]],
            "written_ago": ago(own["at"]),
        }
    if s["changed"]:
        out["files_changed"] = [digest.line(f.rsplit("/", 1)[-1], 60) for f in list(s["changed"])[-most:]]
    return {k: v for k, v in out.items() if v}
