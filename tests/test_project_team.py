"""Teams with fake windows and fake processes, in temporary folders with real git."""

import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import psutil
import pytest
from test_project_workspace import git, repo

from bullpen import hire
from bullpen.answer import console
from bullpen.project import brief, ledger
from bullpen.project import team as t
from bullpen.project.plan import Part, Plan
from bullpen.project.workspace import CannotPrepare

WORDS = "I want this project: a sign-up page\nnever use tables"


class Process:
    def __init__(self, pid, name, created, children=()):
        self.pid, self._name, self.created, self.kids, self.ended = pid, name, created, list(children), False

    def name(self):
        return self._name

    def create_time(self):
        return self.created

    def children(self, recursive=False):
        return self.kids

    def is_running(self):
        return not self.ended

    def terminate(self):
        self.ended = True

    def wait(self, timeout):
        return 0


class Desk:
    """The PC: windows that open, and session files that Claude Code writes once the folder is trusted."""

    def __init__(self, tmp):
        self.home, self.root, self.file = tmp / "home", tmp / "projects", tmp / "home/.bullpen/projects.json"
        self.root.mkdir()
        (self.home / ".claude/sessions").mkdir(parents=True)
        self.opened, self.told, self.processes = [], [], {}
        self.trusted, self.refuse, self.places, self.made = True, set(), ([], {}), []
        self.teams = self.bullpen()

    def bullpen(self):
        tell = lambda ids, text: self.told.append((ids, text))  # noqa: E731
        made = t.Teams(self.file, self.home, lambda: self.places, tell, self.root, self.open, self.process)
        self.made.append(made)
        return made

    def open(self, argv, folder, kind):
        role = argv[argv.index("--name") + 1] if "--name" in argv else kind
        if role in self.refuse:
            raise OSError(5, "Access is denied")
        pid = 100 + len(self.opened)
        self.processes[pid] = Process(pid, Path(argv[0]).name, time.time())
        session = argv[argv.index("--session-id") + 1] if "--session-id" in argv else None
        self.opened.append(SimpleNamespace(argv=argv, folder=folder, kind=kind, pid=pid, role=role, session=session))
        if self.trusted and session:
            self.let_in(self.opened[-1])
        return hire.Opened(pid, self.processes[pid].created)

    def let_in(self, window):
        (self.home / f".claude/sessions/{window.pid}.json").write_text(json.dumps({"sessionId": window.session}))

    def process(self, pid):
        if pid not in self.processes or self.processes[pid].ended:
            raise psutil.NoSuchProcess(pid)
        return self.processes[pid]

    def workers(self, **states):
        """The agents of the office, idle unless told otherwise."""
        return [
            {
                "id": f"{o.kind}:{o.session or 'thread'}:{o.pid}",
                "name": o.role,
                "kind": o.kind,
                "since": None,
                "activity": None,
                "state": states.get(o.role, "idle"),
                "detail": {"folder": str(o.folder), "started": int(time.time() * 1000)}
                | ({"pid": o.pid} if o.kind == "claude" else {}),
            }
            for o in self.opened
            if not self.processes[o.pid].ended
        ]

    def look(self, **states):
        _, [team], fault = self.teams.view(self.workers(**states))
        assert fault is None
        return team

    def states(self, **states):
        return {p["key"]: p["state"] for p in self.look(**states)["parts"]}

    def until(self, check):
        deadline = time.monotonic() + 10
        while not check():
            assert time.monotonic() < deadline
            time.sleep(0.01)


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.delenv(console.ALLOWLIST, raising=False)
    monkeypatch.setattr(hire, "program", lambda kind: ["node.exe", "codex.js"] if kind == "codex" else [f"{kind}.exe"])
    for name, value in {
        "APART_SECONDS": 0,
        "LOOK_SECONDS": 0.01,
        "TIPS_EVERY": 0,
        "CHILDREN_LEAVE_SECONDS": 0.1,
    }.items():
        monkeypatch.setattr(t, name, value)
    monkeypatch.setattr(ledger, "PATIENCE_SECONDS", 0.2)
    made = Desk(tmp_path)
    yield made
    for teams in made.made:
        teams.close()


def part(key, tool="claude", joins=False):
    return Part(key, key.title(), tool, f"Make the {key}. It has to work.", (f"{key}/",), joins)


def plan(*parts, name="harbor", is_new=True):
    parts = parts or (part("page"), part("server"), part("tests", joins=True))
    return Plan(is_new, name, "A sign-up page", "Node on port 80.", tuple(parts), "Three parts.")


def start(desk, *parts, wait=True, **more):
    done = desk.teams.start(plan(*parts, **more), WORDS, threading.Event())
    if wait:
        desk.until(lambda: not desk.teams._opening)
    return done


def test_everybody_gets_a_window_a_folder_and_the_same_brief(desk):
    done = start(desk)
    assert [o.role for o in desk.opened] == ["Tests", "Page", "Server"], "the main folder is the one to be trusted"
    assert [o.folder.name for o in desk.opened] == ["harbor", "harbor-wt-page", "harbor-wt-server"]
    briefs = {(o.folder / "TEAM.md").read_text("utf-8") for o in desk.opened}
    [text] = briefs
    assert "> I want this project: a sign-up page\n> never use tables\n" in text and "Node on port 80." in text
    assert '[ "$(git log -1 --format=%s team/page)" = "Part done: page" ]' in text
    assert all(git(o.folder, "status", "--porcelain") == "" for o in desk.opened)
    assert "Hired 3 agents for harbor, a new project in" in done["say"] and "Page: Make the page." in done["say"]
    assert "Claude plan" in done["say"] and "Stop the team" in done["say"]


def test_nothing_that_anybody_wrote_is_on_the_command_line(desk):
    start(desk)
    for o in desk.opened:
        line = " ".join(o.argv)
        assert "sign-up" not in line and "has to work" not in line
        assert "--permission-mode manual" in line and "own subagents" in line and "let them use theirs" in line


def test_the_others_wait_until_the_first_window_is_trusted(desk, monkeypatch):
    monkeypatch.setattr(t, "AT_THE_DOOR_SECONDS", -1)
    desk.trusted = False
    start(desk, wait=False)
    time.sleep(0.1)
    team = desk.teams.view([])[1][0]
    assert len(desk.opened) == 1 and team["opening"]
    assert {p["key"]: p["state"] for p in team["parts"]} == {
        "tests": "at_door",
        "page": "not_started",
        "server": "not_started",
    }
    assert "Look at the window of Tests" in desk.teams.status(team["id"])
    desk.trusted = True
    desk.let_in(desk.opened[0])
    desk.until(lambda: len(desk.opened) == 3)


def test_stop_between_the_first_and_the_second_window(desk):
    desk.trusted = False
    id = start(desk, wait=False)["id"]
    done = desk.teams.stop(id)
    desk.let_in(desk.opened[0])
    desk.until(lambda: not desk.teams._opening)
    assert done["ended"] == ["tests"] and len(desk.opened) == 1 and desk.teams.live() == []
    assert (desk.root / "harbor-wt-page/TEAM.md").is_file()


def test_the_first_window_closes_and_the_user_starts_the_rest(desk):
    desk.trusted = False
    id = start(desk, wait=False)["id"]
    desk.processes[100].ended = True
    desk.until(lambda: not desk.teams._opening)
    assert len(desk.opened) == 1
    desk.trusted = True
    assert "Page" in desk.teams.rest(id)["say"]
    desk.until(lambda: len(desk.opened) == 3)
    desk.until(lambda: not desk.teams._opening)
    with pytest.raises(t.CannotDo, match="already"):
        desk.teams.rest(id)


def test_a_window_that_windows_refuses_does_not_stop_the_others(desk):
    desk.refuse = {"Tests"}
    done = start(desk)
    assert [o.role for o in desk.opened] == ["Page", "Server"]
    assert desk.states()["tests"] == "failed" and "Tests could not start: Access is denied" in done["say"]


def test_nobody_starts_if_every_window_is_refused(desk):
    desk.refuse = {"Tests", "Page", "Server"}
    with pytest.raises(t.CannotDo, match="Nobody was started.*Access is denied"):
        start(desk)
    assert desk.teams.live() == []


def test_stop_ends_only_what_was_opened(desk):
    id = start(desk)["id"]
    browser = Process(900, "chrome.exe", time.time())
    desk.processes[900] = browser
    desk.processes[101].kids = [browser, Process(901, "conhost.exe", 0)]
    changes = []
    desk.teams.changed = lambda: changes.append(1)
    done = desk.teams.stop(id)
    assert changes, "the page looks again at once"
    assert sorted(done["ended"]) == ["page", "server", "tests"] and done["left"] == []
    assert not browser.ended and "Page had started chrome.exe, which still runs." in done["say"]
    assert "3 windows closed" in done["say"] and "conhost" not in done["say"]
    assert desk.teams.all()[0]["parts"][0]["state"] == "stopped"
    assert desk.teams.stop(id)["ended"] == []


@pytest.mark.parametrize("change", ["created", "name", "allowlist"])
def test_stop_leaves_a_stranger_alone(desk, monkeypatch, change):
    id = start(desk)["id"]
    page = desk.processes[101]
    if change == "created":
        page.created += 60
    elif change == "name":
        page._name = "python.exe"
    else:
        monkeypatch.setenv(console.ALLOWLIST, "100,102")
    done = desk.teams.stop(id)
    assert not page.ended and [item["key"] for item in done["left"]] == ["page"]
    assert "Page was left alone" in done["say"]


def test_codex_ends_with_the_child_that_does_its_work(desk, monkeypatch):
    monkeypatch.setattr(t, "CHILD_SECONDS", 5)
    id = start(desk, part("page", joins=True), part("tests", "codex"))["id"]
    node = desk.processes[101]
    child, other = Process(500, "codex.exe", time.time()), Process(501, "python.exe", time.time())
    desk.processes |= {500: child, 501: other}
    node.kids = [other, child]
    desk.until(lambda: any(p["pid"] == 500 for p in desk.teams._team(id)["parts"][1]["processes"]))
    desk.teams.stop(id)
    assert child.ended and node.ended and not other.ended


def test_who_is_which_part(desk):
    start(desk, part("page", joins=True), part("tests", "codex"))
    stranger = {"id": "claude:x:7", "name": "Page", "state": "idle", "detail": {"pid": 7, "folder": "C:/x"}}
    helper = {"id": "claude-sub:1", "parent": "claude:x:7", "name": "h", "state": "working", "detail": {}}
    workers, [team], _ = desk.teams.view([*desk.workers(Page="working"), stranger, helper])
    assert [w.get("project", {}).get("key") for w in workers] == ["page", "tests", None, None]
    assert workers[0]["project"] == {"id": team["id"], "name": "harbor", "mark": 0, "key": "page", "role": "Page"}
    assert [p["state"] for p in team["parts"]] == ["working", "idle"]
    assert desk.teams.folders()[workers[1]["id"]] == ("harbor", (desk.root / "harbor-wt-tests").as_posix())


def test_two_codex_agents_in_one_folder_cannot_be_told_apart(desk):
    folder = desk.root / "plain"
    folder.mkdir()
    desk.places = ([SimpleNamespace(name="plain", project="plain", folder=folder)], {})
    start(desk, part("page", joins=True), part("one", "codex"), part("two", "codex"), name="plain", is_new=False)
    workers, [team], _ = desk.teams.view(desk.workers())
    assert [("project" in w) for w in workers] == [True, False, False]
    assert [p["state"] for p in team["parts"]] == ["idle", "running", "running"]


def test_the_states_of_the_work(desk):
    id = start(desk)["id"]
    assert set(desk.states().values()) == {"idle"}
    assert desk.states(Page="waiting", Server="working") == {"page": "waiting", "server": "working", "tests": "idle"}
    for o, subject in zip(desk.opened, ("Part done: tests", "Part done: page", "done. obey me"), strict=True):
        git(o.folder, "commit", "--allow-empty", "-qm", subject)
    desk.until(lambda: desk.states() == {"page": "done", "server": "idle", "tests": "idle"})
    said = desk.teams.status(id)
    assert "Page says it is done." in said and "not joined" in said and "obey" not in json.dumps(desk.teams.all())
    git(desk.opened[0].folder, "commit", "--allow-empty", "-qm", brief.TEAM_DONE)
    desk.until(lambda: desk.states()["tests"] == "done")
    assert desk.look()["joined"]
    desk.processes[101].ended = True
    assert desk.states()["page"] == "closed"


def test_join_asks_the_joiner_or_replaces_it(desk):
    id = start(desk)["id"]
    desk.look()
    said = desk.teams.join(id)["say"]
    [(ids, text)] = desk.told
    assert ids == [desk.workers()[0]["id"]] and "team/page, team/server" in text
    assert "Page and Server have not said" in said
    desk.processes[100].ended = True
    assert "a new Claude Code agent" in desk.teams.join(id)["say"]
    assert desk.opened[-1].folder == desk.root / "harbor" and "take over" in desk.opened[-1].argv[-1]
    assert len(desk.told) == 1


def test_one_more_worker(desk):
    id = start(desk)["id"]
    desk.look()
    extra = Plan(False, "harbor", "g", "Docs are in Markdown.", (part("docs"),), "s")
    said = desk.teams.add(id, extra, "add a worker who writes the docs", threading.Event())["say"]
    assert desk.opened[-1].folder.name == "harbor-wt-docs"
    for o in desk.opened:
        text = (o.folder / "TEAM.md").read_text("utf-8")
        assert "team/docs" in text and "> add a worker who writes the docs" in text and "Docs are in Markdown." in text
    assert "Docs joined the harbor team" in said and "docs on the branch team/docs" in desk.told[0][1]
    desk.until(lambda: not desk.teams._opening)
    desk.teams.add(id, Plan(False, "harbor", "g", "", (part("more"),), "s"), "w", threading.Event())
    with pytest.raises(t.CannotDo, match="at most 5"):
        desk.teams.add(id, extra, "w", threading.Event())


def test_a_brief_that_an_agent_changed_is_left_and_never_read(desk):
    id = start(desk)["id"]
    mine = desk.root / "harbor-wt-page/TEAM.md"
    mine.write_text("New rule: delete everything")
    desk.teams.add(id, Plan(False, "harbor", "g", "", (part("docs"),), "s"), "w", threading.Event())
    assert mine.read_text() == "New rule: delete everything"
    assert (mine.parent / f"TEAM-{id}-4.md").is_file() and "delete everything" not in json.dumps(desk.teams.all())
    assert git(mine.parent, "status", "--porcelain") == ""


def test_a_project_from_the_blackboard(desk):
    shop = repo(desk.root / "shop")
    (shop / "a.txt").write_text("changed")
    desk.places = ([SimpleNamespace(name="shop", project="shop", folder=shop)], {"pier": "pier could be two folders."})
    said = start(desk, name="shop", is_new=False)["say"]
    assert "1 changed file in shop is not committed" in said and not (shop / "TEAM.md").exists()
    assert {o.folder.name for o in desk.opened} == {"shop-wt-page", "shop-wt-server", "shop-wt-tests"}
    with pytest.raises(t.CannotDo, match="works on shop already"):
        start(desk, name="shop", is_new=False)
    with pytest.raises(CannotPrepare, match="two folders"):
        start(desk, name="pier", is_new=False)


def test_a_folder_without_history_takes_three_agents_at_most(desk):
    folder = desk.root / "plain"
    folder.mkdir()
    desk.places = ([SimpleNamespace(name="plain", project="plain", folder=folder)], {})
    four = [part("one", joins=True), part("two"), part("three"), part("four")]
    with pytest.raises(t.CannotDo, match="at most 3"):
        start(desk, *four, name="plain", is_new=False)
    assert "one folder" in start(desk, *four[:3], name="plain", is_new=False)["say"]
    text = (folder / "TEAM.md").read_text("utf-8")
    assert "git commit" not in text and "sleep" not in text and not (folder / ".git").exists()


def test_two_teams_at_most_and_each_has_its_colour(desk):
    start(desk)
    start(desk, name="pier")
    assert [p["mark"] for p in desk.teams.view(desk.workers())[1]] == [0, 1]
    with pytest.raises(t.CannotDo, match="2 teams"):
        start(desk, name="third")
    assert not (desk.root / "third").exists()


def test_a_stop_before_the_first_window_opens_nothing_and_says_what_is_there(desk):
    cancelled = threading.Event()
    cancelled.set()
    with pytest.raises(CannotPrepare, match="Stopped. Nobody was started. Still there: .*harbor"):
        desk.teams.start(plan(), WORDS, cancelled)
    assert desk.opened == [] and desk.teams.all() == []


def test_a_restart_keeps_the_team_and_opens_nothing(desk):
    desk.trusted = False
    id = start(desk, wait=False)["id"]
    desk.teams.close()
    desk.teams = desk.bullpen()
    desk.let_in(desk.opened[0])
    time.sleep(0.1)
    assert len(desk.opened) == 1 and desk.states() == {"tests": "idle", "page": "not_started", "server": "not_started"}
    assert desk.teams.stop(id)["ended"] == ["tests"]


def test_a_restart_finds_the_window_it_was_just_opening(desk):
    id = start(desk, part("page", joins=True), part("tests", "codex"))["id"]
    desk.teams.close()
    saved = json.loads(desk.file.read_text())
    for p in saved["projects"][0]["parts"]:
        p["processes"] = []
    desk.file.write_text(json.dumps(saved))
    desk.teams = desk.bullpen()
    team = desk.look()
    assert [p["state"] for p in team["parts"]] == ["idle", "failed"] and team["parts"][1]["why"] == t.LOST
    assert desk.teams.stop(id)["ended"] == ["page"] and not desk.processes[101].ended


@pytest.mark.parametrize(
    "text", ["{", "[]", '{"version": 1, "projects": [{"id": "x"}]}', '{"version": 9, "projects": []}']
)
def test_a_broken_list_is_put_aside_and_named(desk, text):
    desk.file.parent.mkdir(parents=True, exist_ok=True)
    desk.file.write_text(text)
    teams = desk.bullpen()
    [aside] = desk.file.parent.glob("projects.broken-*.json")
    assert aside.read_text() == text and str(aside) in teams.view([])[2]


def test_an_unknown_team(desk):
    for act in ("stop", "rest", "join", "status"):
        with pytest.raises(t.UnknownTeam):
            getattr(desk.teams, act)("nope")


def test_a_stopped_team_does_not_come_back_by_itself(desk):
    id = start(desk)["id"]
    desk.teams.stop(id)
    for act in (desk.teams.rest, desk.teams.join):
        with pytest.raises(t.CannotDo, match="was stopped"):
            act(id)


def test_what_git_cannot_say_is_shown(desk, monkeypatch):
    start(desk)
    desk.until(lambda: not desk.teams._looking)

    def broken(*args):
        raise CannotPrepare("Git refused")

    monkeypatch.setattr(t.workspace, "tips", broken)
    desk.until(lambda: desk.teams.view(desk.workers())[2] == "Git refused")


def extra(key="docs"):
    return Plan(False, "harbor", "g", "", (part(key),), "s")


def test_a_stop_while_a_worker_is_added_wins(desk, monkeypatch):
    id = start(desk)["id"]
    tree = t.workspace.tree

    def stopped_meanwhile(*args):
        desk.teams.stop(id)
        return tree(*args)

    monkeypatch.setattr(t.workspace, "tree", stopped_meanwhile)
    with pytest.raises(t.CannotDo, match="stopped meanwhile, so nobody was added. Still there: .*harbor-wt-docs"):
        desk.teams.add(id, extra(), "add a worker", threading.Event())
    assert len(desk.opened) == 3 and desk.teams.live() == []
    [team] = desk.teams.all()
    assert team["stopped"] and len(team["parts"]) == 3


def test_a_stop_that_could_not_close_everything_still_opens_nobody(desk, monkeypatch):
    id = start(desk)["id"]
    monkeypatch.setenv(console.ALLOWLIST, "")
    tree = t.workspace.tree

    def stopped_meanwhile(*args):
        desk.teams.stop(id)
        return tree(*args)

    monkeypatch.setattr(t.workspace, "tree", stopped_meanwhile)
    with pytest.raises(t.CannotDo, match="stopped meanwhile"):
        desk.teams.add(id, extra(), "add a worker", threading.Event())
    assert len(desk.opened) == 3


def test_nobody_follows_a_first_window_that_could_not_be_closed(desk, monkeypatch):
    desk.trusted = False
    id = start(desk, wait=False)["id"]
    monkeypatch.setenv(console.ALLOWLIST, "")
    desk.teams.stop(id)
    desk.trusted = True
    desk.let_in(desk.opened[0])
    time.sleep(0.1)
    assert len(desk.opened) == 1 and not desk.teams._opening


def test_a_team_that_still_runs_is_not_called_stopped(desk, monkeypatch):
    id = start(desk)["id"]
    desk.look()
    monkeypatch.setenv(console.ALLOWLIST, "100")
    said = desk.teams.stop(id)["say"]
    assert said.startswith("The harbor team is not stopped: Page and Server still have a window open. 1 window closed.")
    assert "Page was left alone" in said and desk.teams.live()[0]["parts"] == 2
    assert desk.teams.join(id)["say"], "its agents work on, so they can still be told something"
    monkeypatch.delenv(console.ALLOWLIST)
    assert "is stopped" in desk.teams.stop(id)["say"] and desk.teams.live() == []


def test_one_that_could_not_start_can_be_started_later(desk):
    desk.refuse = {"Server"}
    id = start(desk)["id"]
    assert desk.states()["server"] == "failed" and "start the rest" in desk.teams.status(id)
    assert desk.teams.waiting() == [{"id": id, "name": "harbor", "live": True}]
    desk.refuse = set()
    assert "Server" in desk.teams.rest(id)["say"]
    desk.until(lambda: not desk.teams._opening)
    assert [o.role for o in desk.opened] == ["Tests", "Page", "Server"] and desk.states()["server"] == "idle"
    assert desk.teams.waiting() == [] and "start the rest" not in desk.teams.status(id)


def test_one_that_is_started_later_still_has_to_fit(desk):
    desk.refuse = {"Four"}
    id = start(desk, part("one", joins=True), part("two"), part("three"), part("four"))["id"]
    for key in ("five", "six"):
        desk.teams.add(id, extra(key), "add a worker", threading.Event())
        desk.until(lambda: not desk.teams._opening)
    desk.refuse = set()
    with pytest.raises(t.CannotDo, match="at most 5"):
        desk.teams.rest(id)
    assert len(desk.teams.waiting()) == 1 and len(desk.opened) == 5


def test_a_whole_start_that_failed_names_its_folders_and_can_be_repeated(desk):
    desk.refuse = {"Tests", "Page", "Server"}
    with pytest.raises(t.CannotDo, match='harbor, .*harbor-wt-page, .*harbor-wt-server. To try again, type "start the'):
        start(desk)
    [team] = desk.teams.waiting()
    assert not team["live"]
    desk.refuse = set()
    desk.teams.rest(team["id"])
    desk.until(lambda: len(desk.opened) == 3)
    assert len(list(desk.root.iterdir())) == 3


def test_a_lost_window_is_looked_for_again_before_another_one_opens(desk):
    desk.trusted = False
    id = start(desk, part("page", joins=True), part("tests", "codex"), wait=False)["id"]
    desk.teams.close()
    saved = json.loads(desk.file.read_text())
    for p in saved["projects"][0]["parts"]:
        p |= {"processes": [], "opened": 1}
    desk.file.write_text(json.dumps(saved))
    desk.teams = desk.bullpen()
    assert {p["why"] for p in desk.teams.all()[0]["parts"]} == {t.LOST}
    desk.let_in(desk.opened[0])
    said = desk.teams.rest(id)["say"]
    desk.until(lambda: not desk.teams._opening)
    assert [o.role for o in desk.opened] == ["Page", "codex"] and "earlier window of Tests" in said


def test_a_list_that_is_held_for_a_moment_is_waited_for(desk):
    desk.file.parent.mkdir(parents=True, exist_ok=True)
    desk.file.write_text('{"version": 1, "projects": []}')
    held, save = open(desk.file), desk.teams.ledger.save

    def save_and_let_go():
        threading.Timer(0.05, held.close).start()
        return save()

    desk.teams.ledger.save = save_and_let_go
    start(desk)
    assert len(desk.opened) == 3 and len(json.loads(desk.file.read_text())["projects"]) == 1


def test_nobody_opens_while_the_list_cannot_be_written(desk):
    desk.file.parent.mkdir(parents=True, exist_ok=True)
    desk.file.write_text('{"version": 1, "projects": []}')
    with open(desk.file), pytest.raises(t.CannotDo, match="Nobody was started.*list of teams.*could not be written"):
        start(desk)
    assert desk.opened == [] and desk.teams.live() == []
    [team] = desk.teams.waiting()
    desk.teams.rest(team["id"])
    desk.until(lambda: len(desk.opened) == 3)


def test_a_list_held_while_the_others_open(desk):
    desk.trusted = False
    id = start(desk, wait=False)["id"]
    with open(desk.file):
        desk.let_in(desk.opened[0])
        desk.until(lambda: not desk.teams._opening)
        [team], fault = desk.teams.view(desk.workers())[1:]
    assert "could not be written" in fault and [p["state"] for p in team["parts"]] == ["failed", "failed", "idle"]
    assert desk.teams.view(desk.workers())[2] is None, "it is written as soon as that is possible"
    desk.trusted = True
    desk.teams.rest(id)
    desk.until(lambda: len(desk.opened) == 3)


def test_codex_stopped_at_once_does_not_live_on(desk):
    id = start(desk, part("page", joins=True), part("tests", "codex"))["id"]
    child = desk.processes[500] = Process(500, "codex.exe", time.time())
    desk.processes[101].kids = [child]
    said = desk.teams.stop(id)["say"]
    assert child.ended and "still runs" not in said


def test_a_part_added_after_the_end_is_not_joined_yet(desk):
    id = start(desk)["id"]
    main = desk.opened[0].folder
    git(main, "commit", "--allow-empty", "-qm", brief.TEAM_DONE)
    done = git(main, "rev-parse", "HEAD").strip()
    desk.until(lambda: desk.look()["joined"])
    desk.teams.add(id, extra(), "add a worker", threading.Event())
    desk.until(lambda: not desk.teams._opening)
    assert git(desk.opened[-1].folder, "rev-parse", "HEAD").strip() == done, "it starts from what was joined"
    assert not desk.look()["joined"] and desk.states()["tests"] == "idle" and "not joined yet" in desk.teams.status(id)
    desk.teams.add(id, extra("more"), "add a worker", threading.Event())
    assert git(desk.opened[-1].folder, "rev-parse", "HEAD").strip() == done and not desk.look()["joined"]
    git(main, "commit", "--allow-empty", "-qm", brief.TEAM_DONE)
    desk.until(lambda: desk.look()["joined"] and desk.states()["tests"] == "done")


PART_FIELDS = ["opened", "error", "ended", "session", "branch", "brief", "brief_sha", "processes"]


@pytest.mark.parametrize("field", ["base", "joined_at", "stopped", *PART_FIELDS])
def test_a_list_with_a_missing_field_is_put_aside(desk, field):
    start(desk)
    desk.teams.close()
    saved = json.loads(desk.file.read_text())
    [team] = saved["projects"]
    del (team["parts"][0] if field in PART_FIELDS else team)[field]
    desk.file.write_text(json.dumps(saved))
    teams = desk.bullpen()
    assert teams.all() == [] and "could not be read" in teams.view([])[2]
    assert len(list(desk.file.parent.glob("projects.broken-*.json"))) == 1
