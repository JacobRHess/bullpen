"""Bullpen's own conversations with Claude Code and OpenCode on another computer.

Each message starts the program there once and continues the same conversation. The text goes in through stdin and never
becomes part of a command. Nobody there can answer a question for permission, so both programs refuse what needs one.
"""

import json
import logging
import re
import subprocess
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path

from bullpen.collect import worker
from bullpen.crew.reach import (
    HALTED,
    NO_TEXT,
    OVER,
    STILL_ANSWERING,
    CannotReach,
    Note,
    Unsure,
    _clip,
    as_ask,
)
from bullpen.manager.manager import stop

log = logging.getLogger("bullpen")

HALT_SECONDS = 10
DESK_SECONDS = 30 * 60
MOST_LINE = 48 << 20
START = 'cd ~/work 2>/dev/null || cd ~; PATH="$HOME/.local/bin:$HOME/.npm-global/bin:$HOME/.opencode/bin:$PATH" exec '
COMMAND = "Commands that begin with / or ! only work in a window of Claude Code itself."

OPENCODE = Path(__file__).with_name("_opencode.py")


class CannotStart(Exception):
    """Nothing could be run on the other computer, and the text says why."""


class Desk:
    """start takes a command for the other computer and gives a Popen. kept remembers the conversation."""

    kind = tool = how = gone = ""
    form: re.Pattern
    # Whether stdin stays open, for answers to what it asks.
    asks = False

    def __init__(self, place: str, start: Callable, kept: Path):
        self.place, self.start, self.kept = place, start, kept
        self.id, self.name = f"{self.kind}-desk", f"{self.tool.removesuffix(' Code')} on {place}"
        self._lock = threading.Lock()
        self._process = None
        self._at: int | None = None
        self.session, self.used = self._remembered()

    # The conversation ---------------------------------------------------------------------------------

    def fresh(self) -> str | None:
        return None

    def _remembered(self) -> tuple[str | None, bool]:
        try:
            id = json.loads(self.kept.read_text(encoding="utf-8"))["session"]
            if self.form.fullmatch(id):
                return id, True
            log.warning("%s has no usable session, so a new conversation begins", self.kept)
        except FileNotFoundError:
            pass
        except (ValueError, KeyError, TypeError) as e:
            log.warning("%s cannot be read (%s), so a new conversation begins", self.kept, type(e).__name__)
        return self.fresh(), False

    def _remember(self, session: str) -> None:
        if self.used:
            return
        if not isinstance(session, str) or not self.form.fullmatch(session):
            raise ValueError("a session has an odd id")
        self.kept.write_text(json.dumps({"session": session}), encoding="utf-8")
        self.session, self.used = session, True

    def waiting(self) -> bool:
        """Whether it asks the user for permission right now."""
        return False

    # What the office shows ----------------------------------------------------------------------------

    @property
    def busy(self) -> bool:
        return self._lock.locked()

    def worker(self) -> dict:
        doing = "Answering you" if self.busy else None if self.used else "Waiting for your first message"
        state = "waiting" if self.waiting() else "working" if self.busy else "idle"
        if state == "waiting":
            doing = "Needs your permission"
        w = worker(self.id, self.kind, self.name, state, self._at, doing, tool=self.tool) | {"session": self.session}
        return w if self.used else w | {"transcript": False}

    # Talking ------------------------------------------------------------------------------------------

    def command(self) -> str:
        raise NotImplementedError

    def hear(self, event: dict, note: Note, parts: list[str]) -> str | None:
        """Takes in one line of the answer. Gives how it ended, "" for well, or None while it goes on."""
        raise NotImplementedError

    def body(self, note: Note) -> str:
        return note.text

    def failed(self, note: Note, said: list[str]) -> None:
        """It ended without saying how. Ends the note or raises."""
        if self.used and self.gone and self.gone in " ".join(said):
            self.kept.unlink(missing_ok=True)
            self.session, self.used = self.fresh(), False
            raise CannotReach("That conversation is no longer there. Send it again, and a new one begins.")
        why = f"{self.name} ended without an answer. {said[-1][:200] if said else ''}".strip()
        raise (Unsure if note.result == "sent" else CannotReach)(why)

    def close(self) -> None:
        if self._process:
            stop(self._process)

    halted = False

    def halt(self) -> str:
        """The user ends this answer. With the connection its program there ends too, at its next word at the latest."""
        if not (process := self._process):
            raise CannotReach("It is not answering you now, so there was nothing to stop.")
        self.halted = True
        stop(process)
        return f"Its answer ends here. On {self.place} the step that it was at may still be finished."

    def tell(self, note: Note) -> None:
        if not self._lock.acquire(blocking=False):
            raise CannotReach(f"{self.name} {STILL_ANSWERING}")
        try:
            self._ask(note)
        finally:
            self._at = int(time.time() * 1000)
            self._process, self.halted = None, False
            self._lock.release()

    def _ask(self, note: Note) -> None:
        try:
            self._process = process = self.start(START + self.command())
        except (OSError, CannotStart) as e:
            raise CannotReach(f"The connection to {self.place} could not be started. {e}") from None
        late = threading.Timer(DESK_SECONDS, stop, [process])
        late.start()
        note.message = f"Waiting for {self.name}."
        parts, end = [], None
        try:
            process.stdin.write(self.body(note).encode())
            if self.asks:
                process.stdin.flush()
            else:
                process.stdin.close()
            for line in iter(lambda: process.stdout.readline(MOST_LINE), b""):
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                end = self.hear(event, note, parts)
                if parts:
                    note.reply, note.message = _clip("\n\n".join(parts)), ""
                if end is not None:
                    break
        except OSError:
            pass  # it ended early, which the missing end says below
        finally:
            late.cancel()
            note.asks = {}
            stop(process)
        if self.halted:
            return note.end(HALTED, note.reply, note.result if note.result == "sent" else "unconfirmed")
        if end is None:
            said = process.stderr.read(4000).decode("utf-8", "replace").strip().splitlines()
            return self.failed(note, said)
        if end:
            return note.end(f"{self.tool} reported an error: {_clip(end)}", note.reply)
        note.end("" if note.reply else NO_TEXT, note.reply)


class ClaudeDesk(Desk):
    kind, tool, gone = "claude", "Claude Code", "No conversation found"
    form = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
    how = (
        "Bullpen hands it to Claude Code on {name}, in a conversation of its own. It can read there, but whatever "
        "needs your permission is refused."
    )

    def fresh(self) -> str:
        return str(uuid.uuid4())

    def command(self) -> str:
        way = "--resume" if self.used else "--session-id"
        return f"claude -p --output-format stream-json --verbose --permission-mode default {way} {self.session}"

    def tell(self, note: Note) -> None:
        if note.text.startswith(("/", "!")):
            raise CannotReach(COMMAND)
        super().tell(note)

    def hear(self, event: dict, note: Note, parts: list[str]) -> str | None:
        if event.get("type") == "system" and event.get("subtype") == "init":
            note.result = "sent"
            self._remember(self.session)
        elif event.get("type") == "assistant":
            content = event["message"]["content"]
            if said := "\n".join(b["text"] for b in content if b.get("type") == "text").strip():
                parts.append(said)
        elif event.get("type") == "result":
            said = str(event.get("result") or "")
            if event.get("is_error"):
                return said or "It gave no reason."
            if said:
                parts[:] = [said]
            return ""
        return None


class OpenCodeDesk(Desk):
    """_opencode.py runs at the other end, for as long as one answer takes."""

    kind, tool = "opencode", "OpenCode"
    form = re.compile(r"ses_\w{4,60}", re.A)
    asks = True
    folder, agent = "", None
    how = (
        "Bullpen hands it to OpenCode on {name}, in a conversation of its own, with the model that is set there. If it "
        "needs your permission, it asks you here."
    )

    def command(self) -> str:
        return f"python3 -I -u -c 'import sys;exec(sys.stdin.read({len(OPENCODE.read_text(encoding='ascii'))}))'"

    def body(self, note: Note) -> str:
        session = self.session if self.used else None
        order = {"folder": self.folder, "session": session, "title": "Bullpen", "agent": self.agent, "text": note.text}
        self._note = note
        return OPENCODE.read_text(encoding="ascii") + json.dumps(order) + "\n"

    def hear(self, event: dict, note: Note, parts: list[str]) -> str | None:
        if "session" in event:
            self._remember(event["session"])
        elif "took" in event:
            note.result = "sent"
        elif "ask" in event:
            ask = event["ask"]
            note.asks |= {str(ask["id"]): as_ask(str(ask["id"]), str(ask["what"]), str(ask["detail"]))}
        elif "answered" in event:
            note.asks = {k: v for k, v in note.asks.items() if k != event["answered"]}
        elif "gone" in event:
            self._forget()
            raise CannotReach(self.lost)
        elif "end" in event:
            last = str(event.get("last") or "")
            if last and last not in "\n\n".join(parts):
                parts.append(last)
            return str(event["end"])
        elif text := str(event.get("text") or ""):
            parts.append(text)
        return None

    lost = "That conversation is no longer there. Send it again, and a new one begins."

    def _forget(self) -> None:
        self.kept.unlink(missing_ok=True)
        self.session, self.used = self.fresh(), False

    def waiting(self) -> bool:
        return self.busy and bool(self._note and self._note.asks)

    _note: Note | None = None

    def allow(self, ask: str, yes: bool) -> None:
        """Passes on what the user pressed. Raises CannotReach if it no longer asks that."""
        note, process = self._note, self._process
        known = note.asks.get(ask) if note else None
        if not process or not known or (yes and not known["whole"]):
            raise CannotReach(OVER)
        try:
            process.stdin.write((json.dumps({"allow": ask, "yes": yes}) + "\n").encode())
            process.stdin.flush()
        except (OSError, ValueError):
            raise CannotReach(OVER) from None
        note.asks = {k: v for k, v in note.asks.items() if k != ask}


class OpenCodeChat(OpenCodeDesk):
    """A conversation that is open in a window without a port. OpenCode is started a second time to go on with it."""

    lost = "That conversation is no longer there."
    how = (
        "Bullpen adds it to this conversation on {name}, with the model it used last, and the answer comes here. The "
        "window there may show both only once you open the conversation again. If it needs your permission, it asks "
        "you here."
    )

    def __init__(self, place: str, start: Callable, session: str):
        self.place, self.start, self.session = place, start, session
        self.name, self.used = f"That conversation on {place}", True
        # Without the agent, a conversation that only plans would go on as one that edits.
        self.agent: str | None = None
        self.folder, self.working = "", False
        self._lock, self._process, self._at = threading.Lock(), None, None

    def _forget(self) -> None:
        pass

    def tell(self, note: Note) -> None:
        if self.working:
            raise CannotReach(f"{self.name} {STILL_ANSWERING}")
        super().tell(note)


class OpenCodeWindow(Desk):
    """A window of OpenCode that was started with a port, so its open conversation can be written into."""

    kind, tool = "opencode", "OpenCode"
    how = (
        "It goes into the OpenCode window that is open on {name}, and you see it there too. If it asks for permission, "
        "answer in that window."
    )

    def __init__(self, place: str, start: Callable, session: str):
        self.place, self.start, self.session = place, start, session
        self.name = f"That window on {place}"
        self.port: int | None = None
        self.agent: str | None = None
        self._lock, self._process = threading.Lock(), None

    def command(self) -> str:
        return (
            "curl -sS --noproxy '*' --fail-with-body -X POST -H 'Content-Type: application/json' --data-binary @- "
            f"http://127.0.0.1:{self.port}/session/{self.session}/message"
        )

    def halt(self) -> str:
        if not self._process:
            return super().halt()
        try:
            asked = self.start(self.command().replace("/message", "/abort").replace("--data-binary @- ", "-d '{}' "))
            asked.stdin.close()
            asked.wait(HALT_SECONDS)
        except (OSError, CannotStart, subprocess.TimeoutExpired):
            log.warning("%s could not be told to stop", self.name)
        super().halt()
        return "Its window was told to stop. Look there if it goes on."

    def body(self, note: Note) -> str:
        # Without the agent, a conversation that only plans would go on as one that edits.
        agent = {"agent": self.agent} if self.agent else {}
        return json.dumps(agent | {"parts": [{"type": "text", "text": note.text}]})

    def hear(self, event: dict, note: Note, parts: list[str]) -> str:
        error = (event.get("info") or {}).get("error") or ("info" not in event and event)
        if error:
            return str((error.get("data") or {}).get("message") or error.get("name") or "It gave no reason.")
        note.result = "sent"
        texts = [p["text"] for p in event["parts"] if p.get("type") == "text" and not p.get("synthetic")]
        parts.append("\n\n".join(texts).strip())
        return ""

    def failed(self, note: Note, said: list[str]) -> None:
        if "curl: (7)" in " ".join(said):
            raise CannotReach("That window is no longer open, or it was started without a port.")
        raise Unsure("The connection ended before an answer came. Check that window before you send it again.")
