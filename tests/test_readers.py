import itertools
import json
import threading
import time
from pathlib import Path

import pytest

from bullpen.council_members import Member, NoAnswer, Reply
from bullpen.crew import crew as module
from bullpen.crew.beside import Target
from bullpen.crew.crew import SECRET_FILES, Checker, Crew
from bullpen.crew.readers import Others, Reader, Shelf
from bullpen.crew.say import hear, without_tools
from bullpen.manager.manager import Refused

CODEX = Member("codex", "codex", "Codex", None, "")
LLAMA = Member("ollama:tiny", "ollama", "tiny", "tiny", "")
FREE = Member("opencode:x", "opencode", "OpenCode x", "x", "", True)
FOUND = {"title": "Wrong sum", "file": "src/sum.py", "line": 2, "detail": "It adds one."}


def says(read=(), search="", say="", findings=()):
    return {"read": list(read), "search": search, "say": say, "findings": list(findings)}


class Model:
    def __init__(self, *answers):
        self.answers, self.calls, self.gate = list(answers), [], threading.Event()
        self.gate.set()

    def ask(self, member, call, talk):
        self.calls.append((member, json.loads(call.prompt())))
        assert call.folder is None  # it gets no tools
        while not self.gate.wait(0.01):
            if talk.stopped:
                raise NoAnswer("It was stopped.")
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return Reply(data=answer)


@pytest.fixture
def shop(tmp_path):
    folder = tmp_path / "shop"
    (folder / "src").mkdir(parents=True)
    (folder / "src/sum.py").write_text("def add(a, b):\n    return a + b + 1\n")
    (folder / ".env").write_text("A=1")
    (folder / "config.py").write_text('password = "hunter2hunter2"\n')
    (folder / "secrets").mkdir()
    (folder / "secrets/plan.txt").write_text("plan")
    (tmp_path / "outside.txt").write_text("outside")
    return folder


def closed(folder):
    return Checker(SECRET_FILES)(folder)


def run(folder, model, member=CODEX):
    reader = Reader(model.ask, member, json.dumps({"project": "shop", "task": None}), folder, closed(folder))
    return [json.loads(line) for line in reader.lines()]


def test_only_open_files_are_listed_and_read(shop):
    shelf = Shelf(shop, closed(shop))
    assert shelf.names == ["src/sum.py"]
    for name in ("config.py", ".env", "secrets/plan.txt", "../outside.txt", str(shop / "src/sum.py"), "", "src"):
        assert shelf.read(name) is None
    assert "return a" in shelf.read("src/sum.py")


def test_a_file_that_gets_a_secret_later_is_closed_then(shop):
    shelf = Shelf(shop, closed(shop))
    (shop / "src/sum.py").write_text('password = "hunter2hunter2"\n')
    (shop / "new.py").write_text("x = 1\n")
    assert shelf.read("src/sum.py") is None and shelf.read("new.py") is None and shelf.search("password") == []


def test_it_asks_for_files_and_reports(shop):
    model = Model(says(["src/sum.py", "../outside.txt", ".env"], "return"), says(say="A bug.", findings=[FOUND]))
    events = run(shop, model)
    second = model.calls[1][1]
    assert second["opened"]["src/sum.py"] == "1 def add(a, b):\n2     return a + b + 1"
    assert second["hits"] == {"return": "src/sum.py:2: return a + b + 1"}
    sent = json.dumps([prompt for _, prompt in model.calls])
    assert "hunter2" not in sent and 'outside"' not in sent and "A=1" not in sent
    assert events[-1]["structured_output"] == {"say": "A bug.", "findings": [FOUND]}
    assert [e["type"] for e in events[:3]] == ["system", "assistant", "user"]


def test_it_cannot_ask_for_ever(shop):
    model = Model(says(["src/sum.py"], say="So far."))
    assert run(shop, model)[-1]["structured_output"]["say"] == "So far."
    assert [prompt["turns_left"] for _, prompt in model.calls] == [3, 2, 1, 0]


def test_a_big_project_still_fits_a_small_model(shop):
    names = [f"{'long_name_' * 6}{part}_{n}.py" for part in "abcd" for n in range(80)]
    for name in names:
        (shop / name).write_text("x = 1\n" * 400)
    names = names[:6]
    model = Model(says(names), says(say="Done."))
    run(shop, model, LLAMA)
    assert all(len(json.dumps(prompt)) < 40_000 for _, prompt in model.calls)
    assert model.calls[0][1]["files_not_listed"] > 0


class Office:
    def __init__(self, folder, model, monkeypatch, *ready, named=None):
        monkeypatch.setattr(module, "find_claude", lambda home: Path("C:/fake/claude.exe"))
        self.others = Others(folder.parent, members=type("M", (), {"ask": staticmethod(model.ask)})())
        self.others.ready = lambda: list(ready)
        self.others.named = lambda kind: (named or {})[kind]
        self.claudes = []
        board = [{"name": "shop", "project": True, "active": 1, "workers": []}]
        self.crew = Crew(lambda: board, folder.parent, self.claude, lambda n: [folder], others=self.others)

    def claude(self, *args):
        gate = threading.Event()
        self.claudes.append(args)
        stand_in = {"lines": lambda s: iter(() if gate.wait(20) else ()), "stop": lambda s: gate.set()}
        return type("P", (), stand_in | {"close": lambda s, *a: ""})()

    def kinds(self):
        return [w["kind"] for w in self.crew.workers()]

    def ended(self, id):
        until = time.monotonic() + 10
        while (r := next(r for r in self.crew.reports() if r["id"] == id))["state"] == "working":
            assert time.monotonic() < until
            time.sleep(0.01)
        return r


def test_the_swarm_is_mixed(shop, monkeypatch):
    model = Model(says(say="Fine."))
    model.gate.clear()
    office = Office(shop, model, monkeypatch, CODEX, LLAMA)
    said = office.crew.release(5)["say"]
    assert sorted(office.kinds()) == ["claude", "claude", "codex", "codex", "ollama"]
    assert "2 Claude" in said and "2 Codex" in said and "1 Ollama" in said and "ChatGPT plan" in said
    assert office.crew.release(2)["released"] and office.kinds().count("ollama") == 1
    office.crew.close()
    assert not office.crew.workers()


def test_a_codex_chudling_reports_like_the_others(shop, monkeypatch):
    model = Model(says(["src/sum.py"]), says(say="A bug.", findings=[FOUND]))
    office = Office(shop, model, monkeypatch, named={"codex": CODEX})
    done = office.crew.release(1, tools=("codex",))
    report = office.ended(done["released"][0])
    assert report["state"] == "done" and report["findings"][0]["exists"] and report["say"] == "A bug."
    assert office.claudes == [] and office.crew.brain(report["id"])["steps"][0]["title"]


def test_a_failure_says_what_that_ai_said(shop, monkeypatch):
    office = Office(shop, Model(NoAnswer("Codex gave no answer. It said: limit")), monkeypatch, named={"codex": CODEX})
    report = office.ended(office.crew.release(1, tools=("codex",))["released"][0])
    assert (report["state"], report["error"]) == ("failed", "Codex gave no answer. It said: limit")


def test_calling_back_ends_the_answer_under_way(shop, monkeypatch):
    model = Model(says(say="Fine."))
    model.gate.clear()
    office = Office(shop, model, monkeypatch, named={"codex": CODEX})
    id = office.crew.release(1, tools=("codex",))["released"][0]
    office.crew.recall(id)
    assert office.ended(id)["state"] == "recalled"


def test_a_cloud_model_goes_out_only_when_it_is_named(tmp_path, monkeypatch):
    members = type("M", (), {"codexes": lambda s: [CODEX], "opencodes": lambda s: [FREE], "ollamas": lambda s: [LLAMA]})
    others = Others(tmp_path, members())
    monkeypatch.setattr("bullpen.crew.readers.ask_local", lambda url: b'{"models": []}')
    assert others.ready() == [CODEX] and others.named("opencode") == FREE
    with pytest.raises(Refused, match="No Ollama model is loaded"):
        others.named("ollama")
    monkeypatch.setattr("bullpen.crew.readers.ask_local", lambda url: b'{"models": [{"name": "tiny"}]}')
    assert others.ready() == [CODEX, LLAMA]


@pytest.mark.parametrize(
    ("text", "plain", "tools"),
    [
        ("release 3 codex chudlings", "release 3 chudlings", ("codex",)),
        ("release 4 Claude and Codex chudlings in shop", "release 4 chudlings in shop", ("claude", "codex")),
        ("release 2 chudlings from open code", "release 2 chudlings", ("opencode",)),
        ("release 3 chudlings", "release 3 chudlings", ()),
        ("ask codex to fix the tests", "ask codex to fix the tests", ()),
        ("release 3 chudlings to look at the codex reader", "release 3 chudlings to look at the codex reader", ()),
    ],
)
def test_the_ai_can_be_named(text, plain, tools):
    assert without_tools(text) == (plain, tools)
    if text.startswith("release"):
        assert hear(plain, ["shop"], [], None, []).kind == "release"


def test_a_codex_chudling_stays_beside_its_agent_for_three_looks(shop, monkeypatch):
    monkeypatch.setattr(module, "WATCH_SECONDS", 0.02)
    monkeypatch.setattr(module, "APART_SECONDS", 0)
    model = Model(says(say="Fine."))
    office = Office(shop, model, monkeypatch, named={"codex": CODEX})
    office.crew.rounds, n = 6, itertools.count()
    look = lambda: {"state": "working", "last_said": str(next(n))}  # noqa: E731
    office.crew.targets = lambda: [Target("claude:a", "A", "This PC", True, shop, look)]
    said = office.crew.release(1, tools=("codex",))
    report = office.ended(said["released"][0])
    assert report["state"] == "done" and len(model.calls) == module.LOOKS == 3
    assert len({prompt["beside"]["last_said"] for _, prompt in model.calls}) == 3
    assert "It stays while its agent works" in said["say"] and "up to 3 looks" in said["say"]
