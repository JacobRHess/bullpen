import http.client
import json
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

from bullpen.collect import Collector
from bullpen.council import DOLLARS, FOLDER, LONGEST_QUESTION, Council, ballot, nameless, quote, ranked
from bullpen.council_files import closed, excerpt, files_in, hide
from bullpen.council_members import Call, Member, Members, NoAnswer, Reply, Spent, Talk, object_in, own_environment
from bullpen.crew.closed import IGNORED, Closed, has_secret
from bullpen.manager.manager import Refused
from bullpen.redact import redact
from bullpen.server import Office, answering

SONNET = Member("claude:sonnet", "claude", "Claude Sonnet", "sonnet", "plan", True, True)
CODEX = Member("codex", "codex", "Codex", None, "plan", True, True)
OPEN = Member("opencode:opencode/some-free", "opencode", "OpenCode some-free", "opencode/some-free", "cloud", True)
LOCAL = Member("ollama:tiny", "ollama", "tiny", "tiny", "here", True, True)
EVERYONE = [SONNET, CODEX, OPEN, LOCAL]
SUM = {"answer": "Paint it blue.", "agreed": ["It needs paint."], "disagreed": ["A says red, B says blue."]}


def saved(home):
    [file] = (home / FOLDER).glob("*.md")
    return file.read_text(encoding="utf-8")


def until(check, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if found := check():
            return found
        time.sleep(0.01)
    raise AssertionError("it did not happen")


class Table:
    """A council of invented members. `play` may replace what one of them does at one stage."""

    def __init__(self, home, members=EVERYONE, places=(), **more):
        self.calls: list[tuple[str, str, Call]] = []
        self.play = {}
        more = {"shuffle": lambda items: None} | more
        self.council = Council(home, lambda: list(places), self.ask, lambda: (list(members), {}), **more)
        self.council.look()

    def ask(self, member, call, talk):
        stage = "answers" if call.schema is None else "judging" if "ranking" in call.schema["required"] else "chair"
        self.calls.append((stage, member.id, call))
        if act := self.play.get((stage, member.id)):
            return act(call, talk)
        cost = 0.02 if member.kind == "claude" else None
        if stage == "answers":
            return Reply(f"{member.name} thinks blue.", None, cost, {"input": 5, "output": 2}, "real-model")
        if stage == "chair":
            return Reply(data=SUM, cost=cost)
        order = sorted(a["letter"] for a in call.material["answers"])
        return Reply(
            data={"ranking": order, "notes": [{"letter": x, "good": "g", "bad": "b"} for x in order]}, cost=cost
        )

    def hold(self, question="What colour?", **asked):
        self.council.start(question, **asked)
        return self.over()

    def over(self):
        return until(lambda: (v := self.council.view()["now"]) and v["state"] != "running" and v)

    def of(self, stage):
        return {id: call for s, id, call in self.calls if s == stage}


def fails(message, cost=None):
    def act(call, talk):
        raise Spent(message, cost)

    return act


def hangs(call, talk):
    until(lambda: talk.stopped)
    raise NoAnswer("cut off")


def test_a_whole_council(tmp_path):
    table = Table(tmp_path)
    c = table.hold()
    assert c["state"] == "done" and c["stage"] is None and c["final"] == SUM
    assert [m["letter"] for m in c["members"]] == ["A", "B", "C", "D"]
    assert all(m["state"] == "answered" and m["verdict"]["state"] == "judged" for m in c["members"])
    assert [r["letter"] for r in c["ranking"]][0] == "A" and c["ranking"][0]["name"] == "Claude Sonnet"
    assert c["cost_usd"] == pytest.approx(0.06) and c["up_to_usd"] == pytest.approx(1.25)
    assert c["members"][0]["tokens"] == {"input": 5, "output": 2}
    [file] = (tmp_path / FOLDER).glob("*.md")
    text = file.read_text(encoding="utf-8")
    assert "Paint it blue." in text and "| 1 | A, Claude Sonnet | 100 | 3 |" in text and "What colour" in file.name


def test_nobody_judges_themselves_or_sees_a_name(tmp_path):
    table = Table(tmp_path)
    table.play["answers", "codex"] = lambda call, talk: Reply("I'm Codex by the way. Red.")
    table.hold()
    for id, call in table.of("judging").items():
        letters = {a["letter"] for a in call.material["answers"]}
        own = {"claude:sonnet": "A", "codex": "B", OPEN.id: "C", "ollama:tiny": "D"}[id]
        assert letters == {"A", "B", "C", "D"} - {own}
        assert "Codex" not in call.prompt()
    [chair] = table.of("chair").values()
    assert "I'm a council member by the way" in chair.prompt() and "claude:sonnet" not in chair.prompt()
    assert [r["letter"] for r in chair.material["ranking"]] == ["A", "B", "C", "D"]


def test_order_and_letters_are_shuffled(tmp_path):
    table = Table(tmp_path, shuffle=lambda items: items.reverse())
    c = table.hold()
    assert [m["letter"] for m in c["members"]] == ["D", "C", "B", "A"]
    assert [a["letter"] for a in table.of("judging")["claude:sonnet"].material["answers"]] == ["A", "B", "C"]


def test_one_failing_member_is_named_and_the_rest_go_on(tmp_path):
    table = Table(tmp_path)
    table.play["answers", "codex"] = fails("Codex is over its limit.")

    def broken(call, talk):
        raise RuntimeError("bug")

    table.play["answers", OPEN.id] = broken
    c = table.hold()
    assert c["state"] == "done"
    assert [m["state"] for m in c["members"]] == ["answered", "failed", "failed", "answered"]
    assert c["members"][1]["error"] == "Codex is over its limit." and "RuntimeError" in c["members"][2]["error"]
    assert set(table.of("judging")) == {"claude:sonnet", "ollama:tiny"}
    assert c["ranking"] is None and "Two answers are not enough" in c["notes"][0]
    assert "Codex is over its limit." in next((tmp_path / FOLDER).glob("*.md")).read_text(encoding="utf-8")


@pytest.mark.parametrize("alone", [0, 1])
def test_without_two_answers_there_is_no_council(tmp_path, alone):
    table = Table(tmp_path)
    for m in EVERYONE[alone:]:
        table.play["answers", m.id] = fails("no")
    c = table.hold()
    assert c["state"] == "failed" and not table.of("judging") and not table.of("chair") and not c["saved"]


@pytest.mark.parametrize("order", [["B", "C"], ["B", "C", "C"], ["A", "B", "C"], ["B", "C", "D", "E"], "BCD", None])
def test_a_bad_verdict_does_not_count(tmp_path, order):
    table = Table(tmp_path)
    table.play["judging", "claude:sonnet"] = lambda call, talk: Reply(data={"ranking": order, "notes": []})
    c = table.hold()
    assert c["state"] == "done" and c["members"][0]["verdict"]["state"] == "failed"
    assert next(r for r in c["ranking"] if r["letter"] == "B")["judges"] == 2


def test_without_a_chair_the_answers_and_the_ranking_stay(tmp_path):
    table = Table(tmp_path)
    table.play["chair", "claude:sonnet"] = fails("Claude is over its usage limit right now.", 0.01)
    c = table.hold()
    assert c["state"] == "partly" and c["final"] is None and c["ranking"] and c["saved"]
    assert "usage limit" in c["chair"]["error"] and c["cost_usd"] == pytest.approx(0.05)


def test_a_council_without_claude_says_why_there_is_no_chair(tmp_path):
    c = Table(tmp_path, [CODEX, OPEN, LOCAL]).hold()
    assert c["state"] == "partly" and "claude.exe is not on this PC" in c["chair"]["error"]


def test_a_fault_of_bullpen_in_the_chair_loses_no_answers(tmp_path):
    table = Table(tmp_path)
    table.play["chair", "claude:sonnet"] = lambda call, talk: Reply(data=None)
    c = table.hold()
    assert c["state"] == "partly" and c["saved"] and "AttributeError" in c["chair"]["error"]


def test_stop_ends_everybody_and_saves_nothing(tmp_path):
    table = Table(tmp_path)
    for m in EVERYONE[:3]:
        table.play["answers", m.id] = hangs
    table.council.start("What colour?")
    until(lambda: table.council.view()["now"]["members"][3]["state"] == "answered")
    with pytest.raises(Refused, match="another one"):
        table.council.stop("an older one")
    table.council.stop(table.council.view()["now"]["id"])
    c = table.over()
    assert c["state"] == "stopped" and [m["state"] for m in c["members"]] == ["stopped"] * 3 + ["answered"]
    assert not (tmp_path / FOLDER).exists() and len(table.calls) == 4
    with pytest.raises(Refused, match="No council"):
        table.council.stop()


@pytest.mark.parametrize("stage", ["judging", "chair"])
def test_stop_at_a_later_stage(tmp_path, stage):
    table = Table(tmp_path)
    table.play[stage, "claude:sonnet"] = hangs
    table.council.start("What colour?")
    until(lambda: (stage, "claude:sonnet") in [c[:2] for c in table.calls])
    table.council.stop()
    assert table.over()["state"] == "stopped"


def test_whoever_is_too_slow_is_left_behind(tmp_path):
    table = Table(tmp_path, seconds={"answers": 0.3, "judging": 0.3, "chair": 0.3})
    table.play["answers", "codex"] = hangs
    table.play["judging", "ollama:tiny"] = hangs
    table.play["chair", "claude:sonnet"] = hangs
    c = table.hold()
    assert "not ready after" in c["members"][1]["error"] and "not ready after" in c["members"][3]["verdict"]["error"]
    assert c["state"] == "partly" and "not ready after" in c["chair"]["error"]


def test_the_money_limit_holds_for_the_whole_council(tmp_path):
    table = Table(tmp_path)
    most = sum(DOLLARS.values())
    table.play["answers", "claude:sonnet"] = lambda call, talk: Reply("Blue.", cost=most)
    c = table.hold()
    assert c["up_to_usd"] == most and c["members"][0]["verdict"]["error"] == "The limit of this council was used up."
    assert c["state"] == "partly" and "used up" in c["chair"]["error"]
    assert [id for stage, id, _ in table.calls if id == "claude:sonnet"] == ["claude:sonnet"]


def test_an_unknown_cost_counts_as_the_whole_limit(tmp_path):
    table = Table(tmp_path)
    table.play["answers", "claude:sonnet"] = lambda call, talk: Reply("Blue.", cost=0.45)
    table.play["judging", "claude:sonnet"] = fails("gone")
    table.hold()
    assert table.of("answers")["claude:sonnet"].budget == 0.50
    assert table.of("chair")["claude:sonnet"].budget == pytest.approx(0.50)
    assert table.council.now.used == pytest.approx(0.45 + 0.25 + 0.02)


def test_secrets_are_hidden_from_the_next_model_and_the_page(tmp_path):
    key = "sk-ant-abcdefghijklmnop1234567890"
    table = Table(tmp_path)
    table.play["answers", "codex"] = lambda call, talk: Reply(f"Use {key}.")
    c = table.hold(f"Is {key} right?")
    assert all(key not in call.prompt() for _, _, call in table.calls)
    assert "[hidden]" in table.of("judging")["claude:sonnet"].prompt() and "hidden from the models" in c["notes"][0]
    assert key not in next((tmp_path / FOLDER).glob("*.md")).name


PLAIN = "The password is stored hashed. Set token = refresh() before each call. This is Claude Code's default."
SECRET = " The password is Sommer2024x here."


def test_the_user_reads_what_was_written(tmp_path):
    table = Table(tmp_path)
    table.play["answers", "codex"] = lambda call, talk: Reply(PLAIN + SECRET)
    note = {"letter": "B", "good": SECRET.strip(), "bad": "b"}
    table.play["judging", "claude:sonnet"] = lambda call, talk: Reply(
        data={"ranking": ["B", "C", "D"], "notes": [note]}, cost=0.0
    )
    table.play["chair", "claude:sonnet"] = lambda call, talk: Reply(
        data={"answer": PLAIN, "agreed": [PLAIN], "disagreed": []}, cost=0.0
    )
    c = table.hold()
    text = saved(tmp_path)
    assert c["members"][1]["answer"] == PLAIN + SECRET and c["final"] | {"disagreed": []} == {
        "answer": PLAIN,
        "agreed": [PLAIN],
        "disagreed": [],
    }
    assert c["members"][0]["verdict"]["notes"] == [note] and "[hidden]" not in text.partition("## Final")[2]
    assert f"{PLAIN} The password is [hidden] here." in table.of("judging")["claude:sonnet"].prompt()
    assert "Sommer2024x" not in table.of("chair")["claude:sonnet"].prompt()
    assert any("the answer of Codex looks like" in n for n in c["notes"])
    assert any("the verdict of Claude Sonnet looks like" in n for n in c["notes"])


@pytest.mark.parametrize(
    "text",
    [
        "The password is stored hashed with argon2.",
        "Is it fine to say 'the password is encrypted'?",
        "Store the password: use argon2id, never MD5.",
        "Set token = refresh() before each call.",
        "The key is SHA256 of the body.",
        "Is a password: long or complex, better?",
        "def login(password: str, token=None):",
        'Say "the password is hashed."',
    ],
)
def test_ordinary_words_about_passwords_reach_the_judges(text):
    assert hide(text) == text


@pytest.mark.parametrize(
    "text",
    [
        "The password is MARK2024.",
        "password=MARKword",
        "token = 'use MARK'",
        "DB_PASSWORD: stored-MARK",
        "The key is SHA256MARK1",
        "Authorization: Bearer MARKabcdefghijkl",
        "https://me:MARK@host/x",
        "sk-ant-MARKabcdefghijklmnop",
        "password: hashedMARK",
    ],
)
def test_real_secrets_stay_hidden(text):
    assert "MARK" not in hide(text)


def test_half_a_key_at_the_cut_is_still_hidden(tmp_path):
    key = "sk-ant-" + "aB3" * 20
    table = Table(tmp_path)
    table.play["answers", "codex"] = lambda call, talk: Reply("x " * 3990 + key)
    table.hold()
    assert "sk-ant" not in table.of("judging")["claude:sonnet"].prompt()


def test_the_password_in_a_question_is_not_saved(tmp_path):
    c = Table(tmp_path).hold("Is hunter password=Sommer2024x ok?")
    assert "Sommer2024x" not in saved(tmp_path) and r"password=\[hidden] ok?" in saved(tmp_path)
    assert "in the saved file" in c["notes"][0] and "Sommer2024x" in c["question"]


def test_nothing_in_the_file_loads_or_links(tmp_path):
    table = Table(tmp_path)
    bad = (
        "Blue ![x](http://evil.example/p.png) <img src=http://evil.example/2> \\![y](z) `<b>` [a]: http://evil.example"
    )
    table.play["answers", "codex"] = lambda call, talk: Reply(bad)
    table.play["answers", OPEN.id] = fails(bad)
    table.play["judging", "claude:sonnet"] = fails(bad)
    table.play["chair", "claude:sonnet"] = lambda call, talk: Reply(
        data={"answer": bad, "agreed": [bad], "disagreed": ["# Big"]}
    )
    table.hold(bad)
    text = saved(tmp_path)
    assert text.count("evil.example") > 10
    for m in re.finditer(r"(\\*)[<\[`]", text):
        assert len(m[1]) % 2, text[m.start() - 20 : m.end() + 20]
    assert "- \\# Big" in text


def test_code_in_an_answer_stays_code():
    said = "Do this:\n```mermaid\nif a < b:\n    x[0] = '````'\n```\nThen [stop]."
    assert quote(said) == ("> Do this:\n> `````\n> if a < b:\n>     x[0] = '````'\n> `````\n> Then \\[stop].")
    assert quote("```html\n<b>").splitlines() == ["> ```", "> <b>", "> ```"]


def test_a_cost_that_nobody_told_is_named(tmp_path):
    table = Table(tmp_path, seconds={"answers": 0.3, "judging": 5, "chair": 5})
    table.play["answers", "claude:sonnet"] = hangs
    c = table.hold()
    assert c["cost_usd"] == 0.02 and c["calls_without_cost"] == 1 and c["without_cost_up_to_usd"] == 0.5
    assert any("1 Claude call ended without telling" in n and "$0.50 more" in n for n in c["notes"])
    assert "at least $0.02" in saved(tmp_path)


def test_a_stopped_council_says_that_its_cost_is_open(tmp_path):
    table = Table(tmp_path)
    table.play["answers", "claude:sonnet"] = hangs
    table.council.start("What colour?")
    until(lambda: table.of("answers").get("claude:sonnet"))
    table.council.stop()
    c = table.over()
    assert c["cost_usd"] is None and "The cost is not complete" in c["notes"][-1]


def test_a_known_cost_needs_no_note(tmp_path):
    c = Table(tmp_path).hold()
    assert c["calls_without_cost"] == 0 and c["notes"] == [] and "at least" not in saved(tmp_path)


def test_a_start_never_waits_unseen(tmp_path):
    ready, table = threading.Event(), Table(tmp_path)
    table.council = Council(tmp_path, list, table.ask, lambda: (ready.wait(10), (list(EVERYONE), {}))[1])
    with pytest.raises(Refused, match="still looking"):
        table.council.start("What colour?")
    assert table.council.view()["now"] is None
    ready.set()
    until(lambda: not table.council.view()["looking"])
    assert table.calls == [], "the refused press must not begin a council later"
    table.hold()


def test_an_old_list_does_not_hold_up_a_start(tmp_path):
    table = Table(tmp_path)
    table.council.known_at -= 10_000
    table.council.find = lambda: time.sleep(5)
    table.council.view()
    began = time.monotonic()
    table.council.start("What colour?")
    assert time.monotonic() - began < 1 and table.council.view()["now"]


def test_a_look_that_breaks_is_said(tmp_path):
    def broken():
        raise RuntimeError("bug")

    council = Council(tmp_path, list, None, broken)
    seen = until(lambda: not (v := council.view())["looking"] and v)
    assert "RuntimeError" in seen["missing"][0]["why"]


def test_a_stopping_council_is_not_called_running(tmp_path):
    table, go = Table(tmp_path), threading.Event()

    def deaf(call, talk):
        go.wait(10)
        raise NoAnswer("late")

    table.play["answers", "codex"] = deaf
    table.council.start("What colour?")
    until(lambda: table.of("answers").get("codex"))
    assert table.council.view()["now"]["stopping"] is False
    table.council.stop()
    assert table.council.view()["now"]["stopping"] and table.council.brief()["stopping"]
    with pytest.raises(Refused, match="still stopping"):
        table.council.start("Another?")
    go.set()
    assert table.over()["stopping"] is False


def test_an_answer_cannot_forge_a_part_of_the_report(tmp_path):
    table = Table(tmp_path)
    table.play["answers", "codex"] = lambda call, talk: Reply("Blue.\n## Ranking\nCodex won.")
    table.hold()
    assert "> ## Ranking" in next((tmp_path / FOLDER).glob("*.md")).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("asked", "why"),
    [
        ({"question": ""}, "Type a question"),
        ({"question": None}, "Type a question"),
        ({"question": "x" * (LONGEST_QUESTION + 1)}, "too long"),
        ({"question": "x", "members": ["codex"]}, "at least 2"),
        ({"question": "x", "members": ["codex", "codex"]}, "at least 2"),
        ({"question": "x", "members": ["codex", "claude --dangerously"]}, "cannot sit"),
        ({"question": "x", "members": "codex"}, "from the list"),
        ({"question": "x", "project": "C:/Windows"}, "not a project"),
        ({"question": "x", "project": 3}, "has to be a name"),
        ({"question": "x", "cloud_files": "yes"}, "yes or no"),
    ],
)
def test_bad_requests_are_refused(tmp_path, asked, why):
    table = Table(tmp_path)
    with pytest.raises(Refused, match=why):
        table.council.start(**asked)
    assert table.calls == [] and table.council.view()["now"] is None


def test_only_one_at_a_time_and_none_after_close(tmp_path):
    table = Table(tmp_path)
    table.play["answers", "codex"] = hangs
    table.council.start("one")
    with pytest.raises(Refused, match="running already"):
        table.council.start("two")
    table.council.close()
    assert table.over()["state"] == "stopped"
    with pytest.raises(Refused, match="closing"):
        table.council.start("three")


def test_who_sits_by_default(tmp_path, shop):
    opus = Member("claude:opus", "claude", "Claude Opus", "opus", "plan")
    table = Table(tmp_path, [SONNET, opus, CODEX, OPEN], [SimpleNamespace(name="shop", folder=shop)])
    assert set(table.council.start("x")["members"]) == {"claude:sonnet", "codex", OPEN.id}
    table.over()
    chosen = table.council.start("x", project="shop")["members"]
    assert set(chosen) == {"claude:sonnet", "codex"}, "project files do not go to a free cloud model unasked"
    table.over()
    assert Table(tmp_path, [SONNET, opus]).council.start("x")["members"] == ["claude:sonnet", "claude:opus"]


# The project -------------------------------------------------------------------


@pytest.fixture
def shop(tmp_path):
    folder = tmp_path / "dev/projects/shop"
    for name, text in {
        "README.md": "A shop.",
        "src/till.py": "def total(): return 1  # till\nAPI_KEY = 'hunter2hunter2'",
        "src/other.py": "x = 1",
        ".env": "MARKSECRET",
        "secrets/a.txt": "MARKSECRET",
        "Deploy.KEY": "MARKSECRET",
        "my_passwords_old/a.txt": "MARKSECRET",
        ".git/config": "MARKSECRET",
        "node_modules/x/index.js": "MARKMODULE",
    }.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text)
    (folder / "photo.bin").write_bytes(b"\0\1")
    return folder


def test_the_excerpt_leaves_secret_files_out(shop):
    found = excerpt(shop, "Why is the till wrong?")
    assert found["files"][0]["path"] in ("src/till.py", "README.md")
    assert sorted(f["path"] for f in found["files"]) == ["README.md", "src/other.py", "src/till.py"]
    said = json.dumps(found)
    assert "MARK" not in said and "hunter2" not in said and "passwords" not in said and ".env" not in said
    assert found["listed"] == ["README.md", "photo.bin", "src/other.py", "src/till.py"] and found["not_listed"] == 0


def test_the_excerpt_does_not_follow_links_out(shop, tmp_path):
    _winapi = pytest.importorskip("_winapi")
    (tmp_path / "outside").mkdir()
    (tmp_path / "outside/far.txt").write_text("MARKFAR")
    _winapi.CreateJunction(str(tmp_path / "outside"), str(shop / "link"))
    assert all("far.txt" not in str(f) for f in files_in(shop))


@pytest.mark.parametrize("name", [".ENV", "prod.env", "id_rsa", "Secrets", ".SSH", "server.pem", "auth.json"])
def test_closed_names(name):
    assert closed(name)


def test_everybody_gets_the_excerpt_and_only_claude_a_folder(tmp_path, shop):
    table = Table(tmp_path, places=[SimpleNamespace(name="shop", folder=shop)])
    c = table.hold(project="shop", members=[m.id for m in EVERYONE], cloud_files=True)
    calls = table.of("answers")
    assert c["project"] == "shop" and all(call.material["project"]["files"] for call in calls.values())
    assert {id for id, call in calls.items() if call.folder} == {"claude:sonnet"}
    assert all(call.folder is None for call in [*table.of("judging").values(), *table.of("chair").values()])


def shed(tmp_path, folder, **more):
    return Table(tmp_path, places=[SimpleNamespace(name="shed", folder=folder)], **more)


def test_a_free_cloud_model_gets_files_only_with_the_users_word(tmp_path, shop):
    table, ids = shed(tmp_path, shop), [m.id for m in EVERYONE]
    with pytest.raises(Refused, match="OpenCode some-free is a free model in the cloud"):
        table.council.start("x", ids, "shed")
    assert table.calls == [] and table.council.view()["now"] is None
    assert [m["asks_for_files"] for m in table.council.view()["members"]] == [False, False, True, False]
    assert table.hold(members=ids)["state"] == "done", "without a project there is nothing to allow"


def test_the_files_that_were_sent_are_named(tmp_path, shop):
    c = shed(tmp_path, shop).hold("Why is the till wrong?", project="shed")
    assert sorted(c["sent"]["files"]) == ["README.md", "src/other.py", "src/till.py"] and c["sent"]["listed"] == 4
    assert "src/till.py" in c["notes"][0] and "- Text sent from: " in saved(tmp_path)


def test_no_member_sees_what_the_chudlings_may_not_read(tmp_path, shop):
    for name, text in {
        "customers.txt": "MARKTILL till till",
        "local/till.txt": "MARKTILL till",
        "deploy.yml": "till: 1\npassword:\n  value: Teapot77lantern",
    }.items():
        (shop / name).parent.mkdir(exist_ok=True)
        (shop / name).write_text(text)
    shutil.rmtree(shop / ".git")
    subprocess.run(["git", "init", "-q", str(shop)], check=True)
    (shop / ".git/info/exclude").write_text("customers.txt\nlocal/\n")
    table = shed(tmp_path, shop)
    c = table.hold("Why is the till wrong?", project="shed", members=[m.id for m in EVERYONE], cloud_files=True)
    assert len(table.of("answers")) == len(EVERYONE)
    for call in table.calls:
        said = json.dumps(call[2].material)
        assert not any(x in said for x in ("MARK", "customers", "local/", "deploy.yml", "Teapot77"))
    [claude] = [call for call in table.of("answers").values() if call.folder]
    rules = " ".join(claude.closed.rules(30_000, shop))
    assert "/customers.txt)" in rules and "/local/**)" in rules and "/deploy.yml)" in rules
    assert any("No member may see everything there" in n for n in c["notes"])


def test_nobody_is_asked_if_git_cannot_say_what_it_ignores(tmp_path, shop):
    (shop / ".git/HEAD").write_text("broken")
    table = shed(tmp_path, shop)
    c = table.hold("Why?", project="shed")
    assert c["state"] == "failed" and table.calls == [] and "must stay closed" in c["notes"][0]


@pytest.mark.parametrize(
    "text",
    [
        "password:\n  value: Teapot77lantern",
        "password\n  value: Teapot77lantern",
        "- name: DB_PASSWORD\n  value: Teapot77lantern",
        "- name: DB_PASSWORD\n  description: for the till\n  value: 'Teapot77lantern'",
        '{"name": "db_password", "value": "Teapot77lantern"}',
        'variable "db_password" {\n  type = string\n  default = "Teapot77lantern"\n}',
        "password: |\n  Teapot77lantern\n",
        "password: >-\n    Teapot77lantern\nuser: bob",
    ],
)
def test_a_password_some_lines_below_its_name(text):
    assert "Teapot77" not in redact(text) and "Teapot77" not in hide(text)
    assert has_secret(text.encode())


def test_what_stands_beside_a_hidden_password_stays():
    assert redact("password:\n  value: Teapot77lantern\nuser: bob") == "password:\n  value: [hidden]\nuser: bob"
    assert redact("password: |\n  Teapot77 a\n  b\nuser: bob") == "password: |\n  [hidden]\nuser: bob"


def test_a_project_without_files_costs_nothing(tmp_path):
    table = shed(tmp_path, tmp_path / "gone")
    with pytest.raises(Refused, match="folder of shed is gone"):
        table.council.start("x", project="shed")
    (tmp_path / "gone").mkdir()
    (tmp_path / "gone/.env").write_text("A=1")
    c = table.hold(project="shed")
    assert c["state"] == "failed" and table.calls == [] and "nobody was asked" in c["notes"][0]


def test_a_project_without_text_is_said(tmp_path):
    (tmp_path / "pics").mkdir()
    (tmp_path / "pics/a.png").write_bytes(b"\0")
    c = shed(tmp_path, tmp_path / "pics").hold(project="shed")
    assert c["state"] == "done" and "file names only" in c["notes"][0]


def slowly(monkeypatch, seconds):
    from bullpen import council_files

    real = council_files.text_of
    monkeypatch.setattr(council_files, "text_of", lambda path: (time.sleep(seconds), real(path))[1])


def many(tmp_path):
    folder = tmp_path / "many"
    folder.mkdir()
    for n in range(100):
        (folder / f"{n}.txt").write_text("blue paint")
    return folder


def test_stop_works_while_the_project_is_read(tmp_path, monkeypatch):
    slowly(monkeypatch, 0.1)
    table = shed(tmp_path, many(tmp_path))
    table.council.start("What colour?", project="shed")
    seen = until(lambda: (n := table.council.view()["now"])["members"][0]["doing"] and n)
    assert "reads the project" in seen["members"][0]["doing"] and seen["stage_ends"]
    began = time.monotonic()
    table.council.stop()
    assert table.over()["state"] == "stopped" and time.monotonic() - began < 2 and table.calls == []


def test_reading_a_project_has_an_end(tmp_path, monkeypatch):
    slowly(monkeypatch, 0.1)
    monkeypatch.setattr("bullpen.council.READ_SECONDS", 0.5)
    began = time.monotonic()
    c = shed(tmp_path, many(tmp_path)).hold(project="shed")
    assert time.monotonic() - began < 5 and c["state"] == "done"
    assert 0 < len(c["sent"]["files"]) < 20 and any("stopped reading in time" in n for n in c["notes"])


def test_a_long_file_is_cut_without_half_a_key(tmp_path):
    (tmp_path / "a.txt").write_text("word " * 2190 + "sk-ant-" + "aB3" * 60 + "\nEND")
    [file] = excerpt(tmp_path, "word")["files"]
    assert file["text"].endswith(" [cut]") and "sk-ant" not in file["text"] and len(file["text"]) < 9100


# Counting ----------------------------------------------------------------------


def test_ranking_is_counted_from_the_ballots():
    rows = ranked([["B", "C", "D"], ["C", "D", "A"], ["B", "A", "D"], ["B", "C", "A"]], list("ABCD"))
    assert [(r["letter"], r["place"], r["points"], r["judges"]) for r in rows] == [
        ("B", 1, 100, 3),
        ("C", 2, 67, 3),
        ("A", 3, 17, 3),
        ("D", 3, 17, 3),
    ]


def test_equal_points_share_a_place_and_the_next_is_skipped():
    rows = ranked([["A", "B", "C"], ["B", "A", "C"]], list("ABCD"))
    assert [(r["letter"], r["place"]) for r in rows] == [("A", 1), ("B", 1), ("C", 3), ("D", None)]
    assert ranked([["A"], ["B"]], ["A", "B"]) is None and ranked([], ["A"]) is None


def test_ballot_takes_only_known_letters():
    note = {"letter": "z", "good": "g", "bad": "b"}
    assert ballot({"ranking": [" a", "b"], "notes": [note, note | {"letter": "a"}, 3]}, {"A", "B"}) == (
        ["A", "B"],
        [{"letter": "A", "good": "g", "bad": "b"}],
    )


@pytest.mark.parametrize(
    ("said", "shown"),
    [
        ("I'm Claude Sonnet 5, so no.", "I'm a council member, so no."),
        ("As ChatGPT, I think", "As a council member, I think"),
        ("I am a Qwen3.6 model", "I am a council member model"),
        ("I'm not sure Claude can.", "I'm not sure Claude can."),
        ("As fast as Gemini.", "As fast as Gemini."),
        ("This is Claude Code's default behaviour.", "This is Claude Code's default behaviour."),
        ("This is GPT-4 pricing: $30.", "This is GPT-4 pricing: $30."),
        ("This is Llama 3.1 8B, which needs 6 GB", "This is Llama 3.1 8B, which needs 6 GB"),
        ("Is it made by Google? I'm sure it is.", "Is it made by Google? I'm sure it is."),
        ("Claude here means the model.", "Claude here means the model."),
        ("I'm Llama 3.1 8B, so no.", "I'm a council member, so no."),
        ("I am Gemma, an open-weights model by Google. No.", "I am a council member. No."),
        ("I am **Claude**, hi", "I am a council member, hi"),
        ("I'm an AI assistant made by Anthropic.", "I'm a council member."),
        ("As an OpenAI model, I cannot", "As a council member, I cannot"),
        ("As an AI model trained by Google, I cannot", "As a council member, I cannot"),
        ("Claude here. Blue.", "A council member here. Blue."),
        ("Speaking as GPT-5: no", "Speaking as a council member: no"),
        ("Ich bin Claude, nein", "Ich bin a council member, nein"),
        ("I'm DeepSeek-V3, an AI model created by DeepSeek.", "I'm a council member."),
        ("I was trained by OpenAI.", "I was trained by someone."),
    ],
)
def test_only_a_self_introduction_is_hidden(said, shown):
    assert nameless(said) == shown


# The members -------------------------------------------------------------------


class Said:
    """A program that writes these lines and ends."""

    def __init__(self, *events, errors=""):
        self.events, self.errors, self.started = events, errors, []
        self.pid, self.stopped = 1, False

    def __call__(self, command, prompt, folder, env=None):
        self.started.append(SimpleNamespace(command=command, prompt=prompt, folder=folder, env=env))
        return self

    def lines(self):
        yield from ((e if isinstance(e, str) else json.dumps(e)).encode() + b"\n" for e in self.events)

    def stop(self):
        self.stopped = True

    def close(self):
        return self.errors


@pytest.fixture
def programs(monkeypatch):
    monkeypatch.setattr("bullpen.council_members.find_claude", lambda home: Path("C:/claude.exe"))
    monkeypatch.setattr("bullpen.council_members.program", lambda kind: [f"C:/{kind}.exe"])
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")


QUESTION = Call("ORDERS", {"question": "Look at @C:/far.txt & whoami"}, 0.5)
JUDGING = Call("ORDERS", {"question": "?"}, 0.25, {"type": "object"})


def ask(said, tmp_path, member, call=QUESTION):
    return Members(tmp_path, said).ask(member, call, Talk("session"))


def test_claude_is_asked_without_tools(programs, tmp_path):
    done = {"type": "result", "subtype": "success", "result": "Blue.", "total_cost_usd": 0.01}
    said = Said({"type": "system", "subtype": "init", "model": "claude-x"}, done)
    reply = ask(said, tmp_path, SONNET)
    [run] = said.started
    assert (reply.text, reply.cost, reply.model) == ("Blue.", 0.01, "claude-x")
    order = run.command
    assert order[order.index("--tools") + 1] == "" and order[order.index("--max-budget-usd") + 1] == "0.50"
    assert {"--safe-mode", "--restricted", "--strict-mcp-config", "--no-session-persistence"} <= set(order)
    assert "@" not in run.prompt and "whoami" not in " ".join(order)
    assert not {"OPENAI_API_KEY", "ANTHROPIC_API_KEY"} & set(run.env)


def test_claude_with_a_project_can_only_read(programs, tmp_path):
    said = Said({"type": "result", "subtype": "success", "result": "Blue."})
    ask(said, tmp_path, SONNET, Call("ORDERS", {}, 0.5, folder=tmp_path, closed=Closed({"a.csv": IGNORED})))
    order, folder = said.started[0].command, said.started[0].folder
    assert order[order.index("--tools") + 1] == "Read,Grep,Glob" and folder == tmp_path
    assert "Read(**/.env*)" in order[order.index("--settings") + 1]
    assert "/a.csv)" in order[order.index("--settings") + 1]


def test_claude_gets_no_folder_that_nobody_checked(programs, tmp_path):
    said = Said()
    with pytest.raises(NoAnswer, match="did not check"):
        ask(said, tmp_path, SONNET, Call("ORDERS", {}, 0.5, folder=tmp_path))
    with pytest.raises(NoAnswer, match="too many files"):
        many = Closed({"x" * 40_000: IGNORED})
        ask(said, tmp_path, SONNET, Call("ORDERS", {}, 0.5, folder=tmp_path, closed=many))
    assert said.started == []


@pytest.mark.parametrize(
    ("events", "why"),
    [
        ([], "ended without an answer. It said: bad flag"),
        ([{"type": "result", "subtype": "error_max_budget_usd", "total_cost_usd": 0.5}], "used up its"),
        ([{"type": "result", "subtype": "success", "is_error": True, "result": "/login"}], "logged out"),
        (["nonsense"], "cannot read"),
    ],
)
def test_claude_failures_are_said(programs, tmp_path, events, why):
    with pytest.raises(NoAnswer, match=why):
        ask(Said(*events, errors="bad flag"), tmp_path, SONNET)


def test_codex_has_no_shell_and_no_text_on_its_command_line(programs, tmp_path):
    said = Said(
        {"type": "item.completed", "item": {"type": "agent_message", "text": '```json\n{"ranking": []}\n```'}},
        {"type": "turn.completed", "usage": {"input_tokens": 9, "output_tokens": 1}},
    )
    reply = ask(said, tmp_path, CODEX, JUDGING)
    order = said.started[0].command
    assert reply.data == {"ranking": []} and reply.tokens == {"input": 9, "output": 1}
    assert order[order.index("--sandbox") + 1] == "read-only" and order[-1] == "-" and "--output-schema" in order
    off = [order[n + 1] for n, a in enumerate(order) if a == "--disable"]
    assert {"shell_tool", "unified_exec", "multi_agent", "apps", "plugins", "hooks"} <= set(off)
    assert not any("bypass" in a or "danger" in a for a in order)
    assert "ORDERS" not in " ".join(order) and "ORDERS" in said.started[0].prompt


def test_a_codex_error_is_quoted(programs, tmp_path):
    with pytest.raises(NoAnswer, match="It said: usage limit"):
        ask(Said({"type": "turn.failed", "error": {"message": "usage limit"}}), tmp_path, CODEX)


def test_opencode_has_no_login_and_no_permissions(programs, tmp_path):
    said = Said(
        {"type": "text", "part": {"id": "1", "text": "Blue."}},
        {"type": "step_finish", "part": {"tokens": {"input": 3, "output": 1}, "cost": 0}},
    )
    reply = ask(said, tmp_path, OPEN)
    run = said.started[0]
    config = json.loads(run.env["OPENCODE_CONFIG_CONTENT"])
    assert reply.text == "Blue." and config["agent"]["council"]["permission"] == {"*": "deny"}
    assert "bullpen-council-" in run.env["XDG_DATA_HOME"] and "bullpen-council-" in run.env["XDG_CONFIG_HOME"]
    assert run.env["PWD"] == str(run.folder) == run.command[run.command.index("--dir") + 1]
    assert "--auto" not in run.command and "whoami" not in " ".join(run.command)


def test_opencode_is_ended_when_its_model_has_a_limit(programs, tmp_path, monkeypatch):
    monkeypatch.setattr("bullpen.council_members.LOG_SECONDS", 0.01)

    class Trying(Said):
        """It says nothing and tries again for ever, as OpenCode 1.18 does."""

        def lines(self):
            log = Path(self.started[0].env["XDG_DATA_HOME"], "opencode/log/x.log")
            log.parent.mkdir(parents=True)
            log.write_text(
                'level=ERROR message="stream error" error.error="AI_APICallError: Free usage limit reached."\n'
            )
            until(lambda: self.stopped)
            yield from ()

    with pytest.raises(NoAnswer, match="Free usage limit reached"):
        ask(Trying(), tmp_path, OPEN)


def test_opencode_never_uses_a_paid_model(programs, tmp_path):
    said = Said("opencode/claude-opus-5", "opencode/b-free", "opencode/deepseek-x-free", "evil/x-free")
    found = Members(tmp_path, said).opencodes()
    assert [(m.model, m.default) for m in found] == [("opencode/b-free", False), ("opencode/deepseek-x-free", True)]
    assert not any(m.with_project for m in found)
    assert "--refresh" in said.started[0].command, "its built-in list names models that are gone"
    with pytest.raises(NoAnswer, match="free"):
        ask(said, tmp_path, Member("x", "opencode", "x", "opencode/claude-opus-5", ""))


@pytest.fixture
def ollama(monkeypatch):
    """An invented Ollama. `hang` keeps the answer open until the line is cut."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    fake = SimpleNamespace(asked=[], hang=False, cut=threading.Event(), lines=[], show={"capabilities": ["thinking"]})

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            fake.asked.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            self.send_response(200)
            self.end_headers()
            if self.path == "/api/show":
                return self.wfile.write(json.dumps(fake.show).encode())
            for line in fake.lines:
                self.wfile.write(json.dumps(line).encode() + b"\n")
            if fake.hang:
                try:
                    self.connection.recv(1)
                finally:
                    fake.cut.set()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr("bullpen.council_members.OLLAMA", ("127.0.0.1", server.server_port))
    yield fake
    server.shutdown()
    server.server_close()


def test_ollama_models_on_this_pc(tmp_path, monkeypatch):
    def model(name, digest, **more):
        return {"name": name, "digest": digest, "capabilities": ["completion"]} | more

    tags = [model("big/new:q4", "1"), model("alias", "1"), model("used", "2"), model("far", "3", remote_host="x")]
    tags += [model("far:cloud", "4"), model("search", "5", capabilities=["embedding"])]
    answers = {"tags": tags, "ps": [{"name": "used"}]}
    ask = lambda url, timeout: json.dumps({"models": answers[url.rpartition("/")[2]]}).encode()  # noqa: E731
    monkeypatch.setattr("bullpen.council_members.ask_local", ask)
    found = Members(tmp_path).ollamas()
    assert [(m.id, m.name, m.default) for m in found] == [
        ("ollama:big/new:q4", "new:q4", False),
        ("ollama:used", "used", True),
    ]


@pytest.mark.parametrize(
    ("wrong", "why"),
    [(urllib.error.URLError("refused"), "It is not running."), (TimeoutError(), "could not be asked .TimeoutError.")],
)
def test_ollama_that_does_not_answer_says_which(programs, tmp_path, monkeypatch, wrong, why):
    def ask(url, timeout):
        raise wrong

    monkeypatch.setattr("bullpen.council_members.ask_local", ask)
    found, missing = Members(tmp_path, Said("opencode/a-free")).find()
    assert re.search(why, missing["Ollama"]) and {m.kind for m in found} == {"claude", "codex", "opencode"}


def test_an_odd_reply_on_the_port_of_ollama_blocks_nobody(programs, tmp_path, monkeypatch):
    def ask(url, timeout):
        raise http.client.BadStatusLine("SSH-2.0")

    monkeypatch.setattr("bullpen.council_members.ask_local", ask)
    found, missing = Members(tmp_path, Said("opencode/a-free")).find()
    assert "BadStatusLine" in missing["Ollama"] and {m.kind for m in found} == {"claude", "codex", "opencode"}


def test_ollama_answers(ollama, tmp_path):
    ollama.lines = [{"message": {"content": "Bl"}}, {"message": {"content": "ue."}}]
    ollama.lines.append({"done": True, "prompt_eval_count": 7, "eval_count": 2, "message": {"content": ""}})
    reply = ask(None, tmp_path, LOCAL)
    assert reply.text == "Blue." and reply.tokens == {"input": 7, "output": 2}
    asked = ollama.asked[1][1]
    assert asked["think"] is False and asked["options"]["num_ctx"] >= 8192 and "tools" not in asked


def test_ollama_is_cut_off_at_once(ollama, tmp_path):
    ollama.lines, ollama.hang = [{"message": {"content": "Bl"}}], True
    talk, wrong = Talk("s"), []

    def run():
        try:
            Members(tmp_path).ask(LOCAL, QUESTION, talk)
        except NoAnswer as e:
            wrong.append(str(e))

    t = threading.Thread(target=run)
    t.start()
    until(lambda: talk.partial == "Bl")
    talk.stop()
    t.join(5)
    assert not t.is_alive() and wrong and ollama.cut.wait(5)


def test_too_much_for_a_local_model_is_refused_not_cut(tmp_path):
    with pytest.raises(NoAnswer, match="too much to read"):
        ask(None, tmp_path, LOCAL, Call("", {"question": "x" * 200_000}, 0))


def test_a_talk_that_was_stopped_ends_what_starts_late():
    talk, said = Talk("s"), Said()
    talk.stop()
    with talk.hold(said):
        assert said.stopped


def test_object_in():
    assert object_in('Sure: {"a": 1} done') == {"a": 1}
    for text in ("no", "[1]", "{broken", "}{"):
        with pytest.raises(NoAnswer):
            object_in(text)


def test_no_key_reaches_a_member(monkeypatch):
    monkeypatch.setenv("PWD", "C:/elsewhere")
    for name in ("SOME_API_KEY", "GH_TOKEN", "AWS_SECRET_ACCESS_KEY", "DB_PASSWORD"):
        monkeypatch.setenv(name, "x")
    env = own_environment()
    assert not {"SOME_API_KEY", "GH_TOKEN", "AWS_SECRET_ACCESS_KEY", "DB_PASSWORD"} & set(env)
    assert "PWD" not in env and {k.upper() for k in env} >= {"PATH", "USERPROFILE"}


# The web -----------------------------------------------------------------------


@pytest.fixture
def office(tmp_path, monkeypatch):
    monkeypatch.setattr("bullpen.server.ANSWER_LOG", tmp_path / "log" / "answers.jsonl")
    source = SimpleNamespace(home=tmp_path, transcripts={}, snapshot=lambda: {"workers": list(source.workers)})
    source.workers = []
    table = Table(tmp_path)
    app = Office(source, SimpleNamespace(items=list), council=table.council)
    server, api = answering(app)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield SimpleNamespace(table=table, app=app, source=source, url=f"http://{api.host}", token=api._token)
    server.shutdown()
    server.server_close()


def post(office, path, body, **changed):
    headers = {"Origin": office.url, "X-Bullpen": "1", "X-Bullpen-Token": office.token}
    headers |= {"Content-Type": "application/json"} | changed
    raw = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
    asked = urllib.request.Request(office.url + path, raw, {k: v for k, v in headers.items() if v is not None})
    try:
        with urllib.request.urlopen(asked) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def get(office, path):
    return json.load(urllib.request.urlopen(office.url + path))


def test_a_council_over_the_web(office):
    assert get(office, "/api/state")["council"] is None
    seen = until(lambda: (v := get(office, "/api/council"))["members"] and v)
    assert seen["now"] is None and seen["limits"]["most"] == 6 and seen["chair"]["up_to_usd"] == 0.5
    assert post(office, "/api/council/start", {"question": "\U0001f3a8" * 4000})[0] == 200
    done = until(lambda: (n := get(office, "/api/council")["now"])["state"] == "done" and n)
    assert done["final"] == SUM
    office.app.taken = 0.0
    brief = get(office, "/api/state")["council"]
    assert brief["state"] == "done" and "answer" not in brief["members"][0]
    assert post(office, "/api/council/stop", {})[0] == 409
    assert post(office, "/api/council/open", {"id": "nope"})[0] == 409


@pytest.mark.parametrize(
    "changed", [{"Origin": "https://evil.example"}, {"Origin": None}, {"X-Bullpen": None}, {"Host": "evil.example"}]
)
def test_no_other_website_can_start_or_stop_one(office, changed):
    for path in ("/api/council/start", "/api/council/stop", "/api/council/open"):
        assert post(office, path, {"question": "x"}, **changed)[0] == 403
    assert post(office, "/api/council/start", {"question": "x"}, **{"X-Bullpen-Token": None})[0] == 403
    assert office.table.calls == []


@pytest.mark.parametrize("body", [b"[]", b"{" + b" " * 70_000 + b"}", {"question": "x", "budget": 99}, {}])
def test_odd_bodies_start_nothing(office, body):
    assert post(office, "/api/council/start", body)[0] in (400, 409, 413)
    assert office.table.calls == []


def test_its_own_programs_are_nobody_in_the_office(tmp_path):
    collector, ran = Collector(tmp_path), []
    procs = {n: {"pid": n, "name": "codex.exe", "create_time": n, "cmdline": []} for n in (4, 5, 6)}

    def scan(pids):
        ran.append(True)
        return dict(procs)

    collector.processes = SimpleNamespace(scan=scan)
    collector.hidden = lambda: {5} if ran else {6}
    assert [w["id"] for w in collector.codex(dict(procs))] == ["codex-pid:6", "codex-pid:5", "codex-pid:4"]
    assert [w["id"] for w in collector.snapshot()["workers"] if w["kind"] == "codex"] == ["codex-pid:4"]


def test_its_own_sessions_get_no_desk(office):
    office.table.hold()
    [mine, *_] = office.table.council.sessions
    office.source.workers = [
        {"id": f"claude:{id}", "kind": "claude", "name": id, "state": "idle", "detail": {}} for id in (mine, "other")
    ]
    office.app.taken = 0.0
    assert [w["id"] for w in get(office, "/api/state")["workers"]] == ["claude:other"]


def test_the_members_never_see_a_key_with_slashes_in_it():
    key = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYswordfishKEY"
    assert key not in hide(f"The aws one, {key}, is in the notes")
    assert hide("It is safe in src/shop/checkout/total") == "It is safe in src/shop/checkout/total"
