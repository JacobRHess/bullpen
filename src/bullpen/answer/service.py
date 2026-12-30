"""Show what a running terminal session is asking, and pass on the user's answer once.

view and reply return {"result", "worker", "message", "prompt"}. Results of view: ok, unavailable.
Results of reply:
  sent           the prompt was seen to go away, or the message to be read
  queued         Codex confirmed that it keeps the message until its current turn ends
  changed        nothing was sent, because the terminal no longer shows what the user answered
  busy           nothing was sent, because another reply to this terminal is still running
  refused        nothing was sent, because this answer does not fit the prompt
  unavailable    nothing was sent, because the terminal cannot be read or found
  unconfirmed    keys were sent, or may have been, but the effect was not seen
"""

import hashlib
import json
import logging
import re
import secrets
import sqlite3
import threading
import time
import unicodedata
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

import psutil

from bullpen.far.ids import computer, is_far
from bullpen.files import read_changing_json
from bullpen.one_desk import asking
from bullpen.redact import redact

from . import claude_prompts, codex_link, codex_prompts, console
from .codex_link import QueueError
from .console import ConsoleError

MAX_TEXT = 4000
MAX_LOGGED = 120
log = logging.getLogger("bullpen")
TEXT_LABEL = "(message)"
FILETIME_EPOCH = 11644473600
STARTED_TOLERANCE = 5
CONFIRM_SECONDS = 8.0
TYPED_SECONDS = 3.0
POLL_SECONDS = 0.25
UNSETTLED = {"unstable", "busy", "pending"}
UNFINISHED_MENTION = re.compile(r"(^|\s)@\S*$")
PUT_BACK = (
    "It had not begun to answer, so your last words stand in the box of its window again. Send or delete them there "
    "before you write to it from here."
)
STILL_SENDING = "Another reply is still being sent."
CHANGED = "The terminal shows something else now, so nothing was sent."
WITNESS = ("sessionId", "status", "waitingFor", "statusUpdatedAt")
CONSOLE_MESSAGES = {
    "gone": "This session has closed.",
    "replaced": "This session has closed.",
    "access_denied": "Windows does not let Bullpen into this terminal. Is it run as administrator?",
    "no_console": "This session has no terminal window to answer in.",
    "scrolled": "The terminal is scrolled up. Scroll it down to the end first.",
    "unstable": "The terminal keeps changing. Try again in a moment.",
    "busy": "Bullpen is still busy with this terminal. Try again in a moment.",
    "changed": CHANGED,
    "pending": "This terminal has not read an earlier key press yet. It will take it as soon as "
    "it goes on, so do not answer it again.",
    "timeout": "The terminal did not respond in time.",
    "not_allowed": "This session is not on the list Bullpen may touch.",
    "typing": "Somebody is typing in that window right now. Try again in a moment.",
    "stopped": "This Claude is suspended. Type fg in its window first.",
    "no_paste": "This terminal does not take a text right now. Look at its window.",
    "unreachable": "The other computer does not answer.",
    "turned_away": "The go-between on the other computer did not let Bullpen in.",
}


NO_PROOF = {"token": None, "call": None, "guard": None}


class Unavailable(Exception):
    pass


class Refused(Exception):
    pass


class NotConfirmed(Exception):
    pass


class Terminal:
    """look() gives the parsed prompt with a `token` that changes with every new prompt, the `call`
    it belongs to, if known, and the `guard` under which keys for this prompt may be written.

    touched is set once any key may have reached the terminal.
    """

    touched = False

    @property
    def key(self) -> tuple:
        """Which program this is. One on another computer can have the pid of one here."""
        return self.pid, self.created

    def gone(self, prompt: dict) -> bool:
        now = self.look()
        return now["kind"] != "unknown" and self.passed(prompt, now)

    def _read(self) -> list[str]:
        return self.con.read_screen(self.pid, self.created, idle=True)

    def _press(self, key: str, guard: dict) -> None:
        self._send(self.con.send_key, key, guard)

    def interrupt(self) -> str:
        """Presses Esc once, and only while the terminal still says that its turn goes on: at any other moment the
        same key would refuse a prompt or open a menu."""
        now = self.look()
        if now["kind"] in ("permission", "question"):
            raise Unavailable("It asks you something. Answer that instead.")
        if now["kind"] == "unknown":
            raise Unavailable(now["title"] or "Bullpen does not recognise what this terminal shows.")
        if now["kind"] != "busy" or not now["stop_rows"]:
            raise Unavailable("It is not at work now, so there was nothing to stop.")
        self._press("escape", now["guard"] | {"rows": now["stop_rows"]})
        if not _wait(self.has_stopped, CONFIRM_SECONDS):
            raise NotConfirmed("Esc was pressed, but it still seems to work. Look at its window.")
        return "It stopped."

    def has_stopped(self) -> bool:
        return self.look()["kind"] in ("composer", "permission", "question")

    def _send(self, function: Callable, what: str, guard: dict) -> None:
        try:
            function(self.pid, self.created, what, guard)
        except ConsoleError as e:
            self.touched = self.touched or e.may_have_sent
            raise
        self.touched = True


class ClaudeTerminal(Terminal):
    """One Claude Code session, addressed as claude:<session id>:<pid>."""

    def __init__(self, worker: dict, home: Path, con, window: int | None = None):
        _, self.session_id, pid = worker["id"].split(":")
        known = {w["pid"] for w in worker.get("windows", ())} or {worker["detail"].get("pid")}
        self.pid, self.home, self.con = window or asking(worker), home / ".claude", con
        if window is not None and window not in known:
            raise Unavailable("That window has closed.")
        if self.pid not in known:
            raise ValueError("the worker and its process differ")
        self.created = self._started()
        self._session()

    def _started(self) -> float:
        return _created(self.pid)

    def _session(self) -> dict:
        try:
            session = read_changing_json(self.home / "sessions" / f"{self.pid}.json")
        except FileNotFoundError:
            raise Unavailable("This session has closed.") from None
        except (PermissionError, json.JSONDecodeError):
            raise Unavailable("This session is just changing. Try again in a moment.") from None
        if session["sessionId"] != self.session_id:
            raise Unavailable("This terminal has moved on to another conversation.")
        ticks = session.get("procStart")
        started = int(ticks) / 1e7 - FILETIME_EPOCH if ticks else session["startedAt"] / 1000
        if abs(started - self.created) > STARTED_TOLERANCE:
            raise Unavailable("This session has closed.")
        return session

    def look(self) -> dict:
        prompt = claude_prompts.parse(self._read())
        if prompt["kind"] == "unknown":
            return prompt | NO_PROOF
        transcript = next((self.home / "projects").glob(f"*/{self.session_id}.jsonl"), None)
        session = self._session()
        prompt = claude_prompts.settled(prompt, session)
        proof = claude_prompts.evidence(prompt, session, transcript)
        if not proof["confirmed"]:
            return _unknown(f"Not certain what this terminal shows: {proof['reason']}")
        path = str(self.home / "sessions" / f"{self.pid}.json")
        witness = {"path": path, "fields": {name: session.get(name) for name in WITNESS}}
        guard = {"rows": prompt["rows"], "ignore": "", "file": witness}
        return prompt | {"token": proof["token"], "call": proof["call"], "guard": guard}

    def interrupt(self) -> str:
        said = super().interrupt()
        kept = _wait(lambda: claude_prompts.field(self._read()), TYPED_SECONDS)
        if kept and kept["text"] and self.look()["kind"] == "unknown":
            return f"{said} {PUT_BACK}"
        return said

    def has_stopped(self) -> bool:
        # Stopped early, it puts the user's last words back into its box, which look() cannot tell from a draft.
        return self._session().get("status") not in ("busy", None)

    def takes_text(self, prompt: dict) -> bool:
        # While Claude works, a permission prompt can open under the text and take it as an answer.
        return prompt["kind"] == "composer" or prompt["text_option"] is not None

    def choose(self, prompt: dict, option: str) -> None:
        keys, now = claude_prompts.keys(prompt, option), prompt
        while keys:
            key, *keys = keys
            self._press(key, now["guard"])
            if keys:
                now = _wait(partial(self._moved, prompt, option, keys), TYPED_SECONDS)
                if not now:
                    raise NotConfirmed("The selection moved, but was not confirmed.")

    def _moved(self, prompt: dict, option: str, keys: list[str]) -> dict | None:
        now = self.look()
        same = claude_prompts.same(now, prompt) and now["token"] == prompt["token"]
        return now if same and claude_prompts.keys(now, option) == keys else None

    def passed(self, prompt: dict, now: dict) -> bool:
        """Whether now, a known screen, proves that the prompt is over."""
        if now["kind"] not in ("permission", "question"):
            return now["token"] != prompt["token"]
        known = prompt["call"] is not None
        if claude_prompts.same(now, prompt):
            # Claude Code can write a new time for the same prompt, so only its tool call is proof.
            return known and now["call"] != prompt["call"]
        if now["kind"] == prompt["kind"] == "permission":
            another = not (known and now["call"] == prompt["call"])
            return another and now["token"] != prompt["token"]
        return True

    def write(self, prompt: dict, text: str) -> str:
        _check_claude_text(text)
        guard = prompt["guard"]
        for key in claude_prompts.text_keys(prompt):
            self._press(key, guard)
            guard = _wait(lambda: self._holds(prompt, ""), TYPED_SECONDS)
            if not guard:
                raise NotConfirmed("The text field did not open, so the text was not typed.")
        self._send(self.con.send_text, text, guard)
        guard = _wait(lambda: self._holds(prompt, text), TYPED_SECONDS)
        if not guard:
            raise NotConfirmed("The text was typed, but not submitted. Finish it in the terminal.")
        self._press("enter", guard)
        if not _wait(lambda: self.gone(prompt) or self._left(prompt, text), CONFIRM_SECONDS):
            raise NotConfirmed("Enter was pressed, but the text was not seen to be accepted.")
        return "sent"

    def _left(self, prompt: dict, text: str) -> bool:
        """While helpers run, the session file says busy before and after, so the empty box is what tells."""
        if not prompt["behind"] or self.look()["kind"] not in ("composer", "busy"):
            return False
        field = claude_prompts.field(self._read())
        return bool(field) and not claude_prompts.same_text(field["text"], text)

    def _holds(self, prompt: dict, text: str) -> dict | None:
        """The guard for the next key, if this prompt's own text field is open and holds the text.

        The guard keeps the prompt's own witness: no other prompt may have come up since.
        """
        field = claude_prompts.field(self._read())
        if not field or not claude_prompts.same(field, prompt | {"options": []}):
            return None
        if not claude_prompts.same_text(field["text"], text):
            return None
        return prompt["guard"] | {"rows": field["rows"]}


class CodexTerminal(Terminal):
    """A Codex conversation (codex:<thread id>), or a terminal without one (codex-pid:<pid>)."""

    def __init__(self, worker: dict, home: Path, con, window: int | None = None):
        self.home, self.con, self.thread = home / ".codex", con, None
        kind, name = worker["id"].split(":")
        if kind == "codex":
            self.thread = name
            found = codex_link.find_terminal(name, self.home, con.read_screen)
            if found is None and not codex_link.has_window(name, self.home):
                raise Unavailable("No open window shows this Codex conversation. Open it with: codex resume")
            if found is None:
                raise Unavailable("Bullpen cannot tell for certain which terminal shows this Codex conversation.")
            self.terminal = found
        else:
            self.terminal = codex_link.Terminal(int(name), _created(int(name)))
            if abs(self.terminal.created * 1000 - worker["detail"]["started"]) > 1:
                raise Unavailable("This session has closed.")
        self.pid, self.created = self.terminal.pid, self.terminal.created

    def look(self) -> dict:
        prompt = codex_prompts.parse(self._read())
        guard = {"rows": prompt["rows"], "ignore": codex_prompts.BLINKING, "file": None}
        return prompt | NO_PROOF | {"guard": guard}

    def takes_text(self, prompt: dict) -> bool:
        return (
            self.thread is not None
            and prompt["kind"] in ("composer", "busy")
            and codex_link.can_queue(self.thread, self.home)
        )

    def choose(self, prompt: dict, option: str) -> None:
        (key,) = codex_prompts.option_keys(prompt, option)
        self._press(key, prompt["guard"])

    def passed(self, prompt: dict, now: dict) -> bool:
        return not codex_prompts.same(now, prompt)

    def write(self, prompt: dict, text: str) -> str:
        since = codex_link.progress(self.thread, self.home)
        message = codex_link.queue_message(self.terminal, self.thread, text)
        read = partial(codex_link.was_read, self.thread, text, since, self.home)
        try:
            if _wait(read, CONFIRM_SECONDS):
                return "sent"
            if codex_link.is_queued(message, self.home):
                return "queued"
        except (OSError, ValueError, sqlite3.Error) as e:
            log.warning("Codex took a message, but its files could not be read: %s", type(e).__name__)
            raise NotConfirmed("Codex took the message, but Bullpen could not check whether it was read.") from e
        raise NotConfirmed("Codex took the message, but was not seen to read it.")


TERMINALS = {"claude": ClaudeTerminal, "codex": CodexTerminal, "codex-pid": CodexTerminal}


class AnswerService:
    """snapshot returns the collector's state: the only source of worker ids and processes."""

    def __init__(self, snapshot: Callable[[], dict], log_file: Path, home: Path, con=console):
        self.snapshot, self.log_file, self.home, self.con = snapshot, log_file, home, con
        self._salt = secrets.token_hex(16)
        self._guard = threading.Lock()
        self._replying: set[tuple] = set()
        # {name in ids: Computer}, for the windows there.
        self.far: dict = {}
        self._sends: dict[tuple, int] = {}
        self._unsure: dict[tuple, dict] = {}

    def view(self, worker: str, window: int | None = None) -> dict:
        """Of a conversation in several windows: that one, or the one that asks something."""
        try:
            terminal = self._find(worker, window)
            return self._result("ok", worker, "", self._shown(terminal, self._look(terminal)))
        except (Unavailable, ConsoleError) as e:
            return self._result("unavailable", worker, _explain(e))

    def reply(
        self,
        worker: str,
        fingerprint: str,
        option: str | None = None,
        text: str | None = None,
        window: int | None = None,
    ) -> dict:
        if (option is None) == (text is None):
            raise ValueError("a reply is either an option or a text")
        try:
            terminal = self._find(worker, window)
        except (Unavailable, ConsoleError) as e:
            return self._result("unavailable", worker, _explain(e))
        with self._guard:
            if terminal.key in self._replying:
                return self._result("busy", worker, STILL_SENDING)
            self._replying.add(terminal.key)
        try:
            return self._reply(terminal, worker, fingerprint, option, text)
        finally:
            with self._guard:
                self._replying.remove(terminal.key)

    def interrupt(self, worker: str, window: int | None = None) -> str:
        """Stops the turn of this terminal. Raises Unavailable or NotConfirmed, with a message for the user."""
        terminal = self._find(worker, window)
        with self._guard:
            if terminal.key in self._replying:
                raise Unavailable(STILL_SENDING)
            self._replying.add(terminal.key)
        try:
            self._log(worker, "(stop)", "sending")
            said = terminal.interrupt()
            self._log(worker, "(stop)", "sent")
            return said
        finally:
            with self._guard:
                self._replying.remove(terminal.key)

    def _reply(self, terminal, worker, fingerprint, option, text) -> dict:
        try:
            prompt = self._look(terminal)
            shown = self._shown(terminal, prompt)
        except (Unavailable, ConsoleError) as e:
            return self._result("unavailable", worker, _explain(e))
        if not secrets.compare_digest(shown["fingerprint"].encode(), fingerprint.encode()):
            return self._result("changed", worker, CHANGED, shown)
        try:
            if text is None:
                label = _label(shown, option)
            else:
                label, text = TEXT_LABEL, _clean_text(shown, text)
        except Refused as e:
            return self._result("refused", worker, str(e), shown)

        self._log(worker, label, "sending")
        key = terminal.key
        self._sends[key] = self._sends.get(key, 0) + 1
        result, message = self._send(terminal, prompt, option, text)
        # Before the log, whose failure must not make Bullpen forget that this prompt may have its answer.
        if result == "unconfirmed" and prompt["kind"] in ("permission", "question"):
            self._unsure[key] = prompt
        self._log(worker, label, result)
        try:
            after = self._shown(terminal, self._look(terminal))
        except (Unavailable, ConsoleError) as e:
            after = None
            if result == "unconfirmed" and getattr(e, "code", None) == "pending":
                message = _explain(e)
        return self._result(result, worker, message, after)

    def _look(self, terminal) -> dict:
        """A program that hangs still shows a prompt whose answer it will read later, and would take
        a second answer for its next prompt. So a prompt gets no second one."""
        key, now = terminal.key, terminal.look()
        answered = self._unsure.get(key)
        if answered and now["kind"] != "unknown":
            if not terminal.passed(answered, now):
                raise Unavailable(
                    "Bullpen has already sent an answer to this prompt, but the terminal has not "
                    "reacted to it. Finish it in the terminal itself."
                )
            del self._unsure[key]
        return now

    def _send(self, terminal, prompt, option, text) -> tuple[str, str]:
        try:
            if text is not None:
                result = terminal.write(prompt, text)
                return result, "Queued. Codex reads it next." if result == "queued" else "Sent."
            terminal.choose(prompt, option)
        except Refused as e:
            return "refused", str(e)
        except NotConfirmed as e:
            return "unconfirmed", str(e)
        except QueueError as e:
            if e.may_have_queued:
                return "unconfirmed", "Codex may have taken the message. Check the terminal."
            return "unavailable", "Codex did not take the message."
        except (Unavailable, ConsoleError) as e:
            changed = getattr(e, "code", None) == "changed"
            if not terminal.touched:
                return "changed" if changed else "unavailable", _explain(e)
            if changed:
                return "unconfirmed", "The terminal changed halfway, so the rest was not sent."
            return "unconfirmed", f"{_explain(e)} The answer may have arrived."
        try:
            gone = _wait(lambda: terminal.gone(prompt), CONFIRM_SECONDS)
        except (Unavailable, ConsoleError) as e:
            return "unconfirmed", f"The answer was sent, but its effect was not seen. {_explain(e)}"
        if gone:
            return "sent", "Sent."
        return "unconfirmed", "The answer was sent, but the prompt was not seen to go away."

    def _find(self, worker: str, window: int | None = None):
        found = [w for w in self.snapshot()["workers"] if w["id"] == worker]
        if len(found) != 1:
            raise Unavailable("This session is no longer in the office.")
        if is_far(worker):
            if (there := self.far.get(computer(worker))) is None:
                raise Unavailable("Bullpen does not know that computer.")
            return there.terminal(found[0], window)
        make = TERMINALS.get(worker.split(":", 1)[0])
        if make is None:
            raise Unavailable("Bullpen can only answer Claude Code and Codex terminals.")
        return make(found[0], self.home, self.con, window)

    def _shown(self, terminal, prompt: dict) -> dict:
        """The prompt for the page. Its fingerprint also covers the evidence token and the number of
        sends, so a repeated request can never answer an identical prompt that comes next."""
        sends = self._sends.get(terminal.key, 0)
        parts = [self._salt, *terminal.key, sends]
        parts += [prompt["token"], prompt["fingerprint"]]
        return {
            "kind": prompt["kind"],
            "title": prompt["title"],
            "body": prompt["body"],
            "options": prompt["options"],
            "multi": prompt.get("multi", False),
            "takes_text": prompt["kind"] != "unknown" and terminal.takes_text(prompt),
            "fingerprint": hashlib.sha256(json.dumps(parts).encode()).hexdigest(),
        }

    def _result(self, result: str, worker: str, message: str, prompt: dict | None = None) -> dict:
        return {"result": result, "worker": worker, "message": message, "prompt": prompt}

    def _log(self, worker: str, label: str, outcome: str) -> None:
        entry = {
            "time": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "session": worker,
            # A label can quote part of the command it is about.
            "option": redact(label)[:MAX_LOGGED],
            "outcome": outcome,
        }
        with self._guard, open(self.log_file, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(entry) + "\n")


def _created(pid: int) -> float:
    try:
        return psutil.Process(pid).create_time()
    except psutil.NoSuchProcess:
        raise Unavailable("This session has closed.") from None


def _wait(check: Callable, seconds: float):
    """What check returns, as soon as that is true. Only reads are repeated here, never a send."""
    deadline = time.monotonic() + seconds
    while True:
        try:
            if found := check():
                return found
        except ConsoleError as e:
            if e.code not in UNSETTLED:
                raise
        if time.monotonic() > deadline:
            return False
        time.sleep(POLL_SECONDS)


def _label(shown: dict, option: str) -> str:
    if shown["kind"] in ("permission", "question"):
        for o in shown["options"]:
            if o["id"] == option:
                return o["label"]
    raise Refused("This option is not on offer.")


def _clean_text(shown: dict, text: str) -> str:
    text = text.replace("\r\n", "\n").strip()
    if not shown["takes_text"]:
        raise Refused("This terminal does not take a message right now.")
    if not text:
        raise Refused("There is no text to send.")
    if len(text) > MAX_TEXT:
        raise Refused(f"The message is longer than {MAX_TEXT} characters.")
    if any(c != "\n" and unicodedata.category(c) in ("Cc", "Cs", "Cf") for c in text):
        raise Refused("The message contains characters that cannot be typed.")
    return text


def _check_claude_text(text: str) -> None:
    if text[0] in "/!#&":
        raise Refused("Type messages that start with / ! # or & in the terminal itself.")
    if UNFINISHED_MENTION.search(text):
        raise Refused("A message cannot end with an @ mention, because Enter would complete it.")
    if any(ord(c) > 0xFFFF for c in text):
        raise Refused("Emoji cannot be checked on the screen. Send the message without them.")


def untypeable(text: str) -> str:
    """Why Claude Code could never be given this text, or an empty text. For a message that has to wait."""
    try:
        _check_claude_text(_clean_text({"takes_text": True}, text))
    except Refused as e:
        return str(e)
    return ""


def _unknown(title: str) -> dict:
    empty = {"kind": "unknown", "title": title, "body": "", "options": [], "fingerprint": ""}
    return empty | NO_PROOF


def _explain(error: Exception) -> str:
    if isinstance(error, ConsoleError):
        return CONSOLE_MESSAGES.get(error.code, f"Bullpen could not use the terminal ({error.code}).")
    return str(error)
