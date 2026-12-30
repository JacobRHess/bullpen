"""Recognise what a Claude Code terminal is asking, from its visible rows (seen on 2.1.358).

A prompt counts only if it sits at the bottom of the screen, under a full-width rule and above a
key-hint row Claude Code is known to draw. Everything else is 'unknown' and cannot be answered.
The screen alone is no proof: call evidence() too, because any program can print the same text.
"""

import hashlib
import json
import re
from pathlib import Path

TAIL_BYTES = 4 * 1024 * 1024

RULE = re.compile(r"─{20,}")
NAMED_RULE = re.compile(r"─{4,} \S.* ─")
PLAN_RULE = re.compile(r"▔{20,}")
# Festive snow drifts over empty cells of the welcome screen, above the composer.
SNOW = str.maketrans(dict.fromkeys("⠁⠂⠄⡀⠈⠐⠠⢀", " "))

MODE_ROW = re.compile(r"  (?:⏸ (?:manual|plan) mode|⏵⏵ (?:accept edits|bypass permissions|auto mode)) on\b.*")
NOT_TYPING = ("? for shortcuts", "esc to interrupt", "← ")
QUEUE_HINT = "Press up to edit queued messages"
SPINNER = re.compile(r"[·✢✳✶✻✽*] \S.*…(?: \(.*)?")

# The turn is over and the composer is free, though Claude Code goes on reporting busy.
BEHIND = re.compile(r"[·✢✳✶✻✽*] Waiting for \d+ [\w ]+ to finish")
BEHIND_ROWS = 4

AMEND = (
    r"tab to amend"
    r"(?: · ctrl\+x r to report unwanted prompt"
    r"| · ctrl\+x ctrl\+k twice to stop background agents)?"
)
PERMISSION_HINT = re.compile(rf" (?:{AMEND}|enter to confirm) · esc to cancel")
TRUST_HINT = " enter to confirm · esc to cancel"
QUESTION_HINT = re.compile(
    r"  ↑/↓ to navigate(?: · ←/→ to switch)?"
    r" · (?:enter to (?:select|submit|confirm)|space to toggle)(?: · ctrl\+g to edit in .+)?"
    r" · esc to cancel"
)
PLAN_HINT = re.compile(r" {1,3}ctrl\+g to edit in .+ · esc to cancel")
GUTTER = re.compile(r"^ ?│ ?", re.MULTILINE)
HIDDEN_ROWS = re.compile(r"\s*[↑↓] \d+ more lines?")

POINTER_ROW = re.compile(r"( +)❯ (.*)")
OPTION = re.compile(r"(\d)\. +(?:\[([ ✔])\] )?(\S.*)")
FREE_TEXT = {"question": "Type something else", "plan": "Tell Claude what to change"}

TITLE_TOOLS = {"Bash command": "Bash", "Create file": "Write", "Edit file": "Edit"}


def parse(lines: list[str]) -> dict:
    """What the terminal shows, as kind, title, body, options and fingerprint.

    Also: `multi` when options are ticked one at a time and 'next' moves on, `text_option` the id
    that opens a free-text answer, `pointer` the row the terminal has selected, and `rows` the last
    rows of the screen, from the prompt's top rule on.
    """
    rows = _trimmed(lines)
    return _composer(rows) or _dialog(rows) or _unknown("This screen is not one Bullpen knows")


def keys(prompt: dict, option: str) -> list[str]:
    """console.send_key names that choose an option. Raises if it is not on offer."""
    ids = [o["id"] for o in prompt["options"]]
    if option not in ids:
        raise ValueError(f"option {option!r} is not on offer")
    if option.isdigit() and not prompt["by_arrows"]:
        return [option]
    distance = (prompt["last_row"] if option == "next" else int(option) - 1) - prompt["pointer"]
    return ["down" if distance > 0 else "up"] * abs(distance) + ["enter"]


def text_keys(prompt: dict) -> list[str]:
    """Keys that put the cursor where free text goes: none for the composer.

    After send_text, press enter only if field() says that this prompt's own field holds that text.
    """
    if prompt["kind"] in ("composer", "busy"):
        return []
    if prompt["text_option"] is None:
        raise ValueError("this prompt takes no text")
    return [prompt["text_option"]]


def field(lines: list[str]) -> dict | None:
    """The text field that is open: its `text`, and the kind, title and body of its prompt."""
    rows = _trimmed(lines)
    box = _composer_box(rows)
    if box:
        return _prompt("composer", "", text=box[1], rows=rows[box[0] :])
    found = _dialog(rows, typing=True)
    return found if found and "text" in found else None


def same(one: dict, other: dict) -> bool:
    """Whether two screens show the same prompt, however wide the terminal wraps it.

    Texts that differ only in white space or in drawn lines count as the same.
    """
    return _essence(one) == _essence(other)


def same_text(one: str, other: str) -> bool:
    return _squeeze(one) == _squeeze(other)


def settled(prompt: dict, session: dict) -> dict:
    """A free composer of a Claude that reports busy is only between two steps, unless it says what it waits for."""
    if prompt["kind"] == "composer" and session.get("status") == "busy" and not prompt["behind"]:
        return _prompt("busy", "Claude is working", stop_rows=prompt["rows"])
    return prompt


def _essence(prompt: dict) -> tuple:
    if prompt["kind"] == "composer":
        return ("composer",)
    ticks = [o["checked"] for o in prompt["options"] if "checked" in o]
    texts = [re.sub(r"[\s╌─│]+", "", prompt[part]) for part in ("title", "body")]
    return prompt["kind"], *texts, ticks


def _trimmed(lines: list[str]) -> list[str]:
    rows = [row.rstrip() for row in lines]
    while rows and not rows[-1]:
        rows.pop()
    return rows


def evidence(prompt: dict, session: dict | None, transcript: Path | None) -> dict:
    """Whether Claude Code's own files agree that it is showing this prompt.

    session is ~/.claude/sessions/<pid>.json, the main witness: Claude Code writes there that it
    waits, and for what. The transcript can only object, because the tool call is often written
    after the answer; call is its id if it was found. The token changes with every new prompt, also
    when two in a row look identical.
    """
    if session is None:
        return _verdict("Claude Code has not registered this session yet")
    status, waiting_for = session.get("status"), session.get("waitingFor")
    stamp = f"{session['sessionId']}:{status}:{session.get('statusUpdatedAt')}"
    kind = prompt["kind"]
    if kind in ("composer", "busy"):
        expected = ("busy",) if kind == "busy" or prompt["behind"] else ("idle", "shell")
        if status not in expected:
            return _verdict(f"Claude Code reports {status}, not {expected[0]}")
        return _verdict(None, stamp)
    wanted = {"permission": "permission prompt", "question": "input needed"}.get(kind)
    if wanted is None or status != "waiting" or waiting_for != wanted:
        return _verdict("Claude Code does not report that it is waiting for this answer")
    calls = _pending_calls(transcript) if transcript else []
    if not calls:
        return _verdict(None, stamp)
    # A subagent's own call is in another file, but the call that started it is pending here.
    if re.search(r" · from the .+ agent$", prompt["title"]):
        return _verdict(None, stamp)
    for call in calls:
        if _matches(prompt, call):
            return _verdict(None, stamp, call["id"])
    return _verdict("the screen does not match the tool call in the transcript")


def _verdict(reason: str | None, token: str | None = None, call: str | None = None) -> dict:
    return {"confirmed": reason is None, "reason": reason, "token": token, "call": call}


def _pending_calls(transcript: Path) -> list[dict]:
    with open(transcript, "rb") as f:
        size = f.seek(0, 2)
        f.seek(max(0, size - TAIL_BYTES))
        raw = f.read().split(b"\n")
    if size > TAIL_BYTES:
        raw = raw[1:]
    calls = {}
    for i, line in enumerate(raw):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            if i == len(raw) - 1:
                break  # being appended right now
            raise
        content = (entry.get("message") or {}).get("content")
        if entry.get("type") not in ("user", "assistant") or entry.get("isSidechain"):
            continue
        blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
        if entry["type"] == "user" and not any(b.get("type") == "tool_result" for b in blocks):
            calls.clear()
        for b in blocks:
            if b.get("type") == "tool_use":
                calls[b["id"]] = b
            elif b.get("type") == "tool_result":
                calls.pop(b["tool_use_id"], None)
    return list(calls.values())


def _matches(prompt: dict, call: dict) -> bool:
    name, args = call["name"], call["input"]
    if prompt["kind"] == "question":
        return name == "AskUserQuestion" and _question_matches(prompt, args["questions"])
    if prompt["title"] == "Ready to code?":
        return name == "ExitPlanMode"
    body = _squeeze(prompt["body"])
    if name in ("Bash", "PowerShell"):
        # A command of several lines is drawn with a bar in front of each row.
        plain, command = _squeeze(GUTTER.sub("", prompt["body"])), _squeeze(args["command"])
        return prompt["title"] == f"{name} command" and (command in body or command in plain)
    if name in ("Write", "Edit"):
        file = args["file_path"].replace("\\", "/").rsplit("/", 1)[-1]
        return TITLE_TOOLS.get(prompt["title"]) == name and _squeeze(file) in body
    return False


def _question_matches(prompt: dict, questions: list[dict]) -> bool:
    if prompt["review"]:
        return True
    shown = [_plain(o["label"]) for o in prompt["options"] if o["id"] != "next"]
    for q in questions:
        labels = [_plain(o["label"]) for o in q["options"]]
        # A wrapped label is cut at the end of its first row, so a prefix has to do.
        same = len(shown) >= len(labels) and all(
            s and label.startswith(s) for s, label in zip(shown, labels, strict=False)
        )
        if same and _plain(q["question"]) == _plain(prompt["body"]):
            return True
    return False


def _squeeze(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _plain(text: str) -> str:
    """For questions, whose markdown the terminal renders away."""
    return re.sub(r"[\s`*_]+", "", text)


def _prompt(kind, title, body="", options=(), *, state="", **extra) -> dict:
    options = list(options)
    # The text above an idle composer does not count: snow drifts through it, and the evidence token
    # already changes with every turn.
    asked = "" if kind == "composer" else body
    seen = json.dumps([kind, title, asked, options, state], ensure_ascii=False)
    return {
        "kind": kind,
        "title": title,
        "body": body,
        "options": options,
        "fingerprint": hashlib.sha256(seen.encode("utf-8", "surrogatepass")).hexdigest()[:24],
        "multi": False,
        "text_option": None,
        "pointer": None,
        "last_row": None,
        "by_arrows": False,
        "review": False,
        "behind": False,
        "rows": [],
        # The rows that stand still while it works, from the composer's top rule on. For the key that stops it.
        "stop_rows": [],
        **extra,
    }


def _unknown(title: str) -> dict:
    return _prompt("unknown", title)


def _composer_box(rows: list[str]) -> tuple[int, str, str] | None:
    """The row of the composer's top rule, its text and the status row under it."""
    rules = [i for i, r in enumerate(rows) if RULE.fullmatch(r) or NAMED_RULE.fullmatch(r)][-2:]
    if len(rules) < 2:
        return None
    top, bottom = rules
    inside, below = rows[top + 1 : bottom], rows[bottom + 1 :]
    if not inside or not re.match(r"❯(?:\s|$)", inside[0]) or not RULE.fullmatch(rows[bottom]):
        return None
    if not below or not MODE_ROW.fullmatch(below[0]):
        return None
    if any(r and not r.startswith("  ") for r in inside[1:]):
        return None
    return top, "\n".join([inside[0][2:], *(r[2:] for r in inside[1:])]).strip(), below[0]


def _composer(rows: list[str]) -> dict | None:
    box = _composer_box(rows)
    if box is None:
        return None
    top, text, status = box
    above = [row.translate(SNOW).rstrip() for row in rows[:top]]
    # A suggestion looks exactly like typed text; only the status row tells them apart, because
    # Claude Code shortens it while there is something in the composer.
    suggestion = text == QUEUE_HINT or any(hint in status for hint in NOT_TYPING)
    if text and not suggestion:
        return _unknown("There may be unsent text in the terminal")
    if "esc to interrupt" in status or any(SPINNER.fullmatch(r) for r in above):
        return _prompt("busy", "Claude is working", stop_rows=rows[top:])
    said = "\n".join(above).strip("\n")
    behind = any(BEHIND.fullmatch(r) for r in above[-BEHIND_ROWS:])
    return _prompt("composer", "Claude is ready for a message", said, rows=rows[top:], behind=behind)


def _dialog(rows: list[str], typing: bool = False) -> dict | None:
    whole = rows
    if rows and (RULE.fullmatch(rows[-1]) or NAMED_RULE.fullmatch(rows[-1])):
        rows = rows[:-1]
    if not rows:
        return None
    hint = rows[-1]
    if not any(p.fullmatch(hint) for p in (PERMISSION_HINT, QUESTION_HINT, PLAN_HINT)):
        return None
    if len(rows) > 1 and HIDDEN_ROWS.fullmatch(rows[-2]):
        return _unknown("This prompt is taller than its terminal window, so answer it there")
    top = next(
        (i for i in reversed(range(len(rows))) if RULE.match(rows[i]) or PLAN_RULE.match(rows[i])),
        None,
    )
    if top is None or not (RULE.fullmatch(rows[top]) or PLAN_RULE.fullmatch(rows[top])):
        return None
    inside = rows[top + 1 : -1]
    while inside and not inside[-1]:
        inside.pop()
    if not inside or any(HIDDEN_ROWS.fullmatch(r) for r in inside):
        return None
    header = inside[0].strip()
    if header == "Trust this folder?":
        found = _trust(inside, hint)
    elif PLAN_RULE.fullmatch(rows[top]) or header == "Ready to code?":
        found = _plan(inside, hint, typing)
    elif re.match(r"  Ask(?: · |  )", inside[0]):
        found = _question(inside, hint, typing)
    else:
        found = _permission(inside, hint)
    return found and found | {"rows": whole[top:]}


def _options(rows: list[str]) -> tuple[int, list[dict], int, str | None] | None:
    """Where the option list at the end of rows starts, its options, the pointer and a last row.

    Options must count up from 1 in one column with one pointer, or nothing is returned.
    """
    pointed = [i for i, r in enumerate(rows) if POINTER_ROW.fullmatch(r)]
    if not pointed:
        return None
    column = len(POINTER_ROW.fullmatch(rows[pointed[-1]])[1]) + 2
    found, extra, last, pointer = [], [], None, None
    for i in reversed(range(len(rows))):
        row = rows[i]
        at_pointer = row[:column] == " " * (column - 2) + "❯ "
        if not row or not (at_pointer or row[:column].isspace()):
            return None
        if at_pointer and pointer is not None:
            return None
        rest = row[column:]
        if not found and last is None and not extra and rest.strip() in ("Next", "Submit"):
            last = rest.strip()
            pointer = "last" if at_pointer else None
            continue
        match = OPTION.fullmatch(rest)
        if not match:
            if at_pointer or not rest.startswith(" "):
                return None
            extra.insert(0, rest.strip())
            continue
        if at_pointer:
            pointer = int(match[1]) - 1
        found.insert(0, (int(match[1]), match[2], match[3], extra))
        extra = []
        if match[1] == "1":
            break
    if pointer is None or [n for n, *_ in found] != list(range(1, len(found) + 1)):
        return None
    options = [
        {"id": str(n), "label": label, "detail": "\n".join(detail)} | ({} if tick is None else {"checked": tick == "✔"})
        for n, tick, label, detail in found
    ]
    return i, options, len(options) if pointer == "last" else pointer, last


def _permission(rows: list[str], hint: str) -> dict | None:
    listed = _options(rows)
    if not PERMISSION_HINT.fullmatch(hint) or listed is None:
        return None
    start, options, pointer, last = listed
    if last or start < 3 or len(options) < 2 or any("checked" in o for o in options):
        return None
    # A file that is shown ends in a dashed line, everything else in an empty one.
    if not re.fullmatch(r" Do you want to .+\?", rows[start - 1]) or rows[start - 2].strip("╌"):
        return None
    if options[0]["label"] != "Yes" or not re.match(r"No\b", options[-1]["label"]):
        return None
    for o in options:
        o["label"] = "\n".join(filter(None, [o["label"], o.pop("detail")]))
    title = re.split(r"\s{3,}", rows[0].strip())[0]
    body = _text(rows[1:start])
    return _prompt("permission", title, body, options, pointer=pointer)


def _plan(rows: list[str], hint: str, typing: bool) -> dict | None:
    listed = _options(rows)
    if not PLAN_HINT.fullmatch(hint) or listed is None or rows[0].strip() != "Ready to code?":
        return None
    start, options, pointer, last = listed
    if last or start < 3 or rows[start - 2].strip() != "Would you like to proceed?":
        return None
    free = options[-1]
    if pointer == len(options) - 1:
        body = _text(rows[1 : start - 2])
        return _typing("permission", "Ready to code?", body, free, FREE_TEXT["plan"], typing)
    if free["label"] != FREE_TEXT["plan"] or not options[0]["label"].startswith("Yes"):
        return None
    for o in options[:-1]:
        o["label"] = "\n".join(filter(None, [o["label"], o.pop("detail")]))
    body = _text(rows[1 : start - 2])
    return _prompt(
        "permission",
        "Ready to code?",
        body,
        options[:-1],
        pointer=pointer,
        text_option=free["id"],
    )


def _question(rows: list[str], hint: str, typing: bool) -> dict | None:
    listed = _options(rows)
    if not QUESTION_HINT.fullmatch(hint) or listed is None:
        return None
    start, options, pointer, last = listed
    title = re.sub(r"^Ask\s+(?:· )?", "", rows[0].strip())
    # A question of several rows is drawn with a bar in front of each.
    body = GUTTER.sub("", _text(rows[1:start]))
    for o in options:
        o["detail"] = " ".join(o["detail"].split("\n"))
    multi = all("checked" in o for o in options)
    if not body or multi != (last is not None):
        return None
    review = [o["label"] for o in options] == ["Submit answers", "Cancel"]
    if "ctrl+g" in hint:
        row = options[pointer]
        return _typing("question", title, body, row, FREE_TEXT["question"], typing)
    free = options[-1]
    if review:
        text_option = None
    elif free["label"] == FREE_TEXT["question"]:
        if free.get("checked"):
            return _typing("question", title, body, free, FREE_TEXT["question"], typing)
        options = options[:-1]
        text_option = None if multi else free["id"]
    elif multi:
        text_option = None
    else:
        return None
    last_row = None
    if multi:
        last_row = int(free["id"])
        options = [*options, {"id": "next", "label": last, "detail": ""}]
    return _prompt(
        "question",
        title,
        body,
        options,
        multi=multi,
        pointer=pointer,
        last_row=last_row,
        text_option=text_option,
        review=review,
    )


def _typing(kind: str, title: str, body: str, row: dict, placeholder: str, typing: bool) -> dict:
    if not typing:
        return _unknown("An answer is being typed in the terminal")
    detail = row["detail"].replace("shift+tab to approve with this feedback", "")
    shown = "" if row["label"] == placeholder else row["label"] + detail
    return _prompt(kind, title, body, text=shown)


def _trust(rows: list[str], hint: str) -> dict | None:
    choices = rows[-2:]
    labels = [r[3:] for r in choices]
    marks = [r[:3] for r in choices]
    if hint != TRUST_HINT or labels != ["No, exit", "Yes, I trust this folder"]:
        return None
    if sorted(marks) != ["   ", " ❯ "]:
        return None
    options = [{"id": str(i), "label": label} for i, label in enumerate(labels, 1)]
    return _prompt(
        "permission",
        "Trust this folder?",
        _text(rows[1:-2]),
        options,
        pointer=marks.index(" ❯ "),
        by_arrows=True,
    )


def _text(rows: list[str]) -> str:
    """The rows as they are on the screen, frames included, without the common indent."""
    return "\n".join(r.removeprefix(" ") for r in rows).strip("\n")
