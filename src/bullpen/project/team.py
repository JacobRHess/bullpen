"""Teams that one sentence of the user started: opens their windows, knows who is who, and ends only what it opened.

Teams(file, home, places, tell) keeps its list in `file` (see ledger.py). places is Crew.places, and tell(ids, text)
is Post.send, used only when the user adds an agent or has the parts joined.

  start(plan, words, cancelled)      a new team -> {"id", "say"}
  add(id, plan, words, cancelled)    more agents for one that is at work -> {"id", "say"}
  stop(id)    -> {"say", "ended": [key], "left": [{"key", "why"}]}
  rest(id), join(id) -> {"say"}      status(id) -> words, by code and without a model
  live()      [{"id", "name", "parts": running or opening}]
  waiting()   [{"id", "name", "live"}]: teams with parts that rest() can start
  all()       every team that is still known, newest first, with the tasks
  view(workers) -> (workers with "project", live teams for the page, a fault or None)
  close()     ends the threads of this class, never an agent

Only a press or typed words of the user may lead to anything but status, live, all and view. Nothing here sends or
starts because an agent finished, and after a restart no window opens by itself.
"""

import logging
import os
import secrets
import threading
import time
import uuid
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import psutil

from bullpen import hire
from bullpen.answer.console import ALLOWLIST
from bullpen.crew.say import _forms, _mentions, _plain
from bullpen.files import read_changing_json

from . import brief, workspace
from .ledger import Ledger
from .plan import MOST_PARTS, Part, Plan
from .workspace import ROOT, CannotPrepare, Tip, Workspace, shown

log = logging.getLogger("bullpen")

MOST_TEAMS, MOST_SHARED = 2, 3
AT_THE_DOOR_SECONDS, PATIENCE_SECONDS = 6, 30 * 60
APART_SECONDS, LOOK_SECONDS, CHILD_SECONDS, END_SECONDS, TIPS_EVERY = 0.3, 0.5, 30, 10, 10
CHILDREN_LEAVE_SECONDS = 2
SAME_START = 1.0
ENDABLE = {"claude.exe", "node.exe", "codex.exe", "opencode.exe"}
ABOUT = 100
LOST = "Bullpen closed while this one was starting. Look for its window."
CLOSED = "Its window is closed"
START_AGAIN = 'To try again, type "start the rest".'
STATES = ("waiting", "at_door", "failed", "working", "running", "idle", "done", "closed", "not_started", "stopped")


class UnknownTeam(KeyError):
    pass


class CannotDo(Exception):
    """The message tells the user why nothing was started or sent."""


class Teams:
    def __init__(
        self,
        file: Path,
        home: Path,
        places: Callable[[], tuple[list, dict[str, str]]],
        tell: Callable[[list[str], str], object],
        root: Path = ROOT,
        open_window: Callable[[list[str], Path, str], hire.Opened] = hire.open_window,
        process: Callable[[int], psutil.Process] = psutil.Process,
    ):
        self.home, self.places, self.tell, self.root = home, places, tell, root
        self._open_window, self._process = open_window, process
        self.changed: Callable[[], None] = lambda: None  # so that the page need not wait for its next look
        self.ledger = Ledger(file)
        self._lock = self.ledger.lock
        self._acting = threading.Lock()
        self._closing = threading.Event()
        self._threads: list[threading.Thread] = []
        # A stop raises the number of its team, and whatever was begun under an older number opens nothing more.
        self._stops: Counter[str] = Counter()
        self._opening: dict[str, int] = {}
        self._workers: list[dict] = []
        self._tips: dict[str, dict[str, Tip]] = {}
        self._looked = float("-inf")
        self._looking = False
        self._tips_fault: str | None = None
        self._find_the_lost()

    # What the user asks for -----------------------------------------------------------------------------

    def start(self, plan: Plan, words: str, cancelled: threading.Event) -> dict:
        with self._acting:
            self._room_for_a_team()
            if plan.is_new:
                typed = any(_mentions(_plain(words), form) for form in _forms(plan.name))
                space = workspace.open_new(self.root, plan.name, typed)
            else:
                space = self._existing(plan)
            project, new = self._new_project(plan, words, space), [self._new_part(p) for p in plan.parts]
            try:
                self._place(project, project, new, space, cancelled)
            except CannotPrepare as e:
                made = [project["folder"]] if plan.is_new else []
                raise CannotPrepare(f"{e} Nobody was started.{_kept([*made, *_folders(new, project)])}") from e
            with self._lock:
                project["parts"] = new
                self.ledger.projects.append(project)
            made = [project["folder"]] if plan.is_new else []
            first = self._begin(project, new, 0, made=[*made, *_folders(new, project)])
            return {"id": project["id"], "say": self._hired(project, new, space, first)}

    def add(self, id: str, plan: Plan, words: str, cancelled: threading.Event) -> dict:
        with self._acting:
            project, turn = self._team(id), self._stops[id]
            if project["stopped"] or not self._is_live(project):
                raise CannotDo(f"The {project['name']} team is not at work any more, so nobody was added.")
            self._room_for(project, len(plan.parts), sum(map(self._here, project["parts"])))
            joiner, tips = _joiner(project), self._tips_now(project)
            joined_at = tips[joiner["branch"]].commit if _joined(project, tips) else project["joined_at"]
            base = joined_at or project["base"]
            space = Workspace(Path(project["folder"]), project["mode"], base)
            new = [self._new_part(p, {p["key"] for p in project["parts"]}) for p in plan.parts]
            changes = {"words": f"{project['words']}\n{words}", "parts": [*project["parts"], *new]}
            changes["joined_at"] = joined_at
            if plan.shared:
                changes["shared"] = f"{project['shared']}\n\n{plan.shared}"
            try:
                self._place(project, project | changes, new, space, cancelled)
            except CannotPrepare as e:
                raise CannotPrepare(f"{e} Nobody was added.{_kept(_folders(new, project))}") from e
            with self._lock:
                if self._stops[id] != turn:
                    raise CannotDo(
                        f"The {project['name']} team was stopped meanwhile, so nobody was added."
                        f"{_kept(_folders(new, project))}"
                    )
                project |= changes
                self.ledger.save()
                waits = id in self._opening
            if not waits:
                self._begin(project, new, turn, made=_folders(new, project))
            say = f"{_hire_list(new)} joined the {project['name']} team: {_abouts(new)} {_who_asks(new)}"
            if waits:
                say += " The window opens after the first one of the team is in."
            say += f" {self._tell_joiner(project, brief.new_part_message(joiner['brief'], new))}"
            return {"id": id, "say": say.strip()}

    def stop(self, id: str) -> dict:
        project = self._team(id)
        with self._lock:
            project["stopped"] = _now()  # from here on no more windows open
            self._stops[id] += 1
            self._opening.pop(id, None)
            for part in project["parts"]:
                if part["tool"] == "codex":
                    for parent in list(part["processes"]):
                        self._note_child(part, parent)
            recorded = [(part, p) for part in project["parts"] for p in reversed(part["processes"])]
        ended, left, others = [], [], []
        for part, known in recorded:
            others += [(part, child) for child in self._children(known)]
            why = self._end(known)
            if why:
                left.append({"key": part["key"], "why": why})
            elif why is None and part["key"] not in ended:
                ended.append(part["key"])
        with self._lock:
            for part in project["parts"]:
                if part["key"] in ended:
                    part["ended"] = True
            open_ = [p["role"] for p in project["parts"] if self._runs(p)]
            if open_:
                project["stopped"] = None  # they still work, so the user can still reach, join and stop them
            self.ledger.save()
        self.changed()
        n = len(ended)
        closed = f"{n} window{'' if n == 1 else 's'} closed."
        if open_:
            still = f"{_and(open_)} still {'has' if len(open_) == 1 else 'have'} a window open"
            say = f"The {project['name']} team is not stopped: {still}. {closed if n else 'No window closed.'} "
            say += f"Try it again, or close {'that window' if len(open_) == 1 else 'those windows'} yourself."
        else:
            say = f"The {project['name']} team is stopped: {closed} Its files are still "
            say += "there. To bring one back, open a terminal in its folder and type claude --resume and its id."
        roles = {p["key"]: p["role"] for p in project["parts"]}
        say += "".join(f" {roles[item['key']]} was left alone: {item['why']}" for item in left)
        known = {(p["pid"], p["created"]) for _, p in recorded}
        others = [(part, c) for part, c in others if (c[0].pid, c[2]) not in known]
        until = time.monotonic() + CHILDREN_LEAVE_SECONDS
        while any(_runs(c) for _, c in others) and time.monotonic() < until:
            time.sleep(0.1)
        still = dict.fromkeys((part["role"], c[1]) for part, c in others if _runs(c))
        say += "".join(f" {role} had started {name}, which still runs." for role, name in still)
        return {"say": say, "ended": ended, "left": left}

    def rest(self, id: str) -> dict:
        with self._acting:
            project, turn = self._team(id), self._stops[id]
            self._not_stopped(project)
            waiting = [p for p in project["parts"] if _never_opened(p)]
            if not waiting:
                raise CannotDo("Everybody in this team has been started already.")
            if id in self._opening:
                raise CannotDo("The others start by themselves once the first window is in. Look at that one.")
            if not self._is_live(project):
                self._room_for_a_team()
            self._room_for(project, len(waiting), sum(map(self._runs, project["parts"])))
            lost = [p["role"] for p in waiting if p["error"] == LOST and not self._found_again(p)]
            waiting = [p for p in waiting if not p["processes"]]
            if not waiting:
                self.ledger.save()
                return {"say": f"Bullpen found the missing windows of {project['name']}, so nobody new was started."}
            with self._lock:
                for part in waiting:
                    if part["session"]:
                        part["session"] = str(uuid.uuid4())  # Claude Code takes an id only once
                    part |= {"opened": None, "error": None}
            first = self._begin(project, waiting, turn)
            say = f"The window of {first['role']} in {project['name']} is open"
            say += ", and the others follow." if len(waiting) > 1 else "."
            say += "".join(f" {p['error']}" for p in waiting if p["error"])
            if lost:
                say += f" If an earlier window of {_and(lost)} is still there, close that one."
            return {"say": f"{say} {_who_asks(waiting)}"}

    def join(self, id: str) -> dict:
        with self._acting:
            project, turn = self._team(id), self._stops[id]
            self._not_stopped(project)
            joiner, tips = _joiner(project), self._tips_now(project)
            others = [p for p in project["parts"] if p is not joiner]
            unsure = [p["role"] for p in others if _subject(tips, p) != brief.part_done(p["key"])]
            branches = [p["branch"] for p in others if p["branch"]]
            if self._runs(joiner):
                worker = self._matched(project).get(joiner["key"])
                if worker is None:
                    raise CannotDo(f"Bullpen cannot reach {joiner['role']} yet. Look at its window.")
                try:
                    self.tell([worker["id"]], brief.join_message(joiner["brief"], branches))
                except ValueError as e:
                    raise CannotDo(str(e)) from e
                say = f"{joiner['role']} was asked to join the parts of {project['name']}."
            else:
                if not self._is_live(project):
                    self._room_for_a_team()
                with self._lock:
                    joiner |= {"tool": "claude", "session": str(uuid.uuid4()), "opened": None, "error": None}
                    joiner["processes"] = []
                message = brief.takeover_message(joiner["role"], joiner["key"], joiner["brief"])
                self._begin(project, [joiner], turn, message)
                say = f"{joiner['role']} had left, so a new Claude Code agent joins the parts of {project['name']}."
            if unsure and project["mode"] != "shared":
                say += f" {_and(unsure)} {'has' if len(unsure) == 1 else 'have'} not said that the work is done."
            return {"say": say}

    def status(self, id: str) -> str:
        project = self._team(id)
        seen = self._for_the_page(project, self._matched(project))
        by_state: dict[str, list[dict]] = {}
        for part in seen["parts"]:
            by_state.setdefault(part["state"], []).append(part)
        said = [_in_words(state, by_state[state]) for state in STATES if state in by_state]
        n = len(seen["parts"])
        end = "The parts are joined." if seen["joined"] else "The parts are not joined yet."
        again = [START_AGAIN] if any(p["id"] == id for p in self.waiting()) else []
        return " ".join([f"{project['name']}, {n} agent{'' if n == 1 else 's'}.", *said, *again, end])

    # What the page and the manager see ------------------------------------------------------------------

    def live(self) -> list[dict]:
        with self._lock:
            return [
                {"id": p["id"], "name": p["name"], "parts": sum(map(self._here, p["parts"]))}
                for p in self.ledger.projects
                if self._is_live(p)
            ]

    def waiting(self) -> list[dict]:
        with self._lock:
            return [
                {"id": p["id"], "name": p["name"], "live": self._is_live(p)}
                for p in self.ledger.projects
                if not p["stopped"] and p["id"] not in self._opening and any(map(_never_opened, p["parts"]))
            ]

    def now(self, id: str) -> dict:
        """What PLAN gets for team_now: from the ledger, never from a file that agents can write to."""
        project = self._team(id)
        fields = ("key", "role", "task", "owns")
        parts = [p for p in project["parts"] if self._here(p)]
        about = {"project": project["name"], "goal": project["goal"], "shared": project["shared"]}
        return about | {"workers": [{k: p[k] for k in fields} for p in parts]}

    def all(self) -> list[dict]:
        with self._lock:
            projects = list(reversed(self.ledger.projects))
            return [self._for_the_page(p, self._matched(p), whole=True) for p in projects]

    def view(self, workers: list[dict]) -> tuple[list[dict], list[dict], str | None]:
        with self._lock:
            self._workers, shown_, badges = workers, [], {}
            live = [p for p in self.ledger.projects if self._is_live(p)]
            for project in live:
                found = self._matched(project)
                shown_.append(self._for_the_page(project, found))
                for part in project["parts"]:
                    if worker := found.get(part["key"]):
                        named = {"id": project["id"], "name": project["name"], "mark": project["mark"]}
                        badges[worker["id"]] = named | {"key": part["key"], "role": part["role"]}
            self._look_at_commits(live)
            marked = [w | {"project": badges[w["id"]]} if w["id"] in badges else w for w in workers]
            if self.ledger.unsaved:
                self.ledger.save()
            return marked, shown_, self.ledger.fault or self.ledger.unsaved or self._tips_fault

    def folders(self) -> dict[str, tuple[str, str]]:
        """The project and folder of each agent that the last view() found, for the blackboard."""
        with self._lock:
            return {
                worker["id"]: (project["name"], part["folder"])
                for project in self.ledger.projects
                if self._is_live(project)
                for part in project["parts"]
                if (worker := self._matched(project).get(part["key"]))
            }

    def close(self) -> None:
        self._closing.set()
        for thread in self._threads:
            thread.join(2)

    # Getting ready --------------------------------------------------------------------------------------

    def _room_for_a_team(self) -> None:
        if len(live := self.live()) >= MOST_TEAMS:
            names = _and([p["name"] for p in live])
            raise CannotDo(f"{MOST_TEAMS} teams are at work already, {names}. Stop one of them first.")

    @staticmethod
    def _room_for(project: dict, more: int, there: int) -> None:
        if there + more > MOST_PARTS:
            raise CannotDo(f"A team has at most {MOST_PARTS} agents, and {there} are there already.")
        if project["mode"] == "shared" and there + more > MOST_SHARED:
            raise CannotDo(f"They all work in one folder there, so at most {MOST_SHARED} agents fit.")

    def _existing(self, plan: Plan) -> Workspace:
        places, unclear = self.places()
        folder = next((p.folder for p in places if p.project == plan.name and p.folder.name.lower() == plan.name), None)
        if folder is None:
            why = unclear.get(plan.name) or f"Bullpen cannot find the main folder of {plan.name}."
            raise CannotPrepare(f"{why} Nobody was started.")
        with self._lock:
            if any(self._is_live(p) and Path(p["folder"]) == folder for p in self.ledger.projects):
                raise CannotDo(f"A team works on {plan.name} already. You can add a worker to it, or stop it first.")
        space = workspace.open_existing(folder)
        if space.mode == "shared" and len(plan.parts) > MOST_SHARED:
            raise CannotDo(
                f"{plan.name} has no git history of its own, so a team works in that one folder, with at most "
                f"{MOST_SHARED} agents. {len(plan.parts)} were planned. Type it again with a team of {MOST_SHARED}."
            )
        return space

    def _new_project(self, plan: Plan, words: str, space: Workspace) -> dict:
        marks = {p["mark"] for p in self.ledger.projects if self._is_live(p)}
        id = secrets.token_hex(4)
        return {
            "id": id,
            "name": space.folder.name if plan.is_new else plan.name,
            "goal": plan.goal,
            "words": words,
            "shared": plan.shared,
            "folder": shown(space.folder),
            "mode": space.mode,
            "base": space.base,
            "joined_at": None,
            "brief": workspace.brief_name(space, id),
            "at": _now(),
            "mark": next(n for n in range(MOST_TEAMS + 1) if n not in marks),
            "stopped": None,
            "parts": [],
        }

    @staticmethod
    def _new_part(part: Part, taken: set[str] | frozenset = frozenset()) -> dict:
        key = next(k for k in (part.key, *(f"{part.key}{c}" for c in "bcdefghijklmnopqrstuvwxyz")) if k not in taken)
        return {
            "key": key,
            "role": part.role,
            "tool": part.tool,
            "task": part.task,
            "owns": list(part.owns),
            "joins": part.joins,
            "folder": "",
            "branch": None,
            "brief": "",
            "brief_sha": None,
            "session": str(uuid.uuid4()) if part.tool == "claude" else None,
            "opened": None,
            "error": None,
            "ended": False,
            "processes": [],
        }

    def _place(self, project: dict, draft: dict, new: list[dict], space: Workspace, cancelled) -> None:
        """A folder for each new part, and the same TEAM.md in the folder of everybody. draft is the project as it
        will be: nobody else sees the new parts before their folders are ready."""
        for part in new:
            self._go_on(cancelled)
            tree = workspace.tree(space, part["key"], part["joins"])
            part |= {"folder": shown(tree.folder), "branch": tree.branch, "brief": project["brief"]}
        text = brief.text(draft | {"parts": [*project["parts"], *new]})
        written: dict[str, tuple[str, str]] = {}
        spare = f"TEAM-{project['id']}-{len(project['parts']) + len(new)}.md"
        if space.mode != "shared":
            workspace.keep_out_of_commits(space.folder, project["brief"])
        for part in [*project["parts"], *new]:
            folder = Path(part["folder"])
            if part["folder"] not in written and folder.is_dir():
                done = workspace.write_brief(folder, part["brief"], text, part["brief_sha"], spare)
                if done[0] == spare and space.mode != "shared":
                    workspace.keep_out_of_commits(space.folder, spare)
                written[part["folder"]] = done
            if part["folder"] in written:
                part["brief"], part["brief_sha"] = written[part["folder"]]
        self._go_on(cancelled)

    @staticmethod
    def _go_on(cancelled: threading.Event) -> None:
        if cancelled.is_set():
            raise CannotPrepare("Stopped.")

    # Opening windows ------------------------------------------------------------------------------------

    @staticmethod
    def _first(parts: list[dict]) -> dict | None:
        """Claude Code asks once whether the main folder can be trusted, and that also counts for its worktrees."""
        claude = [p for p in parts if p["tool"] == "claude"]
        return next((p for p in claude if p["joins"]), claude[0] if claude else None)

    def _begin(
        self,
        project: dict,
        parts: list[dict],
        turn: int,
        message: str | None = None,
        made: list[str] | tuple = (),
    ) -> dict:
        """Opens one window now and has the others follow. Returns the part that has it. turn is what _stops said
        when the user asked, and made are the folders that are new."""
        first = self._first(parts)
        ordered = sorted(parts, key=lambda p: p is not first)
        with self._lock:
            if self._stops[project["id"]] == turn:
                self._opening[project["id"]] = turn
        begun = None
        try:
            begun = next((p for p in ordered if self._open(project, p, turn, message)), None)
        finally:
            if begun is None:
                self._opened_all(project, turn)
        if begun is None:
            why = " ".join(p["error"] for p in parts if p["error"])
            if self._stops[project["id"]] != turn:
                why = f"The {project['name']} team was stopped meanwhile."
            again = f" {START_AGAIN}" if message is None and not project["stopped"] else ""
            raise CannotDo(f"Nobody was started. {why}".strip() + _kept(made) + again)
        self._run(self._open_the_rest, project, begun if begun["tool"] == "claude" else None, turn)
        self.changed()
        return begun

    def _opened_all(self, project: dict, turn: int) -> None:
        with self._lock:
            if self._opening.get(project["id"]) == turn:
                del self._opening[project["id"]]

    def _open(self, project: dict, part: dict, turn: int, message: str | None = None) -> bool:
        with self._lock:
            if self._stops[project["id"]] != turn or self._closing.is_set():
                return False
            part |= {"opened": _now(), "ended": False}
            # Bullpen may only open what it could still find and stop after a restart.
            if not self.ledger.save():
                part |= {"opened": None, "error": f"{part['role']} could not start: {self.ledger.unsaved}"}
                return False
            others = len(project["parts"]) - 1
            message = message or brief.first_message(part["role"], part["key"], others, part["brief"])
            try:
                argv = hire.command(part["tool"], message, part["role"], part["session"])
                window = self._open_window(argv, Path(part["folder"]), part["tool"])
            except (OSError, hire.CannotStart) as e:
                why = e.strerror if isinstance(e, OSError) else e
                part["error"] = f"{part['role']} could not start: {str(why).rstrip('.')}."
                self.ledger.save()
                return False
            exe = Path(argv[0]).name.lower()
            part["processes"].append({"pid": window.pid, "created": window.created, "exe": exe})
            self.ledger.save()
        if part["tool"] == "codex":
            self._run(self._note_children, part, part["processes"][-1])
        return True

    def _open_the_rest(self, project: dict, first: dict | None, turn: int) -> None:
        try:
            deadline = time.monotonic() + PATIENCE_SECONDS
            while first and not self._inside(first):
                if self._closing.wait(LOOK_SECONDS) or self._stops[project["id"]] != turn or not self._runs(first):
                    return
                if time.monotonic() > deadline:
                    return
            # One that the user adds meanwhile is waiting here too.
            while True:
                with self._lock:
                    part = next((p for p in project["parts"] if _not_started(p)), None)
                    if part is None:
                        return self._opened_all(project, turn)
                if not self._open(project, part, turn) and _not_started(part):
                    return
                self._closing.wait(APART_SECONDS)
        finally:
            self._opened_all(project, turn)

    def _inside(self, part: dict) -> bool:
        return any(self._session(p["pid"]) == part["session"] for p in part["processes"])

    def _session(self, pid: int) -> str | None:
        try:
            return read_changing_json(self.home / f".claude/sessions/{pid}.json").get("sessionId")
        except (FileNotFoundError, PermissionError, ValueError):
            return None  # not there yet, or being written right now

    def _note_children(self, part: dict, parent: dict) -> None:
        """Codex runs as node with a child that would live on without it. No other child is ever Bullpen's to end."""
        deadline = time.monotonic() + CHILD_SECONDS
        while time.monotonic() < deadline and not self._closing.wait(1):
            if self._note_child(part, parent):
                return

    def _note_child(self, part: dict, parent: dict) -> bool:
        for child, name, created in self._children(parent, recursive=False):
            known = {"pid": child.pid, "created": created, "exe": name.lower()}
            if known["exe"] == f"{part['tool']}.exe" and created >= parent["created"]:
                with self._lock:
                    if known not in part["processes"]:
                        part["processes"].append(known)
                        self.ledger.save()
                return True
        return False

    def _find_the_lost(self) -> None:
        """If Bullpen was closed between opening a window and noting it, the session id that it made up shows which."""
        with self._lock:
            for project in self.ledger.projects:
                for part in project["parts"]:
                    if part["opened"] is None or part["processes"] or part["error"]:
                        continue
                    if not self._found_again(part):
                        part["error"] = LOST
                    self.ledger.save()

    def _found_again(self, part: dict) -> bool:
        found = self._process_of(part["session"]) if part["session"] else None
        if found:
            with self._lock:
                part["processes"].append(found)
                part["error"] = None
        return bool(found)

    def _process_of(self, session: str) -> dict | None:
        for file in (self.home / ".claude/sessions").glob("*.json"):
            if file.stem.isdecimal() and self._session(int(file.stem)) == session:
                try:
                    p = self._process(int(file.stem))
                    if p.name().lower() == "claude.exe":
                        return {"pid": p.pid, "created": p.create_time(), "exe": "claude.exe"}
                except psutil.NoSuchProcess:
                    continue
        return None

    # Who is who -----------------------------------------------------------------------------------------

    def _team(self, id: str) -> dict:
        with self._lock:
            if project := self.ledger.find(id):
                return project
        raise UnknownTeam(id)

    def _running(self, known: dict) -> psutil.Process | None:
        """The process that was noted, not another one that has its number now."""
        try:
            p = self._process(known["pid"])
            return p if abs(p.create_time() - known["created"]) < SAME_START else None
        except psutil.NoSuchProcess:
            return None

    def _runs(self, part: dict) -> bool:
        return any(self._running(p) for p in part["processes"])

    def _here(self, part: dict) -> bool:
        return self._runs(part) or _not_started(part)

    def _is_live(self, project: dict) -> bool:
        return project["id"] in self._opening or any(map(self._runs, project["parts"]))

    def _matched(self, project: dict) -> dict[str, dict]:
        """The agent in the office for each part, as far as that is certain."""
        found = {}
        for part in project["parts"]:
            pids = {p["pid"] for p in part["processes"] if self._running(p)}
            if not pids:
                continue
            mine = [w for w in self._workers if "parent" not in w and w["id"].partition(":")[0] in _sources(part)]
            by_pid = [w for w in mine if pids & {w["detail"].get("pid"), *(x["pid"] for x in w.get("windows", ()))}]
            if part["tool"] == "claude" or by_pid:
                here = by_pid
            else:
                same = [p for p in project["parts"] if p["tool"] == part["tool"] and p["folder"] == part["folder"]]
                here = [w for w in mine if len(same) == 1 and _started_here(w, part)]
            if len(here) == 1:
                found[part["key"]] = here[0]
        return found

    def _for_the_page(self, project: dict, found: dict[str, dict], whole: bool = False) -> dict:
        tips = self._tips.get(project["id"], {})
        joined = _joined(project, tips)
        parts = []
        for part in project["parts"]:
            worker = found.get(part["key"])
            state, why = self._state(project, part, worker, _subject(tips, part), joined)
            fields = ("key", "role", "tool", "joins", "branch", "folder", "session", *(("task", "owns") * whole))
            shown_ = {k: part[k] for k in fields} | {"about": _about(part["task"]), "state": state, "why": why}
            parts.append(shown_ | {"worker": worker["id"] if worker else None})
        fields = ("id", "name", "goal", "folder", "mode", "mark", "at", *(("words", "shared", "stopped") * whole))
        more = {"live": self._is_live(project)} if whole else {}
        opening = project["id"] in self._opening
        return {k: project[k] for k in fields} | more | {"joined": joined, "opening": opening, "parts": parts}

    def _state(self, project: dict, part: dict, worker: dict | None, tip: str | None, joined: bool) -> tuple[str, str]:
        if not self._runs(part):
            if part["error"]:
                return "failed", part["error"]
            if _not_started(part):
                if project["stopped"]:
                    return "stopped", "Not started"
                return "not_started", "Waits for the first window" if project["id"] in self._opening else "Not started"
            return ("stopped", "") if part["ended"] else ("closed", CLOSED)
        if worker is None:
            late = _now() - part["opened"] > AT_THE_DOOR_SECONDS * 1000
            if part["tool"] == "claude" and late and not any(self._session(p["pid"]) for p in part["processes"]):
                return "at_door", "Look at its window. It may ask whether you trust the folder."
            return "running", "Its window is open"
        if worker["state"] in ("waiting", "working"):
            return worker["state"], ""
        if worker["state"] != "idle":
            return "running", "Its window is open"
        if joined if part["joins"] else tip == brief.part_done(part["key"]):
            return "done", ""
        if part["joins"] and tip == brief.part_done(part["key"]):
            return "idle", "Its own part is done. It joins the parts when the others are done"
        return "idle", ""

    def _tips_now(self, project: dict) -> dict[str, Tip]:
        if project["mode"] == "shared":
            return {}
        found = workspace.tips(Path(project["folder"]), [p["branch"] for p in project["parts"]])
        self._tips[project["id"]] = found
        return found

    def _look_at_commits(self, live: list[dict]) -> None:
        """On a thread, so that nobody who looks at the office waits for git."""
        live = [p for p in live if p["mode"] != "shared"]
        if not live or self._looking or time.monotonic() - self._looked < TIPS_EVERY or self._closing.is_set():
            return

        def look() -> None:
            fault = None
            for project in live:
                try:
                    self._tips_now(project)
                except CannotPrepare as e:
                    fault = str(e)
            self._tips_fault, self._looked, self._looking = fault, time.monotonic(), False

        self._looking = True
        self._run(look)

    # Ending ---------------------------------------------------------------------------------------------

    def _end(self, known: dict) -> str | None:
        """None once it is closed, "" if it was closed before, and otherwise why it was left alone."""
        listed = os.environ.get(ALLOWLIST)
        try:
            p = self._process(known["pid"])
            if abs(p.create_time() - known["created"]) >= SAME_START:
                return "Its window was closed already, and another program has its number now."
            if p.name().lower() != known["exe"] or known["exe"] not in ENDABLE:
                return "It is not the program that Bullpen started."
            if listed is not None and str(known["pid"]) not in {n.strip() for n in listed.split(",")}:
                return f"It is not in {ALLOWLIST}."
            p.terminate()
            p.wait(END_SECONDS)
        except psutil.NoSuchProcess:
            return ""
        except psutil.TimeoutExpired:
            return f"It did not close within {END_SECONDS} seconds."
        except psutil.AccessDenied:
            return "Windows did not let Bullpen close it."
        return None

    def _children(self, known: dict, recursive: bool = True) -> list[tuple[psutil.Process, str, float]]:
        found = []
        try:
            for child in p.children(recursive=recursive) if (p := self._running(known)) else []:
                try:
                    if (name := child.name()).lower() != "conhost.exe":
                        found.append((child, name, child.create_time()))
                except psutil.Error:
                    continue
        except psutil.Error:
            pass  # it closed, or it is not ours to look into. Then there is nothing to name either.
        return found

    # Words ----------------------------------------------------------------------------------------------

    def _hired(self, project: dict, parts: list[dict], space: Workspace, first: dict | None) -> str:
        name, folder = project["name"], project["folder"]
        where = f"a new project in {folder}" if space.mode == "new" else f"in {folder}"
        joiner = _joiner(project)
        said = [f"Hired {len(parts)} agents for {name}, {where}. {_abouts(parts)}"]
        if space.mode == "shared":
            said.append("They all work in that one folder.")
            said.append(
                f'{joiner["role"]} puts the parts together when you press Join the parts or type "join the parts".'
            )
        else:
            said.append(f"{joiner['role']} puts the parts together at the end.")
        if space.dirty:
            files = "1 changed file" if space.dirty == 1 else f"{space.dirty} changed files"
            verb, them = ("is", "it") if space.dirty == 1 else ("are", "them")
            said.append(f"{files} in {name} {verb} not committed. The team does not see {them}.")
        if first and len(parts) > 1:
            said.append(f"The window of {first['role']} opens first, and the others once it is in.")
        said.append(_who_asks(parts))
        if failed := [p["error"] for p in parts if p["error"]]:
            said += [*failed, START_AGAIN]
        return " ".join([*said, "To end it, press Stop the team or type it."])

    def _tell_joiner(self, project: dict, text: str) -> str:
        joiner = _joiner(project)
        if not self._runs(joiner):
            return "Nobody is there to join the parts. Press Join the parts when they are done."
        worker = self._matched(project).get(joiner["key"])
        if worker is None:
            return f"{joiner['role']} could not be told about it yet. Press Join the parts when they are done."
        try:
            self.tell([worker["id"]], text)
        except ValueError as e:
            return f"{joiner['role']} was not told about it: {e}"
        return f"{joiner['role']} is told to join that too."

    @staticmethod
    def _not_stopped(project: dict) -> None:
        if project["stopped"]:
            raise CannotDo(f"The {project['name']} team was stopped. Start a new team for the project instead.")

    def _run(self, work: Callable, *args) -> None:
        def guarded() -> None:
            try:
                work(*args)
            except Exception as e:  # a thread has no caller, so the page has to show this
                log.exception("A team thread failed")
                self._tips_fault, self._looking = f"{type(e).__name__}: {e}", False

        thread = threading.Thread(target=guarded, daemon=True)
        self._threads = [t for t in self._threads if t.is_alive()] + [thread]
        thread.start()


def _now() -> int:
    return int(time.time() * 1000)


def _not_started(part: dict) -> bool:
    return part["opened"] is None and not part["error"]


def _never_opened(part: dict) -> bool:
    return not part["processes"] and (part["opened"] is None or bool(part["error"]))


def _subject(tips: dict[str, Tip], part: dict) -> str | None:
    tip = tips.get(part["branch"])
    return tip.subject if tip else None


def _joined(project: dict, tips: dict[str, Tip]) -> bool:
    """A part that was added after everything was joined is not in that commit, so it takes a new one."""
    joiner = _joiner(project)
    return _subject(tips, joiner) == brief.TEAM_DONE and tips[joiner["branch"]].commit != project["joined_at"]


def _joiner(project: dict) -> dict:
    return next(p for p in project["parts"] if p["joins"])


def _runs(child: tuple[psutil.Process, str, float]) -> bool:
    return child[0].is_running()


def _sources(part: dict) -> tuple[str, ...]:
    return ("codex", "codex-pid") if part["tool"] == "codex" else (part["tool"],)


def _started_here(worker: dict, part: dict) -> bool:
    folder, started = worker["detail"].get("folder"), worker["detail"].get("started")
    same = folder and os.path.normcase(os.path.normpath(folder)) == os.path.normcase(os.path.normpath(part["folder"]))
    return bool(same and started and started >= part["opened"] - 1000)


def _about(task: str) -> str:
    line = task.split("\n")[0].strip()
    first = line.partition(". ")[0].rstrip(".")
    return first if len(first) <= ABOUT else f"{first[: ABOUT - 3].rpartition(' ')[0] or first[: ABOUT - 3]}..."


def _abouts(parts: list[dict]) -> str:
    return " ".join(
        f"{p['role']}: {_about(p['task'])}{'' if _about(p['task']).endswith('...') else '.'}" for p in parts
    )


def _and(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _hire_list(parts: list[dict]) -> str:
    return _and([p["role"] for p in parts])


def _who_asks(parts: list[dict]) -> str:
    many, tools = len(parts) > 1, {p["tool"] for p in parts}
    said = []
    if "claude" in tools:
        said.append(f"{'They use' if many else 'It uses'} your Claude plan, and so do the helpers they start.")
        if not many:
            said[-1] = said[-1].replace("they start", "it starts")
    asks = f"{'They ask' if many else 'It asks'} before {'they change' if many else 'it changes'} files or "
    asks += f"{'run' if many else 'runs'} commands."
    if tools != {"codex"}:
        said.append(asks if "codex" not in tools else f"{asks[:-1]}, except Codex.")
    if "codex" in tools:
        said.append("Codex works on your ChatGPT account and changes files in its own folder without asking.")
    if "opencode" in tools:
        said.append("OpenCode uses the account you set up in it.")
    if other := [hire.NAMES[t] for t in ("codex", "opencode") if t in tools]:
        said.append(f"Questions by {_and(other)} do not show here, so look at the window.")
    return " ".join(said)


def _folders(new: list[dict], project: dict) -> list[str]:
    return [p["folder"] for p in new if p["folder"] and p["folder"] != project["folder"]]


def _kept(made: list[str]) -> str:
    return f" Still there: {', '.join(made)}." if made else ""


def _in_words(state: str, parts: list[dict]) -> str:
    who, one = _and([p["role"] for p in parts]), len(parts) == 1
    if state == "failed":
        return " ".join(p["why"] if p["why"].startswith(p["role"]) else f"{p['role']}: {p['why']}" for p in parts)
    return {
        "waiting": f"{who} {'needs' if one else 'need'} you.",
        "at_door": f"Look at the window of {who}. It may ask whether you trust the folder.",
        "working": f"{who} {'is' if one else 'are'} working.",
        "running": f"{who} {'has' if one else 'have'} a window open, but Bullpen cannot see what happens there.",
        "idle": f"{who} {'is' if one else 'are'} idle and {'has' if one else 'have'} not said that all is done.",
        "done": f"{who} {'says it is' if one else 'say they are'} done.",
        "closed": f"The window of {who} is closed." if one else f"The windows of {who} are closed.",
        "not_started": f"{who} {'has' if one else 'have'} not started.",
        "stopped": f"{who} {'was' if one else 'were'} stopped.",
    }[state]
