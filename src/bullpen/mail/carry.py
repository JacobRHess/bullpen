"""The other end of what Bullpen carries: one exchange with the mailbox of a computer that Bullpen reaches over SSH.

Nothing is lost if the connection breaks in between: each side keeps a message until the other says that it has it, and
a message that comes twice counts once.
"""

from pathlib import Path

from .agents import outdated, readers
from .store import EVENTS_AT_ONCE, WHY_NOT, Damaged, Mailbox


def exchange(box: Mailbox, home: Path, ask: dict) -> dict:
    """ask: state and minutes (the switch), roster, talks (the record of the conversations) and mend (the user allows
    to begin it anew), in (messages for here), took and refused (what became of out), since (of the log)."""
    box.switch(ask["state"], ask["minutes"])
    if ask["state"] == "off":
        nothing = {"took": [], "refused": {}, "out": [], "here": [], "open": [], "waiting": [], "events": []}
        return nothing | {"unread": {}, "talks": [], "broken": False, "older": 0}
    if ask["mend"]:
        box.mend()
    try:
        box.learn(ask["talks"], trusted=True)
        broken = False
    except Damaged:
        broken = True
    box.publish(ask["roster"])
    box.settle("pc", ask["took"], ask["refused"])
    with box.lock():
        box.sweep()
        box.shut_older()
    took, refused = take_in(box, ask["in"])
    here, open_ = readers(box, home)
    events = [e for e in box.events(ask["since"]) if e["what"] != "switch"][-EVENTS_AT_ONCE:]
    return {
        "took": took,
        "refused": refused,
        "out": box.outgoing("pc"),
        "here": here,
        "open": open_,
        "waiting": box.waiting(),
        "events": events,
        "unread": {p["address"]: n for p in here if (n := box.unread(p["address"]))},
        "talks": [] if broken else box.ledger()["talks"],
        "broken": broken,
        "older": outdated(box),
    }


def take_in(box: Mailbox, messages: list) -> tuple[list[str], dict[str, str]]:
    """Which ones are in, and why the others are not. One without a usable id cannot even be refused."""
    took, refused = [], {}
    for message in messages:
        try:
            why = box.arrive(message)
        except Damaged:
            why = "bad"
        id = message.get("id") if isinstance(message, dict) else None
        if not isinstance(id, str):
            continue
        if why:
            refused[id] = why if why in WHY_NOT else "bad"
        else:
            took.append(id)
    return took, refused
