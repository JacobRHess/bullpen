"""Chudlings that are not Claude: Codex, a model in Ollama, or a free model of OpenCode.

Only Claude Code can be told which files of a project stay closed. So these get no tools at all, as on the council.
They name the files they want, and Bullpen itself reads those out to them: only from its own list of the open files
of that project, and each one is checked again for secrets at that moment.

Reader(ask, member, prompt, folder, closed) stands in for the Process of a Claude helper: lines() yields the same
kind of events, stop() ends it early, and close() returns what went wrong.
"""

import json
import os
import threading
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path

from bullpen.collect import ask_local
from bullpen.council_members import OLLAMA, Call, Member, Members, NoAnswer, Talk
from bullpen.files import open_shared
from bullpen.hire import CannotStart
from bullpen.manager.manager import Refused

from .closed import CODE, Closed, has_secret
from .crew import MAX_FINDINGS, SECRET_FILES, SYSTEM, Checker, Helper

KINDS = ("claude", "codex", "opencode", "ollama")
CALLED = {"claude": "Claude", "codex": "Codex", "opencode": "OpenCode", "ollama": "Ollama"}
USES = {
    "codex": "Codex uses your ChatGPT plan, for one search each, or up to 3 looks beside an agent",
    "opencode": "OpenCode uses a free model in the cloud, and some of those keep what they read",
    "ollama": "The Ollama model runs on this PC",
}
TURNS = 4
MOST_READ = 6
MOST_HITS = 40
MOST_LISTED = 600
# Characters of project text that a model gets in all, and of one file.
ROOM = {"ollama": (24_000, 8_000)}
CLOUD_ROOM = 120_000, 30_000

ORDERS = (
    SYSTEM
    + f"""
You have no tools. Bullpen reads for you, and the JSON object also has files (the open files of the project), \
opened (what you asked for so far, with line numbers), hits (where the words you searched for stand) and \
turns_left (how often you can still ask).

- To see more, set read to up to {MOST_READ} names copied from files, or search to one plain word or phrase, and \
leave say empty and findings empty. You are asked again with what was found.
- When you know enough, or turns_left is 0, leave read and search empty and give say and findings.
- line is the number that stands before that line in opened. Give at most {MAX_FINDINGS} findings.
"""
)

SCHEMA = {
    "type": "object",
    "properties": {
        "read": {"type": "array", "items": {"type": "string"}},
        "search": {"type": "string"},
        "say": {"type": "string"},
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "file": {"type": "string"},
                    "line": {"type": "integer"},
                    "detail": {"type": "string"},
                    "job": {"type": ["string", "null"]},
                    "settled_by": {"type": ["integer", "null"]},
                },
                "required": ["title", "file", "line", "detail", "job", "settled_by"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["read", "search", "say", "findings"],
    "additionalProperties": False,
}


class Shelf:
    """The open files of one project, by their names relative to its folder."""

    def __init__(self, folder: Path, closed: Closed):
        self.folder = folder
        self.checker = Checker(SECRET_FILES)
        self.names = self._open(closed)

    def _open(self, closed: Closed) -> list[str]:
        found = []
        for here, folders, files in os.walk(self.folder):
            at = Path(here).relative_to(self.folder).as_posix()
            at = "" if at == "." else f"{at}/"
            folders[:] = sorted(
                f
                for f in folders
                if at + f not in closed.folders
                and at + f not in closed.files
                and f.lower() not in self.checker.folder_names
            )
            found += [at + f for f in sorted(files) if at + f not in closed.files]
        return found

    def read(self, name: str) -> str | None:
        """The text now, or None if it is not one of the open files or must stay closed after all."""
        if name not in self.names:
            return None
        path = self.folder / name
        try:
            if path.resolve(strict=True) != self.folder.resolve(strict=True) / name:
                return None
            with open_shared(path) as f:
                data = f.read(self.checker.most + 1)
        except (OSError, ValueError):
            return None
        if len(data) > self.checker.most or b"\0" in data or has_secret(data, bool(CODE.search(name))):
            return None
        return data.decode("utf-8", "replace")

    def search(self, words: str) -> list[str]:
        hits, wanted = [], words.lower()
        for name in self.names:
            for number, line in enumerate((self.read(name) or "").splitlines(), 1):
                if wanted in line.lower():
                    hits.append(f"{name}:{number}: {line.strip()[:200]}")
                    if len(hits) == MOST_HITS:
                        return hits
        return hits


class Reader:
    pid = None

    def __init__(self, ask: Callable, member: Member, prompt: str, folder: Path, closed: Closed):
        self.ask, self.member, self.folder, self.closed = ask, member, folder, closed
        self.asked = json.loads(prompt)
        self.talk, self.over = Talk(uuid.uuid4().hex), False
        # What the user said since it was sent. None once it takes nothing any more.
        self._words: list[str] | None = []
        self._guard = threading.Lock()

    def stop(self) -> None:
        self.talk.stop()

    def tell(self, text: str) -> bool:
        """It reads this with its next question. text is JSON with user_says."""
        with self._guard:
            if self._words is None:
                return False
            self._words.append(text)
            return True

    def hush(self) -> None:
        with self._guard:
            self._words = None

    def _hear(self) -> Iterator[dict]:
        with self._guard:
            new, self._words = self._words or [], None if self._words is None else []
        for text in new:
            self.asked["user_says"] = [*(self.asked.get("user_says") or []), json.loads(text)["user_says"]]
            yield {"type": "user", "isReplay": True, "message": {"content": text}}

    def close(self) -> str:
        self.over = True
        return ""

    def lines(self) -> Iterator[bytes]:
        try:
            for event in self._work():
                if self.talk.stopped:
                    return
                yield json.dumps(event).encode()
        except NoAnswer as e:
            if not self.talk.stopped:
                yield json.dumps({"type": "result", "subtype": "error", "why": str(e)}).encode()

    def _work(self) -> Iterator[dict]:
        yield {"type": "system", "subtype": "init", "model": self.member.model or self.member.name}
        shelf = Shelf(self.folder, self.closed)
        room, of_one = ROOM.get(self.member.kind, CLOUD_ROOM)
        room -= len(json.dumps(self.asked.get("known")))
        opened, hits = {}, {}
        listed = []
        for name in shelf.names[:MOST_LISTED]:
            room -= len(name) + 4
            if room < of_one:
                break
            listed.append(name)
        turns = list(reversed(range(TURNS)))
        while turns:
            left = turns.pop(0)
            yield from self._hear()
            material = self.asked | {"files": listed, "files_not_listed": len(shelf.names) - len(listed)}
            material |= {"opened": opened, "hits": hits, "turns_left": left}
            data = self.ask(self.member, Call(ORDERS, material, 0, SCHEMA), self.talk).data
            if self.talk.stopped:
                return
            read, search = data.get("read"), data.get("search")
            if not isinstance(read, list) or not isinstance(search, str):
                raise NoAnswer("Its answer came in a form that Bullpen cannot read.")
            read = [n.replace("\\", "/").removeprefix("./") for n in read if isinstance(n, str)][:MOST_READ]
            if not left or not (read or search.strip()):
                yield {"type": "result", "subtype": "success", "is_error": False} | {
                    "structured_output": {k: data.get(k) for k in ("say", "findings")}
                }
                with self._guard:
                    if not self._words:
                        self._words = None
                        return
                turns = list(reversed(range(TURNS)))
                continue
            for name in read:
                text = shelf.read(name)
                shown = text is not None and room > 0 and name not in opened
                if shown:
                    numbered = "\n".join(f"{n} {line}" for n, line in enumerate(text.splitlines(), 1))
                    opened[name] = numbered[: min(of_one, room)]
                    room -= len(opened[name])
                yield from self._step("Read", {"file_path": str(self.folder / name)}, opened.get(name), name in opened)
                if not shown and name not in opened:
                    opened[name] = "[This file cannot be opened here.]"
            if words := search.strip()[:200]:
                found = "\n".join(shelf.search(words))[: max(0, room)]
                hits[words] = found or "[Nothing found.]"
                room -= len(found)
                yield from self._step("Grep", {"pattern": words}, hits[words], True)

    @staticmethod
    def _step(tool: str, args: dict, result: str | None, worked: bool) -> Iterator[dict]:
        id, at = uuid.uuid4().hex, Helper.now()
        call = {"type": "tool_use", "id": id, "name": tool, "input": args}
        yield {"type": "assistant", "timestamp": at, "message": {"content": [call]}}
        back = {"type": "tool_result", "tool_use_id": id, "is_error": not worked}
        back["content"] = result if worked else "This file cannot be opened here."
        yield {"type": "user", "timestamp": Helper.now(), "message": {"content": [back]}}


class Others:
    """Which other AIs can send chudlings, and the ones that are out."""

    def __init__(self, home: Path, members: Members | None = None):
        self.members = members or Members(home)
        self._out: list[Reader] = []
        self._guard = threading.Lock()

    def ready(self) -> list[Member]:
        """Those that go out unasked: Codex, and an Ollama model that is loaded already.

        A free model in the cloud may keep the code it reads, and loading a model takes memory from others. For
        those the user has to name the tool."""
        return [m for kind in ("codex", "ollama") if (m := self._find(kind, unasked=True))]

    def named(self, kind: str) -> Member:
        if found := self._find(kind, unasked=False):
            return found
        if kind == "ollama":
            raise Refused('No Ollama model is loaded. To load one, tell the manager "load" and its name first.')
        raise Refused(f"{CALLED[kind]} cannot send chudlings right now.")

    def _find(self, kind: str, unasked: bool) -> Member | None:
        try:
            if kind == "codex":
                return self.members.codexes()[0]
            if kind == "opencode":
                return None if unasked else next(m for m in self.members.opencodes() if m.default)
            loaded = {m["name"] for m in json.loads(ask_local("http://{}:{}/api/ps".format(*OLLAMA)))["models"]}
            return next((m for m in self.members.ollamas() if m.model in loaded), None) if loaded else None
        except (CannotStart, NoAnswer, OSError, ValueError, LookupError) as e:
            if unasked or kind == "ollama":
                return None
            raise Refused(f"{CALLED[kind]} cannot send chudlings right now. {e}") from e

    def reader(self, member: Member, prompt: str, folder: Path, closed: Closed) -> Reader:
        made = Reader(self.members.ask, member, prompt, folder, closed)
        with self._guard:
            self._out = [r for r in self._out if not r.over] + [made]
        return made

    def pids(self) -> set[int]:
        with self._guard:
            out = list(self._out)
        return set().union(*(r.talk.pids() for r in out), self.members.look.pids())
