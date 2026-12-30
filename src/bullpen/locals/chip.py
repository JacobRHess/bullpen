"""The local models of each computer, and whose turn it is on its graphics chip.

Chips(members, look, computers, folder)
  all()                    a Chip for this PC and for each other computer
  find(id)                 (Chip, model) of ollama:<model> or far:<computer>:ollama:<model>. Raises NoAnswer
Chip
  installed(), loaded()    what Ollama there says. Loading nothing
  before(model)            what a message to this model would mean now: whether it has to be loaded, how large it is,
                           who has to make room, who is at work there and how long loading took last time
  turn(model, talk, agreed, first, keep)
                           a with block in which this model may be asked. It waits until nobody else answers there,
                           makes room, and loads. It unloads only models in agreed, those the user was told about, and
                           those in keep, the ones of the same talk. Gives the length of the context

One model at a time speaks on each computer. Chats of the user go before the next turn of a table talk. On a computer
with a gate all this goes through the port of the gate, which decides whether a picture or a chat goes first.
"""

import json
import math
import re
import threading
import time
import urllib.parse
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import psutil

from bullpen import council_members
from bullpen.council_members import Members, NoAnswer, Talk
from bullpen.crew.reach import BROKEN, CannotReach

from . import store

GB = 2**30
# A model takes more than its file: what it has read has to be in memory too. Seen on 2026-12-26: Ollama counted 67 GB
# for a model of 13 GB that could read 262,144 tokens, and threw two others out for it, though it then took 21 GB.
MORE, EACH_TOKEN, SPARE = 1.1, 220 * 1024, 2 * GB
PC_SPARE = 6 * GB
# How much a model may read if Bullpen loads it. The model's own setting is often far more than a talk needs.
CONTEXT = 8192, 32_768
KNOWN_SECONDS = 20
# The office sees who is at work a little late, so after its own turn Bullpen waits before it calls that somebody else.
LAG_SECONDS = 5
POLL_SECONDS = 0.3
LONGEST_WAIT = 20 * 60


class Changed(NoAnswer):
    """Models of somebody else are in the way, and the user has not said that they may go."""

    def __init__(self, message: str, models: list[str]):
        super().__init__(message)
        self.models = models


class Stopped(NoAnswer):
    pass


def named(models: list[dict], name: str) -> dict | None:
    return next((m for m in models if m["name"] in (name, f"{name}:latest")), None)


def context_for(need: int, own: int | None) -> int:
    wanted = min(CONTEXT[1], max(CONTEXT[0], need))
    return min(wanted, own) if own else wanted


def gb(size: float) -> float:
    return round(size / GB, 1)


class Chip:
    def __init__(self, chips: "Chips", name: str, prefix: str, computer=None):
        self.chips, self.name, self.prefix, self.computer = chips, name, prefix, computer
        # The council's models take their turns with the same one.
        self.lock = threading.Lock() if computer else chips.members.one_local
        self.speaker = ""
        self._first = 0
        self._guard = threading.Lock()
        self._installed: tuple[float, list[dict]] = (-math.inf, [])
        self._shown: dict[str, dict] = {}
        self._last: tuple[str, float] = ("", -math.inf)

    # What is there -----------------------------------------------------------------------------------

    def address(self) -> tuple[str, int]:
        if self.computer is None:
            return council_members.OLLAMA
        try:
            url = urllib.parse.urlsplit(self.computer.ollama_url())
        except CannotReach as e:
            raise NoAnswer(str(e)) from e
        return url.hostname, url.port

    def get(self, path: str) -> dict:
        try:
            host, port = self.address()
            return json.loads(council_members.ask_local(f"http://{host}:{port}{path}", 10))
        except (OSError, ValueError) as e:
            raise NoAnswer(f"Ollama on {self.name} does not answer. Is it running?") from e

    def installed(self) -> list[dict]:
        """Those that can chat and really run there."""
        at, found = self._installed
        if time.monotonic() - at > KNOWN_SECONDS:
            found = [
                m
                for m in self.get("/api/tags")["models"]
                if not (m.get("remote_host") or m.get("remote_model") or m["name"].endswith("cloud"))
                and "completion" in m.get("capabilities", ["completion"])
            ]
            self._installed = time.monotonic(), found
        return found

    def loaded(self) -> list[dict]:
        return self.get("/api/ps")["models"]

    def about(self, model: str) -> dict:
        """{thinks, levels, context, file}: whether it can think first, whether that only has levels, how much its
        settings let it read, or None, and the file it is made of. Two names with one file are one model in memory."""
        if model not in self._shown:
            found = json.loads(b"".join(self.post("/api/show", {"model": model}, Talk(""))))
            context = re.search(r"^num_ctx\s+(\d+)", str(found.get("parameters") or ""), re.M)
            family = str((found.get("details") or {}).get("family") or "")
            made_of = re.search(r"^FROM (.+)$", str(found.get("modelfile") or ""), re.M)
            self._shown[model] = {
                "file": made_of[1].strip() if made_of else model,
                "thinks": "thinking" in found.get("capabilities", []),
                "levels": family.replace("-", "").startswith("gptoss"),
                "context": int(context[1]) if context else None,
            }
        return self._shown[model]

    def same(self, a: str, b: str) -> bool:
        return a == b or self.about(a)["file"] == self.about(b)["file"]

    def here(self, model: str, loaded: list[dict]) -> dict | None:
        return named(loaded, model) or next((m for m in loaded if self.same(m["name"], model)), None)

    def post(self, path: str, body: dict, talk: Talk) -> Iterator[bytes]:
        try:
            yield from self.chips.members.post(path, body, talk, self.address())
        except OSError as e:
            raise NoAnswer(f"Ollama on {self.name} stopped answering ({type(e).__name__}).") from e

    def memory(self) -> dict | None:
        """{used, total, busy} of the graphics chip as of the last look, or None."""
        seen = self.chips.look()
        if self.computer:
            return next((c for c in seen.get("far") or [] if c["name"] == self.name), None)
        card = seen.get("gpu")
        return card and {"used": card["used"] * 2**20, "total": card["total"] * 2**20, "busy": card["util"]}

    def workers(self) -> list[dict]:
        place = self.name if self.computer else None
        return [w for w in self.chips.look()["workers"] if w.get("place") == place]

    def picture(self) -> bool:
        """Whether ComfyUI there makes a picture, or wants to."""
        return any(w["kind"] == "comfyui" and w["state"] == "working" for w in self.workers())

    def answering(self) -> list[str]:
        """The models that answer or load for somebody else now, as far as the office can see it."""
        with self._guard:
            mine, at = self._last
        lag = mine if time.monotonic() - at < LAG_SECONDS else None
        busy = [w for w in self.workers() if w["kind"] == "ollama" and w["state"] == "working"]
        names = [w["id"].removeprefix(self.prefix) for w in busy]
        return [m for m in names if m and not (lag and self.same(m, lag))]

    # What a message would mean -------------------------------------------------------------------------

    def room(self, model: str, loaded: list[dict], keep=(), need: int = 0) -> dict:
        """What has to go so that this model fits, those in keep last. goes are free to go, stuck are at work. may are
        those that Ollama could take out by itself: it has a limit of its own for how many stay, and does not tell it.

        slow means that a part of it would have to run on the processor. full means that it cannot run at all."""
        size = (named(self.installed(), model) or {}).get("size")
        if size is None:
            raise NoAnswer(f"Ollama on {self.name} has no model called {model}.")
        memory = self.memory()
        if memory is None:
            # Nobody knows whether two fit, so there is only ever one.
            free = -math.inf if loaded else math.inf
        else:
            free = memory["total"] - memory["used"]
        tokens = context_for(need, self.about(model)["context"])
        short, goes = size * MORE + tokens * EACH_TOKEN + SPARE - free, []
        busy = self.answering()
        stuck = [m["name"] for m in loaded if m["name"] in busy]
        idle = [m for m in loaded if m["name"] not in busy]
        sizes = {m["name"]: m.get("size_vram") or m["size"] for m in idle}
        for name in sorted(sizes, key=lambda name: (name in keep, sizes[name])):
            if short <= 0:
                break
            goes.append(name)
            short -= sizes[name]
        for name in list(goes):
            if memory and short + sizes[name] <= 0:
                goes.remove(name)
                short += sizes[name]
        if memory is None:
            short = 1 if stuck else 0
        main = 0 if self.computer else psutil.virtual_memory().available - PC_SPARE
        alone = short > 0 and not stuck
        return {
            "size": size,
            "goes": goes,
            "may": [m["name"] for m in idle if m["name"] not in goes],
            "stuck": stuck if short > 0 else [],
            "slow": alone and short <= main,
            "full": alone and short > main,
        }

    def fits_beside(self, models: list[str]) -> bool:
        """Whether all of these could be in memory together, with nothing else of Ollama there."""
        once = list({self.about(m)["file"]: m for m in models}.values())
        memory = self.memory()
        if memory is None:
            return len(once) < 2
        sizes = {m["name"]: m["size"] for m in self.installed()}
        held = sum(m.get("size_vram") or m["size"] for m in self.loaded())
        free = memory["total"] - max(0, memory["used"] - held)
        return sum(sizes.get(m, math.inf) * MORE + CONTEXT[1] * EACH_TOKEN for m in once) + SPARE <= free

    def before(self, model: str) -> dict:
        loaded, memory, busy = self.loaded(), self.memory(), self.answering()
        here = self.here(model, loaded)
        nothing = {"size": 0, "goes": [], "may": [], "stuck": [], "slow": False, "full": False}
        room = nothing if here else self.room(model, loaded)
        size = (named(self.installed(), model) or here or {"size": 0})["size"]
        last = self.chips.loads.get(self.prefix + model)
        return {
            "loaded": here is not None,
            "gb": gb(size),
            "there": [
                {"model": m["name"], "gb": gb(m.get("size_vram") or m["size"]), "busy": m["name"] in busy}
                for m in loaded
            ],
            "goes": room["goes"],
            "may": room["may"],
            "stuck": room["stuck"],
            "slow": room["slow"],
            "full": room["full"],
            "free_gb": memory and gb(memory["total"] - memory["used"]),
            "chip": memory and memory["busy"],
            "speaker": self.speaker,
            "busy": busy,
            "picture": self.picture(),
            "gate": self.computer is not None,
            "last": last,
        }

    # Turns -------------------------------------------------------------------------------------------

    @contextmanager
    def turn(
        self, model: str, who: str, talk: Talk, agreed=(), first: bool = False, need: int = 0, keep=()
    ) -> Iterator[int]:
        """first is for the user's own chat. need is how many tokens it has to read and write."""
        self._get_line(talk, first)
        try:
            self.speaker = who
            yield self._ready(model, talk, agreed, need, keep, first)
        finally:
            with self._guard:
                self._last = model, time.monotonic()
            self.speaker = ""
            self.lock.release()

    def _get_line(self, talk: Talk, first: bool) -> None:
        with self._guard:
            self._first += first
        try:
            until = time.monotonic() + LONGEST_WAIT
            while True:
                self._still_wanted(talk, until)
                if (first or not self._first) and self.lock.acquire(timeout=POLL_SECONDS):
                    return
                who = self.speaker or "Another chat"
                talk.doing = f"Waiting. {who} has the turn on {self.name}"
                time.sleep(0 if first else POLL_SECONDS)
        finally:
            with self._guard:
                self._first -= first

    @staticmethod
    def _still_wanted(talk: Talk, until: float) -> None:
        if talk.stopped:
            raise Stopped("It was stopped.")
        if time.monotonic() > until:
            raise NoAnswer(f"It waited {LONGEST_WAIT // 60} minutes for its turn, and somebody else is still at work.")

    def _ready(self, model: str, talk: Talk, agreed, need: int, keep, first: bool) -> int:
        until = time.monotonic() + LONGEST_WAIT
        while True:
            self._still_wanted(talk, until)
            busy = self.answering()
            loaded = self.loaded()
            here = self.here(model, loaded)
            if busy and not (first and all(self.same(m, model) for m in busy)):
                talk.doing = f"Waiting. {', '.join(busy)} on {self.name} is at work for somebody else"
            elif not self.computer and self.picture() and not (here and first):
                # There is no gate here, and a picture that is being made needs its memory.
                talk.doing = f"Waiting. ComfyUI makes a picture on {self.name} first"
            elif here:
                return int(here.get("context_length") or CONTEXT[0])
            else:
                room = self.room(model, loaded, keep, need)
                if not room["stuck"]:
                    break
                talk.doing = f"Waiting. {', '.join(room['stuck'])} has to finish before there is room"
            time.sleep(POLL_SECONDS * 3)
        if room["full"]:
            raise NoAnswer(f"{model} does not fit into the free memory of {self.name} now.")
        if others := [m for m in room["goes"] if m not in keep and m not in agreed]:
            raise Changed(
                f"{', '.join(others)} was loaded on {self.name} meanwhile, and there is no room for both.", others
            )
        for m in room["goes"]:
            talk.doing = f"Making room on {self.name}. {m} leaves the memory"
            b"".join(self.post("/api/generate", {"model": m, "keep_alive": 0}, talk))
        self._wait_until_gone(room["goes"], talk)
        return self._load(model, talk, need, room["size"])

    def _wait_until_gone(self, goes: list[str], talk: Talk) -> None:
        until = time.monotonic() + 60
        while goes and any(named(self.loaded(), m) for m in goes):
            if time.monotonic() > until:
                raise NoAnswer(f"{', '.join(goes)} did not leave the memory of {self.name}, so nothing was loaded.")
            self._still_wanted(talk, math.inf)
            time.sleep(POLL_SECONDS)

    def _load(self, model: str, talk: Talk, need: int, size: int) -> int:
        tokens = context_for(need, self.about(model)["context"])
        body = {"model": model, "stream": False, "options": {"num_ctx": tokens}}
        there = {m["name"] for m in self.loaded()}
        talk.doing = f"Loading {model}, {gb(size)} GB, on {self.name}"
        began = time.monotonic()
        answer = json.loads(b"".join(self.post("/api/generate", body, talk)))
        if answer.get("error"):
            raise NoAnswer(f"Ollama could not load {model}. {council_members.quoted(str(answer['error']))}")
        loaded = self.loaded()
        here = self.here(model, loaded)
        if here is None:
            raise NoAnswer(f"{model} did not stay in the memory of {self.name}.")
        if out := there - {m["name"] for m in loaded}:
            talk.trouble = f"Ollama on {self.name} took {', '.join(sorted(out))} out of its memory by itself."
        # Its own figure leaves out the time that a picture went first.
        took = answer.get("load_duration")
        self.chips.note_load(self.prefix + model, took / 1e9 if took else time.monotonic() - began)
        return int(here.get("context_length") or CONTEXT[0])

    def ask(self, model: str, body: dict, talk: Talk) -> tuple[str, dict]:
        """Only inside turn(). talk has the answer word by word."""
        began = time.monotonic()
        words = f"{self.name} lets a picture go first" if self.computer and self.picture() else "Reading"
        talk.doing = words
        try:
            text, last = self.chips.members.written(body | {"model": model, "stream": True}, talk, self.address())
        except OSError as e:
            raise NoAnswer(f"Ollama on {self.name} stopped answering ({type(e).__name__}).") from e
        except ValueError as e:
            raise NoAnswer(f"Ollama on {self.name} wrote something that Bullpen cannot read.") from e
        except NoAnswer as e:
            raise NoAnswer(f"{e}{BROKEN}") if "Compute error" in str(e) else e from None
        return text, last | {"seconds": time.monotonic() - began}


class Chips:
    def __init__(self, members: Members, look: Callable[[], dict], computers=(), folder: Path | None = None):
        self.members, self.look, self.folder = members, look, folder
        self.loads: dict[str, dict] = (store.read(folder / "loads.json") or {}) if folder else {}
        self._guard = threading.Lock()
        self._all = [Chip(self, "This PC", "ollama:")]
        self._all += [Chip(self, c.name, f"far:{c.slug}:ollama:", c) for c in computers]

    def all(self) -> list[Chip]:
        return list(self._all)

    def find(self, id: str) -> tuple[Chip, str]:
        for chip in self._all:
            if id.startswith(chip.prefix) and id != chip.prefix:
                return chip, id.removeprefix(chip.prefix)
        raise NoAnswer("That is no local model.")

    def note_load(self, id: str, seconds: float) -> None:
        with self._guard:
            self.loads = {**self.loads, id: {"seconds": round(seconds, 1), "at": int(time.time() * 1000)}}
            if self.folder:
                store.write(self.folder / "loads.json", self.loads)
