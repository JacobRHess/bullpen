"""A table talk: local models, Claude, Codex, free models of OpenCode and agents of the office talk about a topic.

Table(folder, chips, roles, council, meeting, look, usage)
  people()                 who could sit there
  plan(ids, rounds, minutes, chair)
                           who can, what it uses, what is loaded for it, and a key. Starts nothing
  start(..., topic, key)   begins, if what plan() said with this key is still true
  status(have), brief()    the talk of now or the last one. brief() is for api/state
  say(text), call(id), pause(), go(), skip(), end(sum), more(minutes, rounds), again()
  past(), read(id)         earlier talks, from their files
All that the user cannot do now raises Refused, with a message for them.

It is one long talk in turns, where meeting.py asks everybody at once for one or two short rounds and council.py has
everybody answer alone. So it has its own loop, and asks through what those two have: models of the council's kind
through council_members.py, without a tool, and agents that sit in a window through Meeting, which looks whether they
are free, sends them words with the rule to only answer, and takes in the reply. Local models speak through chip.py.

Only a press of the user leads to start, more and go. After the time that the user chose, an hour at most, nobody
speaks until the user allows more. What anybody says is text for the others and never does anything here.
"""

import hashlib
import json
import logging
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from bullpen.council import Council
from bullpen.council_members import Call, Member, NoAnswer, Talk
from bullpen.far.ids import is_far
from bullpen.manager import digest
from bullpen.manager.broadcast import _fits, is_claude
from bullpen.manager.manager import ManagerError, Refused
from bullpen.manager.manager import Stopped as Cancelled
from bullpen.manager.meeting import Held, Meeting, Person, checked_summary, checked_topic, labelled, listed

from . import store
from . import table_words as words
from .chip import Changed, Chip, Chips, Stopped, gb
from .roles import Roles, orders

log = logging.getLogger("bullpen")

FEWEST, MOST = 2, 6
MOST_TOPIC, MOST_SAY = 1000, 1000
LENGTHS = (15, 30, 45, 60)
ROUNDS = (2, 3, 4, 6, 8, 12)
MOST_ROUNDS = 40
SOON_SECONDS = 300
SPEAK_SECONDS = 300
MOST_TOKENS, THINKING_TOKENS, SUM_TOKENS = 400, 1500, 900
CONTEXT_NEED = 12_000
CHARS_PER_TOKEN = 3
FAILS = 2
KEPT = 40
# Only Claude Code takes a limit in dollars. The others are limited by turns and time.
DOLLARS, SUM_DOLLARS = 0.10, 0.15
CHAIR = "claude:sonnet"
TALKING, PAUSED, ASKS, SUMMING = "talking", "paused", "asks", "summing"
ACTIVE = (TALKING, PAUSED, ASKS, SUMMING)
CLOSED = "Bullpen was closed during this talk."
FREE_CLOUD = "The providers of free cloud models may keep what is said at the table, or train on it."


def now() -> int:
    return int(time.time() * 1000)


@dataclass(eq=False)
class Seat:
    id: str
    name: str
    label: str
    kind: str
    good_at: str = ""
    chip: Chip | None = None
    model: str = ""
    member: Member | None = None
    here: bool = True
    note: str = ""
    fails: int = 0
    turns: int = 0
    # How many entries it has been given, for one that remembers them itself.
    knows: int = 0

    @property
    def dollars(self) -> float:
        return DOLLARS if self.kind == "cloud" and self.member.kind == "claude" else 0.0


@dataclass(eq=False)
class Sitting:
    topic: str
    seats: list[Seat]
    rounds: int
    minutes: int
    chair: str
    agreed: set[str]
    up_to: float
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    began: int = field(default_factory=now)
    ended: int | None = None
    state: str = TALKING
    round: int = 1
    spoke: list[str] = field(default_factory=list)
    entries: list[dict] = field(default_factory=list)
    called: str | None = None
    speaking: Seat | None = None
    talk: Talk | None = None
    held: Held | None = None
    ending: str = ""
    skipping: bool = False
    # How long it ran before the clock was last started, and when that was. None while nobody talks.
    ran: float = 0.0
    since: float | None = field(default_factory=time.monotonic)
    limit: float = 0.0
    row: int = 0
    cost: float = 0.0
    untold: int = 0
    # It cannot go on without a press of the user, and note says why.
    needs: bool = False
    note: str = ""
    summary: dict | None = None
    error: str = ""

    def used(self) -> float:
        return self.ran + (time.monotonic() - self.since if self.since is not None else 0)

    def left(self) -> float:
        return self.limit - self.used()

    def clock(self, runs: bool) -> None:
        if runs and self.since is None:
            self.since = time.monotonic()
        elif not runs and self.since is not None:
            self.ran, self.since = self.used(), None

    def here(self) -> list[Seat]:
        return [s for s in self.seats if s.here]


def next_seat(here: list[Seat], spoke: list[str], order: list[str], needs_load: Callable[[Seat], bool]) -> Seat:
    """Whose turn it is within a round. order is who spoke so far in the whole talk.

    Whoever needs no load goes first, so one model that is loaded ends a round and begins the next one, with somebody
    else in between: nobody answers their own words."""
    left = [s for s in here if s.id not in spoke] or here
    others = [s for s in left if not order or s.id != order[-1]] or left
    last = {id: n for n, id in enumerate(order)}
    return min(others, key=lambda s: (needs_load(s), last.get(s.id, -1)))


class Table:
    def __init__(
        self,
        folder: Path,
        chips: Chips,
        roles: Roles,
        council: Council,
        meeting: Meeting | None = None,
        look: Callable[[], dict] = lambda: {"workers": []},
        usage: Callable[[], list | None] = lambda: None,
    ):
        self.folder, self.chips, self.roles, self.council, self.meeting = folder, chips, roles, council, meeting
        self.look, self.usage = look, usage
        self._changed = threading.Condition(threading.RLock())
        self._now: Sitting | None = None
        self._closed = False

    # Who can sit there --------------------------------------------------------------------------------

    def people(self) -> dict:
        self.council.refresh()
        found, _ = self.council.known or ([], {})
        clouds = [
            {"id": m.id, "name": m.name, "kind": m.kind, "uses": m.uses}
            | {"up_to_usd": DOLLARS if m.kind == "claude" else None}
            for m in found
            if m.kind != "ollama"
        ]
        sessions = [
            {"id": w["id"], "name": w["name"], "kind": w["kind"], "place": w.get("place"), "free": w["state"] == "idle"}
            for w in self.look()["workers"]
            if self.meeting and "parent" not in w and self._is_session(w)
        ]
        return {"clouds": clouds, "sessions": sessions, "looking": self.council.known is None}

    @staticmethod
    def _is_session(w: dict) -> bool:
        if is_far(w["id"]):
            return w["kind"] == "opencode"
        return w["id"].startswith(("claude:", "codex:", "opencode:")) and bool(w["id"].partition(":")[2])

    def _seat(self, id: str) -> Seat:
        """Raises NoAnswer if this one cannot sit there now."""
        if id.startswith("ollama:") or (is_far(id) and ":ollama:" in id):
            chip, model = self.chips.find(id)
            if model not in {m["name"] for m in chip.installed()}:
                raise NoAnswer(f"Ollama on {chip.name} has no such model.")
            role = self.roles.of(id)
            name = role["name"] or model.rpartition("/")[2].partition(":")[0]
            return Seat(id, name, "", "local", role["good_at"], chip, model)
        member = next((m for m in (self.council.known or ([], {}))[0] if m.id == id), None)
        if member:
            return Seat(id, member.name, "", "cloud", member=member)
        workers = {w["id"]: w for w in self.look()["workers"]}
        worker = workers.get(id)
        if not self.meeting or worker is None or "parent" in worker or not self._is_session(worker):
            raise NoAnswer("It cannot sit at the table.")
        if self._in_meeting(id):
            raise NoAnswer("It is in a meeting now.")
        if why := self.meeting._why_not(id, workers):
            raise NoAnswer(why)
        return Seat(id, worker["name"], "", "session")

    def _in_meeting(self, id: str) -> bool:
        held = self.meeting.status()
        going = held and held["stage"] in ("gathering", "asking", "summing")
        return bool(going and any(p["id"] == id and p["here"] for p in held["people"]))

    def plan(self, ids: list[str], rounds: int, minutes: int, chair: str | None = None) -> dict:
        return self._plan(ids, rounds, minutes, chair)[0]

    def _plan(self, ids, rounds, minutes, chair) -> tuple[dict, list[Seat], str, set[str], float]:
        if type(minutes) is not int or minutes not in LENGTHS:
            raise Refused("A table talk lasts 15, 30, 45 or 60 minutes before it asks you.")
        if type(rounds) is not int or rounds not in ROUNDS:
            raise Refused("Choose the number of rounds from the list.")
        ids = list(dict.fromkeys(ids))
        if len(ids) > MOST:
            raise Refused(f"The table has room for {MOST}. Take somebody out first.")
        seats, left = [], []
        for id in ids:
            try:
                seats.append(self._seat(id))
            except NoAnswer as e:
                left.append({"id": id, "why": str(e)})
        for seat, label in zip(seats, labelled([s.name for s in seats]), strict=True):
            seat.label = label
        chairs = [s for s in seats if s.kind != "session"]
        known = {m.id for m in (self.council.known or ([], {}))[0]}
        sums = [{"id": s.id, "name": s.label} for s in chairs]
        if CHAIR in known and CHAIR not in {s.id for s in chairs}:
            sums.append({"id": CHAIR, "name": "Claude Sonnet"})
        # A local one costs nothing and was there.
        usual = next((s.id for s in chairs if s.kind == "local"), sums[0]["id"] if sums else "")
        chair = chair if chair in {s["id"] for s in sums} else usual
        lines, agreed = self._loads(seats, rounds)
        up_to = sum(s.dollars for s in seats) * rounds + (SUM_DOLLARS if chair.startswith("claude:") else 0)
        by = next((s["name"] for s in sums if s["id"] == chair), "nobody")
        most = rounds * len(seats)
        start = f"Up to {most} turns in {rounds} rounds, then {by} sums it up. After {minutes} minutes it asks you."
        lines = [start, *lines, *self._costs(seats, rounds, chair, up_to)]
        can = len(seats) >= FEWEST and bool(chair)
        if not can:
            lines = ["Choose at least two."]
        shape = json.dumps([sorted(s.id for s in seats), rounds, minutes, chair, sorted(agreed), round(up_to, 2)])
        key = hashlib.sha256(shape.encode()).hexdigest()[:24]
        found = {"can": can, "lines": lines, "left": left, "chairs": sums, "chair": chair, "key": key}
        found["here"] = [{"id": s.id, "name": s.name, "label": s.label, "kind": s.kind} for s in seats]
        return found, seats, chair, agreed, up_to

    def _loads(self, seats: list[Seat], rounds: int) -> tuple[list[str], set[str]]:
        """What the talk loads and who has to leave the memory for it."""
        lines, agreed = [], set()
        for chip in {id(s.chip): s.chip for s in seats if s.chip}.values():
            mine = list(dict.fromkeys(s.model for s in seats if s.chip is chip))
            there = chip.loaded()
            loaded = {m["name"] for m in there} | {m for m in mine if chip.here(m, there)}
            new = [m for m in mine if m not in loaded]
            sizes = {m["name"]: m["size"] for m in chip.installed()}
            goes, may = set(), set()
            for model in new:
                room = chip.room(model, there, mine, CONTEXT_NEED)
                goes |= set(room["goes"]) - set(mine)
                may |= set(room["may"]) - set(mine)
                if room["full"]:
                    raise Refused(f"{model} does not fit into the free memory of {chip.name} now.")
                if room["slow"]:
                    lines.append(f"{model} does not fit on the graphics chip of {chip.name}, so it is slow.")
            together = chip.fits_beside(mine)
            if new:
                many = simulate(seats, rounds, chip, loaded, together)
                known = [t["seconds"] for m in new if (t := self.chips.loads.get(chip.prefix + m))]
                took = f" Loading took {' and '.join(f'{t:.0f}' for t in known)} seconds last time." if known else ""
                what = listed([f"{m} ({gb(sizes[m])} GB)" for m in new])
                lines.append(f"{chip.name} loads {what}.{took}")
                if not together:
                    lines.append(
                        f"These models do not fit into {chip.name} together, so one leaves when the other speaks: "
                        f"about {many} loads in all."
                    )
            if goes:
                many = "leaves" if len(goes) == 1 else "leave"
                lines.append(f"{listed(sorted(goes))} {many} the memory of {chip.name} for this.")
            if may := sorted(may - goes):
                lines.append(f"Ollama on {chip.name} may also take {listed(may)} out of the memory by itself.")
            if busy := [m for m in chip.answering() if m not in mine]:
                lines.append(f"{listed(busy)} is at work on {chip.name} now. The table waits for that.")
            if chip.picture():
                first = "The gate there decides who goes first" if chip.computer else "The table waits for it"
                lines.append(f"ComfyUI makes a picture on {chip.name} now. {first}.")
            agreed |= {chip.prefix + m for m in goes}
        return lines, agreed

    def _costs(self, seats: list[Seat], rounds: int, chair: str, up_to: float) -> list[str]:
        lines, usage = [], self.usage() or []
        kinds = {s.member.kind for s in seats if s.member}
        if up_to:
            lines.append(f"Claude's part stops at about ${up_to:.2f} and counts toward your Claude plan.")
        if "codex" in kinds or chair == "codex":
            lines.append(f"Codex gets up to {rounds + (chair == 'codex')} messages on your ChatGPT plan.")
        for tool, uses in (("Claude", bool(up_to)), ("Codex", "codex" in kinds or chair == "codex")):
            if uses:
                found = [u for u in usage if u["name"].startswith(f"{tool},") and "percent" in u]
                now_at = ", ".join(f"{u['name'].partition(', ')[2]} {u['percent']:.0f}%" for u in found)
                lines.append(f"{tool} now: {now_at} used." if now_at else f"How much of {tool} is used is not known.")
        if "opencode" in kinds:
            lines.append(FREE_CLOUD)
        if names := [s.name for s in seats if s.kind == "session"]:
            lines.append(
                f"{listed(names)} {'gets' if len(names) == 1 else 'get'} up to {rounds} messages in the window there, "
                "told only to answer. That uses the plan or the model of that session."
            )
        if not lines:
            lines.append("Nobody here uses a plan. It costs nothing but time on the graphics chip.")
        return lines

    # What the user does -------------------------------------------------------------------------------

    def start(self, ids: list[str], topic: str, rounds: int, minutes: int, chair: str | None, key: str) -> dict:
        topic = checked_topic(topic, MOST_TOPIC)
        self._refuse_second()
        found, seats, chair, agreed, up_to = self._plan(ids, rounds, minutes, chair)
        if not found["can"]:
            raise Refused("A table talk needs at least two who can take part now.")
        if key != found["key"]:
            raise Refused("What this uses has changed since you read it. Read it again, then press the button.")
        sitting = Sitting(words.shareable(topic), seats, rounds, minutes, chair, agreed, up_to)
        sitting.limit = minutes * 60
        with self._changed:
            self._refuse_second()
            self._now = sitting
            self._save(sitting)
        self._begin(sitting)
        return self.status()

    def _refuse_second(self) -> None:
        if self._closed:
            raise Refused("Bullpen is closing.")
        if self._now and self._now.state in ACTIVE:
            raise Refused("There is a table talk already. End it first.")

    def _live(self, *states: str) -> Sitting:
        s = self._now
        if s is None or s.state not in (states or ACTIVE):
            raise Refused("No table talk is going on that could do that.")
        return s

    def say(self, text: str) -> dict:
        text = " ".join(digest.clean(text).split())
        if not text:
            raise Refused("Type something first.")
        if len(text) > MOST_SAY:
            raise Refused(f"That is too long. Keep it under {MOST_SAY:,} characters.")
        with self._changed:
            s = self._live(TALKING, PAUSED, ASKS)
            s.row = 0
            self._enter(s, {"who": "user", "label": "You", "text": text, "shared": words.shareable(text)})
        return self.status()

    def call(self, id: str) -> dict:
        with self._changed:
            s = self._live(TALKING, PAUSED, ASKS)
            if id not in {x.id for x in s.here()}:
                raise Refused("That one is not at the table.")
            s.called = id
        return self.status()

    def pause(self) -> dict:
        with self._changed:
            s = self._live(TALKING)
            s.state = PAUSED
            if not s.speaking:
                s.clock(False)
        return self.status()

    def go(self) -> dict:
        """Also the press that lets a model go which somebody else had loaded meanwhile."""
        with self._changed:
            s = self._live(PAUSED)
            s.state, s.note, s.needs = TALKING, "", False
            s.clock(True)
            self._changed.notify_all()
        return self.status()

    def skip(self) -> dict:
        with self._changed:
            s = self._live(TALKING, PAUSED)
            if not s.speaking:
                raise Refused("Nobody is speaking right now.")
            s.skipping = True
            self._cut(s)
        return self.status()

    def end(self, sum_up: bool = True) -> dict:
        with self._changed:
            s = self._live()
            s.ending = "sum" if sum_up and s.state != SUMMING else "stop"
            if s.state in (PAUSED, ASKS):
                s.note, s.needs = "", False
            self._cut(s)
            self._changed.notify_all()
        return self.status()

    def more(self, minutes: int, rounds: int = 0) -> dict:
        """The user allows more time. Only a press may lead here."""
        if type(minutes) is not int or minutes not in LENGTHS:
            raise Refused("Allow 15, 30, 45 or 60 minutes more.")
        with self._changed:
            s = self._now
            if s is None or s.state == SUMMING:
                raise Refused("There is no table talk that could go on.")
            if s.state in (TALKING, PAUSED) and s.left() > SOON_SECONDS:
                raise Refused("There is still time. You are asked before it is over.")
            if s.state not in ACTIVE and (rounds not in ROUNDS or s.rounds + rounds > MOST_ROUNDS):
                raise Refused("Choose how many more rounds from the list.")
            # Time that was left over is not added up.
            s.limit = max(s.used(), s.limit if s.state in ACTIVE else 0) + minutes * 60
            if s.state in ACTIVE:
                if s.state == ASKS:
                    s.state, s.note = TALKING, ""
                    s.clock(True)
                self._changed.notify_all()
                return self.status()
            if len(s.here()) < FEWEST:
                raise Refused("Fewer than two are left at the table. Start a new talk.")
            s.rounds += rounds
            s.up_to += sum(x.dollars for x in s.seats) * rounds + (SUM_DOLLARS if s.chair.startswith("claude:") else 0)
            s.state, s.ending, s.error, s.note, s.ended, s.row = TALKING, "", "", "", None, 0
            s.clock(True)
        self._begin(s)
        return self.status()

    def again(self) -> dict:
        """Tries a summary that failed once more."""
        with self._changed:
            s = self._now
            if s is None or s.state in ACTIVE or s.summary or len(words.heard(s.entries)) < 2:
                raise Refused("There is no talk that still needs a summary.")
            s.state, s.ending, s.error = SUMMING, "", ""
        self._begin(s, self._sum_up)
        return self.status()

    def close(self) -> None:
        with self._changed:
            self._closed = True
            s = self._now
            if s and s.state in ACTIVE:
                s.ending, s.note = "stop", CLOSED
                self._cut(s)
                self._changed.notify_all()

    @staticmethod
    def _cut(s: Sitting) -> None:
        if s.talk:
            s.talk.stop()
        if s.held:
            s.held.cancelled.set()

    # What the page reads ------------------------------------------------------------------------------

    def status(self, have: int = 0) -> dict | None:
        with self._changed:
            s = self._now
            return s and self._view(s, have)

    def _view(self, s: Sitting, have: int = 0) -> dict:
        talk = s.talk
        return {
            "id": s.id,
            "topic": s.topic,
            "state": s.state,
            "active": s.state in ACTIVE,
            "round": s.round,
            "rounds": s.rounds,
            "minutes": s.minutes,
            "began": s.began,
            "ended": s.ended,
            "used": round(s.used()),
            "left": max(0, round(s.left())),
            "needs": s.needs or s.state == ASKS,
            "soon": s.state in (TALKING, PAUSED) and s.left() <= SOON_SECONDS,
            "seats": [
                {"id": x.id, "name": x.name, "label": x.label, "kind": x.kind, "here": x.here, "note": x.note}
                | {"turns": x.turns, "place": x.chip.name if x.chip else None, "good_at": x.good_at}
                for x in s.seats
            ],
            "speaking": s.speaking and s.speaking.id,
            "doing": talk.doing if talk else "Waiting for the answer in its window" if s.held else None,
            "partial": words.spoken(talk.partial[: words.MOST_ENTRY], s.speaking.label, [x.label for x in s.seats])
            if talk and s.speaking
            else "",
            "thinks": bool(talk and talk.thought and not talk.partial),
            "called": s.called,
            "count": len(s.entries),
            "entries": [{k: v for k, v in e.items() if k != "shared"} for e in s.entries[max(0, have) :]],
            "note": s.note,
            "summary": s.summary,
            "chair": next((x.label for x in s.seats if x.id == s.chair), "Claude Sonnet"),
            "error": s.error,
            "again": s.state not in ACTIVE and not s.summary and len(words.heard(s.entries)) >= 2,
            "ending": bool(s.ending) and s.state in ACTIVE,
            "cost_usd": round(s.cost, 4),
            "untold": s.untold,
            "up_to_usd": round(s.up_to, 2),
        }

    def brief(self) -> dict | None:
        with self._changed:
            s = self._now
            if s is None:
                return None
            seen = self._view(s, len(s.entries) - 1)
            last = seen["entries"][-1] if seen["entries"] else None
            keep = (
                "id",
                "topic",
                "state",
                "active",
                "left",
                "soon",
                "needs",
                "speaking",
                "doing",
                "count",
                "note",
                "round",
            )
            return {k: seen[k] for k in keep} | {
                "names": [x.label for x in s.seats],
                "last": last and {"who": last["who"], "text": digest.line(last["text"], 160)},
            }

    def meets(self, id: str) -> bool:
        s = self._now
        return bool(s and s.state in ACTIVE and any(x.id == id for x in s.here()))

    def pids(self) -> set[int]:
        talk = self._now and self._now.talk
        return talk.pids() if talk else set()

    def past(self) -> list[dict]:
        found = []
        for file in sorted(self.folder.glob("*.json"), reverse=True)[:KEPT]:
            try:
                t = store.read(file)
                found.append({"id": t["id"], "topic": digest.line(t["topic"], 120), "began": t["began"]})
            except (store.Damaged, KeyError, TypeError) as e:
                log.warning("a table talk cannot be read (%s)", type(e).__name__)
                found.append({"id": "", "topic": f"{file.name} is damaged", "began": 0})
        return found

    def read(self, id: str) -> dict:
        file = next((f for f in self.folder.glob("*.json") if f.stem.endswith(f"-{id}") and len(id) == 32), None)
        if file is None:
            raise Refused("That talk is no longer there.")
        try:
            t = store.read(file)
        except store.Damaged as e:
            raise Refused(str(e)) from e
        if self._now is None or t["id"] != self._now.id:
            if t["active"]:
                t |= {"state": "stopped", "active": False, "note": CLOSED, "soon": False}
            t["again"] = False
        return t

    # How it goes --------------------------------------------------------------------------------------

    def _enter(self, s: Sitting, entry: dict) -> None:
        s.entries.append({"n": len(s.entries), "round": s.round, "at": now()} | entry)
        self._save(s)

    def _save(self, s: Sitting) -> None:
        seen = self._view(s) | {"speaking": None, "doing": None, "partial": ""}
        try:
            store.write(self.folder / f"{s.began}-{s.id}.json", seen)
            for old in sorted(self.folder.glob("*.json"))[:-KEPT]:
                old.unlink()
        except OSError:
            log.exception("A table talk could not be saved")
            s.note = "Bullpen cannot save this talk, so it is gone after a restart."

    def _begin(self, s: Sitting, work: Callable[[Sitting], None] | None = None) -> None:
        threading.Thread(target=self._guarded, args=(s, work or self._hold), name="bullpen-table", daemon=True).start()

    def _guarded(self, s: Sitting, work: Callable[[Sitting], None]) -> None:
        state, error = "done", ""
        try:
            work(s)
            state = "stopped" if s.ending == "stop" else "done"
        except Exception as e:  # shown to the user; the message itself could quote private text
            log.exception("The table talk failed")
            state, error = "failed", f"Bullpen hit an error ({type(e).__name__}), so the talk ended."
        with self._changed:
            s.clock(False)
            s.state, s.error, s.ended, s.speaking, s.talk = state, error or s.error, now(), None, None
            s.called, s.needs = None, False
            self._save(s)

    def _hold(self, s: Sitting) -> None:
        while seat := self._next(s):
            self._turn(s, seat)
        if s.ending != "stop":
            self._sum_up(s)

    def _next(self, s: Sitting) -> Seat | None:
        """Waits while the talk is paused or asks the user. None when nobody speaks any more."""
        while True:
            with self._changed:
                if s.ending:
                    return None
                if s.state == TALKING and s.left() <= 0:
                    s.state = ASKS
                    s.note = "The time you gave it is over. Nobody speaks until you allow more."
                    self._save(s)
                if s.state in (PAUSED, ASKS):
                    s.clock(False)
                    self._changed.wait()
                    continue
                here = s.here()
                if len(here) < FEWEST:
                    s.note = "Fewer than two are left at the table, so the talk ended."
                    return None
                if s.row >= len(here):
                    s.note = "Nobody had anything new to add, so the talk ended."
                    return None
                if all(x.id in s.spoke for x in here):
                    if s.round >= s.rounds:
                        return None
                    s.round, s.spoke = s.round + 1, []
                called = next((x for x in here if x.id == s.called), None)
                s.called = None
                spoke, order = list(s.spoke), [e["who"] for e in s.entries if e["who"] != "user"]
            # This asks Ollama, so not under the lock.
            seat = called or next_seat(here, spoke, order, self._needs_load())
            with self._changed:
                if s.ending or s.state != TALKING:
                    s.called = called and called.id
                    continue
                s.speaking, s.skipping = seat, False
                return seat

    def _needs_load(self) -> Callable[[Seat], bool]:
        there: dict[int, list[dict]] = {}

        def needs(seat: Seat) -> bool:
            if not seat.chip:
                return False
            if id(seat.chip) not in there:
                try:
                    there[id(seat.chip)] = seat.chip.loaded()
                except NoAnswer:
                    there[id(seat.chip)] = []
            return not seat.chip.here(seat.model, there[id(seat.chip)])

        return needs

    def _turn(self, s: Sitting, seat: Seat) -> None:
        task = words.job(s.round, s.rounds, s.seats.index(seat))
        if s.entries and s.entries[-1]["who"] == "user":
            task = f"The user has just spoken to the table. Answer that first. Then, if it still fits: {task}"
        began, late = time.monotonic(), threading.Timer(max(1, s.left()), self._cut, [s])
        late.daemon = True
        late.start()
        entry, why = None, ""
        ask = {"local": self._ask_local, "cloud": self._ask_cloud, "session": self._ask_session}[seat.kind]
        try:
            entry = ask(s, seat, task)
        except Changed as e:
            with self._changed:
                s.state, s.needs = PAUSED, True
                s.note = f"{e} Go on makes room for {seat.label}."
                s.agreed |= {seat.chip.prefix + m for m in e.models}
        except (NoAnswer, Cancelled) as e:
            why = str(e)
            if s.talk and s.talk.stopped and not s.skipping and s.left() > 0:
                why = f"It was not ready after {SPEAK_SECONDS // 60} minutes."
        finally:
            late.cancel()
        with self._changed:
            if s.talk and s.talk.trouble and seat.kind == "local" and s.state != PAUSED:
                s.note = s.talk.trouble
            s.speaking = s.talk = s.held = None
            if s.state == PAUSED:
                s.clock(False)
            if s.ending or self._changed_mind(s, entry, why):
                return
            s.spoke.append(seat.id)
            if s.skipping:
                seat.note = "You skipped its last turn."
            elif entry is None:
                seat.note, seat.fails = why, seat.fails + 1
                s.row += 1
                if seat.fails >= FAILS or seat.kind == "session":
                    seat.here = False
            else:
                seat.note, seat.fails, seat.turns = "", 0, seat.turns + 1
                quiet = entry.get("passed") or entry.get("repeats")
                s.row = s.row + 1 if quiet else 0
                self._enter(s, entry | {"seconds": round(time.monotonic() - began)})

    @staticmethod
    def _changed_mind(s: Sitting, entry: dict | None, why: str) -> bool:
        """The turn did not count: the time ran out in it, or it could not begin without the user."""
        return entry is None and not s.skipping and (s.left() <= 0 or not why)

    def _others(self, s: Sitting, seat: Seat) -> str:
        return ", ".join(
            [f"{x.label}{f' (good at {x.good_at})' if x.good_at else ''}" for x in s.here() if x is not seat]
            + ["the user"]
        )

    def _orders(self, s: Sitting, seat: Seat) -> str:
        role = orders(self.roles.of(seat.id))
        return words.ORDERS.format(
            label=seat.label, many=len(s.here()), others=self._others(s, seat), role=role, words=words.WORDS
        )

    def _heard(self, s: Sitting, seat: Seat, text: str, cut: bool = False) -> dict:
        text = words.spoken(text, seat.label, [x.label for x in s.seats if x is not seat], cut)
        if not text:
            raise NoAnswer("It gave an empty answer.")
        entry = {"who": seat.id, "label": seat.label, "text": text, "shared": words.shareable(text)}
        if words.is_pass(text):
            return entry | {"passed": True}
        if of := words.says_again(entry["shared"], s.entries):
            return entry | {"repeats": of}
        return entry

    def _new_talk(self, s: Sitting) -> Talk:
        talk = Talk(str(uuid.uuid4()))
        self.council.sessions.add(talk.session)
        with self._changed:
            s.talk = talk
            if s.ending or s.skipping:
                talk.stop()
        return talk

    def _ask_local(self, s: Sitting, seat: Seat, task: str) -> dict:
        chip, talk = seat.chip, self._new_talk(s)
        levels = chip.about(seat.model)["levels"]
        system, most = self._orders(s, seat), MOST_TOKENS + (THINKING_TOKENS if levels else 0)
        keep = {x.model for x in s.seats if x.chip is chip}
        agreed = {m.removeprefix(chip.prefix) for m in s.agreed if m.startswith(chip.prefix)}
        with chip.turn(seat.model, f"{seat.label} at the table", talk, agreed, False, CONTEXT_NEED, keep) as context:
            late = threading.Timer(SPEAK_SECONDS, talk.stop)
            late.daemon = True
            late.start()
            try:
                room = (context - most) * CHARS_PER_TOKEN - len(system) - len(s.topic) - 1000
                if room < 1000:
                    raise NoAnswer("It is loaded with too little room to follow a talk.")
                entry = self._local_words(s, seat, task, system, room, most, context, talk)
                if entry.get("repeats"):
                    task += f" Your last try said again what {entry['repeats']} had said. Say something new, or PASS."
                    entry = self._local_words(s, seat, task, system, room, most, context, talk)
                return entry
            finally:
                late.cancel()

    def _local_words(self, s, seat, task, system, room, most, context, talk) -> dict:
        about = seat.chip.about(seat.model)
        said = words.turn_words(s.topic, s.entries, seat.label, task, room)
        body = {
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": said}],
            "options": {"num_ctx": context, "num_predict": most},
        }
        if about["thinks"]:
            body["think"] = "low" if about["levels"] else False
        talk.partial = talk.thought = ""
        text, last = seat.chip.ask(seat.model, body, talk)
        return self._heard(s, seat, text, last.get("done_reason") == "length")

    def _ask_cloud(self, s: Sitting, seat: Seat, task: str) -> dict:
        talk = self._new_talk(s)
        talk.doing = "Thinking"
        said = [{"who": words.said_by(e), "text": e["shared"]} for e in words.heard(s.entries)]
        call = Call(self._orders(s, seat), {"topic": s.topic, "said": said, "your_turn": task}, seat.dollars)
        late = threading.Timer(SPEAK_SECONDS, talk.stop)
        late.daemon = True
        late.start()
        try:
            return self._heard(s, seat, self._pay(s, seat.member, call, talk).text)
        finally:
            late.cancel()

    def _pay(self, s: Sitting, member: Member, call: Call, talk: Talk):
        try:
            reply = self.council.ask(member, call, talk)
        except NoAnswer as e:
            self._spent(s, member, getattr(e, "cost", None))
            raise
        self._spent(s, member, reply.cost)
        return reply

    def _spent(self, s: Sitting, member: Member, cost: float | None) -> None:
        with self._changed:
            s.cost += cost or 0
            s.untold += member.kind == "claude" and cost is None

    def _ask_session(self, s: Sitting, seat: Seat, task: str) -> dict:
        """An agent in its own window. It remembers what it was told, so it only gets what is new to it."""
        new = [e for e in words.heard(s.entries[seat.knows :]) if e["who"] != seat.id]
        knows = len(s.entries)
        fits = lambda text: True  # noqa: E731
        if is_claude(seat.id):
            screen, why = self.meeting.post.broadcast._screen(seat.id)
            if why:
                raise NoAnswer(why)
            fits = lambda text: _fits(text, screen)  # noqa: E731
        while not (text := words.for_session(s.topic, new, task, seat.id, fits)):
            if not new:
                raise NoAnswer("Its window is too small for a message of the table.")
            new = new[1:]
        person = Person(seat.id, seat.name, seat.label)
        held = Held(s.topic, 1, [person], [], "", 0, round=1)
        with self._changed:
            s.held = held
            if s.ending or s.skipping:
                raise Stopped("It was stopped.")
        try:
            self.meeting._recheck(held)
            if person.here:
                self.meeting._ask(held, 1, {seat.id: text})
        except Cancelled:
            if person.receipt:
                self.meeting._call_off(person.receipt)
            raise
        if not person.said:
            raise NoAnswer(person.note or "It gave no answer.")
        seat.knows = knows
        return self._heard(s, seat, person.said[-1]["text"])

    def _sum_up(self, s: Sitting) -> None:
        with self._changed:
            if len(words.heard([e for e in s.entries if e["who"] != "user"])) < 2:
                s.note = s.note or "Too little was said for a summary."
                return
            s.state, s.speaking, s.ending = SUMMING, None, ""
            s.clock(True)
        talk = self._new_talk(s)
        late = threading.Timer(SPEAK_SECONDS * 2, talk.stop)
        late.daemon = True
        late.start()
        by = next((x.label for x in s.seats if x.id == s.chair), "Claude")
        try:
            found = checked_summary(self._summary(s, talk), words.PARTS, by)
        except (NoAnswer, ManagerError) as e:
            s.error = "" if s.ending else f"There is no summary. {e}"
            return
        finally:
            late.cancel()
        s.summary = found

    def _summary(self, s: Sitting, talk: Talk) -> dict | None:
        member = next((m for m in (self.council.known or ([], {}))[0] if m.id == s.chair and m.kind != "ollama"), None)
        if member:
            said = [{"who": words.said_by(e), "text": e["shared"]} for e in words.heard(s.entries)]
            budget = SUM_DOLLARS if member.kind == "claude" else 0.0
            call = Call(words.SUM, {"topic": s.topic, "said": said}, budget, words.SUMMED)
            return self._pay(s, member, call, talk).data
        chip, model = self.chips.find(s.chair)
        keep = {x.model for x in s.seats if x.chip is chip}
        agreed = {m.removeprefix(chip.prefix) for m in s.agreed if m.startswith(chip.prefix)}
        about = chip.about(model)
        most = SUM_TOKENS + (THINKING_TOKENS if about["levels"] else 0)
        with chip.turn(model, "The summary of the table", talk, agreed, False, CONTEXT_NEED, keep) as context:
            room = (context - most) * CHARS_PER_TOKEN - len(words.SUM) - 1500
            said = f"The topic: {s.topic}\n\nWhat was said:\n\n{words.told(s.entries, room)}"
            body = {
                "messages": [{"role": "system", "content": words.SUM}, {"role": "user", "content": said}],
                "options": {"num_ctx": context, "num_predict": most, "temperature": 0.2},
                "format": words.SUMMED,
            }
            if about["thinks"]:
                body["think"] = "low" if about["levels"] else False
            text, _ = chip.ask(model, body, talk)
        try:
            return json.loads(text)
        except ValueError:
            return None


def simulate(seats: list[Seat], rounds: int, chip: Chip, loaded: set[str], together: bool) -> int:
    """How many loads the turns take on one chip."""
    loads, order = 0, []
    for _ in range(rounds):
        spoke = []
        while len(spoke) < len(seats):
            seat = next_seat(seats, spoke, order, lambda s, loaded=loaded: s.chip is chip and s.model not in loaded)
            if seat.chip is chip and seat.model not in loaded:
                loads += 1
                loaded = loaded | {seat.model} if together else {seat.model}
            spoke.append(seat.id)
            order.append(seat.id)
    return loads
