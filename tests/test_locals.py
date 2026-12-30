import json
import time
from types import SimpleNamespace

import pytest
from fake_ollama import GB, FakeOllama

from bullpen import council_members
from bullpen.answer.http import Rejected
from bullpen.council_members import Member, Members, NoAnswer, Reply, Talk
from bullpen.locals import chip as chip_module
from bullpen.locals import table as table_module
from bullpen.locals.chats import CLOSED, MOST_EACH, STOPPED, Chats, attached
from bullpen.locals.chip import Chips
from bullpen.locals.http import routes
from bullpen.locals.roles import Roles
from bullpen.locals.store import Damaged
from bullpen.locals.table import CLOSED as TALK_CLOSED
from bullpen.locals.table import Seat, Table, next_seat, simulate
from bullpen.locals.table_words import is_pass, says_again, spoken, turn_words
from bullpen.manager.manager import Refused

SMALL, BIG, HUGE = "ollama:small:4b", "ollama:big:30b", "ollama:huge:60b"
CLAUDE = Member("claude:sonnet", "claude", "Claude Sonnet", "sonnet", "Uses your Claude plan", True)


def until(what, seconds=15):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if found := what():
            return found
        time.sleep(0.02)
    raise AssertionError("it did not come")


class Room:
    """This PC with a card of 40 GB, and nobody real."""

    def __init__(self, home):
        self.home = home
        self.ollama = FakeOllama({"small:4b": 3, "big:30b": 20, "huge:60b": 25})
        self.others, self.total, self.asked = [], 40, []
        self.members = Members(home)
        self.council = SimpleNamespace(
            known=([CLAUDE], {}), sessions=set(), refresh=lambda: None, ask=self.ask, members=self.members
        )
        self.cloud = lambda call: Reply("Ask three customers before anybody builds it.", cost=0.01)
        self.build()

    def build(self):
        folder = self.home / "locals"
        self.chips = Chips(self.members, self.look, (), folder)
        self.roles = Roles(folder / "roles.json")
        self.chats = Chats(folder / "chats", self.chips, self.roles, lambda: [])
        self.table = Table(folder / "tables", self.chips, self.roles, self.council, None, self.look)
        self.chip = self.chips.all()[0]

    def ask(self, member, call, talk):
        self.asked.append(call)
        return self.cloud(call)

    def look(self):
        used = sum(self.ollama.models[n]["size"] for n in self.ollama.loaded)
        gpu = {"util": 0, "used": used // 2**20, "total": self.total * 1024}
        return {"workers": list(self.others), "gpu": gpu}

    def works(self, model):
        self.others = [{"id": f"ollama:{model}", "kind": "ollama", "state": "working", "activity": "Generating"}]

    def answer(self, id):
        return until(lambda: (c := self.chats.open(id)) and not c["writing"] and c)

    def start(self, ids, rounds=2, topic="Should the shop open on Sunday?", minutes=30, chair=None):
        plan = self.table.plan(ids, rounds, minutes, chair)
        return self.table.start(ids, topic, rounds, minutes, chair, plan["key"])

    def over(self):
        return until(lambda: (t := self.table.status()) and not t["active"] and t)


@pytest.fixture
def room(tmp_path, monkeypatch):
    here = Room(tmp_path)
    monkeypatch.setattr(council_members, "OLLAMA", here.ollama.address)
    monkeypatch.setattr(chip_module, "POLL_SECONDS", 0.01)
    monkeypatch.setattr(chip_module, "LAG_SECONDS", 0)
    monkeypatch.setattr(chip_module.psutil, "virtual_memory", lambda: SimpleNamespace(available=8 * GB))
    yield here
    here.table.close()
    here.chats.close()
    here.ollama.close()


def talker(*lines):
    """Every turn says something of its own, and the summary has its form."""
    said = iter(lines)
    count = iter(range(10_000))

    def say(body):
        if "format" in body:
            return json.dumps({"result": ["Open it."], "differ": [], "open": ["Who works then?"]})
        n = next(count)
        return next(said, None) or " ".join(f"{chr(97 + n % 26)}{chr(97 + n // 26)}{w}word" for w in "abcdefghijkl")

    return say


# Chats ---------------------------------------------------------------------------------------------------


def test_a_model_is_loaded_only_when_the_user_was_told(room):
    chat = room.chats.new(SMALL)["id"]
    with pytest.raises(Refused, match="has changed"):
        room.chats.say(chat, "Hello")
    assert room.ollama.log == []
    room.chats.say(chat, "Hello", load={"model": "small:4b", "goes": []})
    seen = room.answer(chat)
    assert seen["messages"][-1]["text"] == "I would take the smaller one."
    assert room.ollama.log == ["load small:4b", "ask small:4b"]
    assert room.chips.loads[SMALL]["seconds"] == 3
    assert room.chip.before("small:4b")["last"]["seconds"] == 3


def test_what_leaves_the_memory_is_named_first(room):
    room.ollama.loaded.append("big:30b")
    before = room.chip.before("huge:60b")
    assert before["goes"] == ["big:30b"] and not before["full"]
    chat = room.chats.new(HUGE)["id"]
    with pytest.raises(Refused, match="has changed"):
        room.chats.say(chat, "Hello", load={"model": "huge:60b", "goes": []})
    room.chats.say(chat, "Hello", load={"model": "huge:60b", "goes": ["big:30b"]})
    room.answer(chat)
    assert room.ollama.log == ["unload big:30b", "load huge:60b", "ask huge:60b"]


def test_what_ollama_throws_out_by_itself_is_said_before_and_after(room):
    room.ollama.loaded.append("small:4b")
    assert room.chip.before("big:30b")["may"] == ["small:4b"]
    room.ollama.most = 1
    chat = room.chats.new(BIG)["id"]
    room.chats.say(chat, "Hello", load={"model": "big:30b", "goes": []})
    assert "took small:4b out of its memory by itself" in room.answer(chat)["messages"][-1]["note"]


def test_two_names_of_one_file_are_one_model(room, monkeypatch):
    monkeypatch.setattr(chip_module, "LAG_SECONDS", 60)
    room.ollama.models["twin:4b"] = {"size": 3 * GB, "capabilities": ["completion"], "file": "small:4b"}
    room.ollama.loaded.append("small:4b")
    assert room.chip.before("twin:4b")["loaded"]
    assert room.chip.fits_beside(["small:4b", "twin:4b"])
    with room.chip.turn("small:4b", "me", Talk("")):
        room.works("twin:4b")
        assert room.chip.answering() == ["twin:4b"]
    # The office still shows it at work for a moment after its turn.
    assert room.chip.answering() == []


def test_a_model_at_work_for_somebody_else_never_leaves(room):
    room.ollama.loaded.append("big:30b")
    room.works("big:30b")
    before = room.chip.before("huge:60b")
    assert before["stuck"] == ["big:30b"] and before["goes"] == []
    chat = room.chats.new(HUGE)["id"]
    room.chats.say(chat, "Hello", load={"model": "huge:60b", "goes": []})
    until(lambda: "at work for somebody else" in (room.chats.open(chat)["writing"]["doing"] or ""))
    assert room.ollama.log == []
    room.chats.stop(chat)
    assert room.answer(chat)["messages"][-1]["note"]
    assert room.ollama.log == []


def test_what_fits_nowhere_is_refused(room):
    room.total = 10
    assert room.chip.before("huge:60b")["full"]
    chat = room.chats.new(HUGE)["id"]
    with pytest.raises(Refused, match="does not fit"):
        room.chats.say(chat, "Hello", load={"model": "huge:60b", "goes": []})


def test_a_chat_outlives_a_restart_and_goes_on_with_its_history(room):
    room.ollama.loaded.append("small:4b")
    chat = room.chats.new(SMALL)["id"]
    room.chats.say(chat, "My cat is called Otto.")
    room.answer(chat)
    room.build()
    assert room.chats.list(SMALL)[0]["title"] == "My cat is called Otto."
    room.chats.say(chat, "What is it called?")
    room.answer(chat)
    sent = [m["content"] for m in room.ollama.asked[-1]["messages"][1:]]
    assert sent == ["My cat is called Otto.", "I would take the smaller one.", "What is it called?"]


def test_an_answer_that_never_came_is_said_after_a_restart(room):
    chat = room.chats.new(SMALL)["id"]
    file = room.home / "locals" / "chats" / f"{chat}.json"
    message = {"role": "user", "text": "Hello", "at": 1}
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps({"id": chat, "model": SMALL, "at": 1, "messages": [message]}), "utf-8")
    room.build()
    assert room.chats.open(chat)["messages"][-1]["note"] == CLOSED


def test_the_answer_comes_word_by_word_and_stop_keeps_what_was_written(room):
    room.ollama.loaded.append("small:4b")
    room.ollama.say, room.ollama.pause = lambda body: "word " * 500, 0.01
    chat = room.chats.new(SMALL)["id"]
    room.chats.say(chat, "Count")
    first = until(lambda: room.chats.open(chat)["writing"]["text"])
    until(lambda: len(room.chats.open(chat)["writing"]["text"]) > len(first))
    room.chats.stop(chat)
    said = room.answer(chat)["messages"][-1]
    assert said["role"] == "assistant" and said["text"].startswith("word word") and said["note"] == STOPPED
    until(lambda: "cut small:4b" in room.ollama.log)


def test_thinking_is_kept_apart_and_only_asked_of_a_model_that_can(room):
    room.ollama.models["small:4b"]["capabilities"].append("thinking")
    room.ollama.loaded += ["small:4b", "big:30b"]
    room.ollama.thinks = "Let me see."
    for id, thought in ((SMALL, "Let me see."), (BIG, None)):
        chat = room.chats.new(id)["id"]
        room.chats.say(chat, "Hello", think=True)
        assert room.answer(chat)["messages"][-1].get("thought") == thought
    assert [b.get("think") for b in room.ollama.asked] == [True, None]


def test_the_oldest_messages_stay_out_when_there_is_no_room(room):
    room.ollama.loaded.append("small:4b")
    room.ollama.context = 2500
    chat = room.chats.new(SMALL)["id"]
    for n in range(4):
        room.chats.say(chat, f"{n} " + "long " * 250)
        seen = room.answer(chat)
    assert "It read only the last" in seen["messages"][-1]["note"]
    assert not any(m["content"].startswith("0 ") for m in room.ollama.asked[-1]["messages"])


def test_files_have_the_limits_of_the_council():
    with pytest.raises(Refused, match="secrets"):
        attached(".env", "A=1")
    with pytest.raises(Refused, match="no text"):
        attached("a.png", "a\0b")
    given = attached("notes.txt", "password: hunter2hunter2\n" + "line\n" * 4000)
    assert "hunter2" not in given["text"] and given["cut"] and len(given["text"]) < 9100


def test_a_project_comes_along_without_its_closed_files(room, tmp_path):
    shop = tmp_path / "shop"
    shop.mkdir()
    (shop / "till.py").write_text("def total(rows): ...", "utf-8")
    (shop / ".env").write_text("KEY=very-secret-value", "utf-8")
    room.chats.places = lambda: [SimpleNamespace(name="shop", folder=shop)]
    room.ollama.loaded.append("small:4b")
    chat = room.chats.new(SMALL)["id"]
    with pytest.raises(Refused, match="not a project"):
        room.chats.say(chat, "What does the till do?", project="other")
    room.chats.say(chat, "What does the till do?", project="shop")
    seen = room.answer(chat)
    assert [f["name"] for f in seen["messages"][0]["files"]] == ["till.py"]
    asked = room.ollama.asked[-1]["messages"][1]["content"]
    assert "def total(rows)" in asked and "very-secret" not in asked


def test_a_damaged_chat_is_named_and_left_alone(room):
    file = room.home / "locals" / "chats" / "broken.json"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("{", "utf-8")
    room.build()
    assert room.chats.broken == ["broken.json"] and file.exists()


def test_there_is_a_most_of_conversations(room):
    room.ollama.loaded.append("small:4b")
    for n in range(MOST_EACH + 2):
        chat = room.chats.new(SMALL)["id"]
        room.chats._chats[chat]["messages"] = [{"role": "user", "text": str(n), "at": n}]
        room.chats._chats[chat]["at"] = n
    assert len(room.chats.list(SMALL)) == MOST_EACH


# Roles ---------------------------------------------------------------------------------------------------


def test_a_role_is_kept_told_and_belongs_to_one(room):
    room.roles.write(SMALL, {"name": "Nova", "character": "You doubt everything.", "good_at": "numbers"})
    room.build()
    with pytest.raises(Refused, match="Nova"):
        room.roles.write(BIG, {"name": "nova", "character": "", "good_at": ""})
    room.ollama.loaded.append("small:4b")
    chat = room.chats.new(SMALL)["id"]
    room.chats.say(chat, "Hello")
    room.answer(chat)
    assert "Your name is Nova.\nYou doubt everything." in room.ollama.asked[-1]["messages"][0]["content"]


def test_damaged_roles_do_not_look_like_none(room):
    (room.home / "locals").mkdir(exist_ok=True)
    (room.home / "locals" / "roles.json").write_text("[", "utf-8")
    with pytest.raises(Damaged):
        room.build()


# Turns ---------------------------------------------------------------------------------------------------


def seat(id, chip=None):
    return Seat(id, id, id, "local" if chip else "cloud", chip=chip, model=id)


def test_as_few_loads_as_possible_and_nobody_answers_themselves():
    chip = SimpleNamespace()
    seats = [seat("a", chip), seat("b", chip), seat("c")]
    loaded, order, loads = {"a"}, [], 0
    for _ in range(6):
        spoke = []
        while len(spoke) < 3:
            now = next_seat(seats, spoke, order, lambda s, loaded=loaded: s.chip is chip and s.model not in loaded)
            if now.chip and now.model not in loaded:
                loads, loaded = loads + 1, {now.model}
            spoke.append(now.id)
            order.append(now.id)
        assert sorted(spoke) == ["a", "b", "c"]
    assert loads == 6  # one in a round, where the order of the list would take two
    assert all(x != y for x, y in zip(order, order[1:], strict=False))
    assert simulate(seats, 6, chip, {"a"}, False) == 6
    assert simulate(seats, 6, chip, {"a"}, True) == 1


def test_two_that_do_not_fit_together_are_never_loaded_together(room):
    room.ollama.say = talker()
    plan = room.table.plan([BIG, HUGE], 2, 30)
    assert any("do not fit" in line and "about 4 loads" in line for line in plan["lines"])
    room.start([BIG, HUGE])
    most = 0
    while room.table.status()["active"]:
        most = max(most, len(room.ollama.loaded))
        time.sleep(0.005)
    assert most == 1
    done = room.table.status()
    assert done["state"] == "done" and done["count"] == 4 and done["summary"]["open"] == ["Who works then?"]


def test_the_models_of_the_talk_stay_and_a_strange_idle_one_goes_once(room):
    room.ollama.models["guest:9b"] = {"size": 14 * GB, "capabilities": ["completion"]}
    room.total, room.ollama.say = 52, talker()
    room.ollama.models["huge:60b"]["size"] = 14 * GB
    room.ollama.loaded += ["guest:9b", "big:30b"]
    plan = room.table.plan([BIG, HUGE], 2, 30)
    assert any(line.startswith("guest:9b leaves") for line in plan["lines"])
    room.start([BIG, HUGE])
    assert room.over()["state"] == "done"
    assert [line for line in room.ollama.log if "ask" not in line] == ["unload guest:9b", "load huge:60b"]


def test_the_users_chat_goes_before_the_table(room):
    room.ollama.loaded.append("small:4b")
    talk, mine = Talk(""), Talk("")
    order = []
    import threading

    def take(who, t, first):
        with room.chip.turn("small:4b", who, t, first=first):
            order.append(who)

    with room.chip.turn("small:4b", "first", Talk("")):
        table = threading.Thread(target=take, args=("table", talk, False))
        table.start()
        until(lambda: talk.doing)
        chat = threading.Thread(target=take, args=("chat", mine, True))
        chat.start()
        until(lambda: mine.doing)
        assert "first has the turn on This PC" in mine.doing
    table.join(5)
    chat.join(5)
    assert order == ["chat", "table"]


# The table -----------------------------------------------------------------------------------------------


def test_a_talk_of_local_models_and_claude(room):
    room.roles.write(SMALL, {"name": "Nova", "character": "You count.", "good_at": "numbers"})
    room.ollama.say = talker()
    counter = iter("zebra yellow xylophone".split())
    room.cloud = lambda call: Reply(f"Only {next(counter)} matters.", cost=0.01)
    plan = room.table.plan([SMALL, CLAUDE.id], 2, 30)
    assert plan["can"] and "Nova sums it up" in plan["lines"][0]
    assert any("$0.20" in line for line in plan["lines"])
    room.start([SMALL, CLAUDE.id])
    done = room.over()
    assert [e["label"] for e in done["entries"]].count("Nova") == 2 and done["count"] == 4
    assert done["cost_usd"] == 0.02 and done["summary"]["result"] == ["Open it."]
    said = room.asked[-1].material
    assert said["topic"] == "Should the shop open on Sunday?" and room.asked[-1].budget == 0.10
    assert "You count." in room.ollama.asked[0]["messages"][0]["content"]
    assert room.council.sessions


def test_nothing_starts_that_differs_from_what_was_read(room):
    plan = room.table.plan([SMALL, CLAUDE.id], 2, 30)
    with pytest.raises(Refused, match="has changed"):
        room.table.start([SMALL, CLAUDE.id], "Sunday?", 8, 30, None, plan["key"])
    assert room.ollama.log == [] and room.asked == []


def test_the_user_throws_in_words_calls_pauses_and_goes_on(room):
    room.ollama.say, room.ollama.pause = talker(), 0.005
    room.ollama.loaded += ["small:4b", "big:30b"]
    room.start([SMALL, BIG], rounds=4)
    room.table.pause()
    until(lambda: not room.table.status()["speaking"])
    count = room.table.status()["count"]
    room.table.say("We have no staff on Sunday.")
    last = next((e["who"] for e in reversed(room.table.status()["entries"]) if e["who"] != "user"), SMALL)
    room.table.call(last)
    time.sleep(0.1)
    assert room.table.status()["count"] == count + 1
    room.table.go()
    until(lambda: room.table.status()["count"] > count + 1)
    asked = room.ollama.asked[-1]["messages"][1]["content"] if count else None
    entry = room.table.status()["entries"][count + 1]
    assert entry["who"] == last
    assert asked is None or "The user: We have no staff on Sunday." in asked
    room.table.end(False)
    assert room.over()["state"] == "stopped"


def test_when_the_time_is_over_nobody_speaks_until_the_user_allows_it(room, monkeypatch):
    room.ollama.say = talker()
    room.ollama.loaded += ["small:4b", "big:30b"]
    room.ollama.pause = 0.01
    room.start([SMALL, BIG], rounds=12)
    assert room.table.status()["left"] > 1700 and not room.table.status()["soon"]
    room.table._now.limit = room.table._now.used() + 200
    assert room.table.status()["soon"]
    until(lambda: room.table.status()["count"] > 0)
    room.table._now.limit = room.table._now.used()
    until(lambda: room.table.status()["state"] == "asks")
    asked = len(room.ollama.asked)
    time.sleep(0.2)
    assert len(room.ollama.asked) == asked
    now = room.table.more(60)
    assert now["state"] == "talking" and 3500 < now["left"] <= 3600
    until(lambda: len(room.ollama.asked) > asked)
    with pytest.raises(Refused, match="still time"):
        room.table.more(60)
    room.table.end(False)
    room.over()


def test_the_time_ends_a_turn_that_is_going_on(room):
    room.ollama.say, room.ollama.pause = lambda body: "word " * 5000, 0.01
    room.ollama.loaded += ["small:4b", "big:30b"]
    started = table_module.LENGTHS
    room.start([SMALL, BIG])
    until(lambda: room.table.status()["partial"])
    room.table._cut(room.table._now)
    room.table._now.limit = 0
    until(lambda: room.table.status()["state"] == "asks")
    assert room.table.status()["count"] == 0 and room.table._now.spoke == [] and started
    room.table.end(False)
    room.over()


def test_repeats_and_passes_stay_out_and_end_the_talk(room):
    line = "Opening on Sunday brings more customers because nearby shops remain closed the entire weekend."
    room.ollama.loaded += ["small:4b", "big:30b"]
    room.ollama.say = lambda body: (
        json.dumps({"result": ["x"], "differ": [], "open": []})
        if "format" in body
        else line
        if body["model"] == "small:4b"
        else "PASS"
    )
    room.start([SMALL, BIG], rounds=8)
    done = room.over()
    assert "Nobody had anything new" in done["note"]
    assert [bool(e.get("repeats") or e.get("passed")) for e in done["entries"]] == [False, True, True]
    assert "Your last try said again" in room.ollama.asked[-1]["messages"][1]["content"]


def test_somebody_elses_model_that_came_meanwhile_goes_only_with_the_user(room):
    room.ollama.say = talker()
    room.ollama.models["guest:9b"] = {"size": 30 * GB, "capabilities": ["completion"]}
    plan = room.table.plan([BIG, CLAUDE.id], 2, 30)
    room.ollama.loaded.append("guest:9b")
    with pytest.raises(Refused, match="has changed"):
        room.table.start([BIG, CLAUDE.id], "Sunday?", 2, 30, None, plan["key"])
    assert room.ollama.log == []
    room.ollama.loaded.clear()
    room.table.start([BIG, CLAUDE.id], "Sunday?", 2, 30, None, plan["key"])
    room.ollama.loaded.append("guest:9b") if "big:30b" not in room.ollama.loaded else None
    seen = until(lambda: (t := room.table.status()) and (t["state"] == "paused" or not t["active"]) and t)
    if seen["state"] == "paused":
        assert "guest:9b" in seen["note"] and "unload guest:9b" not in room.ollama.log
        room.table.go()
    assert room.over()["state"] == "done"


def test_one_that_fails_twice_leaves_and_the_talk_says_so(room):
    room.ollama.loaded.append("small:4b")
    room.ollama.say = talker()

    def broken(call):
        raise NoAnswer("It has no plan left.")

    room.cloud = broken
    room.start([SMALL, CLAUDE.id], rounds=4)
    done = room.over()
    claude = next(s for s in done["seats"] if s["kind"] == "cloud")
    assert not claude["here"] and claude["note"] == "It has no plan left." and "Fewer than two" in done["note"]


def test_a_talk_is_kept_and_one_that_was_cut_off_says_so(room):
    room.ollama.say, room.ollama.pause = talker(), 0.02
    room.ollama.loaded += ["small:4b", "big:30b"]
    id = room.start([SMALL, BIG], rounds=12)["id"]
    until(lambda: room.table.status()["count"])
    kept = room.home / "locals" / "tables"
    [file] = kept.glob("*.json")
    as_it_was = file.read_text("utf-8")
    room.table.close()
    room.over()
    file.write_text(as_it_was, "utf-8")
    room.build()
    assert room.table.past()[0]["id"] == id
    old = room.table.read(id)
    assert old["note"] == TALK_CLOSED and not old["active"] and old["entries"]
    with pytest.raises(Refused):
        room.table.read("../roles")


def test_more_rounds_after_the_end_and_never_more_than_an_hour_at_once(room):
    room.ollama.loaded += ["small:4b", "big:30b"]
    room.ollama.say = talker()
    room.start([SMALL, BIG])
    room.over()
    with pytest.raises(Refused):
        room.table.more(90, 2)
    room.table.more(60, 2)
    assert room.over()["count"] == 8


# Words ---------------------------------------------------------------------------------------------------


def test_a_voice_speaks_only_for_itself():
    text = "**Nova:** Close on Sunday. It costs more than it brings.\n\nRex: I agree with Nova."
    assert spoken(text, "Nova", ["Rex"]) == "Close on Sunday. It costs more than it brings."
    assert spoken("One is done. The next is cut of", "Nova", [], cut=True) == "One is done."
    assert is_pass("PASS.") and is_pass("PASS, nothing new.") and not is_pass("Pass the costs on to the customers.")


def test_what_was_said_before_is_noticed_and_other_words_are_not():
    first = "Sunday opening loses money because staff wages double while customer numbers stay flat."
    entries = [{"who": SMALL, "label": "Nova", "shared": first}]
    again = "Because staff wages double on Sunday, opening loses money while customer numbers stay flat."
    other = "Try four trial Sundays in December and compare the takings with ordinary Mondays."
    assert says_again(again, entries) == "Nova" and says_again(other, entries) == ""
    assert "Nova: Sunday opening" in turn_words("Sunday?", entries, "Rex", "Go.", 5000)


def test_the_routes_check_what_they_get(room):
    all = routes(room.chips, room.roles, room.chats, room.table)
    models = all["/api/locals/view"]({})["computers"][0]["models"]
    assert [m["model"] for m in models] == ["small:4b", "big:30b", "huge:60b"]
    assert all["/api/locals/look"]({"model": SMALL})["before"]["gb"] == 3
    for path, body in (
        ("/api/locals/say", {"chat": "x", "text": "a", "files": [{"name": "a"}]}),
        ("/api/locals/say", {"chat": "x", "text": "a", "load": {"model": "a"}}),
        ("/api/locals/view", {"more": 1}),
        ("/api/table/plan", {"ids": "a", "rounds": 2, "minutes": 30}),
        ("/api/locals/look", {"model": "claude:sonnet"}),
        ("/api/table/more", {"minutes": 60}),
    ):
        with pytest.raises(Rejected):
            all[path](body)
