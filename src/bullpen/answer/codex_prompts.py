"""Recognise what a Codex terminal shows, from its visible rows (seen on 0.177.4 and 0.180.0).

Codex draws its live area at the bottom of the screen, so everything is matched upwards from the
last row: text that an agent printed higher up cannot pass for a prompt.
"""

import hashlib
import re
import unicodedata

PANEL_END = "  Press enter to confirm or esc to cancel"
PANEL_TITLES = (
    "Would you like to run the following command?",
    "Would you like to make the following edits?",
)
EDITS_TITLE = PANEL_TITLES[1]
CHANGE_HEAD = re.compile(r"• (?:Added|Edited|Deleted) \S.* \(\+(\d+) -(\d+)\)")
CHANGE_FILE = re.compile(r"  └ \S.* \(\+\d+ -\d+\)")
CHANGE_ROW = re.compile(r"( +\d+ )([+-]).*")
CHANGE_REST = re.compile(r" +(?:\d+  .*|\d+|⋮|\+ Show details)")
FIRST_LABEL = ("Yes, proceed", "y")
MIDDLE_LABEL = "Yes, and don't ask again for "
LAST_LABEL = ("No, and tell Codex what to do differently", "esc")
QUESTION_END = re.compile(
    r"  tab to add notes \| enter to submit (?:answer|all)(?: \| ←/→ to navigate questions)?"
    r" \| esc to interrupt"
)
QUESTION_START = re.compile(r"  Question \d+/\d+ \(\d+ unanswered\)")
PANEL_OPTION = re.compile(r"[› ] (\d+)\. (.+)")
QUESTION_OPTION = re.compile(r"  [› ] (\d+)\. (.+)")
SHORTCUT = re.compile(r"(.*)\s\((\w+)\)", re.DOTALL)
HIDDEN_ROWS = re.compile(r"\s*\[… \d+ lines?\]")
PLACEHOLDER = "› Ask Codex to do anything"
IDLE_HINTS = "  ← for agents · ? for shortcuts"
SCROLLED_HINTS = "  enter/esc latest · ? shortcuts"
DIVIDER = "│"
BUSY_HINTS = "  ← for agents · esc to interrupt"
WORKING = re.compile(r"[•◦] .+ \((?:\d+h )?(?:\d+m )?\d+s • esc to interrupt\)")
WORKING_ROWS = 8
BLINKING = "•◦"


def parse(lines: list[str]) -> dict:
    rows = [line.rstrip() for line in lines]
    while rows and not rows[-1]:
        rows.pop()
    if not rows:
        return _unknown()
    pane = _conversation(rows)
    if pane[-1] == PANEL_END:
        prompt = _permission(pane)
    elif QUESTION_END.fullmatch(pane[-1]):
        prompt = _question(pane)
    else:
        prompt = _composer(pane)
    # A key is only pressed while the whole screen still looks like this, so the list beside it belongs to it.
    foot = rows[-len(prompt["stop_rows"]) :] if prompt["stop_rows"] else []
    return prompt | {"rows": rows if prompt["rows"] else [], "stop_rows": foot}


def _conversation(rows: list[str]) -> list[str]:
    """The rows without the list of agents that Codex can show to the left of them.

    The divider then stands in the same column of every row, the last one included, which text of an agent cannot do.
    """
    at = rows[-1].find(DIVIDER)
    if at < 1 or any(row[at : at + 1] != DIVIDER for row in rows):
        return rows
    return [row[at + 2 :] for row in rows]


def option_keys(prompt: dict, option_id: str) -> list[str]:
    """The keys that choose an option.

    A digit chooses at once. If the prompt is already gone it only lands in the message box, whereas
    Escape would stop the turn and Enter would submit.
    """
    if prompt["kind"] not in ("permission", "question"):
        raise ValueError(f"a {prompt['kind']} screen has no options")
    if option_id not in {option["id"] for option in prompt["options"]}:
        raise ValueError(f"there is no option {option_id!r}")
    return [option_id]


def same(one: dict, other: dict) -> bool:
    """Whether two screens show the same prompt, however wide the terminal wraps it."""
    return all("".join(one[part].split()) == "".join(other[part].split()) for part in ("kind", "title", "request"))


def status_line(lines: list[str]) -> str | None:
    """The row under the message box (model, folder, conversation name) without its spaces."""
    rows = [line.rstrip() for line in lines]
    while rows and not rows[-1]:
        rows.pop()
    rows = _conversation(rows) if rows else rows
    at = _placeholder(rows)
    if at is None:
        return None
    below = [row for row in rows[at + 1 :] if row]
    return "".join("".join(below[:-1]).split())


def _permission(rows: list[str]) -> dict:
    titles = [i for i, row in enumerate(rows) if row.strip() in PANEL_TITLES]
    found = _options(rows, len(rows) - 1, PANEL_OPTION, " " * 5)
    if len(titles) != 1 or found is None or found[0] <= titles[0]:
        return _unknown()
    start, options = found
    # Codex breaks a long command anywhere, also inside a word, so its row breaks stay visible.
    texts = [("\n" if 0 < i < len(options) - 1 else " ").join(o) for i, o in enumerate(options)]
    shortcuts = [SHORTCUT.fullmatch(text) for text in texts]
    if len(options) not in (2, 3) or not all(shortcuts):
        return _unknown()
    labels = [match.groups() for match in shortcuts]
    middle_ok = all(label.replace("\n", " ").startswith(MIDDLE_LABEL) for label, _ in labels[1:-1])
    if labels[0] != FIRST_LABEL or labels[-1] != LAST_LABEL or not middle_ok:
        return _unknown()
    body = rows[titles[0] + 1 : start]
    if any(HIDDEN_ROWS.match(row) for row in body):
        return _unknown("The request is too long to show here in full", _text(body))
    if not _text(body):
        return _unknown()
    title, request = rows[titles[0]].strip(), _text(body)
    shown = request
    if title == EDITS_TITLE:
        change, whole = _change(rows, titles[0])
        shown = f"{change}\n\n{request}".strip("\n")
        if not whole:
            title = "Codex shows only part of this change, so answer it in the terminal"
            return _unknown(title, shown, request)
    labels = [label for label, _ in labels]
    return _prompt("permission", title, shown, labels, rows, request=request)


def _change(rows: list[str], end: int) -> tuple[str, bool]:
    """The change printed above an edit request, and whether all of it is on the screen.

    Codex cuts long lines and long changes without saying so. So the added and removed lines must
    add up to the numbers in the heading, and none may reach the edge of the terminal, whose width
    is at least that of its longest row.
    """
    while end and not rows[end - 1]:
        end -= 1
    start = end - 1
    while start >= 0 and (not rows[start] or rows[start].startswith("  ")):
        start -= 1
    head = CHANGE_HEAD.fullmatch(rows[start]) if start >= 0 else None
    if not head:
        return "", False
    edge, column, counts, whole = max(map(_cells, rows)), None, {"+": 0, "-": 0}, True
    for row in rows[start + 1 : end]:
        if not row:
            continue
        if CHANGE_FILE.fullmatch(row):
            column = None
        elif match := CHANGE_ROW.fullmatch(row):
            column = column or len(match[1])
            whole = whole and len(match[1]) == column and _cells(row) < edge - 1
            counts[match[2]] += 1
        elif not CHANGE_REST.fullmatch(row) or _cells(row) >= edge - 1:
            whole = False
    whole = whole and counts == {"+": int(head[1]), "-": int(head[2])}
    return _text(rows[start:end]), whole


def _cells(row: str) -> int:
    """The width of a row in terminal cells. Windows reports each emoji as one or two U+FFFD."""
    return sum(2 if c == "\ufffd" or unicodedata.east_asian_width(c) in "WF" else 1 for c in row)


def _question(rows: list[str]) -> dict:
    starts = [i for i, row in enumerate(rows) if QUESTION_START.fullmatch(row)]
    found = _options(rows, len(rows) - 1, QUESTION_OPTION, " " * 7)
    if len(starts) != 1 or found is None or found[0] <= starts[0]:
        return _unknown()
    start, options = found
    if any(HIDDEN_ROWS.match(row) for row in rows[starts[0] :]):
        return _unknown("The question is too long to show here in full")
    title = " ".join(row.strip() for row in rows[starts[0] + 1 : start] if row)
    if not title:
        return _unknown()
    labels = []
    for first, *more in options:
        label, _, description = first.partition("  ")
        labels.append(": ".join(filter(None, [label, " ".join([description.strip(), *more])])))
    return _prompt("question", title, rows[starts[0]].strip(), labels, rows)


def _options(rows: list[str], end: int, pattern: re.Pattern, indent: str):
    """The first row and the texts of the numbered list that ends above `end`, or None."""
    i = end - 1
    while i >= 0 and not rows[i]:
        i -= 1
    options, more = [], []
    while i >= 0:
        if match := pattern.fullmatch(rows[i]):
            options.insert(0, (int(match[1]), [match[2], *more]))
            more = []
            if match[1] == "1":
                break
        elif rows[i].startswith(indent):
            more.insert(0, rows[i].strip())
        else:
            return None
        i -= 1
    numbers = [number for number, _ in options]
    if not options or numbers != list(range(1, len(options) + 1)) or len(options) > 9:
        return None
    return i, [parts for _, parts in options]


def _placeholder(rows: list[str]) -> int | None:
    at = [i for i, row in enumerate(rows) if row == PLACEHOLDER]
    return at[-1] if at else None


def _composer(rows: list[str]) -> dict:
    at = _placeholder(rows)
    if at is None or not status_line(rows):
        return _unknown()
    hints = rows[-1]
    working = any(WORKING.fullmatch(row) for row in rows[max(0, at - WORKING_ROWS) : at])
    if hints.startswith(BUSY_HINTS) or (working and hints.startswith(IDLE_HINTS)):
        return _prompt("busy", "Codex is working", "", [], []) | {"stop_rows": rows[at:]}
    if hints.startswith(IDLE_HINTS) or hints == SCROLLED_HINTS:
        return _prompt("composer", "Codex is ready for a message", "", [], rows)
    return _unknown()


def _text(rows: list[str]) -> str:
    return "\n".join(row.removeprefix("  ") for row in rows).strip("\n")


def _unknown(title: str = "", body: str = "", request: str = "") -> dict:
    return _prompt("unknown", title, body, [], [], request=request)


def _prompt(kind: str, title: str, body: str, labels: list[str], rows: list[str], request: str = "") -> dict:
    """The rows above a prompt count towards its fingerprint: the same request asked twice differs.

    The cursor and the blinking bullet do not count. `request` is the body without the change that
    Codex prints above an edit request.
    """
    steady = [re.sub(r"^(\s*)[›•◦]", r"\1 ", row) for row in rows]
    seen = "\n".join([kind, title, body, *labels, *steady])
    return {
        "kind": kind,
        "title": title,
        "body": body,
        "request": request,
        "rows": rows,
        "stop_rows": [],
        "options": [{"id": str(i), "label": label} for i, label in enumerate(labels, 1)],
        "fingerprint": hashlib.sha256(seen.encode()).hexdigest(),
    }
