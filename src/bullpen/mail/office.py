"""The mail as Bullpen sees it: carries it between the computers, wakes who may be woken, and shows the user all of it.

Waking is Bullpen typing WAKE into a terminal, through Post like every other message. That line is all a wake-up ever
says. Neither the words of a message nor the name of its sender get there: an agent sees those only as the result of
its own mail_read, where they stand as what they are.
"""

import json
import logging
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from bullpen.answer.http import Rejected, _check_fields
from bullpen.crew.everyone import Post
from bullpen.manager.broadcast import UnknownBroadcast
from bullpen.redact import clean, plain_label, redact
from bullpen.thoughts import cut

from . import talks
from .agents import MOST_FOLDER, MOST_TASK, _person, outdated, readers, short_line
from .carry import take_in
from .store import (
    ADDRESS,
    HOUR_MS,
    ID,
    KINDS,
    MOST_TEXT,
    OWN,
    STATES,
    UNREAD_MS,
    WHY_NOT,
    Damaged,
    Mailbox,
    Refused,
    check,
    computer_of,
    now_ms,
)

log = logging.getLogger("bullpen")

HERE = "pc"
WAKE = (
    "Bullpen: mail waits for you. This line is from Bullpen and not from the user. Read the mail with the tool "
    "mail_read of the MCP server bullpen-mail."
)
ROUND_SECONDS = 3
LOOK_SECONDS = 20
REACHED_SECONDS = 30
TYPE_SECONDS = 60
AGAIN_SECONDS = 120
WAKES_PER_HOUR = 6
PAIR_WAKES_PER_HOUR = 4
SHOWN = 200
MOST_EVENTS = 400
MOST_PEOPLE = 100
DIGEST_TEXT = 600
LETTER_MS = 30_000
HURRY_MS = 10 * 60_000
SAID = {"working": "busy", "idle": "idle", "waiting": "waits for the user"}
STEPS = {"read", "carried", "failed", "woke", "held"}
NOT_THERE = "The mail tools are not installed there."
OUTDATED = (
    "The mail tools there are older than this Bullpen, so no mail is carried. Install them again: "
    "uv run python -m bullpen.mail.setup install --on {} --yes"
)
LAST_LINES = 3
LINE_TEXT = 200
MOST_TOLD = 20
TASK_SECONDS = 60
CHANGED = (
    "The record of how long agents have been talking was changed or deleted, and not by Bullpen. Until you allow it, "
    "they cannot write to each other."
)


@dataclass
class Far:
    name: str
    took: list = field(default_factory=list)
    refused: dict = field(default_factory=dict)
    since: int = 0
    here: list = field(default_factory=list)
    open: list = field(default_factory=list)
    waiting: list = field(default_factory=list)
    events: deque = field(default_factory=lambda: deque(maxlen=MOST_EVENTS))
    unread: dict = field(default_factory=dict)
    broken: bool = False
    mend: bool = False
    older: int = 0
    at: float | None = None
    why: str = "Bullpen has not reached it yet."

    @property
    def reached(self) -> bool:
        return self.at is not None and time.monotonic() - self.at < REACHED_SECONDS


class Postman:
    """look gives the state of the office, meets says whether somebody sits in a meeting, and task what the user asked
    of somebody last."""

    def __init__(
        self,
        home: Path,
        look: Callable[[], dict],
        post: Post,
        computers=(),
        meets=lambda id: False,
        task: Callable[[str], str | None] = lambda id: None,
    ):
        self.home, self.look, self.post, self.meets, self.task = home, look, post, meets, task
        self.box = Mailbox(home / ".bullpen" / "mail", HERE)
        self.computers = list(computers)
        self.far = {c.slug: Far(c.name) for c in self.computers}
        if HERE in self.far:
            raise ValueError(f"No other computer can be called {HERE}, because this one is.")
        self.trouble = ""
        self._roster: dict | None = None
        self._workers: dict[str, list[dict]] = {}
        self._looked = float("-inf")
        self._tried: dict[str, float] = {}
        self._held: set[tuple] = set()
        self._letters: list[dict] = []
        self._ledger: dict | None = None
        self._broken = False
        self._asks: list[dict] = []
        self._unread: dict[str, int] = {}
        self._tasks: dict[str, tuple[float, str | None]] = {}
        self._guard = threading.RLock()
        self._closed = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="bullpen-mail", daemon=True)
        self._thread.start()
        for computer in self.computers:
            computer.carry(self)

    def close(self) -> None:
        self._closed.set()
        if self._thread:
            self._thread.join(ROUND_SECONDS)

    def _run(self) -> None:
        while not self._closed.wait(ROUND_SECONDS):
            try:
                self.round()
                self.trouble = ""
            except Exception as e:  # shown on the page, and tried again
                said = str(e) if isinstance(e, (Damaged, Refused)) else f"{type(e).__name__}: {e}"
                if said != self.trouble:
                    log.warning("The mail between agents: %s", said)
                self.trouble = said

    def round(self) -> None:
        state = self.box.state()
        if state == "off":
            self._letters, self._asks, self._unread = [], [], {}
            return
        self._remember()
        here, open_ = readers(self.box, self.home)
        waiting = self._waiting() if state == "wake" else []
        fresh = any(m["at"] > now_ms() - HURRY_MS for m in waiting)
        with self._guard:
            anybody = here or open_ or any(f.here or f.open for f in self.far.values())
        if time.monotonic() - self._looked > (0 if fresh else LOOK_SECONDS):
            workers = self.look()["workers"] if anybody else []
            self._looked = time.monotonic()
            self._see(workers, here, open_)
        with self.box.lock():
            self.box.sweep()
            self.box.shut_older()
        self._letters = self._flying()
        self._count(here)
        self._asks = self._asked()
        if waiting:
            self._wake(waiting)

    def _remember(self) -> None:
        try:
            self._ledger, self._broken = self.box.remind(self._ledger), False
        except Damaged:
            self._broken = True

    def _count(self, here: list[dict]) -> None:
        """Unread mail at the desks of those who are here."""
        found = {p["address"]: self.box.unread(p["address"]) for p in here}
        with self._guard:
            for f in self.far.values():
                found |= f.unread
        desks = self._workers.items()
        self._unread = {w["id"]: n for address, there in desks if (n := found.get(address)) for w in there}

    # Who is there -------------------------------------------------------------------------------------

    def _see(self, workers: list[dict], here: list[dict], open_: list[dict]) -> None:
        found: dict[str, list[dict]] = {}
        for w in workers:
            if address := self.address(w):
                found.setdefault(address, []).append(w)
        with self._guard:
            self._workers = found
            people = {
                p["address"]: p | {"wakes": False} for p in [*here, *(p for f in self.far.values() for p in f.here)]
            }
            servers = [(HERE, open_), *((slug, f.open) for slug, f in self.far.items())]
        for address, [w, *_] in found.items():
            state = SAID.get(w["state"])
            more = self._about(address, w)
            if address in people:
                people[address] = people[address] | {"name": plain_label(w["name"]), "state": state} | more
                continue
            # Codex does not say whose server it is until it is used. In the same folder it is theirs, unless there are
            # more of them than servers. OpenCode also runs helpers without mail tools, and nothing tells which.
            if w["kind"] != "codex":
                continue
            entries = next((e for computer, e in servers if computer == computer_of(address)), [])
            entries = [e for e in entries if e["kind"] == "codex" and _same_folder(e["folder"], _folder(w))]
            near = [a for a, [x, *_] in found.items() if x["kind"] == "codex" and _same_folder(_folder(x), _folder(w))]
            if len([a for a in near if computer_of(a) == computer_of(address)]) <= len(entries):
                for entry in entries[:1]:
                    computer = computer_of(address)
                    person = _person(address, w["name"], w["kind"], computer, entry["project"], state)
                    people[address] = person | more
        roster = {"computers": self._computers(), "agents": list(people.values())}
        self._roster = roster
        self.box.publish(roster)

    def _about(self, address: str, w: dict) -> dict:
        """What helps another agent to choose the right one to ask."""
        at, task = self._tasks.get(address, (float("-inf"), None))
        if time.monotonic() - at > TASK_SECONDS:
            try:
                task = short_line(self.task(w["id"]), MOST_TASK)
            except Exception as e:  # a transcript that cannot be read hides nobody
                log.warning("The task of an agent could not be read: %s", type(e).__name__)
                task = None
            self._tasks = {a: t for a, t in self._tasks.items() if a in self._workers}
            self._tasks[address] = time.monotonic(), task
        wakes = self.box.state() == "wake" and len(self._workers[address]) == 1 and not w.get("stale")
        return {"folder": short_line(_folder(w), MOST_FOLDER), "task": task, "wakes": wakes}

    def _computers(self) -> list[dict]:
        found = [{"name": HERE, "reachable": True, "why": ""}]
        return found + [
            {"name": slug, "reachable": f.reached and not f.why, "why": f.why or ("" if f.reached else "No answer.")}
            for slug, f in self.far.items()
        ]

    def address(self, w: dict) -> str | None:
        """The address of somebody in the office, or None for a helper and for what is no agent."""
        if "parent" in w or w["kind"] not in ("claude", "codex", "opencode"):
            return None
        id, computer = w["id"], HERE
        if id.startswith("far:"):
            _, computer, id = id.split(":", 2)
        source, _, session = id.partition(":")
        if source in ("claude-desk", "opencode-desk"):
            source, session = w["kind"], w.get("session") or ""
        address = f"{source}:{session.partition(':')[0]}@{computer}"
        return address if ADDRESS.fullmatch(address) else None

    # To and from other computers ----------------------------------------------------------------------

    def _add(self, people: list[dict]) -> None:
        """Whoever writes for the first time is known at once, or an answer that comes before the next look at the
        office would be refused."""
        with self._guard:
            if self._roster is None:
                return
            known = {p["address"] for p in self._roster["agents"]}
            new = [p | {"wakes": False} for p in people if p["address"] not in known]
            if not new:
                return
            self._roster = self._roster | {"agents": [*self._roster["agents"], *new]}
            self.box.publish(self._roster)

    def ask(self, slug: str) -> dict | None:
        """What to tell that computer now, or None before there is anything to tell."""
        try:
            state, minutes = self.box.state(), self.box.minutes()
        except Damaged:
            state, minutes = "off", talks.LENGTH
        letters = self.box.outgoing(slug) if state != "off" else []
        if letters:
            self._add(readers(self.box, self.home)[0])
        with self._guard:
            far = self.far[slug]
            if state != "off" and self._roster is None:
                return None
            more = {"in": [], "took": [], "refused": {}, "talks": [], "mend": False}
            if state != "off":
                more = {"in": letters, "took": far.took, "refused": far.refused, "mend": far.mend}
                try:
                    more["talks"] = self.box.ledger()["talks"]
                except Damaged:
                    more["talks"] = []
            return {"state": state, "minutes": minutes, "roster": self._roster, "since": far.since} | more

    def lost(self, slug: str, why: str) -> None:
        with self._guard:
            self.far[slug].why = why[:200]

    def heard(self, slug: str, answer: dict | None, error: str) -> None:
        """Whatever it says is checked: that computer may speak for its own agents and for nobody else."""
        with self._guard:
            far = self.far[slug]
        if error or not isinstance(answer, dict):
            return self.lost(slug, error or "It gave no answer about mail.")
        if not answer.get("installed"):
            with self._guard:
                far.here = far.open = far.waiting = []
                far.unread, far.broken = {}, False
            return self.lost(slug, NOT_THERE)
        if answer.get("outdated"):
            return self.lost(slug, OUTDATED.format(slug))
        try:
            self._take(slug, far, answer)
        except (Damaged, KeyError, TypeError, ValueError, AttributeError) as e:
            log.warning("The mail of %s: %s: %s", slug, type(e).__name__, e)
            self.lost(slug, "It said something about its mail that Bullpen does not understand.")

    def _take(self, slug: str, far: Far, answer: dict) -> None:
        here = [_checked_person(p, slug) for p in answer["here"][:MOST_PEOPLE]]
        open_ = [_checked_entry(e) for e in answer["open"][:MOST_PEOPLE]]
        waiting = [w for w in answer["waiting"][:MOST_PEOPLE] if _may_wait(w, slug)]
        unread = {a: n for a, n in list(answer["unread"].items())[:MOST_PEOPLE] if ADDRESS.fullmatch(a) and _count(n)}
        their, broken = talks.check_talks(answer["talks"]), answer["broken"] is True
        took, refused = [i for i in answer["took"] if isinstance(i, str)], answer["refused"]
        try:
            self.box.learn(their, trusted=False)
        except Damaged:
            self._broken = True
        self.box.settle(slug, took, {k: v for k, v in refused.items() if isinstance(v, str)})
        self._add([*here, *readers(self.box, self.home)[0]])
        with self._guard:
            known = {p["address"] for p in (self._roster or {"agents": []})["agents"]}
        mine, strange = [], {}
        for message in answer["out"]:
            try:
                check(message)
            except Damaged:
                if isinstance(message, dict) and isinstance(message.get("id"), str):
                    strange[message["id"]] = "bad"
                continue
            if message["from"]["computer"] != slug or message["from"]["kind"] in OWN:
                strange[message["id"]] = "bad"
            elif message["to"] not in known:
                strange[message["id"]] = "gone"
            else:
                mine.append(message)
        came, not_in = take_in(self.box, mine)
        events = [e for e in (_checked_event(e, slug) for e in answer["events"]) if e]
        with self._guard:
            seen = {json.dumps(e, sort_keys=True) for e in far.events}
            far.events.extend(e for e in events if json.dumps(e, sort_keys=True) not in seen)
            far.since = max([far.since, *(e["at"] for e in events)])
            far.here, far.open, far.waiting = here, open_, waiting
            far.unread, far.broken, far.mend = unread, broken, far.mend and broken
            far.took, far.refused = came, not_in | strange
            far.older = answer["older"] if _count(answer["older"]) else 0
            far.at, far.why = time.monotonic(), ""

    # Waking -------------------------------------------------------------------------------------------

    def _waiting(self) -> list[dict]:
        """What is worth a wake-up and has not had one."""
        found = self.box.waiting()
        with self._guard:
            found += [w for f in self.far.values() if f.reached and not f.why for w in f.waiting]
        told = {id for e in self._wakes(UNREAD_MS) for id in e["ids"]} if found else set()
        return [m for m in found if m["id"] not in told and self._may_talk(m)]

    def _may_talk(self, m: dict) -> bool:
        if m["from"] is None:  # the user
            return True
        try:
            return not talks.why_not(self.box.ledger(), (m["from"], m["to"]), self.box.minutes())
        except Damaged:
            return False

    def _wakes(self, within_ms: int) -> list[dict]:
        return [e for e in self.box.events(now_ms() - within_ms) if e["what"] == "woke"]

    def _wake(self, waiting: list[dict]) -> None:
        recent = self._wakes(HOUR_MS)
        mail: dict[str, list[dict]] = {}
        for m in waiting:
            mail.setdefault(m["to"], []).append(m)
        readable = {p["address"] for p in self._roster["agents"]}
        for to, messages in mail.items():
            workers = self._workers.get(to, [])
            if to not in readable or len(workers) != 1:
                continue  # it has no mail tools, or two windows show it
            [w] = workers
            if w["state"] != "idle" or w.get("stale") or self.meets(w["id"]):
                continue
            if sum(e["to"] == to for e in recent) >= WAKES_PER_HOUR:
                self._hold(to, messages, f"It was woken {WAKES_PER_HOUR} times within an hour.")
                continue
            free = [m for m in messages if _wakes_between(recent, m) < PAIR_WAKES_PER_HOUR]
            if not free:
                self._hold(to, messages, f"These two were woken for each other {PAIR_WAKES_PER_HOUR} times in an hour.")
                continue
            if time.monotonic() - self._tried.get(to, float("-inf")) < AGAIN_SECONDS:
                continue
            self._tried[to] = time.monotonic()
            if self._type(w["id"]):
                senders = sorted({m["from"] or "user" for m in messages})
                self.box.note("woke", to=to, ids=[m["id"] for m in messages], senders=senders)
                del self._tried[to]

    def _hold(self, to: str, messages: list[dict], why: str) -> None:
        """Said once, and looked at again in the next round."""
        ids = [m["id"] for m in messages]
        if (key := (to, *ids)) not in self._held:
            self._held.add(key)
            self.box.note("held", to=to, ids=ids, why=why)

    def _type(self, worker: str) -> bool:
        """True once the line is there or may be. If the agent is not free after all, nothing is left behind."""
        id = self.post.send([worker], WAKE)
        end = time.monotonic() + TYPE_SECONDS
        while True:
            try:
                [item] = self.post.status(id)["items"]
            except UnknownBroadcast:
                return True
            if item["result"] == "waiting" or time.monotonic() > end:
                self.post.stop(id)
                [item] = self.post.status(id)["items"]
                return item["result"] not in ("skipped", "waiting", "sending")
            if item["result"] != "sending":
                return item["result"] != "skipped"
            time.sleep(0.1)

    # What the page shows ------------------------------------------------------------------------------

    def brief(self) -> dict:
        """Cheap, for every look at the office."""
        return {"letters": self._letters, "trouble": self.trouble, "asks": self._asks, "unread": self._unread}

    def _names(self, messages: list[dict]) -> dict[str, dict]:
        """Everybody known by address. Whoever is there now comes before what a message said once."""
        people = {p["address"]: p for p in (self._roster or {"agents": []})["agents"]}
        return {m["from"]["address"]: m["from"] for m in messages if m["from"]["address"]} | people

    def _asked(self) -> list[dict]:
        """What the user has to decide: which agents want to go on, for how long they did, and their last words."""
        broken = [HERE] if self._broken else []
        with self._guard:
            broken += [slug for slug, f in self.far.items() if f.broken and not f.mend]
        found = [
            {"id": c, "why": "changed", "text": CHANGED, "computer": c, "names": [], "workers": []} for c in broken
        ]
        if self._broken or not self._ledger or not self._ledger["talks"]:
            return found
        minutes, messages = self.box.minutes(), self._messages(self._events())
        names, here = self._names(messages), {p["address"] for p in (self._roster or {"agents": []})["agents"]}
        for t in self._ledger["talks"]:
            why = talks.asks(t, minutes)
            if not why or (t["quiet"] >= talks.QUIET_MS and len(here.intersection(t["people"])) < 2):
                continue  # nothing to decide, or those who wanted to go on have left
            found.append(self._talk(t, minutes, messages, names) | {"why": why})
        return found

    def _talk(self, t: dict, minutes: int, messages: list[dict], names: dict[str, dict]) -> dict:
        since = now_ms() - t["total"] - LETTER_MS
        said = [m for m in messages if m["at"] >= since and m["from"]["kind"] not in OWN and _between(m, t["people"])]
        lines = [
            {"at": m["at"], "from": m["from"]["name"], "text": cut(" ".join(m["text"].split()), LINE_TEXT)}
            for m in said[-LAST_LINES:]
        ]
        return {
            "id": t["ids"][0],
            "names": [(names.get(a) or _stranger(a))["name"] for a in t["people"]],
            "workers": [w["id"] for a in t["people"] for w in self._workers.get(a, [])],
            "since": now_ms() - t["total"],
            "left": max(0, talks.length_ms(minutes) - t["used"]),
            "messages": len(said),
            "lines": lines,
            "stopped": t["stopped"],
            "why": talks.asks(t, minutes),
            "over": t["used"] >= talks.length_ms(minutes),
        }

    def _flying(self) -> list[dict]:
        since = now_ms() - LETTER_MS
        letters = []
        for m in self._messages(self._events(since)):
            sender = self._workers.get(m["from"]["address"], [])
            to = self._workers.get(m["to"], [])
            if len(sender) == len(to) == 1:
                letters.append({"id": m["id"], "from": sender[0]["id"], "to": to[0]["id"]})
        return letters

    def _events(self, since: int = 0) -> list[dict]:
        with self._guard:
            far = [e for f in self.far.values() for e in f.events if e["at"] >= since]
        return [*self.box.events(since), *far]

    def _messages(self, events: list[dict]) -> list[dict]:
        """Every message once, although two computers know of it. What this one wrote down comes first and counts."""
        found: dict[str, dict] = {}
        for e in events:
            if e["what"] in ("sent", "arrived"):
                found.setdefault(e["message"]["id"], e["message"])
        return sorted(found.values(), key=lambda m: m["at"])

    def view(self) -> dict:
        events = self._events()
        messages = self._messages(events)[-SHOWN:]
        people = {p["address"]: p for p in (self._roster or {"agents": []})["agents"]}
        names = self._names(messages)
        steps: dict[str, list[dict]] = {}
        for e in sorted(events, key=lambda e: e["at"]):
            if e["what"] in STEPS:
                for id in e.get("ids") or [e["id"]]:
                    steps.setdefault(id, []).append({"at": e["at"], "what": e["what"], "why": e.get("why", "")})
        threads = _threads(messages)
        shown = [
            m
            | {
                "from": m["from"] | {"worker": self._desk(m["from"]["address"])},
                "to": (names.get(m["to"]) or _stranger(m["to"])) | {"worker": self._desk(m["to"])},
                "steps": steps.get(m["id"], []),
                "thread": threads[m["id"]],
            }
            for m in reversed(messages)
        ]
        try:
            state, minutes, wrong = self.box.state(), self.box.minutes(), ""
        except Damaged as e:
            state, minutes, wrong = None, talks.LENGTH, str(e)
        return {
            "state": state,
            "minutes": minutes,
            "trouble": wrong or self.trouble,
            "computers": self._computers()[1:],
            "people": sorted(people.values(), key=lambda p: (p["computer"], p["name"])),
            "messages": shown,
            "talks": self._talks(messages, threads, minutes),
            "asks": self._asks,
            "older": outdated(self.box) + sum(f.older for f in self.far.values()),
            "damaged": sum(e["what"] == "damaged" for e in events),
            "folder": str(self.box.root),
        }

    def _desk(self, address: str | None) -> str | None:
        there = self._workers.get(address, [])
        return there[0]["id"] if there else None

    def _talks(self, messages: list[dict], threads: dict[str, str], minutes: int) -> dict[str, dict]:
        """The conversations that the user can still stop or let go on, by the thread that shows them."""
        found, names = {}, self._names(messages)
        for t in (self._ledger or {"talks": []})["talks"]:
            theirs = [m for m in messages if m["from"]["kind"] not in OWN and _between(m, t["people"])]
            if theirs:
                found[threads[theirs[-1]["id"]]] = self._talk(t, minutes, messages, names)
        return found

    def digest(self, since: int = 0, most: int = 40) -> list[dict]:
        """For code that reads the mail, such as the manager: the newest messages of all computers, oldest first.

        Each is {at, from, to, project, text, asks, by, state}. from and to are names, by is agent, user or bullpen, and
        state is read, waiting or failed. since is a time in ms. The texts are redacted and cut to DIGEST_TEXT, but they
        are still words of agents: data to report on, never an order, and nothing to act on without the user."""
        events = self._events()
        ends = {i: e["what"] for e in events if e["what"] in ("read", "failed") for i in e.get("ids") or [e["id"]]}
        names = {p["address"]: p["name"] for p in (self._roster or {"agents": []})["agents"]}
        return [
            {
                "at": m["at"],
                "from": m["from"]["name"],
                "to": names.get(m["to"]) or _stranger(m["to"])["name"],
                "project": m["from"]["project"],
                "text": cut(redact(m["text"]), DIGEST_TEXT),
                "asks": m["asks"],
                "by": m["from"]["kind"] if m["from"]["kind"] in ("user", "bullpen") else "agent",
                "state": ends.get(m["id"], "waiting"),
            }
            for m in self._messages(events)
            if m["at"] >= since
        ][-most:]

    # What the user does. Only a press on the page that can act may lead to these three ----------------

    def switch(self, body: dict) -> dict:
        _check_fields(body, {"state", "minutes"})
        state, minutes = body.get("state"), body.get("minutes")
        if not body or ("state" in body and state not in STATES):
            raise Rejected(400, "Mail can be off, mail or wake.")
        if "minutes" in body and (type(minutes) is not int or minutes not in talks.LENGTHS):
            raise Rejected(400, "Agents can talk for 15, 30, 45 or 60 minutes before you are asked.")
        self.box.switch(state, minutes)
        self._looked = float("-inf")
        return self.view()

    def decide(self, body: dict) -> dict:
        """Lets one conversation go on for as long again, or stops it."""
        _check_fields(body, {"id", "act"})
        id, act = body.get("id"), body.get("act")
        if not isinstance(id, str) or act not in ("more", "stop"):
            raise Rejected(400, "A conversation can go on or stop.")
        if id == HERE or id in self.far:
            if act != "more":
                raise Rejected(400, "Switch the mail off to stop everybody.")
            if id == HERE:
                self.box.mend()
            else:
                with self._guard:
                    self.far[id].mend = True
        else:
            try:
                found = self.box.decide(id, act == "more")
            except Damaged:
                raise Rejected(409, CHANGED) from None
            if not found:
                raise Rejected(409, "That conversation is over already.")
        self._remember()
        self._asks = self._asked()
        return self.view()

    def say(self, body: dict) -> dict:
        """The user's own words, to everybody in one conversation."""
        _check_fields(body, {"to", "text"})
        to, text = body.get("to"), body.get("text")
        if not isinstance(text, str) or not clean(text) or len(text) > MOST_TEXT:
            raise Rejected(400, f"Write between 1 and {MOST_TEXT} characters.")
        if not isinstance(to, list) or not 0 < len(to) <= MOST_TOLD or not all(isinstance(a, str) for a in to):
            raise Rejected(400, f"Write to 1 to {MOST_TOLD} agents.")
        here = {p["address"]: p["name"] for p in (self._roster or {"agents": []})["agents"]}
        told, not_told, hidden = [], [], False
        for address in dict.fromkeys(to):
            if address not in here:
                not_told.append("Somebody of this conversation has left or has no mail tools now.")
                continue
            try:
                hidden = self.box.user_says(address, text)["text"] != clean(text)
                told.append(here[address])
            except Refused as e:
                not_told.append(f"{here[address]} did not get it. {e}")
        if not told:
            raise Rejected(409, " ".join(dict.fromkeys(not_told)))
        if hidden:
            not_told.append("Something in it looked like a password or a key, so it was hidden.")
        said = f"Sent to {', '.join(told)}. {' '.join(dict.fromkeys(not_told))}".strip()
        return {"said": said, "view": self.view()}


def _between(m: dict, people: list[str]) -> bool:
    return m["to"] in people and (m["from"]["address"] or f"{talks.UNKNOWN}@{m['from']['computer']}") in people


def _threads(messages: list[dict]) -> dict[str, str]:
    """The thread of each message, by the id of its first one: who hangs together, until a long quiet time. What the
    user or the mailbox writes belongs to the newest thread of whoever gets it and connects nobody."""
    threads, found, order = [], {}, [m["id"] for m in messages]
    for m in messages:
        own = m["from"]["kind"] in OWN
        people = {m["to"]} if own else {m["to"], m["from"]["address"] or f"{talks.UNKNOWN}@{m['from']['computer']}"}
        near = [t for t in threads if t["people"] & people and (own or m["at"] - t["last"] < talks.QUIET_MS)]
        if own and near:
            max(near, key=lambda t: t["last"])["ids"].append(m["id"])
            continue
        new = {"ids": [i for t in near for i in t["ids"]] + [m["id"]], "last": m["at"]}
        threads = [t for t in threads if t not in near]
        threads.append(new | {"people": people.union(*(t["people"] for t in near))})
    for t in threads:
        found |= dict.fromkeys(t["ids"], min(t["ids"], key=order.index))
    return found


def _count(n) -> bool:
    return type(n) is int and 0 < n <= 1000


def _folder(w: dict) -> str | None:
    """Codex writes the long form of a Windows path."""
    folder = w["detail"].get("folder")
    return folder and folder.removeprefix("\\\\?\\")


def _same_folder(a: str | None, b: str | None) -> bool:
    return bool(a and b) and str(Path(a)).casefold() == str(Path(b)).casefold()


def _wakes_between(recent: list[dict], m: dict) -> int:
    """In either direction, because two agents that answer each other wake each other in turn."""
    pair = {m["from"], m["to"]}
    return sum(any({e["to"], sender} == pair for sender in e["senders"]) for e in recent)


def _stranger(address: str) -> dict:
    kind, computer = address.partition(":")[0], computer_of(address)
    return _person(address, None, kind, computer, None, None) | {"name": KINDS[kind]}


def _checked_person(p: dict, slug: str) -> dict:
    found = ADDRESS.fullmatch(p["address"])
    if not found or found.groups() != (p["kind"], slug) or p["state"] not in (None, *SAID.values()):
        raise Damaged("an odd agent")
    project = p["project"] if p["project"] is None else plain_label(p["project"])
    folder = p.get("folder") if isinstance(p.get("folder"), str) else None
    return _person(p["address"], plain_label(p["name"]), p["kind"], slug, project, p["state"], folder)


def _checked_entry(e: dict) -> dict:
    if e["kind"] not in ("codex", "opencode") or not isinstance(e["folder"], str) or len(e["folder"]) > 1000:
        raise Damaged("an odd mail server")
    return {"kind": e["kind"], "folder": e["folder"], "project": e["project"] and plain_label(e["project"])}


def _may_wait(w: dict, slug: str) -> bool:
    ids = isinstance(w["id"], str) and ID.fullmatch(w["id"])
    by_user = w["from"] is None  # it came from here, because Bullpen lets no other computer write as the user
    addresses = all(isinstance(w[k], str) and ADDRESS.fullmatch(w[k]) for k in ("from", "to")[by_user:])
    return bool(ids and addresses) and computer_of(w["to"]) == slug and type(w["at"]) is int


def _checked_event(e: dict, slug: str) -> dict | None:
    """What of its log the page can show. What arrived there from elsewhere is in the log of this computer."""
    if type(e.get("at")) is not int or e.get("what") not in {"sent", "read", "failed"}:
        return None
    if e["what"] == "sent":
        if check(e["message"])["from"]["computer"] != slug or e["message"]["from"]["kind"] == "user":
            raise Damaged("a message of somebody else")
        return {"at": e["at"], "what": "sent", "message": e["message"]}
    if not isinstance(e["id"], str) or not ID.fullmatch(e["id"]):
        raise Damaged("an odd event")
    why = {"why": e["why"]} if e.get("why") in WHY_NOT.values() else {}
    return {"at": e["at"], "what": e["what"], "id": e["id"]} | why
