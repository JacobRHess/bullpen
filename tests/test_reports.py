import json
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler
from types import SimpleNamespace

import pytest

from bullpen.answer.http import TOKEN_HEADER, AnswerApi, AnswerServer, Rejected
from bullpen.collect import worker
from bullpen.manager import reports as module
from bullpen.manager.manager import DISPATCH, READ, ManagerError, Refused, room
from bullpen.manager.reports import GAP_SECONDS, HOLD_SECONDS, MOST_OFFICE, REPORT, Reports, routes

START = 1_800_000_000.0
MIN = 60_000
KEY = "sk-ant-" + "a1B2" * 8


def said(text, kind="said"):
    return {"kind": kind, "text": text, "at": None}


def did(title, running=False, failed=False):
    return {"kind": "did", "title": title, "running": running, "failed": failed, "at": None}


class Office:
    """An invented office. `answer` is what the model would write for a mark."""

    def __init__(self, tmp):
        self.home, self.time = tmp, START
        self.workers, self.topics, self.brains = [], [], {}
        self.errors, self.unread, self.items, self.back = {}, [], [], []
        self.prompts, self.calls, self.reads = [], [], []
        self.answer, self.hold = self.lines, None
        self.reports = self.open()

    def open(self):
        return Reports(
            self.snapshot,
            self.home,
            lambda: {},
            self.run,
            lambda: self.items,
            lambda: self.back,
            self.read,
            lambda: self.time,
        )

    def snapshot(self):
        now = {"at": int(self.time * 1000), "workers": [dict(w) for w in self.workers], "topics": self.topics}
        return now | {"errors": self.errors, "unread": self.unread}

    def read(self, home, w, path):
        self.reads.append(w["id"])
        brain = self.brains.get(w["id"], [])
        if isinstance(brain, Exception):
            raise brain
        return {"steps": brain, "task": f"Task of {w['name']}" if brain else None}

    def run(self, call, prompt, cancelled):
        self.calls.append(call)
        self.prompts.append(json.loads(prompt))
        if self.hold:
            self.hold.wait(10)
        return self.answer(self.prompts[-1])

    @staticmethod
    def lines(prompt):
        agents = [
            {"agent": a["agent"], "did": f"Did {a['name']}.", "doing": None, "needs": None} for a in prompt["agents"]
        ]
        return {
            "agents": agents,
            "projects": [{"project": p["project"], "line": f"{p['name']} goes well."} for p in prompt["projects"]],
        }

    def add(self, id, state="idle", ago=5, activity=None, steps=("Done.",), kind="claude", project=None, **more):
        name = more.pop("name", id.capitalize())
        full = f"{kind}:{id}"
        since = int(self.time * 1000) - ago * MIN if ago is not None else None
        self.workers = [w for w in self.workers if w["id"] != full]
        self.workers.append(worker(full, kind, name, state, since, activity) | more)
        self.brains[full] = [said(s) if isinstance(s, str) else s for s in steps] if steps is not None else []
        if project:
            topic = next((t for t in self.topics if t["name"] == project), None)
            if not topic:
                self.topics.append(topic := {"name": project, "project": True, "active": 1, "workers": []})
            if full not in topic["workers"]:
                topic["workers"].append(full)
        return full

    def look(self):
        self.reports.note(self.snapshot())

    def later(self, minutes=1.0):
        """The page keeps looking while time goes on."""
        until = self.time + minutes * 60
        while self.time < until:
            self.time = min(until, self.time + 60)
            self.look()

    def written(self):
        self.reports.write()
        end = time.monotonic() + 10
        while (facts := self.reports.facts())["summary"]["busy"]:
            assert time.monotonic() < end
            time.sleep(0.01)
        return facts

    def news(self):
        return {a["id"]: [e["kind"] for e in a["events"]] for a in self.reports.facts()["away"]["agents"]}


@pytest.fixture
def office(tmp_path):
    return Office(tmp_path)


def by_id(facts):
    return {a["id"]: a for a in facts["agents"]}


# Facts ---------------------------------------------------------------------------------------------------


def test_those_who_need_the_user_come_first_and_code_says_why(office):
    office.add("idle", ago=1)
    office.add("busy", "working", activity="Running tests")
    office.add("asks", steps=("I can do both.\n\nShall I go on?",))
    office.add("broke", steps=("Fine so far.", said("Stopped: API Error: 529 Overloaded", "note")))
    office.add("waits", "waiting", activity="Permission prompt")
    office.add("Editor", "open", kind="cursor", ago=None, steps=None)
    facts = office.reports.facts()
    assert [(a["id"], a["why"]) for a in facts["agents"]] == [
        ("claude:waits", "waiting"),
        ("claude:broke", "stopped"),
        ("claude:asks", "question"),
        ("claude:busy", None),
        ("claude:idle", None),
        ("cursor:Editor", None),
    ]
    assert by_id(facts)["claude:broke"]["stopped"] == "API Error: 529 Overloaded"
    assert by_id(facts)["claude:waits"]["activity"] == "Permission prompt"
    assert not office.calls, "facts never call a model"


@pytest.mark.parametrize(
    "steps",
    [
        ("Is it? Yes, and it is done.",),
        ("Shall I?", said("Told that a background task had news", "note")),
        ("Shall I?", said("Go on", "told")),
        ("Shall I?", did("Edit till.py")),
    ],
)
def test_only_an_open_question_at_the_very_end_counts(office, steps):
    id = office.add("a", steps=steps)
    assert by_id(office.reports.facts())[id]["why"] is None


def test_a_question_by_someone_still_working_needs_nobody(office):
    id = office.add("a", "working", steps=("What if I try this?",))
    assert by_id(office.reports.facts())[id]["why"] is None


def test_helpers_and_the_managers_own_session_are_no_agents(office):
    lead = office.add("lead", "working")
    office.workers.append(worker("claude-sub:x", "claude", "Sub", "working") | {"parent": lead})
    own = worker("claude:own:1", "claude", "Claude Code", "working", folder=str(room(office.home)))
    office.workers.append(own)
    facts = office.reports.facts()
    assert [(a["id"], a["helpers"]) for a in facts["agents"]] == [(lead, 1)]
    office.workers.remove(own)
    office.later()
    assert office.news() == {}


def test_agents_with_one_name_can_be_told_apart(office):
    office.add("aaaa1111", name="Twin")
    office.add("bbbb2222", name="Twin")
    names = [a["name"] for a in office.reports.facts()["agents"]]
    assert len(set(names)) == 2 and all(n.startswith("Twin (id ends in ") for n in names)


def test_an_unreadable_transcript_is_named_and_hides_nobody(office):
    broken, fine = office.add("broken"), office.add("fine")
    office.brains[broken] = OSError("private words")
    facts = office.written()
    assert by_id(facts)[broken]["unreadable"] and not by_id(facts)[broken]["to_write"]
    assert by_id(facts)[fine]["line"]["did"] == "Did Fine."
    assert "private words" not in json.dumps(facts)


def test_sources_that_could_not_be_read_are_named_and_stale_ones_need_nobody(office):
    office.errors = {"Codex": "OSError: C:/somewhere"}
    old = office.add("old", "waiting", stale=1)
    fine = office.add("fine")
    facts = office.reports.facts()
    assert facts["unread"] == ["Codex"] and "somewhere" not in json.dumps(facts)
    assert [a["id"] for a in facts["agents"]] == [fine, old] and by_id(facts)[old]["why"] is None


def test_a_missing_blackboard_is_no_error(office):
    office.add("a")
    office.topics = None
    assert office.reports.facts()["projects"] == []


def test_usage_says_what_is_left(office):
    office.items = [
        {"name": "Claude, week", "percent": 72.0, "note": "resets Friday"},
        {"name": "Codex, week", "percent": 104},
        {"name": "OpenCode spent", "amount": "$1.20"},
        {"name": "Codex", "problem": "ValueError: x"},
    ]
    items = office.reports.facts()["usage"]
    assert [i.get("left") for i in items] == [28.0, 0, None, None]
    assert "left" not in items[2] and items[0]["note"] == "resets Friday"
    office.items = None
    assert office.reports.facts()["usage"] is None


def test_helpers_reports_are_there_and_the_new_ones_are_marked(office):
    base = {"say": "One thing.", "findings": [], "error": None}
    now = int(START * 1000)
    office.back = [
        base | {"id": "crew:2", "state": "done", "ended": now + 5 * MIN},
        base | {"id": "crew:3", "state": "working", "ended": None, "started": now + MIN},
        base | {"id": "crew:4", "state": "working", "ended": None, "started": now, "say": None},
        base | {"id": "crew:1", "state": "done", "ended": now - MIN},
    ]
    assert [(h["id"], h["new"]) for h in office.reports.facts()["helpers"]] == [
        ("crew:2", True),
        ("crew:3", True),
        ("crew:1", False),
    ], "one that still looks shows what it has reported so far"


# The model's lines ---------------------------------------------------------------------------------------


def test_everyone_with_activity_gets_a_line_and_asking_twice_costs_nothing(office):
    a, b = office.add("a", project="shop"), office.add("b", "working", project="shop")
    app = office.add("app", "open", kind="cursor", steps=None)
    new = office.add("new", steps=None)
    facts = office.written()
    assert facts["summary"] == {"busy": False, "error": None, "missing": 0}
    assert by_id(facts)[a]["line"] == {"did": "Did A.", "doing": None, "needs": None, "at": facts["at"], "old": False}
    assert by_id(facts)[b]["line"] and by_id(facts)[app]["line"] is None and by_id(facts)[new]["line"] is None
    assert facts["projects"][0]["line"]["text"] == "shop goes well."
    office.written()
    office.reports.facts()
    office.later(60)
    office.written()
    assert len(office.calls) == 1


def test_only_what_changed_is_asked_again(office):
    a, b = office.add("a"), office.add("b")
    office.written()
    office.add("b", steps=("Done.", "And one more thing is done."))
    old = by_id(office.reports.facts())
    assert old[b]["line"]["old"] and not old[a]["line"]["old"], "an old line stays, and says that it is old"
    facts = office.written()
    assert [x["name"] for x in office.prompts[1]["agents"]] == ["B"]
    assert not by_id(facts)[b]["line"]["old"]


def test_a_busy_agent_is_not_asked_about_at_every_step(office):
    id = office.add("a", "working", steps=(did("Read a"),))
    office.written()
    office.add("a", "working", steps=(did("Read a"), did("Read b")))
    office.time += HOLD_SECONDS - 10
    assert not by_id(office.written())[id]["line"]["old"] and len(office.calls) == 1
    office.time += 20
    assert by_id(office.reports.facts())[id]["line"]["old"]
    office.written()
    assert len(office.calls) == 2


def test_a_new_state_makes_a_line_old_at_once(office):
    id = office.add("a", "working")
    office.written()
    office.add("a", "waiting", activity="Permission prompt")
    assert by_id(office.reports.facts())[id]["line"]["old"]


def test_one_change_in_a_project_asks_about_its_whole_team(office):
    for id in "abc":
        office.add(id, project="shop" if id != "c" else "harbor")
    office.written()
    assert [p["name"] for p in office.prompts[0]["projects"]] == ["shop"], "one agent alone is its project's line"
    office.add("a", steps=("Something else.",), project="shop")
    facts = office.written()
    assert {x["name"] for x in office.prompts[1]["agents"]} == {"A", "B"}
    assert not next(p for p in facts["projects"] if p["name"] == "shop")["line"]["old"]


def test_projects_with_needs_come_first(office):
    office.add("a", "working", project="shop")
    office.add("b", "waiting", project="harbor")
    office.add("c", project="harbor")
    found = office.reports.facts()["projects"]
    assert [(p["name"], p["needs"], p["working"], len(p["agents"])) for p in found] == [
        ("harbor", 1, 0, 2),
        ("shop", 0, 1, 1),
    ]


def test_the_model_sees_no_secrets_ids_times_or_reports(office):
    office.add("0f9c-session", steps=(f"The key is {KEY}", did(f"Run curl -u me:{KEY}")), name=f"Fix {KEY}")
    office.back = [{"id": "crew:1", "state": "done", "ended": 1, "say": "HELPERWORDS", "findings": []}]
    office.items = [{"name": "Claude, week", "percent": 12.0}]
    office.written()
    prompt = json.dumps(office.prompts[0])
    assert KEY not in prompt and "[hidden]" in prompt
    for word in ("0f9c-session", "HELPERWORDS", "percent", "state_for", "since"):
        assert word not in prompt
    assert office.calls == [REPORT] and REPORT not in (DISPATCH, READ)


def test_marks_cannot_be_guessed(office):
    office.add("a")
    office.written()
    office.add("a", steps=("x",))
    office.written()
    first, second = (p["agents"][0]["agent"] for p in office.prompts)
    assert first != second and len(first) == 6


BAD = {
    "an unknown mark": lambda a: a["agents"][0].update(agent="ffffffff"),
    "the same mark twice": lambda a: a["agents"].append(dict(a["agents"][0])),
    "a missing field": lambda a: a["agents"][0].pop("needs"),
    "one field more": lambda a: a["agents"][0].update(state="waiting"),
    "a number": lambda a: a["agents"][0].update(did=7),
    "a list as mark": lambda a: a["agents"][0].update(agent=["x"]),
    "an unknown project": lambda a: a["projects"].append({"project": "nope", "line": "x"}),
    "an agent as project": lambda a: a["projects"].append({"project": a["agents"][0]["agent"], "line": "x"}),
    "no list": lambda a: a.update(agents=None),
    "one key more": lambda a: a.update(send="everyone"),
}


@pytest.mark.parametrize("break_it", BAD.values(), ids=BAD.keys())
def test_an_answer_that_does_not_fit_is_refused_whole(office, break_it):
    id = office.add("a")

    def answer(prompt):
        found = office.lines(prompt)
        break_it(found)
        return found

    office.answer = answer
    facts = office.written()
    assert "cannot read" in facts["summary"]["error"] and facts["summary"]["missing"] == 1
    assert by_id(facts)[id]["line"] is None and by_id(facts)[id]["state"] == "idle"


@pytest.mark.parametrize(
    "error, words",
    [(ManagerError("Claude is over its usage limit right now."), "usage limit"), (KeyError("private"), "KeyError")],
)
def test_when_the_call_fails_the_facts_stay_and_it_is_said(office, error, words):
    id = office.add("a", "waiting", activity="Permission prompt")

    def fail(prompt):
        raise error

    office.answer = fail
    facts = office.written()
    assert words in facts["summary"]["error"] and "private" not in facts["summary"]["error"]
    assert facts["summary"]["missing"] == 1 and by_id(facts)[id]["why"] == "waiting"
    office.answer = office.lines
    assert office.written()["summary"] == {"busy": False, "error": None, "missing": 0}


def test_a_failed_call_keeps_the_lines_from_before(office):
    id = office.add("a")
    office.written()
    office.add("a", steps=("New.",))

    def fail(prompt):
        raise ManagerError("No.")

    office.answer = fail
    line = by_id(office.written())[id]["line"]
    assert line["did"] == "Did A." and line["old"]


def test_an_agent_left_out_by_the_model_is_said_and_asked_again(office):
    office.add("a")
    office.add("b")
    office.answer = lambda p: office.lines(p | {"agents": p["agents"][:1]})
    facts = office.written()
    assert "not complete" in facts["summary"]["error"] and facts["summary"]["missing"] == 1
    office.answer = office.lines
    assert office.written()["summary"]["missing"] == 0 and len(office.prompts[1]["agents"]) == 1


def test_words_are_cut_cleaned_and_kept_to_one_line(office):
    id = office.add("a")

    def answer(prompt):
        found = office.lines(prompt)
        found["agents"][0] |= {"did": f"Used {KEY}\n\u202eand more", "doing": "x" * 500, "needs": "This \u2014 that"}
        return found

    office.answer = answer
    line = by_id(office.written())[id]["line"]
    assert line["did"] == "Used [hidden] and more" and len(line["doing"]) < 180 and line["needs"] == "This, that"


def test_a_big_office_is_fitted_and_the_rest_follows(office):
    for n in range(90):
        office.add(f"agent{n:03}", steps=[f"Word {n} " * 90] * 2 + [did(f"Step {k} " * 10) for k in range(9)])
    waits = office.add("waits", "waiting", steps=("Word " * 100,))
    facts = office.written()
    assert len(json.dumps(office.prompts[0], ensure_ascii=False)) <= MOST_OFFICE
    assert by_id(facts)[waits]["line"], "those who need the user are never the ones left out"
    left = facts["summary"]["missing"]
    assert 0 < left < 91 and "not complete" in facts["summary"]["error"]
    for _ in range(20):
        if not office.written()["summary"]["missing"]:
            break
    assert office.reports.facts()["summary"]["missing"] == 0


def test_one_call_at_a_time_and_stop_ends_it(office):
    id = office.add("a")
    office.hold = threading.Event()
    assert office.reports.write()["summary"]["busy"]
    office.reports.write()
    office.reports.stop()
    office.hold.set()
    facts = office.reports.facts()
    end = time.monotonic() + 10
    while facts["summary"]["busy"] and time.monotonic() < end:
        time.sleep(0.01)
        facts = office.reports.facts()
    assert len(office.calls) == 1 and facts["summary"]["error"] == "Stopped."
    assert by_id(facts)[id]["line"] is None


def test_an_agent_that_moved_on_during_the_call_gets_an_old_line(office):
    id = office.add("a", "working")

    def answer(prompt):
        office.add("a", steps=("All done now.",))
        return office.lines(prompt)

    office.answer = answer
    line = by_id(office.written())[id]["line"]
    assert line["old"]


# What happened while the user was away -------------------------------------------------------------------


def test_finished_asked_failed_and_left_are_remembered(office):
    for id in "abcde":
        office.add(id, "working", ago=30)
    office.look()
    office.later(20)
    office.add("a", ago=1)
    office.add("b", "waiting", ago=2, activity="Permission prompt")
    office.add("c", ago=3, steps=("Hm.", said("Stopped: API Error: 500", "note")))
    office.workers = [w for w in office.workers if w["id"] != "claude:d"]
    office.later()
    assert office.news() == {
        "claude:b": ["asked"],
        "claude:c": ["failed"],
        "claude:a": ["finished"],
        "claude:d": ["left"],
    }
    away = office.reports.facts()["away"]
    assert away["agents"][0]["id"] == "claude:b", "who still needs the user comes first"
    found = {a["id"]: a for a in away["agents"]}
    assert found["claude:d"]["state"] is None and found["claude:d"]["name"] == "D"
    assert found["claude:c"]["events"][0]["note"] == "API Error: 500"
    assert found["claude:b"]["events"][0]["note"] == "Permission prompt"
    assert away["since"] == int(START * 1000) and away["gaps"] == []
    assert not office.calls


def test_the_time_is_when_it_happened_not_when_it_was_noticed(office):
    office.add("a", "working")
    office.look()
    office.time += 60
    id = office.add("a", ago=0.5)
    [event] = office.reports.facts()["away"]["agents"][0]["events"]
    assert event["at"] == by_id(office.reports.facts())[id]["since"] == int((START + 30) * 1000)


def test_nothing_from_before_the_first_look_is_news(office):
    office.add("a", ago=3)
    office.add("b", "waiting", ago=3)
    office.later(3)
    assert office.news() == {}


def test_the_same_state_is_told_once_and_a_new_question_again(office):
    office.add("a", "working")
    office.look()
    office.time += 60
    office.add("a", "waiting", ago=0, activity="First")
    office.later(5)
    assert office.news() == {"claude:a": ["asked"]}
    office.add("a", "waiting", ago=0, activity="Second")
    office.later(5)
    assert office.news() == {"claude:a": ["asked", "asked"]}
    notes = [e["note"] for e in office.reports.facts()["away"]["agents"][0]["events"]]
    assert notes == ["Second", "First"]


def test_a_turn_nobody_saw_begin_still_counts_when_it_ends(office):
    office.add("a", ago=10)
    office.look()
    office.time += 100
    office.add("a", ago=0)
    assert office.news() == {"claude:a": ["finished"]}


def test_a_late_older_picture_changes_nothing(office):
    office.add("a", "working")
    old = office.snapshot()
    office.look()
    office.time += 30
    office.add("a", ago=0)
    office.look()
    office.reports.note(old)
    office.look()
    assert office.news() == {"claude:a": ["finished"]}


def test_news_goes_on_after_the_clock_was_set_back(office):
    office.add("a", "working")
    office.look()
    office.time -= 3600
    office.add("a", ago=0)
    office.look()
    assert office.news() == {"claude:a": ["finished"]}


def test_a_source_that_cannot_be_read_does_not_make_anyone_leave(office):
    office.add("a", "working")
    office.look()
    [w] = office.workers
    office.workers, office.unread = [w | {"stale": 1}], ["Claude Code"]
    office.later()
    office.workers = []
    office.later()
    assert office.news() == {}
    office.unread = []
    office.later()
    assert office.news() == {"claude:a": ["left"]}


def test_an_end_that_cannot_be_read_is_said(office):
    id = office.add("a", "working")
    office.look()
    office.time += 30
    office.add("a", ago=0)
    office.brains[id] = OSError("private")
    [event] = office.reports.facts()["away"]["agents"][0]["events"]
    assert (event["kind"], event["note"]) == ("finished", "Bullpen could not read how it ended.")


def test_seen_forgets_only_what_was_on_the_page(office):
    office.add("a", "working")
    office.add("b", "working")
    office.look()
    office.time += 30
    office.add("a", ago=0)
    upto = office.reports.facts()["away"]["upto"]
    shown = office.time
    office.time += 30
    office.add("b", ago=0)
    office.look()
    facts = office.reports.seen(upto)
    assert [a["id"] for a in facts["away"]["agents"]] == ["claude:b"]
    assert facts["away"]["since"] == int(shown * 1000)
    assert office.reports.seen(facts["away"]["upto"])["away"]["agents"] == []


@pytest.mark.parametrize("upto", [None, True, "1", -1, 99, 1.0])
def test_a_number_that_was_never_shown_is_refused(office, upto):
    with pytest.raises(Refused):
        office.reports.seen(upto)


def test_a_restart_forgets_nothing_and_says_when_nobody_looked(office):
    office.add("done", "working")
    office.add("asked", "working")
    office.add("gone", "working")
    office.look()
    office.time += 30
    office.add("done", ago=0)
    office.look()
    shut = office.time
    office.time += 3600
    office.add("asked", "waiting", ago=40, activity="Permission prompt")
    office.add("later", ago=20)
    office.workers = [w for w in office.workers if w["id"] != "claude:gone"]
    office.reports = office.open()
    assert office.news() == {
        "claude:asked": ["asked"],
        "claude:gone": ["left"],
        "claude:later": ["finished"],
        "claude:done": ["finished"],
    }
    away = office.reports.facts()["away"]
    assert away["since"] == int(START * 1000)
    assert away["gaps"] == [[int(shut * 1000), int(office.time * 1000)]]
    assert office.reports.seen(away["upto"])["away"]["gaps"] == []


def test_a_short_pause_is_no_gap(office):
    office.look()
    office.time += GAP_SECONDS - 1
    office.look()
    assert office.reports.facts()["away"]["gaps"] == []


@pytest.mark.parametrize("text", ["{", "[]", "{}", '{"looked":1,"watched":1,"last":1,"events":5,"gaps":[],"known":{}}'])
def test_a_broken_memory_is_said_and_started_again(office, text):
    office.look()
    path = office.home / ".bullpen/away.json"
    assert json.loads(path.read_text())
    path.write_text(text)
    office.reports = office.open()
    away = office.reports.facts()["away"]
    assert "could not be read" in away["problem"] and away["agents"] == []
    assert office.reports.seen(away["upto"])["away"]["problem"] is None
    office.reports = office.open()
    assert office.reports.facts()["away"]["problem"] is None


def test_a_memory_that_cannot_be_saved_is_said(office):
    (office.home / ".bullpen").write_text("a file in the way")
    office.reports = office.open()
    office.add("a", "working")
    office.look()
    assert "cannot save" in office.reports.facts()["away"]["problem"]


def test_what_is_kept_has_no_secret_in_it(office):
    office.add("a", "working", name=f"Fix {KEY}")
    office.look()
    office.time += 30
    office.add("a", "waiting", ago=0, activity=f"Run {KEY}", name=f"Fix {KEY}")
    office.look()
    assert KEY not in (office.home / ".bullpen/away.json").read_text()


def test_a_transcript_is_read_again_only_when_it_changed(office, tmp_path):
    id, path = office.add("a"), tmp_path / "a.jsonl"
    path.write_text("1")
    office.reports.transcripts = lambda: {id: path}
    office.later(5)
    office.reports.facts()
    office.reports.facts()
    assert office.reads == [id]
    path.write_text("12")
    office.reports.facts()
    assert office.reads == [id, id]


# The way to the page -------------------------------------------------------------------------------------


def test_routes(office):
    office.add("a")
    found = routes(office.reports)
    assert found["/api/manager/report"]({})["result"] == "ok"
    assert found["/api/manager/report/write"]({})["agents"]
    office.written()
    assert found["/api/manager/report/stop"]({})["summary"]["busy"] is False
    assert found["/api/manager/report/seen"]({"upto": 0})["away"]["upto"] == 0
    for path, body in (("", {"x": 1}), ("/write", {"text": "x"}), ("/seen", {"upto": 9}), ("/seen", {})):
        with pytest.raises(Rejected):
            found[f"/api/manager/report{path}"](body)


def test_the_routes_need_the_token(office):
    office.add("a")
    server = AnswerServer()
    api = AnswerApi(SimpleNamespace(), server.host)
    api.routes |= routes(office.reports)
    server.RequestHandlerClass = type(
        "Page", (BaseHTTPRequestHandler,), {"do_POST": lambda self: api.handle_post(self)}
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def post(path, **changed):
        headers = {
            "Origin": f"http://{server.host}",
            "Content-Type": "application/json",
            "X-Bullpen": "1",
            TOKEN_HEADER: api._token,
        }
        asked = urllib.request.Request(f"http://{server.host}{path}", b"{}", headers | changed)
        try:
            with urllib.request.urlopen(asked) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code

    try:
        for path in ("/api/manager/report", "/api/manager/report/write"):
            assert post(path, **{TOKEN_HEADER: "wrong"}) == 403
            assert post(path, Origin="https://evil.example") == 403
        assert not office.calls
        assert post("/api/manager/report") == 200
    finally:
        server.shutdown()
        server.server_close()


def test_nothing_in_here_can_act():
    """The words of a model end on the page. Whoever adds a way to act has to meet this test."""
    names = set(vars(module))
    assert not names & {"Manager", "Broadcast", "Crew", "Reach", "Hire", "hire", "DISPATCH"}
