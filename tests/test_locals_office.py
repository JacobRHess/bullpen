"""The table talk and the chats through the whole server with invented staff."""

import json
import time
import urllib.error

import pytest
from fake_ollama import FakeOllama
from talk_site import DOCS, SHOP
from test_sending import post
from test_talk import ask, site  # noqa: F401

from bullpen import council_members
from bullpen.manager import meeting
from bullpen.manager.meeting import RULE


@pytest.fixture
def models(site, monkeypatch):  # noqa: F811
    fake = FakeOllama({"small:4b": 3})
    fake.loaded.append("small:4b")
    fake.say = lambda body: (
        json.dumps({"result": ["Close it."], "differ": [], "open": ["When?"]})
        if "format" in body
        else "Sunday costs more wages than any baker earns back before noon."
    )
    monkeypatch.setattr(council_members, "OLLAMA", fake.address)
    monkeypatch.setattr(meeting, "POLL_SECONDS", 0.02)
    site.office.council.find = lambda: ([], {})
    site.office.council.look()
    site.workers.append(
        {"id": "ollama:small:4b", "kind": "ollama", "name": "small:4b", "state": "open", "activity": None}
        | {"since": 1, "detail": {}}
    )
    yield fake
    site.office.table.close()
    fake.close()


def until(what, seconds=15):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if found := what():
            return found
        time.sleep(0.03)
    raise AssertionError("it did not come")


def test_an_agent_in_its_window_takes_part_with_words_only(site, models):  # noqa: F811
    site.think = 0.1
    ids = ["ollama:small:4b", SHOP]
    plan = ask(site, "table/plan", ids=ids, rounds=2, minutes=30)
    assert plan["can"] and any("told only to answer" in line for line in plan["lines"])
    assert site.service.sent == []
    ask(
        site,
        "table/start",
        ids=ids,
        topic="Open on Sunday?",
        rounds=2,
        minutes=30,
        chair=plan["chair"],
        key=plan["key"],
    )
    assert site.office.meets(SHOP)
    done = until(lambda: (t := ask(site, "table/status")["table"]) and not t["active"] and t)
    assert not site.office.meets(SHOP)
    sent = [text for id, text in site.service.sent if id == SHOP]
    assert sent and all(RULE in text and "\n" not in text for text in sent)
    assert any('Voice small said: "Sunday costs more wages' in text for text in sent)
    assert {e["who"] for e in done["entries"]} == set(ids)
    assert done["summary"]["open"] == ["When?"]


def test_one_at_work_is_left_alone(site, models):  # noqa: F811
    plan = ask(site, "table/plan", ids=["ollama:small:4b", DOCS], rounds=2, minutes=30)
    assert not plan["can"] and "working" in plan["left"][0]["why"]


def test_the_office_shows_the_role_at_the_desk_and_the_talk(site, models):  # noqa: F811
    role = {"name": "Nova", "character": "You count.", "good_at": "numbers"}
    ask(site, "locals/role", model="ollama:small:4b", **role)
    seen = json.loads(site.office.state())
    desk = next(w for w in seen["workers"] if w["id"] == "ollama:small:4b")
    assert desk["detail"]["role"] == "Nova, good at numbers" and desk["nick"] == "Nova" and seen["table"] is None


@pytest.mark.parametrize("route", ["locals/view", "locals/say", "table/start", "table/more", "table/status"])
def test_nothing_goes_without_the_token(site, models, route):  # noqa: F811
    with pytest.raises(urllib.error.HTTPError) as e:
        post(site.address, f"/api/{route}", {}, "wrong")
    assert e.value.code == 403 and models.log == []
