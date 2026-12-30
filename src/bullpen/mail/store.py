"""The mailbox: mail between the user's AI agents, in files under ~/.bullpen/mail.

  new/<box>/<id>.json   not read yet. A box is the hash of an address, so no address can name a path
  old/<box>/<id>.json   read, and kept for a while
  out/<computer>/       for an agent on another computer, until Bullpen has carried it there
  here/<pid>.json       which agents have the mail tools right now
  bad/                  files that were not what they should be
  settings.json         off, mail or wake, and how long agents may talk without the user. Without the file it is mail
                        and an hour: nobody is woken
  switch.json           always off. Only the mail tools before the hour was counted read it, and sessions that were
                        open at the time still run those: they refuse to send and to read anything
  talks.json            how long agents have been talking, see talks.py
  roster.json           who Bullpen saw last, on every computer
  log.jsonl, log.1.jsonl   everything that happened, with the whole text of each message

Every change happens under one lock, and a file appears under its name only once it is whole. The same code runs on
each computer, so it needs nothing but Python 3.13.

Every file and every line of the log carries a seal, made with ~/.bullpen/mail.key. What an agent writes or changes here
with an ordinary tool has none that fits: it is put aside, and it is logged and shown. That is no wall. A program that
runs as this user can read the key as well, or simply call this code.
"""

import hashlib
import hmac
import json
import os
import re
import secrets
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from ..redact import clean, plain_label, redact
from . import talks

STATES = ("off", "mail", "wake")
DEFAULT = "mail"
KINDS = {"claude": "Claude Code", "codex": "Codex", "opencode": "OpenCode"}
KINDS |= {"bullpen": "Bullpen", "user": "The user", "unknown": "an agent"}
COMPUTER = re.compile(r"[a-z0-9][a-z0-9-]{0,30}", re.A)
ADDRESS = re.compile(rf"(claude|codex|opencode):[A-Za-z0-9_-]{{4,80}}@({COMPUTER.pattern})", re.A)
ID = re.compile(r"m[0-9a-f]{20}", re.A)

MOST_TEXT = 8000
MOST_FILE = 64 * 1024
MOST_NEW = 30
MOST_OLD = 100
MOST_OUT = 100
MOST_BOXES = 300
MOST_BAD = 50
MOST_BAD_BYTES = 1 << 20
MOST_LOG = 4 << 20
UNREAD_MS = 3 * 24 * 3600_000
KEPT_MS = 7 * 24 * 3600_000
HOUR_MS = 3600_000
SENT_PER_HOUR = 30
PAIR_PER_HOUR = 12
AT_ONCE = 10
SHOWN_AT_ONCE = 24_000
LOCK_SECONDS = 10
OLDER_OFF = {"state": "off", "because": "The mail tools have changed. Start this session again to get the new ones."}
CARRIED_AT_ONCE = 20
EVENTS_AT_ONCE = 200

WHY_NOT = {
    "full": "Its mailbox is full. It has to read its mail first.",
    "late": "Nobody read it within three days.",
    "far": "The other computer could not be reached within three days.",
    "bad": "The other computer found the message damaged.",
    "gone": "Nobody with that address can read mail there now.",
}
BROKEN = (
    "The record of how long agents have been talking was changed or deleted, and not by Bullpen. The user has to allow "
    "more first. Finish what you can alone."
)
SEAL = re.compile(rb'\{"seal": "([0-9a-f]{64})", ', re.A)
THANKS = re.compile(r"\b(?:thanks?|thx|cheers|you'?re welcome|no problem|no worries)\b", re.I)
LONGEST_THANKS = 120


class Refused(Exception):
    """Nothing was sent or read, and the text says why."""


class Damaged(ValueError):
    """Not a message, or not all of one."""


# Whoever is not an agent. Only Bullpen itself writes in their name.
OWN = ("bullpen", "user")


def now_ms() -> int:
    return int(time.time() * 1000)


def new_id() -> str:
    return f"m{secrets.token_hex(10)}"


def computer_of(address: str) -> str:
    return address.rpartition("@")[2]


def check(message) -> dict:
    """The message, if it is exactly what the tools write. Raises Damaged."""
    if not isinstance(message, dict) or message.keys() != {
        *("id", "at", "from", "to", "text", "answers", "asks", "chain")
    }:
        raise Damaged("not the fields of a message")
    who = message["from"]
    if not isinstance(who, dict) or who.keys() != {"address", "kind", "name", "computer", "project", "sure"}:
        raise Damaged("not the fields of a sender")
    address = who["address"]
    texts = (message["id"], message["to"], message["text"], who["kind"], who["name"], who["computer"])
    if not all(isinstance(t, str) for t in texts):
        raise Damaged("a text is missing")
    if not ID.fullmatch(message["id"]) or not ADDRESS.fullmatch(message["to"]):
        raise Damaged("an odd id or address")
    if message["answers"] is not None and not (
        isinstance(message["answers"], str) and ID.fullmatch(message["answers"])
    ):
        raise Damaged("it answers something odd")
    if who["kind"] not in KINDS or not COMPUTER.fullmatch(who["computer"]):
        raise Damaged("an odd sender")
    if address is not None:
        found = ADDRESS.fullmatch(address) if isinstance(address, str) else None
        if not found or found.groups() != (who["kind"], who["computer"]):
            raise Damaged("the address of the sender does not fit")
    if type(who["sure"]) is not bool or (who["sure"] and address is None and who["kind"] not in OWN):
        raise Damaged("the sender is said to be known, but has no address")
    if who["name"] != plain_label(who["name"]) or not (
        who["project"] is None or (isinstance(who["project"], str) and who["project"] == plain_label(who["project"]))
    ):
        raise Damaged("an odd name")
    if not message["text"].strip() or len(message["text"]) > MOST_TEXT or message["text"] != clean(message["text"]):
        raise Damaged("an odd text")
    if type(message["asks"]) is not bool or type(message["chain"]) is not int or not 0 <= message["chain"] <= 1000:
        raise Damaged("odd marks")
    if type(message["at"]) is not int or not 0 < message["at"] < 1 << 53:
        raise Damaged("an odd time")
    return message


def is_thanks(text: str) -> bool:
    """Short, polite, and no question in it. A longer text may say thanks and more."""
    return len(text) <= LONGEST_THANKS and "?" not in text and bool(THANKS.search(text))


class Mailbox:
    def __init__(self, root: Path, computer: str):
        if not COMPUTER.fullmatch(computer):
            raise ValueError("the name of a computer is a short word")
        self.root, self.computer = root, computer
        self._parsed: tuple = (), []

    # The switch ---------------------------------------------------------------------------------------

    def state(self) -> str:
        """Raises Damaged for a switch that nobody can read. Then no mail goes anywhere."""
        return self._settings()[0]

    def minutes(self) -> int:
        """How long agents may talk before the user is asked."""
        return self._settings()[1]

    def _settings(self) -> tuple[str, int]:
        while True:
            try:
                return self._read_settings()
            except Damaged:
                if not self._begins():
                    raise
            time.sleep(0.02)

    def _begins(self) -> bool:
        """Another process makes the key right now, and the files that belong to it follow within a moment."""
        try:
            return 0 <= time.time() - self.root.with_name(f"{self.root.name}.key").stat().st_mtime < 1
        except FileNotFoundError:
            return False

    def _read_settings(self) -> tuple[str, int]:
        try:
            found = self._read(self.root / "settings.json")
        except FileNotFoundError:
            if self._key() is not None:
                raise Damaged("settings.json is gone, so mail counts as off.") from None
            return self._older_state(), talks.LENGTH
        except Damaged as e:
            raise Damaged(f"settings.json cannot be read ({e}), so mail counts as off.") from None
        if found.get("state") not in STATES or found.get("minutes") not in talks.LENGTHS:
            raise Damaged("settings.json holds an unknown state, so mail counts as off.")
        return found["state"], found["minutes"]

    def _older_state(self) -> str:
        """What the user chose while the mail had its older form."""
        try:
            found = json.loads(_patiently((self.root / "switch.json").read_bytes))
            found = found.get("was", found["state"])
        except FileNotFoundError:
            return DEFAULT
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            raise Damaged(f"switch.json cannot be read ({type(e).__name__}), so mail counts as off.") from None
        if found not in STATES:
            raise Damaged("switch.json holds an unknown state, so mail counts as off.")
        return found

    def switch(self, state: str | None = None, minutes: int | None = None) -> None:
        """What is left out stays as it is."""
        try:
            now = self._settings()
        except Damaged:  # this writes it anew
            now = None
        wanted = state or (now or (DEFAULT,))[0], minutes or (now or (0, talks.LENGTH))[1]
        if wanted[0] not in STATES or wanted[1] not in talks.LENGTHS:
            raise ValueError("off, mail or wake, and 15 minutes to an hour")
        if wanted == now and (self.root / "settings.json").exists():
            return
        with self.lock():
            self._write(self.root / "settings.json", {"state": wanted[0], "minutes": wanted[1]})
            self._log("switch", state=wanted[0], minutes=wanted[1])

    def shut_older(self) -> None:
        """Keeps the older mail tools off, which know nothing of the hour. Call it under the lock."""
        path = self.root / "switch.json"
        try:
            if json.loads(_patiently(path.read_bytes)) == OLDER_OFF:
                return
        except (FileNotFoundError, ValueError):
            pass
        self._place(path, json.dumps(OLDER_OFF).encode())

    def _adopt(self) -> None:
        """Mail from before the seals: letters and log are kept. They begin no conversation and wake nobody."""
        kept = []
        for kind in ("new", "old", "out"):
            for path in [p for folder in _folders(self.root / kind) for p in _files(folder)]:
                before = path.stat()
                if message := _older(path.read_bytes() if before.st_size <= MOST_FILE else b""):
                    self._write(path, message)
                    os.utime(path, (before.st_atime, before.st_mtime))
                    kept.append(message["id"])
        for path in (self.root / "log.1.jsonl", self.root / "log.jsonl"):
            if path.exists():
                events = [e for line in path.read_bytes().split(b"\n") if (e := _older_event(line))]
                self._place(path, b"".join(_sealed(e, self._key()) + b"\n" for e in events))
        if kept:
            self._log("kept", ids=kept)

    def must_be_on(self) -> str:
        try:
            state = self.state()
        except Damaged as e:
            raise Refused(str(e)) from None
        if state == "off":
            raise Refused("The user has switched mail between agents off in Bullpen.")
        return state

    # Sending ------------------------------------------------------------------------------------------

    def send(self, who: dict, to: str, text: str, answers: str | None = None, asks: bool = False) -> dict:
        """who is the sender as the server found out, never as it was told."""
        self.must_be_on()
        text = redact(clean(text))
        if not text:
            raise Refused("The message is empty.")
        if len(text) > MOST_TEXT:
            raise Refused(f"The message is longer than {MOST_TEXT} characters. Put it in a file and name the file.")
        if not ADDRESS.fullmatch(to):
            raise Refused("That is no address. mail_who lists the addresses.")
        if to == who["address"]:
            raise Refused("That is your own address.")
        message = {"id": new_id(), "at": now_ms(), "from": who, "to": to, "text": text}
        with self.lock():
            message |= {"answers": answers, "asks": asks, "chain": self._chain(who["address"], to, answers)}
            check(message)
            ledger = self._may_talk(who, to, message["chain"])
            self._brake(who, to)
            self._post(message)
            self._write(self.root / "talks.json", ledger)
        return message

    def user_says(self, to: str, text: str) -> dict:
        """The user's own words. Only what the user typed on the page that can act may lead here, never a tool."""
        self.must_be_on()
        who = {"address": None, "kind": "user", "name": "The user", "computer": self.computer, "project": None}
        message = {"id": new_id(), "at": now_ms(), "from": who | {"sure": True}, "to": to, "text": redact(clean(text))}
        message |= {"answers": None, "asks": False, "chain": 0}
        with self.lock():
            self._post(check(message))
        return message

    def _post(self, message: dict) -> None:
        computer = computer_of(message["to"])
        if computer == self.computer:
            self._put(message)
        else:
            folder = self._out(computer)
            if len(_files(folder)) >= MOST_OUT:
                raise Refused("Too much mail waits for that computer already.")
            self._write(folder / f"{message['id']}.json", message)
        self._log("sent", message=message)

    # How long they talk -------------------------------------------------------------------------------

    def ledger(self) -> dict:
        """How long everybody has been talking by now. Raises Damaged if somebody changed the record of it."""
        try:
            found = self._read(self.root / "talks.json")
            if found.keys() != {"wall", "mono", "talks"} or not all(type(found[k]) is int for k in ("wall", "mono")):
                raise Damaged("not the fields of the record")
            talks.check_talks(found["talks"])
        except FileNotFoundError:
            if self._key() is not None:
                raise Damaged("the record of the conversations is gone") from None
            found = talks.new_ledger()
        except Damaged:
            raise
        except ValueError as e:
            raise Damaged(str(e)) from None
        return talks.advance(found, self.minutes())

    def _may_talk(self, who: dict, to: str, chain: int) -> dict:
        """The record with this message in it. Raises Refused if the user has to allow it first."""
        try:
            ledger = self.ledger()
        except Damaged:
            raise Refused(BROKEN) from None
        people = _talkers(who, to)
        if why := talks.why_not(ledger, people, self.minutes(), chain):
            self._write(self.root / "talks.json", talks.want(ledger, people))
            raise Refused(why)
        if len(ledger["talks"]) >= talks.MOST_TALKS and not talks.around(ledger, people):
            raise Refused("There are too many conversations between agents already. Tell the user.")
        return talks.join(ledger, people, chain)

    def remind(self, known: dict | None) -> dict:
        """The record, together with what Bullpen remembers of it. So a changed or an older file does not last."""
        with self.lock():
            try:
                on_disk = ledger = self.ledger()
            except Damaged as e:
                if known is None:
                    raise
                on_disk, ledger = None, talks.new_ledger()
                self._log("damaged", file="talks.json", why=str(e))
            if known is not None:
                ledger = talks.meet(ledger, talks.advance(known, self.minutes())["talks"], trusted=True)
            self._keep(on_disk, ledger)
            return ledger

    def learn(self, their: list[dict], trusted: bool) -> None:
        """What the other computer knows about it. Only Bullpen is trusted to bring a decision of the user."""
        try:
            talks.check_talks(their)
        except ValueError as e:
            raise Damaged(str(e)) from None
        with self.lock():
            ledger = self.ledger()
            self._keep(ledger, talks.meet(ledger, their, trusted))

    def _keep(self, before: dict | None, ledger: dict) -> None:
        """Once a minute the times alone are worth writing down."""
        times = ("used", "total", "quiet")
        [old, new] = [
            [{k: v for k, v in t.items() if k not in times} for t in (x or {}).get("talks", [])]
            for x in (before, ledger)
        ]
        path = self.root / "talks.json"
        if before is None or old != new or (new and time.time() - path.stat().st_mtime > 60):
            self._write(path, ledger)

    def decide(self, id: str, more: bool) -> bool:
        """What the user pressed about one conversation. Nothing that an agent can call may lead here."""
        with self.lock():
            ledger = talks.decide(self.ledger(), id, more)
            if ledger is None:
                return False
            self._write(self.root / "talks.json", ledger)
            self._log("allowed" if more else "stopped", talk=id)
            return True

    def mend(self) -> None:
        """The user allows more although nobody knows how long they talked."""
        with self.lock():
            self._write(self.root / "talks.json", talks.new_ledger())
            self._log("allowed", talk="all")

    def _chain(self, sender: str | None, to: str, answers: str | None) -> int:
        """How many answers led here. Mail that goes back and forth counts also if it does not say so."""
        parents = []
        if sender is not None:
            parents = [m for m in self._all("old", sender) if m["from"]["address"] == to]
        if answers is not None:
            parent = (
                self.load(self._box("old", sender) / f"{answers}.json") if sender and ID.fullmatch(answers) else None
            )
            if parent is None:
                raise Refused("You have read no message with that id.")
            if parent["from"]["address"] != to:
                raise Refused("That message is from somebody else, so it cannot be answered there.")
        last = [m["chain"] for m in parents if now_ms() - m["at"] < HOUR_MS]
        return max(last) + 1 if last else 0

    def _brake(self, who: dict, to: str) -> None:
        # Everybody whose address is not known shares one allowance, or a new process would begin a new one.
        sender = who["address"]
        recent = [e["message"] for e in self.events(now_ms() - HOUR_MS) if e["what"] == "sent"]
        mine = [m for m in recent if m["from"]["address"] == sender]
        if len(mine) >= SENT_PER_HOUR:
            raise Refused(f"You have sent {SENT_PER_HOUR} messages in an hour, which is the most. Tell the user.")
        if sum(m["to"] == to for m in mine) >= PAIR_PER_HOUR:
            raise Refused(f"You have sent this agent {PAIR_PER_HOUR} messages in an hour, which is the most.")

    def _put(self, message: dict) -> None:
        box = self._box("new", message["to"])
        if len(_files(box)) >= MOST_NEW:
            raise Refused(WHY_NOT["full"])
        if not box.exists() and sum(1 for _ in (self.root / "new").glob("*")) >= MOST_BOXES:
            raise Refused("There are too many mailboxes on this computer.")
        self._write(box / f"{message['id']}.json", message)

    # Reading ------------------------------------------------------------------------------------------

    def unread(self, address: str) -> int:
        return len(_files(self._box("new", address)))

    def take(self, address: str) -> tuple[list[dict], int]:
        """The oldest unread messages, which count as read from now on, and how many more there are."""
        self.must_be_on()
        with self.lock():
            self.sweep()
            found, size = [], 0
            waiting = sorted(self._all("new", address), key=lambda m: (m["at"], m["id"]))
            for message in waiting[:AT_ONCE]:
                size += len(message["text"])
                if found and size > SHOWN_AT_ONCE:
                    break
                found.append(message)
            for message in found:
                old = self._box("old", address)
                old.mkdir(parents=True, exist_ok=True)
                _replace(self._box("new", address) / f"{message['id']}.json", old / f"{message['id']}.json")
                self._log("read", id=message["id"], to=address)
            return found, len(waiting) - len(found)

    def again(self, address: str, id: str) -> dict:
        """One that was read before."""
        self.must_be_on()
        with self.lock():
            found = self.load(self._box("old", address) / f"{id}.json") if ID.fullmatch(id) else None
        if found is None:
            raise Refused("You have read no message with that id, or it is older than a week.")
        return found

    def waiting(self) -> list[dict]:
        """Unread mail that is worth a wake-up: words of the user, or a question or its answer from a known sender.

        Nobody is woken for two that may not talk any more."""
        with self.lock():
            unread = [m for box in _folders(self.root / "new") for m in map(self.load, _files(box)) if m]
            events = self.events(now_ms() - UNREAD_MS) if unread else []
            try:
                ledger, minutes = self.ledger(), self.minutes()
            except Damaged:
                unread = []  # nobody is woken until the user has allowed it
        asked = {(e["message"]["id"], e["message"]["from"]["address"]) for e in events if _is_question(e)}
        older = {id for e in events if e["what"] == "kept" for id in e["ids"]}
        return [
            {"id": m["id"], "from": m["from"]["address"], "to": m["to"], "at": m["at"]}
            for m in sorted(unread, key=lambda m: m["at"])
            if m["id"] not in older
            if m["from"]["kind"] == "user"
            or (
                (m["from"]["sure"] and m["from"]["address"] and not is_thanks(m["text"]))
                and (m["asks"] or (m["answers"], m["to"]) in asked)
                and not talks.why_not(ledger, _talkers(m["from"], m["to"]), minutes)
            )
        ]

    # Between computers --------------------------------------------------------------------------------

    def outgoing(self, computer: str) -> list[dict]:
        with self.lock():
            return [m for m in map(self.load, _files(self._out(computer))[:CARRIED_AT_ONCE]) if m]

    def arrive(self, message: dict) -> str:
        """Takes in one from another computer, also to pass it on. "" if it is in, or a key of WHY_NOT.

        The same one twice is one."""
        name, computer = f"{check(message)['id']}.json", computer_of(message["to"])
        message = message | {"text": clean(redact(message["text"])[:MOST_TEXT])}
        with self.lock():
            places = [self._box("new", message["to"]), self._box("old", message["to"]), self._out(computer)]
            if any((p / name).exists() for p in places):
                return ""
            if computer != self.computer:
                if len(_files(places[2])) >= MOST_OUT:
                    return "full"
                self._write(places[2] / name, message)
            else:
                try:
                    self._put(message)
                except Refused:
                    return "full"
            self._log("arrived", message=message)
            if message["from"]["kind"] not in OWN:
                try:
                    ledger = talks.join(self.ledger(), _talkers(message["from"], message["to"]), message["chain"])
                    self._write(self.root / "talks.json", ledger)
                except Damaged:
                    pass  # nobody can answer it before the user has allowed that
        return ""

    def settle(self, computer: str, took: list[str], refused: dict[str, str]) -> None:
        """What became of outgoing mail."""
        with self.lock():
            for id in took:
                path = self._out(computer) / f"{id}.json"
                if ID.fullmatch(id) and path.exists():
                    _unlink(path)
                    self._log("carried", id=id, computer=computer)
            for id, why in refused.items():
                path = self._out(computer) / f"{id}.json"
                if ID.fullmatch(id) and (message := self.load(path)):
                    _unlink(path)
                    self._failed(message, why if why in WHY_NOT else "bad")

    def _failed(self, message: dict, why: str) -> None:
        """The sender hears of it, if its mailbox is on this computer."""
        self._log("failed", id=message["id"], why=WHY_NOT[why])
        sender = message["from"]["address"]
        if sender is None or computer_of(sender) != self.computer or message["from"]["kind"] in OWN:
            return
        bullpen = {"address": None, "kind": "bullpen", "name": "Bullpen", "computer": self.computer, "project": None}
        text = f"Your message {message['id']} to {message['to']} was not delivered. {WHY_NOT[why]}"
        notice = {"id": new_id(), "at": now_ms(), "from": bullpen | {"sure": True}, "to": sender, "text": text}
        notice |= {"answers": message["id"], "asks": False, "chain": 0}
        try:
            self._put(check(notice))
            self._log("sent", message=notice)
        except Refused as e:
            self._log("failed", id=notice["id"], why=str(e))

    # Keeping it small ---------------------------------------------------------------------------------

    def sweep(self) -> None:
        """Call it under the lock. Old mail goes, and the sender of what nobody read is told."""
        now = now_ms()
        for kind, why in (("new", "late"), ("out", "far")):
            for folder in _folders(self.root / kind):
                for path in _files(folder):
                    if now - path.stat().st_mtime * 1000 > UNREAD_MS and (message := self.load(path)):
                        _unlink(path)
                        self._failed(message, why)
                _drop_if_empty(folder)
        read = sorted(_folders(self.root / "old"), key=lambda p: p.stat().st_mtime, reverse=True)
        for folder in read[MOST_BOXES:]:
            for path in _files(folder, "*"):
                _unlink(path)
        for folder in read:
            files = sorted(_files(folder), key=lambda p: p.stat().st_mtime, reverse=True)
            for n, path in enumerate(files):
                if n >= MOST_OLD or now - path.stat().st_mtime * 1000 > KEPT_MS:
                    _unlink(path)
            _drop_if_empty(folder)
        for path in sorted(_files(self.root / "bad", "*"), key=lambda p: p.stat().st_mtime)[:-MOST_BAD]:
            _unlink(path)
        for path in _files(self.root / "tmp", "*"):
            if now - path.stat().st_mtime * 1000 > HOUR_MS:
                _unlink(path)

    # Files --------------------------------------------------------------------------------------------

    def _box(self, kind: str, address: str) -> Path:
        return self.root / kind / hashlib.sha256(address.encode()).hexdigest()[:32]

    def _out(self, computer: str) -> Path:
        if not COMPUTER.fullmatch(computer):
            raise Refused("There is no such computer.")
        return self.root / "out" / computer

    def _all(self, kind: str, address: str) -> list[dict]:
        return [m for m in map(self.load, _files(self._box(kind, address))) if m]

    def load(self, path: Path) -> dict | None:
        """None if there is none. One that is damaged is put aside and logged."""
        try:
            message = check(self._read(path))
            if path.stem != message["id"]:
                raise Damaged("the id is not the one of the file")
            if path.parent not in (self._box("new", message["to"]), self._box("old", message["to"])) and (
                path.parent != self.root / "out" / computer_of(message["to"])
            ):
                raise Damaged("it lies in the mailbox of somebody else")
            return message
        except FileNotFoundError:
            return None
        except Damaged as e:
            why = str(e)
        aside = self.root / "bad" / f"{secrets.token_hex(6)}.txt"
        aside.parent.mkdir(parents=True, exist_ok=True)
        try:
            _replace(path, aside)
        except FileNotFoundError:
            return None  # somebody else put it aside
        if aside.stat().st_size > MOST_BAD_BYTES:
            os.truncate(aside, MOST_BAD_BYTES)
        self._log("damaged", file=aside.name, why=why)
        return None

    def _read(self, path: Path) -> dict:
        """Raises Damaged for what the tools did not write."""

        def whole() -> bytes:
            with open(path, "rb") as f:
                return f.read(MOST_FILE + 1 if path.parent != self.root else -1)

        raw, key = _patiently(whole), self._key()
        if len(raw) > MOST_FILE and path.parent != self.root:
            raise Damaged("too large")
        return _open(raw, key)

    def _write(self, path: Path, value: dict) -> None:
        self._place(path, _sealed(value, self._make_key()))

    def _place(self, path: Path, raw: bytes) -> None:
        (self.root / "tmp").mkdir(parents=True, exist_ok=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        part = self.root / "tmp" / secrets.token_hex(12)
        part.write_bytes(raw)
        _replace(part, path)

    def _key(self) -> bytes | None:
        try:
            found = _patiently(self.root.with_name(f"{self.root.name}.key").read_bytes)
        except FileNotFoundError:
            return None
        return found if len(found) == 32 else None

    def _make_key(self) -> bytes:
        """Call it under the lock. The record of the conversations begins with the key, so it cannot just be missing.

        If neither is there, the mail is new, or it still has its older form."""
        if found := self._key():
            return found
        path = self.root.with_name(f"{self.root.name}.key")
        part = self.root / "tmp" / secrets.token_hex(12)
        part.parent.mkdir(parents=True, exist_ok=True)
        with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
            f.write(secrets.token_bytes(32))
        _replace(part, path)
        if not (self.root / "talks.json").exists():
            self._write(self.root / "talks.json", talks.new_ledger())
            try:
                state = self._older_state()
            except Damaged:
                state = "off"
            self._write(self.root / "settings.json", {"state": state, "minutes": talks.LENGTH})
            self._adopt()
        self.shut_older()
        return _patiently(path.read_bytes)

    @contextmanager
    def lock(self) -> Iterator[None]:
        """One at a time over all processes. The system lets go of it if a process dies. Not for use inside itself."""
        self.root.mkdir(parents=True, exist_ok=True)
        with open(self.root / "lock", "a+b") as f:
            end = time.monotonic() + LOCK_SECONDS
            while not _lock(f):
                if time.monotonic() > end:
                    raise Refused("The mailbox is busy. Try again in a moment.")
                time.sleep(0.01)
            try:
                if self._key() is None:
                    self._make_key()
                yield
            finally:
                _unlock(f)

    # The log ------------------------------------------------------------------------------------------

    def _log(self, what: str, **more) -> None:
        path = self.root / "log.jsonl"
        if path.exists() and path.stat().st_size > MOST_LOG:
            _replace(path, self.root / "log.1.jsonl")
        with open(path, "ab") as f:
            f.write(_sealed({"at": now_ms(), "what": what} | more, self._make_key()) + b"\n")

    def note(self, what: str, **more) -> None:
        with self.lock():
            self._log(what, **more)

    def events(self, since: int = 0) -> list[dict]:
        """Oldest first. A line that a crash cut short, or that something else wrote, is left out."""
        key, texts = self._key(), []
        for name in ("log.1.jsonl", "log.jsonl"):
            try:
                texts.append((self.root / name).read_bytes())
            except FileNotFoundError:
                continue
        stamp = key, *(hashlib.sha256(t).digest() for t in texts)
        if stamp != self._parsed[0]:
            found = []
            for line in b"\n".join(texts).split(b"\n"):
                try:
                    found.append(_open(line, key))
                except Damaged:
                    continue
            self._parsed = stamp, found
        return [e for e in self._parsed[1] if e["at"] >= since]

    # Who Bullpen saw ----------------------------------------------------------------------------------

    def publish(self, roster: dict) -> None:
        with self.lock():
            self._write(self.root / "roster.json", roster | {"at": now_ms()})

    def roster(self, fresh_ms: int) -> dict | None:
        """None if Bullpen has not said anything for that long."""
        try:
            found = self._read(self.root / "roster.json")
        except (FileNotFoundError, Damaged):
            return None
        return found if 0 <= now_ms() - found["at"] < fresh_ms else None


def _sealed(value: dict, key: bytes) -> bytes:
    raw = json.dumps(value).encode()
    return b'{"seal": "%s", %s' % (hmac.new(key, raw, "sha256").hexdigest().encode(), raw[1:])


def _open(raw: bytes, key: bytes | None) -> dict:
    found = SEAL.match(raw)
    if not found or key is None:
        raise Damaged("it is not from the mail tools")
    rest = b"{" + raw[found.end() :]
    if not hmac.compare_digest(hmac.new(key, rest, "sha256").hexdigest().encode(), found[1]):
        raise Damaged("something else changed it")
    return json.loads(rest)


def _older(raw: bytes) -> dict | None:
    """A message in the form without a seal, if it is one that an agent or the mailbox itself wrote."""
    try:
        message = check(json.loads(raw))
        message = check(message | {"text": clean(redact(message["text"])[:MOST_TEXT])})
    except (ValueError, RecursionError):
        return None
    return None if message["from"]["kind"] == "user" else message


def _older_event(line: bytes) -> dict | None:
    try:
        event = json.loads(line)
    except (ValueError, RecursionError):
        return None
    if not isinstance(event, dict) or type(event.get("at")) is not int or not isinstance(event.get("what"), str):
        return None
    if event["what"] in ("sent", "arrived"):
        message = _older(json.dumps(event.get("message")).encode())
        return event | {"message": message} if message else None
    return event


def _talkers(who: dict, to: str) -> tuple[str, str]:
    """All whose address is not known count as one, or each new process would begin a new conversation."""
    return who["address"] or f"{talks.UNKNOWN}@{who['computer']}", to


def _files(folder: Path, form: str = "*.json") -> list[Path]:
    return sorted(p for p in folder.glob(form) if p.is_file())


def _folders(folder: Path) -> list[Path]:
    return sorted(p for p in folder.glob("*") if p.is_dir())


def _drop_if_empty(folder: Path) -> None:
    if not any(folder.iterdir()):
        folder.rmdir()


def _is_question(event: dict) -> bool:
    return event["what"] == "sent" and event["message"]["asks"]


def _patiently(act: Callable):
    """Windows refuses to touch a file in the instant that somebody else opens or replaces it."""
    for left in range(50, -1, -1):
        try:
            return act()
        except PermissionError:
            if not left:
                raise
            time.sleep(0.02)


def _replace(source: Path, target: Path) -> None:
    _patiently(lambda: os.replace(source, target))


def _unlink(path: Path) -> None:
    _patiently(path.unlink)


if os.name == "nt":
    import msvcrt

    def _lock(f) -> bool:
        f.seek(0)
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True

    def _unlock(f) -> None:
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def _lock(f) -> bool:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True

    def _unlock(f) -> None:
        fcntl.flock(f, fcntl.LOCK_UN)
