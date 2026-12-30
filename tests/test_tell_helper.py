"""What the user says to a released helper while it is out."""

import json
import sys

import pytest
from test_crew import Office, result, topic, until

from bullpen.crew import crew as module
from bullpen.crew.beside import Target
from bullpen.crew.crew import BUDGET_USD, HANDING_IN, MISSED, NO_ANSWER, SPENT, THROUGH, Process
from bullpen.manager.manager import Refused

DOING = {"state": "working", "last_said": "x"}


def heard(text):
    return {"type": "user", "isReplay": True, "message": {"content": json.dumps({"user_says": text})}}


def answer(say, cost=0.1):
    return result({"say": say, "findings": []}) | {"total_cost_usd": cost}


@pytest.fixture
def told(monkeypatch):
    """What each Fake was told, and whether it still listens."""
    lines = []

    def tell(self, text):
        if getattr(self, "deaf", False):
            return False
        lines.append((self, json.loads(text)))
        return True

    monkeypatch.setattr("test_crew.Fake.tell", tell, raising=False)
    monkeypatch.setattr(module, "WATCH_SECONDS", 0.02)
    return lines


def beside(tmp_path, **more):
    target = Target("claude:s1:1", "Ann", "This PC", True, None, lambda: DOING)
    return Office(tmp_path, topic("shop"), targets=lambda: [target], rounds=6, **more)


def last(office, id):
    return office.crew.messages(id)[-1]


def test_one_at_work_reads_it_at_its_next_step_and_answers(tmp_path, told):
    office = Office(tmp_path, topic("shop"))
    id, fake = office.one(task="Look at the till", project="shop")
    fake.say({"type": "system", "subtype": "init", "model": "m"})
    office.crew.tell(id, "Look at the login instead")
    assert told == [(fake, {"user_says": "Look at the login instead"})]
    assert (last(office, id)["result"], last(office, id)["message"]) == ("queued", module.READS_IT)
    fake.say(heard("Look at the login instead"))
    until(lambda: last(office, id)["result"] == "sent")
    assert last(office, id)["replyDone"] is False
    fake.say(answer("The login has no limit."))
    assert office.ended(id)["say"] == "The login has no limit."
    assert (last(office, id)["reply"], last(office, id)["replyDone"]) == ("The login has no limit.", True)
    assert [s["text"] for s in office.crew.brain(id)["steps"] if s["kind"] == "told"] == ["Look at the login instead"]


def test_words_that_come_while_it_reports_get_a_turn_of_their_own_and_are_paid_once(tmp_path, told):
    office = Office(tmp_path, topic("shop"))
    id, fake = office.one(task="Look at the till", project="shop")
    office.crew.tell(id, "And the tax?")
    fake.say(answer("The till is fine.", 0.10))
    until(lambda: office.report(id)["say"])
    assert office.report(id)["state"] == "working" and last(office, id)["reply"] is None
    fake.say(heard("And the tax?"), answer("The tax is rounded twice.", 0.13))
    report = office.ended(id)
    assert "rounded twice" in last(office, id)["reply"] and report["cost_usd"] == 0.13


def test_one_that_watches_looks_again_at_once_with_the_words_and_with_what_is_left(tmp_path, told, monkeypatch):
    monkeypatch.setattr(module, "APART_SECONDS", 900)
    office = beside(tmp_path)
    id, first = office.one()
    first.say(answer("Nothing yet.", 0.2))
    until(lambda: office.crew.workers()[0].get("watching"))
    first.deaf = True
    office.crew.tell(id, "Look at the @login")
    until(lambda: len(office.started) == 2)
    second = office.started[1]
    assert json.loads(second.prompt)["user_says"] == ["Look at the @login"] and "@" not in second.prompt
    assert second.command[second.command.index("--max-budget-usd") + 1] == f"{BUDGET_USD - 0.2:.2f}"
    assert last(office, id)["result"] == "queued", "nothing is said to be read before it was"
    second.say({"type": "system", "subtype": "init", "model": "m"})
    until(lambda: last(office, id)["result"] == "sent")
    second.say(answer("The login is open.", 0.1))
    until(lambda: last(office, id)["replyDone"])
    assert last(office, id)["reply"] == "The login is open."
    assert office.report(id)["cost_usd"] == pytest.approx(0.3)
    office.crew.close()


def test_one_that_has_used_its_share_says_so(tmp_path, told):
    office = beside(tmp_path)
    office.crew.rounds = 99
    id, fake = office.one()
    with office.crew.lock:
        helper = office.crew.helpers[id]
        helper.cost, helper.round_over = 0.45, True
        assert office.crew._deaf(helper) == SPENT
        helper.job = object()
        assert office.crew._deaf(helper) == HANDING_IN
        helper.job, helper.round_over = None, False
    fake.stop()
    office.ended(id)
    with pytest.raises(Refused, match="hears nothing any more"):
        office.crew.tell(id, "Hello")
    assert office.crew.deaf("crew:unknown") == THROUGH


def test_what_it_never_read_is_not_said_to_have_arrived(tmp_path, told):
    office = Office(tmp_path, topic("shop"))
    id, fake = office.one(task="Look at the till", project="shop")
    office.crew.tell(id, "First")
    fake.say(heard("First"))
    until(lambda: last(office, id)["result"] == "sent")
    office.crew.tell(id, "Second")
    office.crew.recall(id)
    first, second = office.crew.messages(id)
    assert (first["result"], first["message"], first["replyDone"]) == ("sent", NO_ANSWER, True)
    assert (second["result"], second["message"], second["replyDone"]) == ("skipped", MISSED, True)


ECHO = """
import sys, json
for line in sys.stdin:
    print(json.dumps({"got": json.loads(line)["message"]["content"]}), flush=True)
print(json.dumps({"over": True}), flush=True)
"""


def test_a_real_program_gets_the_prompt_and_later_words_and_ends_when_no_more_come(tmp_path):
    prompt = "é" * 100_000
    process = Process([sys.executable, "-X", "utf8", "-c", ECHO, "--input-format"], prompt, tmp_path)
    lines = process.lines()
    assert json.loads(next(lines))["got"] == prompt
    assert process.tell("later")
    assert json.loads(next(lines))["got"] == "later"
    process.hush()
    assert json.loads(next(lines))["over"] and not process.tell("too late")
    assert process.close() == ""
