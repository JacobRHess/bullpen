"""What new helpers hear of earlier ones, and that nobody does the same thing twice."""

import json

import pytest
from test_beside import sent
from test_crew import Office, claude, result, topic, until  # noqa: F401

from bullpen.crew import crew as module
from bullpen.crew.bench import Benches
from bullpen.crew.known import DISMISSED, GIVEN, MOST_TOLD, OPEN, ROOM, Known, Past, alike, told
from bullpen.crew.shelf import Shelf

TWICE = ("The discount is taken off twice", "total() subtracts it and the view subtracts it again. Drop the second.")
AGAIN = ("Discount gets subtracted two times", "The view subtracts the discount that total() already subtracts.")
EMPTY = ("An empty cart crashes the receipt", "max() of no prices raises ValueError. Return early for no items.")


def finding(words, file="total.py", line=1, job=None):
    return {"title": words[0], "file": file, "line": line, "detail": words[1], "job": job}


def answer(*findings):
    return result({"say": "Looked.", "findings": list(findings)})


def past(words, state=OPEN, file="total.py", line=1, n=0):
    return Past(("crew:x", n), words[0], file, line, words[1], state)


@pytest.fixture
def shop(tmp_path):
    folder = tmp_path / "shop"
    folder.mkdir()
    for name in ("total.py", "receipt.py"):
        (folder / name).write_text("x = 1\n" * 90)
    return folder


@pytest.fixture
def office(tmp_path, shop, monkeypatch):
    monkeypatch.setattr(module, "WATCH_SECONDS", 0.05)
    made = Office(tmp_path, topic("shop"))
    made.shelf = Shelf(tmp_path)
    made.crew.keep = lambda r: made.shelf.put(r | {"helped": made.crew.attached().get(r["id"]), "helped_name": "A"})
    yield made
    made.crew.close()


def beside(office, shop, *agents):
    ids = sent(office, agents or ["claude:a"], folder=shop, look=lambda: {"state": "working"})["released"]
    return ids, office.started[-len(ids) :]


def found(office, id):
    until(lambda: office.report(id)["say"])
    until(lambda: any(r["id"] == id for r in office.shelf.list()))
    return office.report(id)["findings"]


def called_back(office):
    office.crew.recall()
    until(lambda: all(r["state"] != "working" for r in office.shelf.list()))


def known(started):
    return json.loads(started.prompt)["known"]


def test_the_same_in_other_words_is_seen_and_something_else_is_not():
    assert alike(past(TWICE), past(AGAIN))
    assert not alike(past(TWICE), past(EMPTY))
    assert not alike(
        past(("add_item has no test", "Nothing checks that a price below zero is refused.")),
        past(("remove_item has no test", "It is unproven what happens for an unknown name."), line=40),
    )


def test_titles_of_one_pattern_about_two_things_are_not_the_same():
    detail = "No test covers it, so a price below zero could pass unseen. Add one that expects ValueError."
    assert not alike(past(("add_item() has no test", detail)), past(("remove_item() has no test", detail)))
    one = past(("The price check has no test", "Nothing checks that a price below zero is refused."))
    assert not alike(
        one, past(("The name check has no test", "It is unproven what an unknown customer gives."), line=40)
    )


def test_a_new_helper_hears_what_was_found_and_what_became_of_it(office, shop):
    [first], [one] = beside(office, shop)
    one.say(answer(finding(TWICE), finding(EMPTY, "receipt.py")))
    found(office, first)
    called_back(office)
    office.shelf.hand_over("claude:a", [[first, 0]])
    _, [two] = beside(office, shop)
    assert known(two) == {
        "given to its agent": [f"{TWICE[0]} (total.py:1)"],
        "waiting for the user": [f"{EMPTY[0]} (receipt.py:1)"],
    }
    called_back(office)
    office.shelf.dismiss(first)
    _, [three] = beside(office, shop, "claude:b")
    assert known(three) == {
        "dismissed by the user": [f"{EMPTY[0]} (receipt.py:1)"],
        "given to its agent": [f"{TWICE[0]} (total.py:1)"],
    }


def test_what_the_user_dismissed_is_left_out_also_in_other_words(office, shop):
    [first], [one] = beside(office, shop)
    one.say(answer(finding(TWICE)))
    found(office, first)
    called_back(office)
    office.shelf.dismiss(first)
    [second], [two] = beside(office, shop, "claude:b")
    two.say(answer(finding(AGAIN), finding(EMPTY, "receipt.py")))
    assert [f["title"] for f in found(office, second)] == [EMPTY[0]]
    assert f"reported it before: {AGAIN[0]} (for A)." in office.report(second)["say"]


def test_what_an_agent_that_left_never_got_can_be_found_again(office, shop):
    [first], [one] = beside(office, shop)
    one.say(answer(finding(TWICE)))
    found(office, first)
    office.crew.recall()
    [second], [two] = beside(office, shop, "claude:new")
    assert known(two) is None
    two.say(answer(finding(AGAIN)))
    assert len(found(office, second)) == 1


def test_two_at_once_never_do_the_same_job(tmp_path, office, shop):
    from test_bench import git

    git(shop, "init", "-q", "-b", "main")
    git(shop, "add", "-A")
    git(shop, "commit", "-qm", "Start")
    office.crew.benches = Benches(tmp_path)
    ids, (one, two) = beside(office, shop, "claude:a", "claude:b")
    one.say(answer(finding(TWICE, job="Drop the second")))
    until(lambda: len(office.started) == 3)
    two.say(answer(finding(AGAIN, job="Subtract it once"), finding(EMPTY, "receipt.py", job="Return early")))
    until(lambda: len(office.started) == 4)
    assert json.loads(office.started[3].prompt)["job"] == "Return early"
    assert json.loads(office.started[3].prompt)["others"] == [f"{TWICE[0]} (total.py:1)"]
    assert [f["title"] for f in office.report(ids[1])["findings"]] == [EMPTY[0]]

    (office.started[2].folder / "total.py").write_text("x = 2\n")
    office.started[2].say(result({"title": "Once", "say": "Done."}))
    until(lambda: any(f.get("work") for r in office.shelf.list() for f in r["findings"]))
    office.crew.recall()
    [third], [new] = beside(office, shop, "claude:new")
    new.say(answer(finding(AGAIN, job="Subtract it once")))
    [f] = found(office, third)
    assert f["work"]["files"] == ["total.py"] and "changed this earlier" in f["detail"]
    assert len(office.started) == 5, "the change that is there is offered instead of a second one"


def test_a_finding_that_a_colleague_found_wrong_does_not_come_back(tmp_path, shop):
    shelf = Shelf(tmp_path)
    base = {"project": "shop", "place": "shop", "folder": str(shop), "state": "done", "ended": None, "say": "Hm."}
    from time import time

    base |= {"name": "Looking", "started": int(time() * 1000), "error": None, "task": None}
    shelf.put(base | {"id": "crew:1", "findings": [finding(TWICE) | {"exists": True}]})
    shelf.put(base | {"id": "crew:2", "findings": [], "sources": [["crew:1", 0]]})
    crew = Office(tmp_path, topic("shop"))
    crew.crew.release(1)
    assert list(known(crew.started[0])) == ["a colleague checked it and nothing had to change"]
    crew.crew.close()


def test_a_task_of_the_user_is_answered_whatever_was_said_before(office, shop):
    [first], [one] = beside(office, shop)
    one.say(answer(finding(TWICE)))
    found(office, first)
    id, started = office.one(task="Is the discount right?", project="shop")
    assert known(started) is None
    started.say(answer(finding(TWICE)))
    assert len(office.ended(id)["findings"]) == 1


def test_what_stood_in_a_chat_is_told_to_nobody_else(office, shop):
    [first], [one] = beside(office, shop)
    sent_far = sent(office, ["far:x:claude:a"], place="X", look=lambda: {"state": "working"})["released"]
    office.started[-1].say(answer(finding(("The customer is called Miller", "It says so."), "its chat")))
    found(office, sent_far[0])
    office.crew.recall()
    sent(office, ["far:x:claude:b"], place="X", look=lambda: {"state": "working"})
    assert known(office.started[-1]) is None
    sent(office, ["far:x:claude:a"], place="X", look=lambda: {"state": "working"})
    assert known(office.started[-1]) == {"waiting for the user": ["The customer is called Miller (its chat:1)"]}


def test_the_list_is_short_redacted_and_begins_with_what_was_not_wanted():
    names = [f"{a}{b}" for a in "bcdfghjklm" for b in ("oat", "ill", "umper", "arrow", "elt", "ound")]
    many = [past((name * 3, f"{name} here"), file=f"{name}.py", n=n) for n, name in enumerate(names)]
    many += [past(("Key sk-ant-api03-" + "a1B2" * 12, "It leaks."), DISMISSED, "keys.py")]
    lists = told(many)
    assert list(lists)[0] == "dismissed by the user" and "a1B2" not in json.dumps(lists)
    assert sum(map(len, lists.values())) == MOST_TOLD
    long = [past((" ".join([p.title] * 9), p.detail), file=p.file) for p in many[:-1]]
    assert len(json.dumps(told(long))) < ROOM + 100
    assert told([]) is None


def test_a_report_that_cannot_be_read_is_only_missing(tmp_path, office, shop):
    [first], [one] = beside(office, shop)
    one.say(answer(finding(TWICE)))
    found(office, first)
    (office.shelf.folder / "2999-01-01 000000 x.json").write_text("{")
    (office.shelf.folder / "2001-01-01 000000 old.json").write_text("{")
    assert list(Known(tmp_path).read(shop, "shop")) == [first]
    assert Known(tmp_path).read(tmp_path, "harbor") == {}
    assert GIVEN not in json.dumps(known(one))
