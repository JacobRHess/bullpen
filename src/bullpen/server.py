import argparse
import json
import logging
import os
import sys
import threading
import time
import webbrowser
from collections.abc import Callable
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from .answer.http import PAGE_HEADERS, WAITING, AnswerServer, Rejected, _check_fields, drop_body
from .answer.service import AnswerService
from .board import Board
from .brain import read_brain
from .collect import Collector, is_dismissed
from .comfy import comfy_picture
from .control.control import Control
from .control.here import Here
from .control.manager import ControlManager
from .control.manager import routes as control_routes
from .control.there import There
from .council import Council
from .crew.apps import Apps
from .crew.bench import Benches
from .crew.beside import Targets
from .crew.crew import MOST, ROUNDS, Crew, dev_folder
from .crew.drafts import Drafts
from .crew.everyone import Post
from .crew.http import CrewApi
from .crew.join import helped
from .crew.need import needs
from .crew.pictures import NoPicture, Pictures
from .crew.reach import Reach
from .crew.readers import Others
from .crew.shelf import Shelf
from .crew.talk import Talk
from .crew.talk import routes as talk_routes
from .ending import StillOpen, close
from .explain import CannotExplain, Explainer
from .far.computers import computers
from .far.ids import computer as computer_of
from .far.ids import is_far
from .history import memories, page, shelf
from .load import Load
from .locals import store as locals_store
from .locals.chats import Chats
from .locals.chip import Chips
from .locals.http import routes as locals_routes
from .locals.roles import Roles, shown
from .locals.table import Table
from .mail.office import Postman
from .manager.broadcast import Broadcast
from .manager.http import _unless_refused
from .manager.manager import ClaudeCli, Refused
from .manager.meeting import ACTIVE, Meeting
from .manager.meeting_manager import MeetingApi
from .manager.needed import unread
from .manager.reports import Reports, routes
from .memorizer import CannotMemorize, Memorizer
from .moods import Moods
from .one_desk import conversation
from .phone.phones import Phones
from .phone.server import PhoneApi, PhoneServer, phone_handler, phone_routes
from .project.team import Teams
from .project.workspace import ROOT
from .screens import Screens
from .thoughts import Thoughts, sorted_steps
from .usage import Usage, ask_claude

STATIC = Path(__file__).parent / "static"
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".ttf": "font/ttf",
}
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; connect-src 'self'; img-src 'self'; "
    "frame-ancestors 'none'"
)
ANSWER_LOG = Path.home() / ".bullpen" / "answers.jsonl"
REFRESH_SECONDS = 1.5
KEEP_LEFT = 50
RELEASED_AT_ONCE = MOST
LONGEST_POST = 4096
# A connection that says nothing for this long is closed. After a sleep of the PC its other end may be long gone.
SILENT_SECONDS = 60
IN_MEETING = "It is in a meeting. Wait for the end, or stop the meeting first."
log = logging.getLogger("bullpen")


class Office:
    """Collects only while a page is watching, so an unattended server costs next to nothing. Only the load goes on."""

    def __init__(
        self,
        collector: Collector,
        usage: Usage | None = None,
        crew: Crew | None = None,
        memorizer: Memorizer | None = None,
        council: Council | None = None,
    ):
        self.collector = collector
        self.load = Load(collector)
        self.board = Board()
        self.thoughts, self.screens = Thoughts(collector.home), Screens(collector.home)
        self.usage = usage or Usage(collector.home)
        self.shelf, self.moods = Shelf(collector.home), Moods()
        self.joined: dict[str, tuple[str, str]] = {}
        self.crew = crew or Crew(
            lambda: self.look()["topics"],
            collector.home,
            rounds=ROUNDS,
            need=lambda: needs(self.look()["topics"], self.workers, collector.home),
            keep=self.keep,
            targets=Targets(
                collector.home, self.state, lambda: self.workers, lambda: self.crew.attached(), self.folder_of
            ),
            benches=Benches(collector.home),
        )
        self.memorizer = memorizer or Memorizer(collector.home, close=self.close)
        self.explainer = Explainer()
        self.council = council or Council(collector.home, lambda: self.crew.places()[0])
        collector.hidden = lambda: self.council.pids() | self.crew.pids() | (self.table.pids() if self.table else set())
        self.teams: Teams | None = None
        self.projects: dict[str, str] = {}
        self.helps: dict[str, str] = {}
        self.reports: Reports | None = None
        self.meeting: Meeting | None = None
        self.port: int | None = None
        self.mail: Postman | None = None
        self.roles: Roles | None = None
        self.chats: Chats | None = None
        self.table: Table | None = None
        self.talk: Talk | None = None
        self.control: Control | None = None
        self.broken: dict[str, str] = {}
        self.lock = threading.Lock()
        self.body, self.taken = b"", 0.0
        self.workers: dict[str, tuple[dict, Path | None]] = {}
        self.left: dict[str, tuple[dict, Path | None]] = {}

    def without(self, file: str, error: Exception) -> None:
        """One damaged file must not keep the whole office shut. The page says what is missing because of it."""
        log.error("%s could not be used", file, exc_info=error)
        self.broken[file] = f"{type(error).__name__}: {error}. Bullpen runs without it until you repair it and restart."

    def state(self) -> bytes:
        # A slow source holds up one request at most: the others get the last picture meanwhile.
        if not self.lock.acquire(blocking=not self.body):
            return self.body
        try:
            if not self.body or time.monotonic() - self.taken > REFRESH_SECONDS:
                jobs = [dict(j) for j in self.memorizer.jobs]
                # Whoever was memorized is gone until their session goes on.
                self.collector.dismissed = {j["worker"]: j["since"] for j in jobs if j["closed"]}
                snapshot = self.collector.snapshot()
                if self.broken:
                    snapshot["errors"] = snapshot.get("errors", {}) | self.broken
                snapshot["workers"] = [w for w in snapshot["workers"] if not is_dismissed(w, self.collector.dismissed)]
                snapshot["workers"] = self.crew.place(self.council.hide(snapshot["workers"]))
                known = self.find_teams(snapshot)
                self.remember(snapshot["workers"])
                try:
                    snapshot["topics"], fault = self.board.topics(
                        snapshot["workers"], self.collector.transcripts, known
                    )
                except Exception as e:  # the office still opens without its blackboard, and says why
                    log.exception("The blackboard failed")
                    snapshot["topics"], fault = None, f"{type(e).__name__}: {e}"
                if fault:
                    snapshot.setdefault("errors", {})["the blackboard"] = fault
                topics = snapshot["topics"] or []
                self.projects = {id: t["name"] for t in topics if t["project"] for id in t["workers"]}
                if fault := self.thoughts.add(snapshot["workers"], self.collector.transcripts, self.crew.brain):
                    snapshot.setdefault("errors", {})["some thoughts"] = fault
                self.join(snapshot["workers"])
                if self.reports:
                    try:
                        self.reports.note(snapshot | {"topics": topics})
                    except Exception as e:  # the office still opens, and says that the news has a hole
                        log.exception("Noting what happened failed")
                        snapshot.setdefault("errors", {})["the news"] = f"{type(e).__name__}: {e}"
                snapshot["usage"] = with_far(self.usage.items(), snapshot.get("far", []))
                # A page that can act has an address that ends with this start. This one leads it to the next.
                snapshot["port"] = self.port
                snapshot["memories"] = jobs
                snapshot["meeting"] = self.meeting and self.meeting.status()
                snapshot["council"] = self.council.brief()
                snapshot["mail"] = self.mail and self.mail.brief()
                snapshot["table"] = self.table and self.table.brief()
                self.show_roles(snapshot["workers"])
                self.moods.mark(snapshot["workers"], self.collector.transcripts)
                reports = self.crew.reports()
                lost = None
                for r in reports:
                    try:
                        self.keep(r)
                    except Exception as e:  # one report must not close the whole office
                        log.exception("A report could not be kept")
                        lost = f"One could not be kept ({type(e).__name__}: {e})."
                wrong = lost or self.shelf.fault()
                snapshot["crew"] = with_present_ids(self.shelf.list(), snapshot["workers"])
                # One may have ended since the workers were counted, even after reports() was read, and must not
                # look alive beside its last report.
                over = {r["id"] for r in (*reports, *snapshot["crew"]) if r["state"] != "working"}
                snapshot["workers"] = [w for w in snapshot["workers"] if w["id"] not in over]
                if wrong:
                    snapshot.setdefault("errors", {})["all chudling reports"] = wrong
                self.body = json.dumps(snapshot).encode()
                self.taken = time.monotonic()
            return self.body
        finally:
            self.lock.release()

    def show_roles(self, workers: list[dict]) -> None:
        for w in workers if self.roles else ():
            if w["kind"] == "ollama" and (role := shown(self.roles.of(w["id"]))):
                w["detail"]["role"], w["nick"] = role, self.roles.of(w["id"])["name"]

    def find_teams(self, snapshot: dict) -> dict[str, tuple[str, str]]:
        """Adds the teams, and returns the project and folder of their agents. The office opens without them too."""
        snapshot["projects"] = []
        if not self.teams:
            return {}
        try:
            snapshot["workers"], snapshot["projects"], fault = self.teams.view(snapshot["workers"])
            known = self.teams.folders()
        except Exception as e:
            log.exception("Looking at the teams failed")
            known, fault = {}, f"{type(e).__name__}: {e}"
        if fault:
            snapshot.setdefault("errors", {})["the team"] = fault
        return known

    def look(self) -> dict:
        """The state for code that acts on it. The page is told why the blackboard is missing, here it is just empty."""
        seen = json.loads(self.state())
        return seen | {"topics": seen["topics"] or []}

    def folder_of(self, id: str) -> Path | None:
        """The project folder that one agent works in, if it is one that helpers may read."""
        found = self.board.folder(id, self.projects.get(id))
        return dev_folder(found) if found else None

    def task_of(self, id: str) -> str | None:
        """What the user asked of somebody last, as it stands in the transcript."""
        found = self.brain(id)
        return json.loads(found).get("task") if found else None

    def join(self, workers: list[dict]) -> None:
        """Each released helper stays with the agent it was sent to, or joins a main agent of its project."""
        projects = {r["id"]: r["project"] for r in self.crew.reports()}
        self.joined = {id: lead for id, lead in self.joined.items() if id in projects}
        self.helps = helped(workers, projects, self.projects, self.crew.attached() | self.helps)
        here = {w["id"]: w for w in workers}
        for id, lead in self.helps.items():
            name = here[lead]["name"]
            here[id]["helps"], here[id]["detail"]["reports_to"] = lead, name
            self.joined[id] = (lead, name)

    def keep(self, report: dict) -> None:
        lead, name = self.joined.get(report["id"], (None, None))
        self.shelf.put(report | {"helped": lead, "helped_name": name})

    def put_away(self, act: Callable, value) -> dict:
        done = act(value)
        self.taken = 0.0
        return done

    def brain(self, id: str) -> bytes | None:
        """Uses the newest snapshot there is: reading one transcript must not wait for a slow source."""
        if not self.body:
            self.state()
        if id.startswith("crew:"):
            found = self.crew.brain(id)
            return None if found is None else json.dumps(sorted_steps(found)).encode()
        known = self.workers.get(id) or self.left.get(id)
        if known is None:
            return None
        gone = {"left": True} if id not in self.workers else {}
        return json.dumps(sorted_steps(read_brain(self.collector.home, *known)) | gone).encode()

    def wall(self, had: str) -> bytes:
        """The last lines of everybody, or only that nothing changed since the wall that has this v."""
        if not self.body:
            self.state()
        workers = [w for w, _ in self.workers.values()]
        return json.dumps(self.screens.view(workers, self.collector.transcripts, self.crew.brain, had)).encode()

    def remember(self, workers: list[dict]) -> None:
        now = {w["id"]: (w, self.collector.transcripts.get(w["id"])) for w in workers}
        # Someone who just left can still be read, or the reader would miss the last thing it said.
        left = {id: known for id, known in (self.left | self.workers).items() if id not in now}
        self.left = dict(list(left.items())[-KEEP_LEFT:])
        self.workers = now

    def look_again(self) -> None:
        self.taken = 0.0

    def release(self, body: dict) -> dict:
        """Only a press of the button may lead here. More helpers go out, and the next look shows them."""
        if body:
            raise Refused("The button takes no orders.")
        said = self.crew.release(RELEASED_AT_ONCE)
        self.look_again()
        return said

    def pick_window(self, body: dict) -> dict:
        """The user chose which of the windows of one conversation gets their messages."""
        _check_fields(body, {"worker", "window"})
        id, pid = body.get("worker"), body.get("window")
        found = next((w for w in self.look()["workers"] if w["id"] == id), {})
        if type(pid) is not int or pid not in {w["pid"] for w in found.get("windows", ())}:
            raise Rejected(409, "That window has closed.")
        there = next((c for c in self.collector.computers if is_far(id) and c.slug == computer_of(id)), None)
        (there.pick if there else self.collector.desks.pick)(id, pid)
        self.look_again()
        return {"result": "ok"}

    def memorize(self, body: dict) -> dict:
        _check_fields(body, {"id"})
        self.state()
        id = body.get("id")
        if not isinstance(id, str) or id not in self.workers:
            raise Rejected(409, "It has left the office.")
        if self.meets(id):
            raise Rejected(409, IN_MEETING)
        try:
            return self.memorizer.start(*self.workers[id], self.projects.get(id))
        except CannotMemorize as e:
            raise Rejected(409, str(e)) from e

    def keep_open(self, body: dict) -> dict:
        _check_fields(body, {"n"})
        n = body.get("n")
        try:
            job = self.memorizer.keep(n if type(n) is int else -1)
        except CannotMemorize as e:
            raise Rejected(409, str(e)) from e
        self.taken = 0.0
        return job

    def meets(self, id: str) -> bool:
        """Whether this agent sits in a meeting that is still going on."""
        if self.table and self.table.meets(id):
            return True
        held = self.meeting and self.meeting.status()
        return bool(held and held["stage"] in ACTIVE and any(p["id"] == id and p["here"] for p in held["people"]))

    def close(self, home: Path, worker: dict, unchanged: Callable[[], bool]) -> str | None:
        """A meeting may have begun while it was being saved."""
        if self.meets(worker["id"]):
            raise StillOpen("It is in a meeting now, so it was not closed.")
        return close(home, worker, unchanged)

    def explain(self, body: dict) -> dict:
        """One Claude call for one press on the button of a brain view."""
        _check_fields(body, {"id"})
        id = body.get("id")
        found = self.brain(id) if isinstance(id, str) else None
        if found is None:
            raise Rejected(409, "It has left the office.")
        name = self.workers[id][0]["name"] if id in self.workers else "An agent that left"
        try:
            return self.explainer.explain(id, name, json.loads(found))
        except CannotExplain as e:
            raise Rejected(409, str(e)) from e

    def open_memory(self, body: dict) -> dict:
        _check_fields(body, {"n", "key"})
        n, key = body.get("n"), body.get("key")
        folder = self.memorizer.folder(n) if type(n) is int else None
        if isinstance(key, str):
            folder = shelf(self.memorizer.root).get(key)
        if folder is None or not folder.is_dir():
            raise Rejected(409, "That memory is no longer where it was saved.")
        os.startfile(folder)
        return {"opened": True}

    def council_view(self) -> bytes:
        if not self.body:
            self.state()
        return json.dumps(self.council.view()).encode()

    def council_start(self, body: dict) -> dict:
        """Only the question that the user just typed may lead here."""
        if not body.keys() <= {"question", "members", "project", "cloud_files"}:
            raise Refused("The council takes a question, members, a project and cloud_files, nothing else.")
        started = self.council.start(
            body.get("question"), body.get("members"), body.get("project"), body.get("cloud_files", False)
        )
        self.taken = 0.0
        return started

    def council_open(self, id) -> dict:
        folder = self.council.folder(id)
        if folder is None or not folder.is_dir():
            raise Refused("That council is no longer where it was saved.")
        os.startfile(folder)
        return {"opened": True}

    def picture(self, asked: dict[str, list[str]]) -> tuple[str, bytes] | None:
        id, job, n = (asked.get(k, [""])[0] for k in ("id", "job", "n"))
        if id not in self.workers or not id.startswith("comfyui:") or not (n.isascii() and n.isdecimal()):
            return None
        return comfy_picture(int(id.split(":")[1]), job, int(n), "full" not in asked)


def with_present_ids(reports: list[dict], workers: list[dict]) -> list[dict]:
    """A conversation that was closed and opened again has another id. What was found for it is still for it."""
    ids = {w["id"] for w in workers}
    now = {conversation(id): id for id in ids if conversation(id) != id}

    def moved(thing: dict) -> dict:
        old = thing.get("helped")
        return (
            thing
            if not old or old in ids or conversation(old) not in now
            else thing | {"helped": now[conversation(old)]}
        )

    return [moved(r) | {"findings": [moved(f) for f in r["findings"]]} for r in reports]


def with_far(usage: list[dict] | None, far: list[dict]) -> list[dict] | None:
    """The usage board also shows how full the graphics memory of other computers is."""
    items = [
        {
            "name": f"{c['name']} graphics memory",
            "percent": 100 * c["used"] / c["total"],
            "note": f"{c['used'] / 2**30:.0f} of {c['total'] / 2**30:.0f} GB, its graphics chip is {c['busy']}% busy",
        }
        for c in far
    ]
    return [*(usage or []), *items] if usage or items else usage


def static_files(folder: Path) -> dict[str, tuple[Path, str]]:
    """URL path to file. Requests only ever look up this fixed map, so no URL can name another file."""
    files = {
        f"/{f.name}": (f, TYPES[f.suffix])
        for f in folder.iterdir()
        if f.suffix in TYPES and f.is_file() and not f.is_symlink()
    }
    return files | {"/": files["/index.html"]}


def make_handler(office: Office, api: CrewApi | None = None, sends: bool = False, static: Path = STATIC):
    """With sends, the page can reach the agents, and is served only at the api's own address."""
    files = static_files(static)
    # What anyone may do who passes posted(): nothing of it uses the plan or starts a model. Everything else needs
    # the token of the api, because a program on this PC can send every header that posted() looks at.
    posts = {
        "/api/reports/seen": lambda b: office.put_away(office.shelf.seen, b.get("ids")),
        "/api/reports/dismiss": lambda b: office.put_away(office.shelf.dismiss, b.get("id")),
        "/api/council/stop": lambda b: office.council.stop(b.get("id")),
        "/api/council/open": lambda b: office.council_open(b.get("id")),
    }
    if api and not sends:
        posts["/api/open"] = partial(open_page, api)

    class Handler(BaseHTTPRequestHandler):
        timeout = SILENT_SECONDS

        def do_GET(self):
            # Session titles are private. Checking Host stops a website from reading them by DNS rebinding.
            host = self.headers.get("Host", "").rsplit(":", 1)[0]
            if not (api.is_local(self) if sends else host in ("127.0.0.1", "localhost")):
                return self.reply(403, "text/plain", b"Forbidden")
            path, _, asked = self.path.partition("?")
            # A website could not read the answer, but asking alone makes Bullpen look around on this PC.
            if path.startswith("/api/") and self.headers.get("Sec-Fetch-Site", "none") not in ("none", "same-origin"):
                return self.reply(403, "text/plain", b"Forbidden")
            if path == "/api/state":
                return self.answer(office.state)
            if path == "/api/load":
                return self.answer(lambda: office.load.view(parse_qs(asked).get("seconds", [""])[0]))
            if path == "/api/control":
                return self.answer(lambda: office.control and json.dumps(office.control.view()).encode())
            if path == "/api/mail":
                return self.answer(lambda: office.mail and json.dumps(office.mail.view()).encode())
            if path == "/api/council":
                return self.answer(office.council_view)
            if path == "/api/wall":
                return self.answer(lambda: office.wall(parse_qs(asked).get("v", [""])[0]))
            if path == "/api/brain":
                return self.answer(lambda: office.brain(parse_qs(asked).get("id", [""])[0]))
            if path == "/api/memories":
                return self.answer(lambda: json.dumps(memories(office.memorizer.root)).encode())
            if path == "/api/memories/one":
                key, what = (parse_qs(asked).get(k, [""])[0] for k in ("key", "what"))
                return self.answer(
                    lambda: (found := page(office.memorizer.root, key, what)) and json.dumps(found).encode()
                )
            if path == "/api/picture":
                try:
                    found = office.picture(parse_qs(asked))
                except OSError as e:
                    log.warning("Getting a picture from ComfyUI failed: %s", e)
                    return self.reply(502, "text/plain", b"ComfyUI did not send the picture")
                return self.reply(200, *found) if found else self.reply(404, "text/plain", b"No such picture")
            if path == "/favicon.ico":
                return self.reply(204, "image/x-icon", b"")
            if path in files:
                file, kind = files[path]
                return self.reply(200, kind, file.read_bytes())
            return self.reply(404, "text/plain", b"Not found")

        def do_POST(self):
            if sends and self.path not in posts:
                return api.handle_post(self)
            body = self.posted()
            if body is None:
                return
            try:
                done = posts[self.path](body)
            except Refused as e:
                return self.reply(409, "text/plain; charset=utf-8", str(e).encode())
            except Exception as e:  # the page shows the reason, and the server keeps running
                log.exception("Doing %s failed", self.path)
                return self.reply(500, "text/plain; charset=utf-8", f"{type(e).__name__}: {e}".encode())
            return self.reply(200, "application/json", json.dumps(done).encode())

        def posted(self) -> dict | None:
            """What the office page itself sent, or None once the request has been refused.

            Another website can make the browser send requests here, but it can neither change Origin
            nor add a header of its own without asking first, and nothing here answers that question.
            """
            port = self.server.server_address[1]
            host = self.headers.get_all("Host") or []
            here = api.is_local(self) if sends else host in ([f"127.0.0.1:{port}"], [f"localhost:{port}"])
            if (
                not here
                or self.headers.get_all("Origin") != [f"http://{host[0]}"]
                or self.headers.get_all("X-Bullpen") != ["1"]
            ):
                drop_body(self)
                self.reply(403, "text/plain", b"Forbidden")
                return None
            if self.path not in posts:
                drop_body(self)
                self.reply(404, "text/plain", b"Not found")
                return None
            size = self.headers.get("Content-Length", "")
            try:
                if not (size.isascii() and size.isdecimal() and int(size) <= LONGEST_POST):
                    raise ValueError("size")
                body = json.loads(self.rfile.read(int(size)))
                if not isinstance(body, dict):
                    raise ValueError("not an object")
            except (ValueError, RecursionError):
                self.reply(400, "text/plain", b"Bad request")
                return None
            return body

        def answer(self, ask):
            try:
                body = ask()
            except Exception as e:  # the page shows the reason, and the server keeps running
                log.exception("Answering %s failed", self.path.partition("?")[0])
                return self.reply(500, "text/plain; charset=utf-8", f"{type(e).__name__}: {e}".encode())
            if body is None:
                return self.reply(404, "text/plain", b"Not in the office")
            return self.reply(200, "application/json", body)

        def reply(self, code, kind, body, more=()):
            self.send_response(code)
            for k, v in {
                "Content-Type": kind,
                "Content-Length": str(len(body)),
                "Cache-Control": "no-store",
                "Content-Security-Policy": CSP,
                "X-Content-Type-Options": "nosniff",
                "Cross-Origin-Resource-Policy": "same-origin",
                **(PAGE_HEADERS if sends else {}),
                **dict(more),
            }.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    return Handler


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = WAITING
    # On Windows, SO_REUSEADDR would let a second copy silently share the port.
    allow_reuse_address = False

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], ConnectionError):  # a closed or reloaded tab is not a fault
            log.exception("A request failed")


class SendingServer(AnswerServer):
    handle_error = Server.handle_error


def answering(
    office: Office, root: Path = ROOT, apps: Apps | None = None, far=(), machines=()
) -> tuple[AnswerServer, CrewApi]:
    """The page that can send, at an address of its own. Only new_link() of the api leads into it.

    Without apps nothing is copied and no desktop app comes to the front. Without machines no program is started or
    stopped."""
    ANSWER_LOG.parent.mkdir(exist_ok=True)
    home = office.collector.home
    service = AnswerService(office.look, ANSWER_LOG, home)
    service.far = {c.slug: c for c in far}
    broadcast = Broadcast(service, office.look, home)
    reach = Reach(broadcast, office.look, pictures=Pictures(home), apps=apps, far=far)
    office.reports = Reports(
        office.look,
        home,
        lambda: office.collector.transcripts,
        usage=office.usage.items,
        helpers=office.shelf.list,
        mail=lambda workers: unread_mail(office, workers),
    )
    post = Post(broadcast, reach)
    office.mail = Postman(home, office.look, post, far, office.meets, office.task_of)
    office.meeting = Meeting(office.look, post, reach, ClaudeCli(home))
    office.teams = Teams(ANSWER_LOG.with_name("projects.json"), home, office.crew.places, post.send, root)
    office.teams.changed = office.look_again
    held = {"meeting": office.meeting, "council": office.council, "reports": office.reports, "teams": office.teams}
    office.control = Control(
        office.look, home, post, lambda: office.crew.places()[0], machines, look_again=office.look_again
    )
    manager = ControlManager(office.look, home, post, office.crew, reach, control=office.control, **held)
    server = SendingServer()
    api = MeetingApi(service, server.host, manager, office.crew)
    api.routes |= {
        "/api/memorize": office.memorize,
        "/api/memorize/keep": office.keep_open,
        "/api/memorize/open": office.open_memory,
        "/api/explain": office.explain,
        "/api/talk/window": office.pick_window,
        "/api/mail/switch": office.mail.switch,
        "/api/mail/decide": office.mail.decide,
        "/api/mail/say": office.mail.say,
        "/api/pictures/choose": partial(choose_workflow, office, reach.pictures),
        "/api/release": partial(_unless_refused, office.release),
        "/api/council/start": partial(_unless_refused, office.council_start),
    }
    api.routes |= routes(office.reports)
    api.routes |= control_routes(office.control, manager)
    office.talk = Talk(post, reach, office.crew, office.shelf, Drafts(ANSWER_LOG.with_name("drafts.json")))
    api.routes |= talk_routes(office.talk, manager.include)
    try:
        api.routes |= local_ais(office, far)
    except locals_store.Damaged as e:
        office.without("locals", e)
    phones = None
    if Phones.wanted(home):
        try:
            phones = Phones(home)
        except (OSError, ValueError) as e:
            office.without("phone.json", e)
    api.routes |= phone_routes(phones)
    api.phones = phones
    server.RequestHandlerClass = make_handler(office, api, sends=True)
    return server, api


def local_ais(office: Office, far=()) -> dict:
    """The chats with local models and the table talk. Their files are beside those of the page that can act."""
    folder = ANSWER_LOG.with_name("locals")
    chips = Chips(office.council.members, office.look, far, folder)
    roles = Roles(folder / "roles.json")
    chats = Chats(folder / "chats", chips, roles, lambda: office.crew.places()[0])
    table = Table(folder / "tables", chips, roles, office.council, office.meeting, office.look, office.usage.items)
    office.roles, office.chats, office.table = roles, chats, table
    locks = {c.computer.slug if c.computer else "pc": c.lock for c in chips.all()}
    office.control.lock_of = locks.__getitem__
    return locals_routes(chips, roles, chats, table)


def unread_mail(office: Office, workers: list[dict]) -> list[dict]:
    addresses = {address: w["id"] for w in workers if (address := office.mail.address(w))}
    return unread(office.mail.view(), addresses) if addresses else []


def phone_server(office: Office, api: CrewApi) -> PhoneServer | None:
    if not api.phones:
        return None
    door = PhoneApi(api, api.phones)
    try:
        server = PhoneServer(api.phones.port)
    except OSError as e:
        office.without("phone.json", e)
        return None
    server.RequestHandlerClass = phone_handler(make_handler(office, door, sends=True), door, STATIC / "index.html")
    return server


def choose_workflow(office: Office, pictures: Pictures, body: dict) -> dict:
    _check_fields(body, {"id", "job"})
    id, job = body.get("id"), body.get("job")
    if not isinstance(id, str) or id not in office.workers or not id.startswith("comfyui:"):
        raise Rejected(409, "ComfyUI has left the office.")
    try:
        return pictures.choose(int(id.partition(":")[2]), job if isinstance(job, str) else "")
    except NoPicture as e:
        raise Rejected(409, str(e)) from e


PANELS = ("manager", "speaker", "meeting", "crew", "new project", "mail")


def open_page(api: CrewApi, body: dict | None = None) -> dict:
    """Never returns or logs the link: whoever has it can type into the terminals."""
    show = (body or {}).get("show", "")
    if set(body or {}) - {"show"} or show not in ("", *PANELS):
        raise Refused("Nothing else can be asked for here.")
    if not webbrowser.open(api.new_link(show)):
        raise Refused("No browser could be opened.")
    return {"opened": True}


def try_to_open(api: CrewApi) -> None:
    try:
        open_page(api)
    except Refused as e:
        log.error("%s", e)


def open_on_enter(api: CrewApi) -> None:
    # os.read, because a thread inside sys.stdin.read() can crash Python when it exits.
    while os.read(0, 1024):
        try_to_open(api)


def main():
    parser = argparse.ArgumentParser(description="Pixel-art office of the AI agents running on this PC")
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    collector = Collector()
    office = Office(collector, Usage(collector.home, ask_claude))
    try:
        collector.computers = computers(collector.home)
    except (OSError, ValueError, KeyError, TypeError) as e:
        office.without("computers.json", e)
    office.crew.others = Others(collector.home)
    machines = [Here(collector.gpu_reading), *(There(c) for c in collector.computers)]
    sending, api = answering(office, apps=Apps(), far=collector.computers, machines=machines)
    server = Server(("127.0.0.1", args.port), make_handler(office, api))
    office.port = args.port
    # Only once the port is ours: this clears the copies of the other computers, which a running Bullpen still uses.
    office.load.start()
    office.mail.start()
    threading.Thread(target=sending.serve_forever, daemon=True).start()
    if phone := phone_server(office, api):
        threading.Thread(target=phone.serve_forever, daemon=True).start()
        log.info("A paired phone can open http://%s", api.phones.hosts[0])
    url = f"http://127.0.0.1:{args.port}/"
    log.info("Office open at %s, only to look at (Ctrl+C to close)", url)
    if not args.no_browser:
        try_to_open(api)
    if sys.stdin and sys.stdin.isatty():
        log.info("Press Enter here for a page that can also send messages")
        threading.Thread(target=open_on_enter, args=(api,), daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        try:
            office.mail.close()
            office.control.close()
            for computer in collector.computers:
                computer.close()
            if office.table:
                office.table.close()
                office.chats.close()
            office.council.close()
        finally:
            try:
                api.manager.broadcast.close()
                office.talk.close()
            finally:
                try:
                    office.crew.close()
                finally:
                    office.teams.close()
