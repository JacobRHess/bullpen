"""The loudspeaker: one message to many terminals, and the reply of each one.

Broadcast(service, snapshot, home) has
  audience()       [{id, name, kind, state, can, why}] for every main session; why says what is in
                   the way if can is false
  send(ids, text)  starts sending and returns the id of this broadcast at once. ids None is every
                   main session of that moment. Raises ValueError, with a message for the user.
  stop(id)         cancels what was not sent yet and returns for how many agents
  status(id)       {text, items: [{id, name, result, message, reply, replyDone}]}
stop and status raise UnknownBroadcast, a KeyError, for an id that is not known (any more).

Every read and every send goes through AnswerService. Results of an item:
  sending      not finished with this agent yet
  sent         the agent has the message
  queued       Codex keeps the message until its current turn ends
  skipped      nothing was sent, and message says why
  unconfirmed  keys were sent, or may have been, but the effect was not seen
replyDone means that nothing more will come. If reply is None then, message says why.
"""

import json
import logging
import secrets
import textwrap
import threading
import time
import unicodedata
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from bullpen.answer.console import ConsoleError
from bullpen.answer.service import MAX_TEXT, AnswerService, Unavailable, _explain
from bullpen.far.ids import copies, inner, is_window
from bullpen.files import read_changing_json

log = logging.getLogger("bullpen")

KINDS = ("claude", "codex")
AT_ONCE = 8
AUDIENCE_SECONDS = 1.5
REPEAT_SECONDS = 10
FIND_SECONDS = 120
GONE_SECONDS = 15
MAX_AGENTS = 100
MAX_KEPT = 200
MAX_REPLY = 6000
# Claude Code 2.1.358 turns a longer text into "[Pasted text #1]". The answering package does not
# recognise that as its own text, so it would stay unsent and block the session.
MAX_CLAUDE_TEXT = 800

WORKING = "Claude Code is working. It takes a message when this turn ends."
HELD_BACK = "Codex does not take messages after a stopped turn. Continue it in its terminal first."
NO_CONVERSATION = "This Codex terminal has no conversation yet. Start one there first."
ASKING = "This agent is waiting for your answer. Answer that first."
SHARED = "Another message reached this agent in the same turn, so its answer may not be to yours."
STOPPED = "The turn was stopped before the agent replied."
NO_TEXT = "The turn ended without a written reply."
NOT_FOUND = "The message is not in the transcript, so Bullpen cannot tell which reply is to it."
CANCELLED = "You stopped this message before it was sent."
UNKNOWN_SCREEN = "Bullpen does not recognise what this terminal shows. There may be unsent text in it."
TOO_LONG = (
    f"Bullpen can type at most {MAX_CLAUDE_TEXT} characters into Claude Code at once. Shorten the message, "
    "or put it in a file and tell them where it is."
)
SMALL_WINDOW = (
    "This terminal window is too small to show the whole message, so nothing was typed. Make the window taller, "
    "or shorten the message."
)
TWO_WINDOWS = (
    "This conversation is open in two windows, and Bullpen cannot tell which answer is for this message. Both write "
    "their answers into the same conversation."
)
# Claude Code notes when a window was given a prompt and writes that prompt down within a few milliseconds.
PROMPTED_MS = 500
CLOSED = "This session closed or began another conversation before it replied."


class UnknownBroadcast(KeyError):
    """Never sent, forgotten, or from an earlier start of Bullpen."""


@dataclass
class Item:
    id: str
    name: str
    text: str
    result: str = "sending"
    message: str = ""
    reply: str | None = None
    started: bool = False
    done: bool = False
    finished_at: float = 0.0
    path: Path | None = None
    position: int = 0
    find_before: int | None = None
    turn: str | None = None
    gone_since: float | None = None
    shared: bool = False
    # The window it goes to, if its conversation is open in more than one.
    window: int | None = None
    # When its window was last given a prompt, in ms, and the entries that go back to this message.
    prompted: int | None = None
    chain: set[str] = field(default_factory=set)

    def end(self, message: str = "", reply: str | None = None) -> None:
        self.message, self.reply, self.done = message, reply, True

    def end_turn(self) -> None:
        self.end("" if self.reply else NO_TEXT, self.reply)

    def shown(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "result": self.result,
            "message": self.message,
            "reply": self.reply,
            "replyDone": self.done,
        }


@dataclass
class Sent:
    text: str
    ids: frozenset[str] | None
    items: list[Item]
    at: float = field(default_factory=time.monotonic)

    def repeats(self, ids: frozenset[str] | None, text: str) -> bool:
        if (self.ids, self.text) != (ids, text):
            return False
        results = {item.result for item in self.items}
        recent = time.monotonic() - self.at < REPEAT_SECONDS
        return "sending" in results or (recent and results != {"skipped"})


class Broadcast:
    """snapshot returns the collector's state: the only source of agents."""

    def __init__(self, service: AnswerService, snapshot: Callable[[], dict], home: Path):
        self.service, self.snapshot, self.home = service, snapshot, home
        self._sent: dict[str, Sent] = {}
        self._guard = threading.Lock()
        self._reading = threading.Lock()
        self._slots = threading.Semaphore(AT_ONCE)
        self._codex = threading.Lock()
        self._looking = threading.Lock()
        self._audience: tuple[float, list[dict]] | None = None

    def audience(self) -> list[dict]:
        with self._looking:
            if self._audience and time.monotonic() - self._audience[0] < AUDIENCE_SECONDS:
                return self._audience[1]
            mains = [w for w in self.snapshot()["workers"] if _is_main(w)]
            with ThreadPoolExecutor(AT_ONCE) as pool:
                looks = [
                    (group, pool.submit(lambda group=group: [self._look(w["id"]) for w in group]))
                    for group in _groups(mains)
                ]
            whys = {w["id"]: why for group, looked in looks for w, (_, why) in zip(group, looked.result(), strict=True)}
            agents = [
                {k: w[k] for k in ("id", "name", "kind", "state")} | {"can": not whys[w["id"]], "why": whys[w["id"]]}
                for w in mains
            ]
            self._audience = time.monotonic(), agents
            return agents

    def send(self, ids: list[str] | None, text: str) -> str:
        """A repeat within seconds sends nothing and returns the first id."""
        text = text.replace("\r\n", "\n").strip()
        # Agents come and go between two clicks, so "everyone" is compared as such.
        wanted = None if ids is None else frozenset(ids)
        if not text:
            raise ValueError("There is no message to send.")
        if len(text) > MAX_TEXT:
            raise ValueError(f"The message is longer than {MAX_TEXT} characters.")
        if wanted is not None and not 0 < len(wanted) <= MAX_AGENTS:
            raise ValueError(f"Pick between 1 and {MAX_AGENTS} agents.")
        workers = {w["id"]: w for w in self.snapshot()["workers"]}
        if ids is None:
            ids = [id for id, w in workers.items() if _is_main(w)]
            if not ids:
                raise ValueError("There is no Claude Code or Codex session to tell.")
        if len(text) > MAX_CLAUDE_TEXT and any(is_claude(id) for id in ids):
            raise ValueError(TOO_LONG)
        items = []
        for id in dict.fromkeys(ids):
            item = Item(id, workers[id]["name"] if id in workers else "Unknown agent", text)
            item.shared = _in_two_windows(id, workers)
            items.append(item)
            if why := _not_a_recipient(workers.get(id), workers):
                item.result = "skipped"
                item.end(why)
        with self._guard:
            for id, sent in self._sent.items():
                if sent.repeats(wanted, text):
                    return id
            broadcast = secrets.token_urlsafe(12)
            self._sent[broadcast] = Sent(text, wanted, items)
            self._forget()
        waiting = {item.id: item for item in items if not item.done}
        for group in _groups([workers[id] for id in waiting]):
            each = [waiting[w["id"]] for w in group]
            threading.Thread(target=self._send_all, args=(each,), name=f"bullpen-{broadcast}", daemon=True).start()
        return broadcast

    def stop(self, id: str) -> int:
        with self._guard:
            waiting = [i for i in self._known(id).items if not i.started and not i.done]
            for item in waiting:
                item.result = "skipped"
                item.end(CANCELLED)
        return len(waiting)

    def halted(self, id: str) -> None:
        """The user stopped the turn of this agent. Before its first word Claude Code writes nothing about that, so
        whoever waited for an answer to a message would wait for good."""
        with self._reading:
            for item in self._items(id):
                if not item.done and item.result == "sent":
                    item.end(STOPPED, item.reply)

    def _known(self, id: str) -> Sent:
        if id not in self._sent:
            raise UnknownBroadcast(id)
        return self._sent[id]

    def status(self, id: str) -> dict:
        with self._guard:
            sent = self._known(id)
        with self._reading:
            waiting = [item for item in sent.items if not item.done and item.result != "sending"]
            present = {w["id"]: w for w in self.snapshot()["workers"]} if waiting else {}
            for item in waiting:
                try:
                    self._collect(item.id, present)
                except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
                    # One agent must not hide the others.
                    log.error("loudspeaker could not read a reply: %s", type(e).__name__)
                    item.end(f"Bullpen could not read this transcript ({type(e).__name__}).")
            return {"text": sent.text, "items": [item.shown() for item in sent.items]}

    def _forget(self) -> None:
        spare = len(self._sent) - MAX_KEPT
        for id in list(self._sent)[: max(0, spare)]:
            if all(item.result != "sending" for item in self._sent[id].items):
                del self._sent[id]

    def look(self, id: str) -> str:
        """Why this terminal takes no message right now, or an empty text."""
        return self._look(id)[1]

    def _window(self, id: str) -> dict:
        """The window for messages, as an argument of the service. Empty if there is only one."""
        worker = next((w for w in self.snapshot()["workers"] if w["id"] == id), {})
        return {"window": worker["detail"]["pid"]} if worker.get("windows") else {}

    def _look(self, id: str) -> tuple[dict | None, str]:
        """The prompt, and why it takes no message: empty if it does."""
        try:
            seen = self.service.view(id, **self._window(id))
        except Exception as e:  # one unreadable agent must not hide the rest; it is shown as such
            log.error("loudspeaker could not look at an agent: %s", type(e).__name__)
            return None, f"Bullpen could not read this terminal ({type(e).__name__})."
        prompt = seen["prompt"]
        if seen["result"] != "ok":
            return prompt, seen["message"] or "Bullpen could not read this terminal."
        kind = prompt["kind"]
        if kind in ("permission", "question"):
            return prompt, ASKING
        if kind not in ("composer", "busy"):
            return prompt, prompt["title"].rstrip(".") + "." if prompt["title"] else UNKNOWN_SCREEN
        if prompt["takes_text"]:
            return prompt, ""
        if is_claude(id):
            return prompt, WORKING
        return prompt, NO_CONVERSATION if inner(id).startswith("codex-pid:") else HELD_BACK

    def _send_all(self, items: list[Item]) -> None:
        for item in items:
            with nullcontext() if is_claude(item.id) else self._codex, self._slots:
                try:
                    result, message = self._send(item)
                except Exception as e:  # the thread has no caller; the page shows this result
                    log.error("loudspeaker send failed: %s", type(e).__name__)
                    result = "unconfirmed"
                    message = f"Bullpen hit an error ({type(e).__name__}). Check the terminal."
            with self._reading:
                item.finished_at = time.monotonic()
                item.result, item.message = result, message
                item.done = result == "skipped"

    def _send(self, item: Item) -> tuple[str, str]:
        if item.done:
            return "skipped", CANCELLED
        door = self._window(item.id)
        prompt, why = self._look(item.id)
        if not why and is_claude(item.id):
            why = self._too_small(item)
        if why:
            return "skipped", why
        item.path = self._transcript(item.id)
        item.position = item.path.stat().st_size if item.path else 0
        with self._guard:
            if item.done:
                return "skipped", CANCELLED
            item.started = True
            for other in self._items(item.id):
                if other is not item and other.result == "unconfirmed" and other.turn is None:
                    other.find_before = item.position
        item.window = door.get("window") or (int(item.id.rpartition(":")[2]) if is_claude(item.id) else None)
        before = self._prompted(item)
        answer = self.service.reply(item.id, prompt["fingerprint"], text=item.text, **door)
        after = self._prompted(item)
        item.prompted = after if after != before else None
        if answer["result"] in ("sent", "queued", "unconfirmed"):
            return answer["result"], "" if answer["result"] == "sent" else answer["message"]
        return "skipped", answer["message"]

    def _too_small(self, item: Item) -> str:
        """Why the text would not fit, or an empty text. The answering package compares what it typed
        with what the box shows, so a text that scrolls in the box would stay there unsent."""
        screen, why = self._screen(item.id)
        return why or ("" if _fits(item.text, screen) else SMALL_WINDOW)

    def _screen(self, id: str) -> tuple[list[str], str]:
        """The rows of a terminal, and why they cannot be read: empty if they can."""
        try:
            return self.service._find(id, **self._window(id))._read(), ""
        except (Unavailable, ConsoleError) as e:
            return [], _explain(e)

    def _items(self, id: str) -> list[Item]:
        return [item for sent in self._sent.values() for item in sent.items if item.id == id]

    def _transcript(self, id: str) -> Path | None:
        source, name = inner(id).split(":")[:2]
        folder, pattern = {
            "claude": (".claude/projects", f"*/{name}.jsonl"),
            "codex": (".codex/sessions", f"**/*{name}.jsonl"),
        }[source]
        return next((copies(self.home, id) / folder).glob(pattern), None)

    def _prompted(self, item: Item) -> int | None:
        if item.window is None:
            return None
        try:
            return read_changing_json(copies(self.home, item.id) / ".claude/sessions" / f"{item.window}.json").get(
                "promptedAt"
            )
        except (OSError, ValueError):
            return None

    def _rivals(self, item: Item) -> list[Item]:
        """Messages with the same words that went to another window, are not found yet and look the same by time."""
        session = item.id.rpartition(":")[0]
        with self._guard:
            all_of_them = [i for sent in self._sent.values() for i in sent.items]
        return [
            i
            for i in all_of_them
            if i.window != item.window
            and i.id.rpartition(":")[0] == session
            and i.turn is None
            and (not i.done or i.message == TWO_WINDOWS)
            and _same(i.text, item.text)
            and (None in (i.prompted, item.prompted) or abs(i.prompted - item.prompted) < 2 * PROMPTED_MS)
        ]

    def _taken(self, id: str) -> set[str]:
        """Entries that belong to a message already, also to one for another window."""
        session = id.rpartition(":")[0] if is_claude(id) else id
        with self._guard:
            return {i.turn for sent in self._sent.values() for i in sent.items if i.turn and i.id.startswith(session)}

    def _collect(self, id: str, present: dict[str, dict]) -> None:
        """Oldest first, so that two equal messages each get their own turn."""
        with self._guard:
            items = self._items(id)
        path = next((item.path for item in items if item.path), None) or self._transcript(id)
        size = path.stat().st_size if path else 0
        taken = self._taken(id)
        read = _claude_reply if is_claude(id) else _codex_reply
        shared = _in_two_windows(id, present)
        for item in items:
            if item.done or item.result == "sending":
                continue
            twins = item.shared or shared
            if twins and item.turn is None and (rivals := self._rivals(item)):
                if all(r.result != "sending" for r in rivals):
                    item.end(TWO_WINDOWS)
                continue
            item.path = path
            limit = size
            if item.turn is None and item.find_before is not None:
                limit = min(size, item.find_before)
            if path:
                entries = _new_entries(item, limit)
                read(item, _of_one_window(item, entries, twins) if is_claude(id) else entries, taken)
            if item.turn:
                taken.add(item.turn)
                if item.result != "sent":
                    item.result, item.message = "sent", item.message if item.done else ""
            if item.done:
                continue
            waited = time.monotonic() - item.finished_at
            if item.turn is None and item.result != "queued" and waited > FIND_SECONDS:
                item.end(NOT_FOUND if item.result == "sent" else item.message)
            elif id in present:
                item.gone_since = None
            else:
                # A session file that is just being rewritten drops out of one snapshot.
                item.gone_since = item.gone_since or time.monotonic()
                if time.monotonic() - item.gone_since > GONE_SECONDS:
                    item.end(CLOSED)


def is_claude(id: str) -> bool:
    """Whether it is a window of Claude Code, here or on another computer."""
    return inner(id).startswith("claude:")


def _in_two_windows(id: str, workers: dict[str, dict]) -> bool:
    """Whether another terminal has the same Claude Code conversation open, and so the same transcript."""
    session = id.rpartition(":")[0] + ":"
    if not is_claude(id):
        return False
    return "windows" in workers.get(id, ()) or any(other != id and other.startswith(session) for other in workers)


def _fits(text: str, screen: list[str]) -> bool:
    """Whether the box of Claude Code shows all of the text (measured on 2.1.358, 12 to 60 rows)."""
    wide = "".join("\n" if c == "\n" else "ww" if unicodedata.east_asian_width(c) in "WF" else c for c in text)
    columns = max(len(row.rstrip()) for row in screen) - 4
    needed = sum(len(textwrap.wrap(line, max(columns, 1))) or 1 for line in wide.split("\n"))
    return needed <= max(2, len(screen) // 2 - 5)


def _is_main(worker: dict) -> bool:
    source = worker["id"].partition(":")[0]
    return worker["kind"] in KINDS and "parent" not in worker and (source in (*KINDS, "codex-pid") or is_window(worker))


def _not_a_recipient(worker: dict | None, workers: dict[str, dict]) -> str | None:
    if worker is None:
        return "This session is no longer in the office."
    if "parent" in worker:
        lead = worker
        while lead and "parent" in lead:
            lead = workers.get(lead["parent"])
        ask = f"Ask its lead, {lead['name']}, instead." if lead else "Its lead has left the office."
        return f"Subagents cannot be messaged directly. {ask}"
    return None if _is_main(worker) else "Bullpen can only message Claude Code and Codex terminals."


def _groups(workers: list[dict]) -> list[list[dict]]:
    """Claude Code sessions go side by side. To find one Codex conversation, the service reads all
    Codex terminals in its folder, so those go one after another."""
    claude = [[w] for w in workers if is_claude(w["id"])]
    codex = [w for w in workers if not is_claude(w["id"])]
    return claude + ([codex] if codex else [])


def _new_entries(item: Item, limit: int) -> Iterator[dict]:
    """The complete lines up to limit that this item has not seen."""
    with open(item.path, "rb") as f:
        f.seek(item.position)
        while f.tell() < limit:
            line = f.readline()
            if not line.endswith(b"\n"):
                return
            item.position = f.tell()
            if line.strip():
                yield json.loads(line)


def _of_one_window(item: Item, entries: Iterator[dict], twins: bool) -> Iterator[dict]:
    """Two windows of one conversation write into the same file. Each entry names the one before it in its own window,
    so whatever goes back to this message is about it, and the rest is what the other window does."""
    for entry in entries:
        if item.turn is None:
            if not twins or item.prompted is None or _was_prompted(entry, item.prompted):
                yield entry
            if item.turn is None:
                continue
            if twins and "parentUuid" not in entry:
                return item.end(TWO_WINDOWS)
            item.chain.add(entry.get("uuid"))
        else:
            before = {entry.get("parentUuid"), entry.get("logicalParentUuid")} - {None}
            if twins and not before & item.chain:
                continue
            item.chain.add(entry.get("uuid"))
            yield entry


def _was_prompted(entry: dict, at: int) -> bool:
    """Whether this entry was written when its window was given a prompt at that time."""
    try:
        written = datetime.fromisoformat(entry["timestamp"]).timestamp() * 1000
    except (KeyError, ValueError, TypeError):
        return False
    return -PROMPTED_MS < written - at < PROMPTED_MS


def _claude_reply(item: Item, entries: Iterator[dict], taken: set[str]) -> None:
    for entry in entries:
        if entry.get("isSidechain") or entry.get("isMeta"):
            continue
        kind, attachment = entry.get("type"), entry.get("attachment") or {}
        queued = attachment.get("type") == "queued_command"
        if queued and attachment.get("commandMode") == "prompt":
            mine = item.turn is None and _same(_plain(attachment.get("prompt")), item.text)
            if mine and entry["uuid"] not in taken:
                item.turn = entry["uuid"]
            if item.turn:
                return item.end(SHARED)
        content = (entry.get("message") or {}).get("content")
        if kind == "user" and not _is_tool_result(content):
            text = _plain(content)
            origin = (entry.get("origin") or {}).get("kind")
            if item.turn is None:
                if origin in (None, "human") and _same(text, item.text) and entry["uuid"] not in taken:
                    item.turn = entry["uuid"]
            elif text.startswith("[Request interrupted by user"):
                return item.end(STOPPED)
            elif origin:
                return item.end_turn()
        elif item.turn is None:
            continue
        elif kind == "system" and entry.get("subtype") == "turn_duration":
            return item.end_turn()
        elif kind == "assistant":
            text = _plain(content)
            if entry.get("isApiErrorMessage"):
                return item.end(f"Claude Code reported an error: {_clip(text)}")
            if text and entry["message"].get("stop_reason") == "end_turn":
                return item.end(reply=_clip(text))
            if text:
                item.reply = _clip(text)


def _codex_reply(item: Item, entries: Iterator[dict], taken: set[str]) -> None:
    for entry in entries:
        payload = entry.get("payload") or {}
        kind = payload.get("type")
        if entry["type"] == "response_item" and kind == "message":
            meta = payload.get("internal_chat_message_metadata_passthrough") or {}
            turn = meta.get("turn_id")
            text = _plain(payload["content"])
            if payload["role"] == "user":
                if item.turn is None:
                    if turn and turn not in taken and _same(text, item.text):
                        item.turn = turn
                elif turn == item.turn and not text.startswith("<"):
                    return item.end(SHARED)
            elif payload["role"] == "assistant" and turn and turn == item.turn:
                item.reply = _clip(text)
        elif entry["type"] == "event_msg" and item.turn and payload.get("turn_id") == item.turn:
            if kind == "task_complete":
                text = payload.get("last_agent_message")
                if text:
                    item.reply = _clip(text)
                return item.end_turn()
            if kind == "turn_aborted":
                return item.end(STOPPED)


def _is_tool_result(content) -> bool:
    return isinstance(content, list) and any(b.get("type") == "tool_result" for b in content)


def _plain(content) -> str:
    if isinstance(content, str):
        return content.strip()
    texts = [b["text"] for b in content or [] if isinstance(b.get("text"), str)]
    return "\n\n".join(texts).strip()


def _same(a: str, b: str) -> bool:
    return a.split() == b.split()


def _clip(text: str) -> str:
    text = text.strip()
    if len(text) <= MAX_REPLY:
        return text
    return f"{text[:MAX_REPLY]}\n[{len(text) - MAX_REPLY:,} more characters in the terminal]"
