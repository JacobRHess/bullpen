"""One place for the AI programs of every computer: what runs, a fixed list of things to do to it, and what came of it.

Control(...) has
  view()               what runs on each computer, as of the last look, and what was done. It starts the looking, which
                       ends by itself once nobody asks any more
  press(order, sure)   carries out one entry of the list, or gives {"ask": {id, words}} if that would interrupt work.
                       The same order with that id as sure goes on. Raises Refused
  offer(order)         the question alone, for the manager, who always asks before something ends
An order is {computer, act, what} and for "open" also {tool, project, task}. Every part of it is looked up in what the
computer said a moment ago or in the lists here. Nothing in it is ever run.

  start, stop, restart  what: one of the programs in PROGRAMS
  load, unload          what: a model that is installed there
  free, job, queue      what: comfyui. Empty its memory, stop what it makes now, take out what waits
  open                  a new Claude Code, Codex or OpenCode in a project folder
  away                  what: the id of a desk that "open" made on another computer

A result is only called done after a look that showed it. ~/.bullpen/control.jsonl keeps the list of what was done.
"""

import json
import logging
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import psutil

from bullpen.far.more_desks import NoDesk
from bullpen.hire import LONGEST_TASK, NAMES, CannotStart, hire
from bullpen.locals.chip import CONTEXT, EACH_TOKEN, MORE
from bullpen.manager import digest
from bullpen.manager.manager import Refused

log = logging.getLogger("bullpen")

LOOK_SECONDS, WANTED_SECONDS = 4, 20
SURE_SECONDS = 600
HANDED_SECONDS, ALIVE_SECONDS = 25, 3
LOCK_SECONDS = 30
KEPT, SHOWN = 200, 40
SPARE = 6 << 30  # what the rest of a computer with one memory for everything should keep
BUSY_CHIP = 20
PROGRAMS = {
    "ollama": ("Ollama", "Runs the models."),
    "comfyui": ("ComfyUI", "Makes pictures."),
    "claude-remote": ("Claude remote", "Lets the Claude app open Claude Code here."),
    "opencode": ("OpenCode service", "Works for the OpenCode windows and app."),
}
FAR_NAMES = {"opencode": ("OpenCode web", "OpenCode in the browser, also on the phone.")}
SYSTEM = "It belongs to the system and needs the administrator."
WATCHED = {
    "ollama": ("Ollama", SYSTEM),
    "gate": ("Turns on the graphics chip", SYSTEM),
    "agents": ("Ollama for agents", SYSTEM),
    "docker": ("Docker", SYSTEM),
    "ssh": ("SSH", SYSTEM),
    "tailscale": ("Tailscale", SYSTEM),
    "codex": ("Codex background service", "Codex starts and ends it by itself."),
    "bullpen": ("Bullpen", "This program. Close its own window to end it."),
}
PROGRAM_ACTS = {"start": "Start", "stop": "Stop", "restart": "Restart"}
COMFY_ACTS = {"free": "Empty the memory of", "job": "Stop the present job of", "queue": "Clear the queue of"}
MODEL_ACTS = {"load": "Load", "unload": "Unload"}
ENDS = {"stop", "restart", "unload", "job", "queue"}
FIELDS = {"computer", "act", "what", "tool", "project", "task"}
LOST = "Bullpen closed before the result was known."


def gb(size: float) -> str:
    size /= 2**30
    return f"{size:.0f} GB" if size >= 10 else f"{size:.1f} GB"


def listed(names: list[str], most: int = 4) -> str:
    names = [*names[:most], *([f"{len(names) - most} more"] if len(names) > most else [])]
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def sentence(text: str) -> str:
    text = text.strip()
    return text if text.endswith((".", "!", "?")) or not text else f"{text}."


def pictures(n: int, verb: str) -> str:
    return f"1 picture {verb}s" if n == 1 else f"{n} pictures {verb}"


class Seen:
    """What one computer said last, and when. It is looked at again and again for as long as somebody asks."""

    def __init__(self, machine):
        self.machine = machine
        self.facts: dict | None = None
        self.at = 0.0
        self.trouble = ""
        self._wanted, self._thread = 0.0, None
        self._look, self._guard = threading.Lock(), threading.Lock()
        self._closed = threading.Event()

    def want(self) -> None:
        self._wanted = time.monotonic()
        with self._guard:
            if self._thread is None and not self._closed.is_set():
                self._thread = threading.Thread(target=self._watch, name="bullpen-control", daemon=True)
                self._thread.start()

    def look(self) -> dict:
        """What it says right now. Raises Refused if it says nothing."""
        with self._look:
            try:
                self.facts, self.at, self.trouble = self.machine.look(), time.time(), ""
            except Exception as e:  # said on the page, and before every act
                if isinstance(e, CannotStart | OSError) or str(e).startswith(self.machine.name):
                    self.trouble = sentence(str(e))
                else:
                    log.exception("Looking at the programs of %s failed", self.machine.name)
                    self.trouble = f"{self.machine.name} could not be looked at ({type(e).__name__})."
                raise Refused(self.trouble) from e
            return self.facts

    def _watch(self) -> None:
        while not self._closed.is_set():
            if time.monotonic() - self._wanted > WANTED_SECONDS:
                with self._guard:
                    self._thread = None
                if rest := getattr(self.machine, "rest", None):
                    rest()
                return
            try:
                self.look()
            except Refused:
                pass
            self._closed.wait(LOOK_SECONDS)

    def close(self) -> None:
        self._closed.set()
        self.machine.close()


@dataclass
class Question:
    order: dict
    causes: set[str]
    words: str
    job: str | None
    until: float = field(default_factory=lambda: time.monotonic() + SURE_SECONDS)


class Diary:
    """What was done, oldest first. Each entry is written when it begins and again when it is over."""

    def __init__(self, file: Path):
        self.file, self._guard = file, threading.Lock()
        self.entries: dict[str, dict] = {}
        if file.exists():
            for line in file.read_text(encoding="utf-8").splitlines()[-2 * KEPT :]:
                try:
                    entry = json.loads(line)
                    self.entries[entry["id"]] = entry
                except (ValueError, KeyError, TypeError):
                    log.warning("%s has a line that cannot be read", file)
        for entry in self.entries.values():
            if entry["state"] == "doing":
                entry |= {"state": "unsure", "result": LOST}

    def write(self, entry: dict) -> None:
        with self._guard:
            self.entries = dict([*(self.entries | {entry["id"]: dict(entry)}).items()][-KEPT:])
            self.file.parent.mkdir(parents=True, exist_ok=True)
            with open(self.file, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")

    def newest(self) -> list[dict]:
        with self._guard:
            return [dict(e) for e in list(self.entries.values())[::-1]][:SHOWN]


class Control:
    """machines are a Here and a There for each other computer. Without any, nothing is looked at and nothing done."""

    def __init__(
        self,
        look: Callable[[], dict],
        home: Path,
        post=None,
        places: Callable[[], list] = list,
        machines=(),
        open_window: Callable[..., list[int]] = hire,
        look_again: Callable[[], None] = lambda: None,
        alive: Callable[[int], bool] = psutil.pid_exists,
    ):
        self.office, self.post, self.places = look, post, places
        self.open_window, self.look_again, self.alive = open_window, look_again, alive
        self.seen = {m.slug: Seen(m) for m in machines}
        self.diary = Diary(home / ".bullpen" / "control.jsonl")
        # The chats with local models and the table talk take turns with what is loaded from here.
        self.lock_of: Callable[[str], threading.Lock] = lambda slug: threading.Lock()
        self._questions: dict[str, Question] = {}
        self._doing: set[tuple[str, str]] = set()
        self._guard = threading.Lock()

    def close(self) -> None:
        for seen in self.seen.values():
            seen.close()

    # What runs --------------------------------------------------------------------------------------------------

    def view(self) -> dict:
        for seen in self.seen.values():
            seen.want()
        workers = self.office()["workers"] if self.seen else []
        return {"computers": [self._shown(s, workers) for s in self.seen.values()], "log": self.diary.newest()}

    def _shown(self, seen: Seen, workers: list[dict]) -> dict:
        m, facts = seen.machine, seen.facts
        out = {"slug": m.slug, "name": m.name, "trouble": seen.trouble, "at": seen.at or None}
        if facts is None:
            return out | {"known": False}
        busy = self._busy(m.slug, facts, workers)
        programs = [self._program(m.slug, key, u) for key, u in (facts["units"] or {}).items() if u["there"]]
        return out | {
            "known": True,
            "programs": programs,
            "models": self._models(m, facts, busy),
            "agents": sorted(facts["agents"] or {}),
            "chip": self._chip(facts, busy),
            "comfy": facts.get("comfy") and {k: len(facts["comfy"][k]) for k in ("running", "waiting")},
            "holds": (facts.get("comfy") or {}).get("holds"),
            "elsewhere": self._elsewhere(facts),
            "tools": facts["tools"] or {},
            "projects": self._projects(m.slug, facts),
            "desks": self._desks(m, workers),
            "errors": sorted(facts["errors"]),
        }

    @staticmethod
    def names(slug: str, key: str) -> tuple[str, str]:
        return (FAR_NAMES.get(key) if slug != "pc" else None) or PROGRAMS[key]

    def _program(self, slug: str, key: str, unit: dict) -> dict:
        name, about = self.names(slug, key)
        state = {"active": "on", "inactive": "off", "failed": "failed", "activating": "starting"}
        state |= {"waiting": "starting", "deactivating": "stopping"}
        on = unit["state"] in ("active", "activating", "waiting")
        return {
            "key": key,
            "name": name,
            "about": about,
            "state": state.get(unit["state"], "unknown"),
            "for": unit["for"],
            "memory": unit["memory"],
            "acts": ["stop", "restart"] if on else ["start"],
            "kept": bool(unit.get("kept")),
        }

    def _models(self, m, facts: dict, busy: dict) -> list[dict] | None:
        if facts["models"] is None:
            return None
        out = []
        for found in facts["models"]:
            now, name = found["loaded"], found["name"]
            more = {"name": name, "size": found["size"], "loaded": now, "busy": busy.get(name) if now else False}
            if now is None:
                more["fit"] = self.fit(m, facts, found, busy)
            out.append(more)
        return sorted(out, key=lambda x: (x["loaded"] is None, x["name"]))

    @staticmethod
    def _busy(slug: str, facts: dict, workers: list[dict]) -> dict:
        """Whether each loaded model is answering somebody, or None if nothing says so."""
        if slug != "pc":
            return facts.get("busy") or {}
        states = {w["id"]: w for w in workers}
        out = {}
        for found in facts["models"] or []:
            w = states.get(f"ollama:{found['name']}")
            hidden = not w or w.get("stale") or "not visible" in (w["activity"] or "")
            out[found["name"]] = None if hidden else w["state"] == "working"
        return out

    @staticmethod
    def _chip(facts: dict, busy: dict) -> dict:
        chip, turns, comfy = facts["chip"], facts["turns"], facts.get("comfy")
        uses, waits = [], []
        making = bool(comfy and comfy["running"])
        if making and (turns is None or turns["pictures_run"]):
            uses.append("ComfyUI is making a picture.")
        elif making:
            waits.append("A picture of ComfyUI waits for its turn.")
        loaded = [f["name"] for f in facts["models"] or [] if f["loaded"]]
        uses += [f"{name} is answering." for name in loaded if busy.get(name)]
        unseen = [name for name in loaded if busy.get(name) is None]
        if unseen:
            uses.append(f"Bullpen cannot see whether {listed(unseen)} is answering.")
        if not uses and chip:
            nobody = "Nobody that Bullpen knows."
            uses = [f"{nobody} It is {chip['busy']}% busy, so something else uses it."]
            uses = uses if chip["busy"] >= BUSY_CHIP else ["Nobody."]
        if comfy and comfy["waiting"]:
            waits.append(f"{pictures(len(comfy['waiting']), 'wait')} in ComfyUI.")
        if turns and turns["chats_wait"]:
            waits.append("A chat waits for its turn.")
        return {"load": chip, "memory": facts["memory"], "uses": uses, "waits": waits}

    @staticmethod
    def _elsewhere(facts: dict) -> list[dict]:
        out = []
        for key, unit in (facts["system"] or {}).items():
            if unit.get("there") is False:
                continue
            name, why = WATCHED[key]
            out.append({"name": name, "on": unit["state"] == "active", "for": unit["for"], "why": why})
        for name, status in facts.get("containers") or []:
            out.append({"name": name, "on": True, "for": None, "why": f"In Docker. {status}"})
        if facts.get("guests"):
            n = len(facts["guests"])
            many = f"{n} lab machine{'' if n == 1 else 's'}"
            out.append({"name": many, "on": True, "for": None, "why": f"In VirtualBox: {', '.join(facts['guests'])}"})
        return out

    def _projects(self, slug: str, facts: dict) -> list[str]:
        return [p.name for p in self.places()] if slug == "pc" else [f or "work" for f in facts["folders"] or []]

    @staticmethod
    def _desks(m, workers: list[dict]) -> list[dict]:
        if m.slug == "pc":
            return []
        mine = {m.computer.id(id) for id in m.computer.more.desks}
        return [{"id": w["id"], "name": w["name"], "state": w["state"]} for w in workers if w["id"] in mine]

    # Room for a model -------------------------------------------------------------------------------------------

    @staticmethod
    def fit(m, facts: dict, found: dict, busy: dict) -> dict:
        """Whether a model has room now, what would have to go and whose turn it is. can is None if that is unknown.

        A guess from the size of its file and from how much Bullpen lets it read. The true figure comes with loading."""
        need, chip, memory = int(found["size"] * MORE + CONTEXT[1] * EACH_TOKEN), facts["chip"], facts["memory"]
        if m.slug != "pc" and found["name"].startswith("agents:"):
            words = "It is for the agents, and has an Ollama of its own there. It is loaded when they ask it."
            return {"can": False, "words": words, "go": []}
        if chip is None or (m.ram_too and memory is None):
            return {"can": None, "words": f"It needs about {gb(need)}. Bullpen cannot see how much is free.", "go": []}
        free = chip["total"] - chip["used"]
        if m.ram_too:
            free = min(free, memory["total"] - memory["used"] - SPARE)
        free = max(0, free)
        here = [f for f in facts["models"] if f["loaded"]]
        needs = f"It needs about {gb(need)}, and {gb(free)} are free."
        # The gate in front of Ollama, and only there is one.
        turns = facts["turns"] and facts["turns"]["pictures_run"]
        turn = " A picture is being made, so the gate lets it in after that, or gives up after 10 minutes."
        turn = turn if turns else ""
        if need <= free:
            if facts["most"] and len(here) >= facts["most"]:
                names = listed([f["name"] for f in here])
                words = f"{needs} Ollama keeps {facts['most']} models there at most, so it takes one of these out: "
                return {"can": True, "words": f"{words}{names}.{turn}", "go": [f["name"] for f in here]}
            return {"can": True, "words": needs + turn, "go": []}
        go, room = [], free
        for f in sorted(here, key=lambda f: (busy.get(f["name"]) is not False, f["loaded"]["chip"])):
            if room >= need:
                break
            go.append(f)
            room += f["loaded"]["chip"]
        holds = (facts.get("comfy") or {}).get("holds") or 0
        comfy = f" ComfyUI holds {gb(holds)}." if holds >= 1 << 30 else ""
        if room >= need:
            names = listed([f"{f['name']} ({gb(f['loaded']['chip'])})" for f in go])
            words = f"{needs} First unload {names}."
            return {"can": False, "words": words + comfy, "go": [f["name"] for f in go]}
        if not m.ram_too and memory and need <= room + memory["total"] - memory["used"] - SPARE:
            words = f"{needs} The rest would go to the main memory, which is slow."
            return {"can": True, "words": words + comfy, "go": [], "slow": True}
        others = " even without the other models" if here else ""
        return {"can": False, "words": f"{needs} It does not fit{others}.{comfy}", "go": []}

    # Orders -----------------------------------------------------------------------------------------------------

    def press(self, order: dict, sure: str | None = None, by: str = "button", ask: bool = False) -> dict:
        """ask makes a question of everything that ends something, also if nobody is interrupted by it."""
        order = self._known(order)
        agreed = None
        if sure is not None:
            with self._guard:
                agreed = self._questions.pop(sure, None)
            if not agreed or agreed.order != order or time.monotonic() > agreed.until:
                raise Refused("That question is too old. Press again.")
        seen = self.seen[order["computer"]]
        facts = seen.look()
        workers = self.office()["workers"]
        busy = self._busy(order["computer"], facts, workers)
        self._possible(order, seen.machine, facts, busy, workers)
        causes, job = self._causes(order, seen.machine, facts, busy, workers), None
        if order["act"] == "job":
            job = agreed.job if agreed else facts["comfy"]["running"][0]
        news = causes.keys() - (agreed.causes if agreed else set())
        if news or (ask and not agreed and order["act"] in ENDS):
            title = f"{self.title(order)}?"
            question = Question(order, set(causes), " ".join([title, *causes.values()]), job)
            id = secrets.token_urlsafe(9)
            with self._guard:
                now = time.monotonic()
                self._questions = {k: q for k, q in self._questions.items() if q.until > now} | {id: question}
            return {"ask": {"id": id, "words": question.words}}
        return {"doing": self._begin(order, job, by)}

    def _known(self, order: dict) -> dict:
        if not isinstance(order, dict) or not order.keys() <= FIELDS:
            raise Refused("Bullpen does not know this order.")
        order = {k: v for k, v in order.items() if v is not None}
        if not all(isinstance(v, str) for v in order.values()):
            raise Refused("Bullpen does not know this order.")
        act, what = order.get("act"), order.get("what")
        fits = (
            (act in PROGRAM_ACTS and what in PROGRAMS)
            or (act in COMFY_ACTS and what == "comfyui")
            or (act in MODEL_ACTS and what)
            or (act == "away" and what)
            or (act == "open" and order.get("tool") in NAMES and order.get("project"))
        )
        if not fits:
            raise Refused("That is not on the list of what Bullpen does.")
        if order.get("computer") not in self.seen:
            raise Refused("Bullpen does not know that computer.")
        extra = {"tool", "project", "task"} if act == "open" else {"what"}
        if order.keys() - {"computer", "act"} - extra:
            raise Refused("Bullpen does not know this order.")
        return order

    def _possible(self, order: dict, m, facts: dict, busy: dict, workers: list[dict]) -> None:
        act, what = order["act"], order.get("what")
        if act in PROGRAM_ACTS:
            unit = (facts["units"] or {}).get(what)
            if unit is None:
                why = facts["errors"].get("units")
                raise Refused(f"Bullpen cannot see the services of {m.name}. {sentence(why or '')}".strip())
            name = self.names(m.slug, what)[0]
            if not unit["there"]:
                raise Refused(f"{name} is not on {self.place(m.slug)}, or it is not one that Bullpen may change.")
            off = unit["state"] in ("inactive", "failed")
            if act == "start" and not off:
                raise Refused(f"{name} runs already on {self.place(m.slug)}.")
            if act != "start" and off:
                raise Refused(f"{name} is not running on {self.place(m.slug)}.")
        elif act in COMFY_ACTS:
            comfy = facts.get("comfy")
            if not comfy:
                raise Refused(f"ComfyUI does not answer on {self.place(m.slug)}, or it is off.")
            if act == "job" and not comfy["running"]:
                raise Refused("ComfyUI is making nothing now.")
            if act == "queue" and not comfy["waiting"]:
                raise Refused("Nothing waits in ComfyUI.")
        elif act in MODEL_ACTS:
            if facts["models"] is None:
                raise Refused(f"Ollama does not answer on {self.place(m.slug)}, or it is off.")
            found = next((f for f in facts["models"] if f["name"] == what), None)
            if not found:
                raise Refused(f"{what} is not installed on {self.place(m.slug)}.")
            if act == "unload" and not found["loaded"]:
                raise Refused(f"{what} is not loaded.")
            if act == "load":
                if found["loaded"]:
                    raise Refused(f"{what} is loaded already.")
                fit = self.fit(m, facts, found, busy)
                if fit["can"] is False:
                    raise Refused(f"{what} was not loaded. {fit['words']}")
        elif act == "open":
            self._can_open(order, m, facts)
        elif what not in {d["id"] for d in self._desks(m, workers)}:
            raise Refused("That one is not here any more.")

    def _can_open(self, order: dict, m, facts: dict) -> None:
        tool, task = NAMES[order["tool"]], order.get("task", "")
        state = (facts["tools"] or {}).get(order["tool"])
        if state == "no":
            raise Refused(f"{tool} is not installed on {self.place(m.slug)}.")
        if state == "out":
            raise Refused(f"{tool} is not logged in on {self.place(m.slug)}. Log in there first.")
        if order["project"] not in self._projects(m.slug, facts):
            raise Refused(f"{order['project']} is not a project folder on {self.place(m.slug)} that Bullpen knows.")
        if len(task) > LONGEST_TASK or "\0" in task:
            raise Refused("That task is too long to hand over.")
        if task.lstrip().startswith(("!", "/")):
            raise Refused("Type the task as a sentence. A new agent would run this one as a command.")

    def _causes(self, order: dict, m, facts: dict, busy: dict, workers: list[dict]) -> dict[str, str]:
        """Whose work it would interrupt, or what else the user should know first. By a key that stays the same."""
        act, what, out = order["act"], order.get("what"), {}
        far = f"far:{m.slug}:"
        here = [w for w in workers if (w["id"].startswith(far) if m.slug != "pc" else "place" not in w)]
        here = [w for w in here if "parent" not in w]
        comfy = facts.get("comfy") or {"running": [], "waiting": []}
        if what == "comfyui" and act in ("stop", "restart", "job"):
            if comfy["running"]:
                out["running"] = "It is making a picture, which would be lost. ComfyUI does not say who ordered it."
        if what == "comfyui" and act in ("stop", "restart", "queue") and comfy["waiting"]:
            out["waiting"] = f"{pictures(len(comfy['waiting']), 'wait')} and would be lost."
        if what == "comfyui" and act in ("stop", "restart") and not facts.get("comfy"):
            out["blind"] = "Bullpen cannot see whether it is making something."
        if act == "unload":
            out |= self._answering(what, busy, workers)
        if act in ("stop", "restart") and what == "ollama":
            for f in facts["models"] or []:
                if f["loaded"]:
                    out |= self._answering(f["name"], busy, workers)
            if facts["models"] is None:
                out["blind"] = "Bullpen cannot see whether a model is answering."
        if act in ("stop", "restart") and what == "claude-remote":
            for w in [w for w in here if w["kind"] == "claude" and w.get("page")]:
                now = "is at work in it" if w["state"] == "working" else "is open in it"
                out[w["id"]] = f"{w['name']} {now} and would end."
        if act in ("stop", "restart") and what == "opencode":
            for w in [w for w in here if w["kind"] == "opencode" and w["state"] in ("working", "waiting")]:
                out[w["id"]] = f"{w['name']} is at work and may run in it."
        if act == "load":
            fit = self.fit(m, facts, next(f for f in facts["models"] if f["name"] == what), busy)
            if fit["go"] or fit["can"] is None or fit.get("slow"):
                out["room"] = fit["words"]
            if m.slug == "pc" and comfy["running"]:
                out["running"] = "ComfyUI is making a picture on the same graphics card."
        if act == "away" and any(w["id"] == what and w["state"] != "idle" for w in workers):
            out["busy"] = "It is at work."
        return out

    @staticmethod
    def _answering(model: str, busy: dict, workers: list[dict]) -> dict[str, str]:
        if busy.get(model) is False:
            return {}
        plain = model.removesuffix(":latest")
        asks = [
            w["name"]
            for w in workers
            if w["state"] == "working" and str(w["detail"].get("model") or "").removesuffix(":latest") == plain
        ]
        if busy.get(model) is None:
            return {f"model {model}": f"Bullpen cannot see whether {model} is answering somebody."}
        whom = f" {listed(asks)}" if asks else ". Bullpen cannot see whom"
        return {f"model {model}": f"{model} is answering{whom}."}

    def place(self, slug: str) -> str:
        return "this PC" if slug == "pc" else f"the {self.seen[slug].machine.name}"

    def title(self, order: dict) -> str:
        act, what, slug = order["act"], order.get("what"), order["computer"]
        where = f"on {self.place(slug)}"
        if act in PROGRAM_ACTS:
            return f"{PROGRAM_ACTS[act]} {self.names(slug, what)[0]} {where}"
        if act in COMFY_ACTS:
            return f"{COMFY_ACTS[act]} ComfyUI {where}"
        if act in MODEL_ACTS:
            return f"{MODEL_ACTS[act]} {what} {where}"
        if act == "open":
            return f"Open {NAMES[order['tool']]} in {order['project']} {where}"
        return f"Put away a conversation {where}"

    # Doing it ---------------------------------------------------------------------------------------------------

    def _begin(self, order: dict, job: str | None, by: str) -> str:
        group = {"load": "models", "unload": "models"}.get(order["act"], order.get("what") or "open")
        lane = (order["computer"], group)
        id = secrets.token_urlsafe(9)
        entry = {"id": id, "at": int(time.time() * 1000), "words": self.title(order), "by": by}
        entry |= {"state": "doing", "result": "", "computer": order["computer"], "what": order.get("what")}
        with self._guard:
            if lane in self._doing:
                raise Refused("Bullpen is still busy with that. Wait for the result.")
            self._doing.add(lane)
        self.diary.write(entry)
        threading.Thread(target=self._do, args=(order, job, entry, lane), daemon=True).start()
        return id

    def _do(self, order: dict, job: str | None, entry: dict, lane: tuple[str, str]) -> None:
        try:
            done = self._carry_out(order, job)
            entry |= {"state": done["state"], "result": self._told(order, done)}
        except (Refused, CannotStart, NoDesk) as e:
            entry |= {"state": "failed", "result": str(e)}
        except Exception as e:  # the thread has no caller; the page shows this
            log.exception("Doing %s failed", order["act"])
            entry |= {
                "state": "unsure",
                "result": f"Bullpen hit an error ({type(e).__name__}). Look whether it was done.",
            }
        # Looked at again first, so that what is shown beside the result is not older than it.
        self.look_again()
        try:
            self.seen[order["computer"]].look()
        except Refused:
            pass  # the page says so
        entry["ended"] = int(time.time() * 1000)
        with self._guard:
            self._doing.discard(lane)
        self.diary.write(entry)

    def _carry_out(self, order: dict, job: str | None) -> dict:
        machine, act, what = self.seen[order["computer"]].machine, order["act"], order.get("what")
        if act in PROGRAM_ACTS:
            return machine.act({"do": "unit", "act": act, "what": what})
        if act in MODEL_ACTS:
            order = {"do": "model", "act": act, "what": what} | ({"reads": CONTEXT[1]} if act == "load" else {})
            lock = self.lock_of(machine.slug)
            if not lock.acquire(timeout=LOCK_SECONDS):
                raise Refused(f"A local AI is answering on {self.place(machine.slug)}. Try again when it is done.")
            try:
                return machine.act(order)
            finally:
                lock.release()
        if act in COMFY_ACTS:
            return machine.act({"do": "comfyui", "act": act, "job": job})
        if act == "away":
            name = machine.computer.put_desk_away(what)
            return {"state": "done", "say": f"{name} is put away. The conversation itself stays on {machine.name}."}
        return self._open_here(order) if order["computer"] == "pc" else self._open_there(order, machine)

    def _open_here(self, order: dict) -> dict:
        places = self.places()
        folder = next(p.folder for p in places if p.name == order["project"])
        [pid] = self.open_window(order["tool"], 1, folder, {p.folder for p in places}, order.get("task"))
        time.sleep(ALIVE_SECONDS)
        if not self.alive(pid):
            return {"state": "failed", "say": "Its window closed again right away."}
        say = "Its window is open on this PC. What it asks you, answer there."
        return {"state": "done", "say": say}

    def _open_there(self, order: dict, machine) -> dict:
        folder = "" if order["project"] == "work" else order["project"]
        id = machine.computer.open_desk(order["tool"], folder)
        name = machine.computer.desks[id.split(":", 2)[2]].name
        here = f"{name} is in the room of {machine.name} now."
        task = (order.get("task") or "").strip()
        if not task:
            return {"state": "done", "say": f"{here} It starts with your first message: click it and write."}
        until = time.monotonic() + HANDED_SECONDS
        self.look_again()
        while not any(w["id"] == id for w in self.office()["workers"]):
            if time.monotonic() > until:
                return {"state": "unsure", "say": f"{here} Its task was not handed over. Click it and write."}
            time.sleep(0.3)
            self.look_again()
        sent = self.post.send([id], task)
        while (item := self.post.status(sent)["items"][0])["result"] in ("sending", "waiting"):
            if time.monotonic() > until:
                return {"state": "unsure", "say": f"{here} It has not said yet whether it got its task."}
            time.sleep(0.3)
        if item["result"] in ("sent", "queued"):
            return {"state": "done", "say": f"{here} It has its task. The answer comes in its chat."}
        return {"state": "failed", "say": f"{here} Its task did not arrive. {item['message']}"}

    def _told(self, order: dict, done: dict) -> str:
        if "say" in done:
            return done["say"]
        act, seconds = order["act"], round(done.get("seconds", 0))
        if done["state"] != "done":
            lead = {"start": "Did not come up: ", "restart": "Did not come up: ", "stop": "Did not stop: "}
            said = f" Its last words: {digest.short(done['log'], 200)}" if done.get("log") else ""
            lead = lead.get(act, "") if done["state"] == "failed" else ""
            return f"{lead}{sentence(digest.short(done['why'], 300))}{said}"
        if act in ("start", "restart"):
            if done.get("answers"):
                return f"Started. It answered {f'after {seconds} s' if seconds else 'within a second'}."
            return "Started, and it still runs. Bullpen cannot see whether it can be reached."
        if act == "stop":
            return "Stopped. It was still off a moment later."
        if act == "load":
            now = done["model"]
            beside = now["memory"] - now["chip"]
            slow = f", {gb(beside)} of it outside the graphics chip, which is slow" if beside > 1 << 28 else ""
            return f"Loaded in {max(1, seconds)} s. It takes {gb(now['memory'])}{slow}."
        if act == "free":
            return f"ComfyUI holds {gb(done['holds'])} now, {gb(done['before'])} before."
        if act == "queue":
            return f"{done['count']} taken out of the queue."
        return {"unload": "Unloaded.", "job": "The job was stopped."}[act]

    # For the manager --------------------------------------------------------------------------------------------

    def now(self) -> dict:
        """view() with a look at every computer that has not been looked at just now."""
        for seen in self.seen.values():
            if time.time() - seen.at > 2 * LOOK_SECONDS:
                try:
                    seen.look()
                except Refused:
                    pass  # its trouble is in the view
        return self.view()

    def result(self, id: str) -> dict | None:
        return self.diary.entries.get(id)
