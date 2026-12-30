"""How long agents have been writing to each other, and what the user allowed.

A conversation is everybody who hangs together through messages: whoever writes to one of them, or gets a message from
one, belongs to it. So neither a new thread nor somebody in the middle begins a new one. It may go on for the length
that the user chose, an hour at most, counted from its first message. Then nobody in it can send, and nobody is woken,
until the user allows more. Two hours without a message or a try end it, but not while it waits for the user.

Every function here works on a ledger: {"wall", "mono", "talks"}. The times are lengths in ms and not clock times, so
two computers with different clocks can compare them. A talk is
  ids      names of all conversations that became this one. The first one is what the page calls it
  people   addresses
  used     since its first message, or since the user last allowed more
  total    since its first message
  quiet    since the last message or the last try to send one
  row      the longest chain of answers so far, and row_ok how long it may get
  oks      how often the user decided about it. Of two pictures of one conversation the one with more counts
  stopped  by the user, until the user lets it go on
  wanted   it has reached its end, and somebody wants to go on
"""

import re
import secrets
import time

LENGTHS = (15, 30, 45, 60)
LENGTH = 60
QUIET_MS = 2 * 3600_000
FORGET_MS = 7 * 24 * 3600_000
ACTIVE_MS = 15 * 60_000
LONGEST_ROW = 8
MOST_TALKS = 300
UNKNOWN = "unknown"

TALK_ID = re.compile(r"t[0-9a-f]{16}", re.A)
PERSON = re.compile(r"(?:(?:claude|codex|opencode):[A-Za-z0-9_-]{4,80}|unknown)@[a-z0-9][a-z0-9-]{0,30}", re.A)
NUMBERS = ("used", "total", "quiet", "row", "row_ok", "oks")
MOST_NUMBER = 1 << 53

ENDED = (
    "You and the agents you write with have reached the time that agents may talk without the user. The user has to "
    "allow more first, and has been asked in Bullpen. Finish what you can alone."
)
IN_A_ROW = (
    f"You two have answered each other {LONGEST_ROW} times without the user. The user has to allow more first, and has "
    "been asked in Bullpen. Finish what you can alone."
)
STOPPED = "The user has stopped this conversation. Do not write to each other. Finish what you can alone."


def clock() -> tuple[int, int]:
    """The time of day, which somebody can set, and one that only runs on until the computer starts again."""
    boot = getattr(time, "CLOCK_BOOTTIME", None)
    mono = time.monotonic() if boot is None else time.clock_gettime(boot)
    return int(time.time() * 1000), int(mono * 1000)


def new_ledger(talks=()) -> dict:
    wall, mono = clock()
    return {"wall": wall, "mono": mono, "talks": list(talks)}


def length_ms(minutes: int) -> int:
    return minutes * 60_000


def advance(ledger: dict, minutes: int) -> dict:
    """The same ledger now. Of two clocks that disagree, the one that ends the hour sooner counts."""
    wall, mono = clock()
    walked, ran, limit = wall - ledger["wall"], mono - ledger["mono"], length_ms(minutes)
    if ran >= 0:
        spent, silent = max(walked, ran), max(0, min(walked, ran))
    elif walked >= 0:  # the computer was started again
        spent = silent = walked
    else:  # and its clock went back, so nobody knows how long it was off
        spent, silent = limit, 0
    talks = []
    for t in ledger["talks"]:
        used, quiet = t["used"] + spent, t["quiet"] + silent
        ends = t["used"] < limit <= used and t["quiet"] + min(silent, limit - t["used"]) < ACTIVE_MS
        t = t | {"used": used, "total": t["total"] + spent, "quiet": quiet, "wanted": t["wanted"] or ends}
        if quiet < (FORGET_MS if t["stopped"] or t["wanted"] else QUIET_MS):
            talks.append(t)
    return {"wall": wall, "mono": mono, "talks": talks}


def around(ledger: dict, people) -> list[dict]:
    return [t for t in ledger["talks"] if not set(people).isdisjoint(t["people"])]


def why_not(ledger: dict, people, minutes: int, row: int = 0) -> str:
    """Why these may not go on, or an empty text."""
    found = around(ledger, people)
    if any(t["stopped"] for t in found):
        return STOPPED
    if any(t["used"] >= length_ms(minutes) for t in found):
        return ENDED
    return IN_A_ROW if row > min((t["row_ok"] for t in found), default=LONGEST_ROW) else ""


def want(ledger: dict, people) -> dict:
    """Somebody tried to go on, so it is not quiet, and the user is asked."""
    tried = around(ledger, people)
    return ledger | {
        "talks": [t | {"quiet": 0, "wanted": not t["stopped"]} if t in tried else t for t in ledger["talks"]]
    }


def join(ledger: dict, people, row: int = 0) -> dict:
    """A message went between these."""
    new = {"ids": [f"t{secrets.token_hex(8)}"], "people": sorted(set(people)), "used": 0, "total": 0, "quiet": 0}
    new |= {"row": row, "row_ok": LONGEST_ROW, "oks": 0, "stopped": False, "wanted": False}
    found = around(ledger, people)
    if found:
        new["ids"], new["row_ok"] = [], max(t["row_ok"] for t in found)
    for t in found:
        new = _one(new, t)
    return ledger | {"talks": [*(t for t in ledger["talks"] if t not in found), new]}


def meet(mine: dict, theirs: list[dict], trusted: bool) -> dict:
    """Both pictures as one. Only one that is trusted may bring a decision of the user."""
    talks = list(mine["talks"])
    for their in theirs:
        found = around({"talks": talks}, their["people"])
        found += [t for t in talks if t not in found and not set(t["ids"]).isdisjoint(their["ids"])]
        for t in found:
            if not trusted and not set(t["ids"]).isdisjoint(their["ids"]):
                their = their | {"oks": min(their["oks"], t["oks"])}
            their = _one(t, their)
        talks = [*(t for t in talks if t not in found), their]
    return mine | {"talks": talks}


def _one(a: dict, b: dict) -> dict:
    ids = {
        "ids": [*a["ids"], *(i for i in b["ids"] if i not in a["ids"])],
        "people": sorted({*a["people"], *b["people"]}),
        "total": max(a["total"], b["total"]),
        "quiet": min(a["quiet"], b["quiet"]),
        "row": max(a["row"], b["row"]),
        "oks": max(a["oks"], b["oks"]),
    }
    for new, old in ((a, b), (b, a)):
        if new["oks"] > old["oks"] and set(old["ids"]) <= set(new["ids"]):
            return ids | {k: new[k] for k in ("used", "row_ok", "stopped", "wanted")}
    return ids | {
        "used": max(a["used"], b["used"]),
        "row_ok": min(a["row_ok"], b["row_ok"]),
        "stopped": a["stopped"] or b["stopped"],
        "wanted": a["wanted"] or b["wanted"],
    }


def decide(ledger: dict, id: str, more: bool) -> dict | None:
    """What the user pressed. None if there is no such conversation (any more)."""
    if not any(id in t["ids"] for t in ledger["talks"]):
        return None

    def decided(t: dict) -> dict:
        t = t | {"oks": t["oks"] + 1, "stopped": not more, "wanted": False}
        return t | {"used": 0, "quiet": 0, "row_ok": t["row"] + LONGEST_ROW} if more else t

    return ledger | {"talks": [decided(t) if id in t["ids"] else t for t in ledger["talks"]]}


def asks(t: dict, minutes: int) -> str:
    """Why the user should decide now: soon, over, row, or nothing."""
    limit = length_ms(minutes)
    if t["stopped"]:
        return ""
    if t["used"] >= limit:
        return "over" if t["wanted"] else ""
    if t["wanted"]:
        return "row"
    return "soon" if t["used"] >= limit * 5 // 6 and t["quiet"] < ACTIVE_MS else ""


def check_talks(talks) -> list[dict]:
    """Raises ValueError for anything that is not a list of conversations."""
    keys = {"ids", "people", "stopped", "wanted", *NUMBERS}
    if not isinstance(talks, list) or len(talks) > 2 * MOST_TALKS:
        raise ValueError("odd conversations")
    for t in talks:
        fits = isinstance(t, dict) and t.keys() == keys
        fits = fits and all(type(t[k]) is int and 0 <= t[k] < MOST_NUMBER for k in NUMBERS)
        fits = fits and all(type(t[k]) is bool for k in ("stopped", "wanted"))
        for k, form in (("ids", TALK_ID), ("people", PERSON)):
            fits = fits and isinstance(t[k], list) and 0 < len(t[k]) <= 1000
            fits = fits and all(isinstance(x, str) and form.fullmatch(x) for x in t[k])
        if not fits:
            raise ValueError("an odd conversation")
    return talks
