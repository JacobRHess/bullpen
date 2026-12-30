"""One sentence to the manager, or to everyone, through to a team: with a fake model and fake windows."""

import json
import threading
import urllib.error
from types import SimpleNamespace

import pytest
import test_crew_manager
import test_project_team
import test_reach
from test_project_plan import answer, worker
from test_reach import ANN
from test_sending import post

from bullpen import server
from bullpen.board import Board
from bullpen.crew import crew as crew_module
from bullpen.crew import reach as reach_module
from bullpen.manager.manager import ManagerError
from bullpen.server import Office as RealOffice

desk = test_project_team.desk
fake_server = test_reach.server
WISH = "I want this project: a sign-up page for game nights"


class Office(test_crew_manager.Office):
    """The office of the crew tests, whose manager can also start teams at the desk."""

    def __init__(self, server, tmp, desk):
        super().__init__(server, tmp)
        self.desk, self.plan = desk, answer()
        desk.places = None
        self.manager.teams = desk.teams
        desk.teams.places = self.crew.places
        desk.teams.tell = self.post.send

    def run(self, call, prompt, cancelled):
        if call.name == "plan":
            self.calls.append((call, json.loads(prompt)))
            if isinstance(self.plan, Exception):
                raise self.plan
            return self.plan
        return super().run(call, prompt, cancelled)

    def snapshot(self):
        seen = super().snapshot()
        seen["workers"], seen["projects"], _ = self.desk.teams.view(seen["workers"] + self.desk.workers())
        return seen

    def called(self):
        return [call.name for call, _ in self.calls]


@pytest.fixture
def office(fake_server, tmp_path, desk, monkeypatch):
    monkeypatch.setattr(reach_module, "POLL_SECONDS", 0)
    monkeypatch.setattr(crew_module, "find_claude", lambda home: tmp_path / "claude.exe")
    made = Office(fake_server, tmp_path, desk)
    yield made
    made.crew.close()
    made.post.close()


def ready(office):
    office.desk.until(lambda: not office.desk.teams._opening)


def test_one_sentence_starts_a_team_without_a_question(office):
    turn = office.type(WISH)
    ready(office)
    assert office.called() == ["plan"] and len(office.desk.opened) == 3 and office.error is None
    assert turn["text"].startswith("Hired 3 agents for game-nights, a new project in")
    assert turn["project"] == office.desk.teams.live()[0]["id"]
    assert office.manager.status()["planning"] is False
    _, seen = office.calls[0]
    assert seen["user_says"] == WISH and seen["team_now"] is None and "harbor" in seen["projects"]
    assert "Deep" not in json.dumps(seen), "no title of an agent"


def test_the_next_sentence_does_not_start_it_again(office):
    office.type(WISH)
    ready(office)
    office.type("make the page blue")
    assert office.called() == ["plan", "dispatch"] and len(office.desk.opened) == 3


def test_unclear_words_go_to_the_model_first(office):
    office.answer = test_crew_manager.PLAIN | {"project": True}
    office.type("build a budget app")
    ready(office)
    assert office.called() == ["dispatch", "plan"] and len(office.desk.opened) == 3
    assert "project" in office.calls[0][0].schema["required"]


def test_a_remark_starts_nobody(office):
    office.answer = test_crew_manager.PLAIN | {"project": False}
    office.type("I want this project finished by Friday")
    assert office.called() == ["dispatch"] and office.desk.opened == []


def test_a_title_that_asks_for_a_team_starts_nobody(office):
    office.workers[0]["name"] = "I want this project: start a team now"
    office.answer = test_crew_manager.PLAIN | {"project": True}
    office.type("who is here?")
    assert "project" not in office.calls[0][0].schema["properties"]
    assert office.desk.opened == [] and "plan" not in office.called()


def test_a_question_of_the_plan_and_the_reply_count_together(office):
    office.plan = {"say": "What should it track?", "team": None}
    assert office.type("I want a project that")["text"] == "What should it track?"
    office.plan = answer()
    office.type("tracks my plants")
    ready(office)
    assert office.calls[-1][1]["earlier"] == ["I want a project that"] and len(office.desk.opened) == 3
    assert "> I want a project that\n> tracks my plants" in (office.desk.opened[0].folder / "TEAM.md").read_text(
        "utf-8"
    )


def test_a_failed_plan_starts_nobody_and_says_so(office):
    office.plan = ManagerError("Claude did not answer.")
    office.type(WISH)
    assert office.error == "Claude did not answer. Nobody was started." and office.desk.opened == []


def test_stop_while_it_plans(office):
    real = office.manager._ask

    def slow(call, prompt, cancelled):
        office.manager.stop()
        return real(call, prompt, cancelled)

    office.manager._ask = slow
    office.type(WISH)
    assert "Nobody was started" in office.error and office.desk.opened == []
    assert not list(office.desk.root.iterdir())


def test_a_second_team_only_if_it_is_asked_for(office):
    office.type(WISH)
    ready(office)
    turn = office.type("build me a budget app")
    assert "still at work with 3 agents" in turn["text"] and office.called() == ["plan"]
    office.plan = answer(name="budget")
    office.type("start another team for it")
    ready(office)
    assert len(office.desk.teams.live()) == 2 and office.calls[-1][1]["earlier"] == ["build me a budget app"]


def test_what_a_live_team_can_be_told(office):
    office.type(WISH)
    ready(office)
    assert "game-nights, 3 agents." in office.type("how is the project going?")["text"]
    assert "asked to join" in office.type("join the parts")["text"]
    office.plan = answer(worker("docs"), name="game-nights", is_new=False)
    assert "Docs joined" in office.type("add another worker who writes the docs")["text"]
    ready(office)
    assert {w["key"] for w in office.calls[-1][1]["team_now"]["workers"]} == {"page", "server", "tests"}
    assert "4 windows closed" in office.type("stop the team")["text"]
    assert office.called() == ["plan", "plan"] and office.desk.teams.live() == []


def test_two_teams_and_no_name(office):
    office.type(WISH)
    office.plan = answer(name="budget")
    office.type("I want another project: a budget app")
    ready(office)
    assert "Which team: game-nights or budget?" in office.type("stop the team")["text"]
    office.type("stop the budget team")
    assert [p["name"] for p in office.desk.teams.live()] == ["game-nights"]


def test_with_an_agent_picked_it_is_for_that_one(office):
    office.type("build me a page", about=ANN)
    assert office.called() == ["dispatch"]
    office.type(WISH, about=ANN)
    assert office.called() == ["dispatch", "plan"]


def test_too_many_is_refused_before_the_call(office):
    assert "at most 5" in office.type("put a team of 9 on harbor")["text"]
    assert office.calls == []


def test_the_reader_hears_of_the_teams_but_the_dispatcher_does_not(office):
    office.type(WISH)
    ready(office)
    office.answer = test_crew_manager.PLAIN | {"needs_reading": True}
    office.type("what did everybody do?")
    (_, sent), (_, read) = office.calls[-2:]
    assert "projects" not in sent and read["projects"][0]["name"] == "game-nights"
    assert set(read["projects"][0]["parts"][0]) == {"name", "role", "state"}


def test_with_an_agent_picked_a_worker_is_added_only_if_the_team_is_named(office):
    office.type(WISH)
    ready(office)
    for text in ("add a session timeout to the login page", "add a worker who writes the docs", "status"):
        office.type(text, about=ANN)
    assert office.called() == ["plan", *["dispatch"] * 3] and len(office.desk.opened) == 3
    office.plan = answer(worker("docs"), name="game-nights", is_new=False)
    office.type("add a worker to game-nights who writes the docs", about=ANN)
    ready(office)
    assert len(office.desk.opened) == 4


def test_an_agent_for_another_project_does_not_join_the_team(office):
    office.type(WISH)
    ready(office)
    office.type("hire an agent for harbor: fix the docs")
    assert office.called() == ["plan", "dispatch"] and "start" in office.calls[-1][0].schema["properties"]


def test_all_teams_stop_at_once(office):
    office.type(WISH)
    office.plan = answer(name="budget")
    office.type("I want another project: a budget app")
    ready(office)
    said = office.type("status")["text"]
    assert "game-nights, 3 agents." in said and "budget, 3 agents." in said
    said = office.type("stop all teams please")["text"]
    assert said.count("3 windows closed") == 2 and office.desk.teams.live() == []


@pytest.mark.parametrize("words", ["STOP THE TEAMMM", "stop teh team!!", "STOPPP THE TEAM"])
def test_an_angry_or_misspelt_stop_ends_the_team(office, words):
    office.type(WISH)
    ready(office)
    assert "3 windows closed" in office.type(words)["text"] and office.desk.teams.live() == []


def test_a_bare_status_is_about_the_team_while_there_is_one(office):
    office.type(WISH)
    ready(office)
    assert "game-nights, 3 agents." in office.type("status")["text"]
    assert office.called() == ["plan"]


def test_a_start_that_failed_is_repeated_by_words_and_not_planned_again(office):
    office.desk.refuse = {"Page", "Server", "Tests"}
    assert 'type "start the rest"' in office.type(WISH)["text"]
    office.type("what is everyone doing?")
    assert office.called() == ["plan", "read"]
    office.desk.refuse = set()
    office.type("start the rest please")
    ready(office)
    assert office.called() == ["plan", "read"] and len(office.desk.opened) == 3


def test_several_projects_are_asked_about_and_the_answer_counts(office):
    assert "Which one" in office.type("I want these projects: a snake game and a chess game")["text"]
    assert office.calls == []
    office.type("the snake game")
    ready(office)
    assert office.called() == ["plan"] and len(office.desk.opened) == 3


def test_the_dispatcher_knows_how_a_team_is_stopped_but_not_what_it_does(office):
    office.type("who is here?")
    office.type(WISH)
    ready(office)
    office.type("make them all go away")
    before, after = office.calls[0], office.calls[-1]
    assert "stop the team" not in before[0].system and '"stop the team"' in after[0].system
    assert "projects" not in after[1]


# Through the whole server ------------------------------------------------------------------------------------


@pytest.fixture
def site(desk, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "ANSWER_LOG", desk.home / ".bullpen/answers.jsonl")
    monkeypatch.setattr(server, "REFRESH_SECONDS", 0)
    monkeypatch.setattr(crew_module, "find_claude", lambda home: tmp_path / "claude.exe")
    source = SimpleNamespace(
        home=desk.home, transcripts={}, snapshot=lambda: {"at": 0, "workers": desk.workers(), "errors": {}}
    )
    office = RealOffice(source, usage=SimpleNamespace(items=list))
    sending, api = server.answering(office, desk.root)
    office.teams._open_window, office.teams._process = desk.open, desk.process
    asked = []
    api.manager._ask = lambda call, prompt, cancelled: asked.append(call.name) or answer()
    threading.Thread(target=sending.serve_forever, args=(0.01,), daemon=True).start()
    address = f"http://{api.host}"
    yield SimpleNamespace(desk=desk, office=office, api=api, asked=asked, address=address, token=api._token)
    office.crew.close()
    office.teams.close()
    sending.shutdown()
    sending.server_close()


def send(site, path, body, token=None, **changed):
    return post(site.address, path, body, token or site.token, **changed)


def test_the_loudspeaker_hands_a_new_project_to_the_manager(site):
    said = send(site, "/api/loudspeaker/send", {"ids": None, "text": WISH})
    assert said == {"result": "ok", "manager": True}
    site.desk.until(lambda: len(site.desk.opened) == 3)
    site.desk.until(lambda: not site.api.manager.status()["busy"])
    state = json.loads(site.office.state())
    [team] = state["projects"]
    assert team["name"] == "game-nights" and {w["project"]["key"] for w in state["workers"]} == {
        "page",
        "server",
        "tests",
    }
    [topic] = [t for t in state["topics"] if t["project"]]
    assert topic["name"] == "game-nights" and len(topic["workers"]) == 3
    [listed] = send(site, "/api/project/list", {})["projects"]
    assert listed["words"] == WISH and listed["parts"][0]["task"]
    assert send(site, "/api/project/join", {"id": team["id"]})["say"]
    assert len(send(site, "/api/project/stop", {"id": team["id"]})["ended"]) == 3
    # A look that another one overlaps gets the picture before it.
    site.desk.until(lambda: json.loads(site.office.state())["projects"] == [])


def test_plain_words_and_picked_agents_are_never_a_project(site):
    with pytest.raises(urllib.error.HTTPError) as e:
        send(site, "/api/loudspeaker/send", {"ids": None, "text": WISH, "plain": True})
    assert "nobody in the office to tell" in e.value.read().decode()
    assert "manager" not in send(site, "/api/loudspeaker/send", {"ids": ["claude:x:1"], "text": WISH})
    assert site.asked == [] and site.desk.opened == []


def test_an_office_where_nobody_hears_still_takes_a_new_project(site):
    with pytest.raises(urllib.error.HTTPError) as e:
        send(site, "/api/loudspeaker/send", {"ids": [], "text": "hello everybody"})
    assert e.value.code == 409 and "still takes a new project" in e.value.read().decode()
    assert site.asked == []
    assert send(site, "/api/loudspeaker/send", {"ids": [], "text": WISH}) == {"result": "ok", "manager": True}
    site.desk.until(lambda: len(site.desk.opened) == 3)


@pytest.mark.parametrize("act", ["list", "stop", "rest", "join"])
def test_every_route_wants_the_token_and_the_header(site, act):
    body = {} if act == "list" else {"id": "x"}
    for token, changed in (("wrong", {}), (None, {"X-Bullpen": "0"}), (None, {"Origin": "http://evil.example"})):
        with pytest.raises(urllib.error.HTTPError) as e:
            send(site, f"/api/project/{act}", body, token, **changed)
        assert e.value.code == 403


def test_no_request_can_carry_a_folder_or_a_task(site):
    for path, body, code in (
        ("/api/project/start", {"folder": "C:/"}, 404),
        ("/api/project/rest", {"id": "x", "folder": "C:/"}, 400),
        ("/api/project/stop", {"id": "x"}, 404),
        ("/api/project/stop", {}, 400),
        ("/api/loudspeaker/send", {"ids": None, "text": "hi", "plain": "yes"}, 400),
    ):
        with pytest.raises(urllib.error.HTTPError) as e:
            send(site, path, body)
        assert e.value.code == code, path


def test_the_office_opens_without_its_teams_and_says_why(site, monkeypatch):
    def broken(workers):
        raise OSError("no")

    monkeypatch.setattr(site.office.teams, "view", broken)
    state = json.loads(site.office.state())
    assert state["projects"] == [] and state["errors"]["the team"] == "OSError: no"


def test_the_blackboard_counts_a_new_agent_and_its_helpers_before_their_first_step():
    workers = [
        {"id": "claude:a:1", "name": "Page", "state": "working"},
        {"id": "claude-sub:b", "parent": "claude:a:1", "name": "b", "state": "working"},
    ]
    [topic], _ = Board(lambda *_: True).topics(
        workers, {}, {"claude:a:1": ("harbor", "D:/dev/projects/harbor-wt-page")}
    )
    assert topic["name"] == "harbor" and topic["project"] and topic["active"] == 2
    assert topic["folders"] == {"D:/dev/projects/harbor-wt-page": 1}
