"""The chat with one worker, through the whole server with invented staff."""

import json
import re
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
import talk_site
from talk_site import (
    ANSWER,
    CHUDLING,
    COMFY,
    DESKTOP,
    DOCS,
    IDLE_OLLAMA,
    ODA,
    PORT,
    SHOP,
    STUCK,
)
from test_sending import post

from bullpen import server
from bullpen.answer import console
from bullpen.crew import everyone
from bullpen.crew.bench import Benches
from bullpen.crew.talk import as_notes
from bullpen.manager.broadcast import ASKING, CANCELLED, MAX_CLAUDE_TEXT


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.delenv(console.ALLOWLIST, raising=False)
    monkeypatch.setattr(everyone, "ROUND_SECONDS", 0.02)
    monkeypatch.setattr(everyone, "POLL_SECONDS", 0.01)
    monkeypatch.setattr(everyone, "LOOK_ANYWAY_SECONDS", 0)
    made = talk_site.Site(tmp_path, monkeypatch.setattr)
    made.address, key = made.api.new_link().split("/#key=")
    made.token = post(made.address, "/api/answer/open", {"key": key})["token"]
    yield made
    made.close()


def ask(site, route, **body):
    return post(site.address, f"/api/{route}", body, site.token)


def refusal(site, route, body, token, **headers):
    with pytest.raises(urllib.error.HTTPError) as e:
        post(site.address, f"/api/{route}", body, token, **headers)
    return e.value.code, json.load(e.value)


def until(site, id, check):
    deadline = time.monotonic() + 8
    # A look that another one overlaps gets the picture before it, so a message can show up one look late.
    while not (seen := ask(site, "talk/chat", worker=id)["messages"]) or not check(seen[-1]):
        assert time.monotonic() < deadline, seen
        time.sleep(0.02)
    return seen[-1]


def test_a_message_goes_to_exactly_that_one_and_its_answer_comes_back(site):
    said = ask(site, "talk/say", worker=SHOP, text="  What is left? ", load=False)
    assert [m["text"] for m in said["messages"]] == ["What is left?"] and said["again"] is False
    arrived = until(site, SHOP, lambda m: m["result"] == "sent")
    assert site.service.sent == [(SHOP, "What is left?")] and arrived["reply"] is None and not arrived["replyDone"]
    site.answer(SHOP)
    assert until(site, SHOP, lambda m: m["replyDone"])["reply"] == ANSWER
    assert ask(site, "talk/chat", worker=DOCS)["messages"] == [], "nobody else has it in their chat"


def test_the_same_words_twice_within_seconds_go_once(site):
    ask(site, "talk/say", worker=SHOP, text="Go on")
    until(site, SHOP, lambda m: m["result"] == "sent")
    again = ask(site, "talk/say", worker=SHOP, text="Go on")
    assert again["again"] and len(again["messages"]) == 1 and len(site.service.sent) == 1


def test_a_busy_agent_gets_it_when_its_turn_ends(site):
    assert "waits here until its turn ends" in ask(site, "talk/look", worker=DOCS)["hint"]
    ask(site, "talk/say", worker=DOCS, text="Then the tables")
    waiting = until(site, DOCS, lambda m: m["result"] == "waiting")
    assert waiting["cancel"] and waiting["until"] and site.service.sent == []
    site.free(DOCS)
    assert until(site, DOCS, lambda m: m["result"] == "sent")["cancel"] is None
    assert site.service.sent == [(DOCS, "Then the tables")]


def test_a_waiting_message_can_be_cancelled(site):
    ask(site, "talk/say", worker=DOCS, text="Then the tables")
    waiting = until(site, DOCS, lambda m: m["result"] == "waiting")
    assert ask(site, "waiting/cancel", id=waiting["cancel"])["cancelled"] == 1
    site.free(DOCS)
    time.sleep(0.2)
    last = until(site, DOCS, lambda m: m["replyDone"])
    assert (last["result"], last["message"]) == ("skipped", CANCELLED) and site.service.sent == []


def test_a_permission_prompt_is_never_answered_by_a_message(site):
    assert "Answer that first" in ask(site, "talk/look", worker=STUCK)["hint"]
    ask(site, "talk/say", worker=STUCK, text="yes, go ahead")
    last = until(site, STUCK, lambda m: m["replyDone"])
    assert (last["result"], last["message"]) == ("skipped", ASKING) and site.service.sent == []


def test_a_chudling_is_told_through_its_lead(site):
    seen = ask(site, "talk/look", worker=CHUDLING)
    assert (seen["way"], seen["lead"]) == ("chat", "Rebuild the checkout page")
    ask(site, "talk/say", worker=CHUDLING, text="Look at the last card first")
    assert until(site, CHUDLING, lambda m: m["result"] == "sent")["lead"] == "Rebuild the checkout page"
    [(id, text)] = site.service.sent
    assert id == SHOP and '"Check the card errors"' in text and text.endswith(": Look at the last card first")
    site.answer(SHOP, "I passed it on.")
    assert until(site, CHUDLING, lambda m: m["replyDone"])["reply"] == "I passed it on."


@pytest.mark.parametrize("id", [COMFY, DESKTOP])
def test_who_cannot_be_reached_says_so(site, id):
    seen = ask(site, "talk/look", worker=id)
    assert seen["way"] == "none" and seen["why"] and seen["costs"] == ""
    ask(site, "talk/say", worker=id, text="Hello")
    assert until(site, id, lambda m: m["replyDone"])["result"] == "skipped"
    assert site.service.sent == [] and site.cli.posted == [] and site.ollama.asked == []


def test_somebody_unknown_gets_nothing(site):
    assert ask(site, "talk/look", worker="claude:gone:99")["way"] == "none"
    ask(site, "talk/say", worker="claude:gone:99", text="Hello")
    assert until(site, "claude:gone:99", lambda m: m["replyDone"])["result"] == "skipped"


def test_codex_and_opencode(site):
    ask(site, "talk/say", worker=PORT, text="Hi Codex")
    until(site, PORT, lambda m: m["result"] == "sent")
    ask(site, "talk/say", worker=ODA, text="Hi OpenCode")
    until(site, ODA, lambda m: m["result"] == "queued")
    assert site.service.sent == [(PORT, "Hi Codex")] and [p["text"] for p in site.cli.posted] == ["Hi OpenCode"]


def test_opencode_without_its_service_is_no_chat(site):
    site.cli.status = "no server\n"
    seen = ask(site, "talk/look", worker=ODA)
    assert seen["way"] == "none" and "background service" in seen["why"]


def test_an_idle_ollama_answers_once_a_model_was_picked_and_may_be_loaded(site):
    assert ask(site, "talk/look", worker=IDLE_OLLAMA)["models"] == ["tiny:1b", "big:8b"]
    seen = ask(site, "talk/look", worker="ollama:tiny:1b")
    assert seen["way"] == "chat" and seen["load"] == {"model": "tiny:1b", "gb": 2.0}
    ask(site, "talk/say", worker="ollama:tiny:1b", text="Hello", load=False)
    assert until(site, "ollama:tiny:1b", lambda m: m["replyDone"])["result"] == "skipped"
    assert site.ollama.asked == [], "nothing is loaded without a press of its button"
    ask(site, "talk/say", worker="ollama:tiny:1b", text="Hello", load=True)
    assert until(site, "ollama:tiny:1b", lambda m: m["replyDone"])["reply"] == "Hello, I am small."


def test_a_released_helper_hears_the_user_until_it_is_through_and_then_another_one_can_go(site):
    [first] = ask(site, "crew/release", count=1, project="shop", task="Look for a missing test")["released"]
    seen = ask(site, "talk/look", worker=first)
    assert (seen["way"], seen["helper"]) == ("chat", {"project": "shop"}) and "about $0.75" in seen["costs"]
    said = ask(site, "talk/say", worker=first, text="Look harder", once="a")
    assert ask(site, "talk/say", worker=first, text="Look harder", once="a")["again"]
    assert [m["result"] for m in said["messages"]] == ["queued"] and len(site.started[0].told) == 1
    assert ask(site, "talk/stop", worker=first)["say"] == "1 chudling called back."
    assert until(site, first, lambda m: m["replyDone"])["result"] == "skipped"
    seen = ask(site, "talk/look", worker=first)
    assert seen["way"] == "helper" and "hears nothing any more" in seen["hint"]
    code, answer = refusal(site, "talk/say", {"worker": first, "text": "Look harder still"}, site.token)
    assert code == 409 and "hears nothing any more" in answer["message"]
    assert len(site.started) == 1, "a message never releases anybody"


def test_too_long_or_untypeable_is_said_at_once(site):
    code, said = refusal(site, "talk/say", {"worker": SHOP, "text": "x" * (MAX_CLAUDE_TEXT + 1)}, site.token)
    assert code == 400 and "at most" in said["message"]
    assert ask(site, "talk/look", worker=SHOP)["most"] == MAX_CLAUDE_TEXT
    ask(site, "talk/say", worker=SHOP, text="/clear")
    assert until(site, SHOP, lambda m: m["replyDone"])["result"] == "skipped" and site.service.sent == []


def test_what_opencode_asks_here_is_shown_whole_and_only_a_press_answers_it(site):
    site.cli.asks = [{"id": "per_1", "action": "bash", "resources": ["rm x"], "metadata": {"command": "rm -r build"}}]
    [asked] = ask(site, "talk/look", worker=ODA)["asks"]
    assert asked == {"id": "per_1", "wants": "It wants to run this command", "detail": "rm -r build", "whole": True}
    assert not getattr(site.cli, "told", []), "looking answers nothing"
    ask(site, "talk/allow", worker=ODA, ask="per_1", yes=True)
    ask(site, "talk/allow", worker=ODA, ask="per_1", yes=False)
    assert [(n, json.loads(b)["decision"]) for n, b in site.cli.told] == [
        ("/permission/per_1/reply", "once"),
        ("/permission/per_1/reply", "reject"),
    ]
    site.cli.asks = [{"id": "per_2", "action": "bash", "resources": ["a\u202eb"]}]
    for id in ("per_1", "per_2"):
        assert refusal(site, "talk/allow", {"worker": ODA, "ask": id, "yes": True}, site.token)[0] == 409
    assert len(site.cli.told) == 2
    site.cli.asks = []
    site.set(ODA, "working")
    ask(site, "talk/stop", worker=ODA)
    assert site.cli.told[-1][0] == "/interrupt"


@pytest.mark.parametrize("route", ["talk/look", "talk/say", "talk/chat", "talk/open"])
def test_only_the_page_that_bullpen_opened_gets_in(site, route):
    body = {} if route == "talk/open" else {"worker": SHOP} | ({"text": "Hi"} if route == "talk/say" else {})
    for token, headers in ((None, {}), ("wrong", {}), (site.token, {"Origin": "http://evil.example"})):
        assert refusal(site, route, body, token, **headers)[0] == 403
    assert refusal(site, route, body | {"option": "1"}, site.token)[0] == 400
    assert site.service.sent == []


def test_load_has_to_be_a_real_yes(site):
    for load in ("true", 1, None):
        assert refusal(site, "talk/say", {"worker": SHOP, "text": "Hi", "load": load}, site.token)[0] == 400


def test_the_page_to_look_at_has_no_chat(site):
    look = server.Server(("127.0.0.1", 0), server.make_handler(site.office, site.api))
    talk_site.threading.Thread(target=look.serve_forever, daemon=True).start()
    try:
        with pytest.raises(urllib.error.HTTPError) as e:
            post(f"http://127.0.0.1:{look.server_port}", "/api/talk/say", {"worker": SHOP, "text": "Hi"}, site.token)
        assert e.value.code == 404 and site.service.sent == []
    finally:
        look.shutdown()
        look.server_close()


def test_an_old_message_stays_in_the_chat_after_post_has_forgotten_it(site, monkeypatch):
    ask(site, "talk/say", worker=SHOP, text="One")
    until(site, SHOP, lambda m: m["result"] == "sent")
    site.api.broadcast._sent.clear()
    last = until(site, SHOP, lambda m: m["replyDone"])
    assert (last["text"], last["result"]) == ("One", "sent") and "no longer follows" in last["message"]


def test_the_manager_hears_what_was_said_in_the_chat(site):
    ask(site, "talk/say", worker=SHOP, text="What is left?")
    until(site, SHOP, lambda m: m["result"] == "sent")
    site.answer(SHOP)
    until(site, SHOP, lambda m: m["replyDone"])
    assert ask(site, "manager/status")["replies"]


def test_a_repeat_after_a_lost_reply_is_sent_only_once(site, monkeypatch):
    monkeypatch.setattr(everyone, "REPEAT_SECONDS", 0)
    ask(site, "talk/say", worker=SHOP, text="Deploy it", once="n1")
    until(site, SHOP, lambda m: m["result"] == "sent")
    again = ask(site, "talk/say", worker=SHOP, text="Deploy it", once="n1")
    assert again["again"] and [m["once"] for m in again["messages"]] == ["n1"]
    assert site.service.sent == [(SHOP, "Deploy it")]
    for wrong in ("", 1, "x" * 5000):
        assert refusal(site, "talk/say", {"worker": SHOP, "text": "Hi", "once": wrong}, site.token)[0] == 400


def test_the_limit_for_a_chudling_leaves_room_for_the_words_to_its_lead(site):
    most = ask(site, "talk/look", worker=CHUDLING)["most"]
    assert 0 < most < MAX_CLAUDE_TEXT
    ask(site, "talk/say", worker=CHUDLING, text="x" * most)
    until(site, CHUDLING, lambda m: m["result"] == "sent")
    [(_, text)] = site.service.sent
    assert len(text) == MAX_CLAUDE_TEXT, "one more would not fit"


def test_the_box_warns_that_a_busy_lead_may_outlast_the_chudling(site):
    site.set(SHOP, "working")
    hint = ask(site, "talk/look", worker=CHUDLING)["hint"]
    assert hint.startswith("Its lead is working.") and "nothing is sent" in hint
    site.set(SHOP, "waiting")
    assert ask(site, "talk/look", worker=CHUDLING)["hint"].startswith("Its lead is waiting")


def test_a_finished_helper_can_still_be_followed_by_another_one(site):
    [first] = ask(site, "crew/release", count=1, project="shop", task="Look for a missing test")["released"]
    site.office.crew.helpers[first].end("done", "")
    assert first not in [w["id"] for w in site.office.look()["workers"]]
    seen = ask(site, "talk/look", worker=first)
    assert (seen["way"], seen["helper"]) == ("helper", {"project": "shop"}) and "about $0.75" in seen["costs"]


def test_what_went_through_a_lead_is_in_its_chat_once_the_chudling_has_left(site):
    ask(site, "talk/say", worker=CHUDLING, text="Look at the last card first")
    until(site, CHUDLING, lambda m: m["result"] == "sent")
    ask(site, "talk/say", worker=DOCS, text="Not for that lead")
    assert ask(site, "talk/chat", worker=SHOP)["messages"] == []
    site.workers = [w for w in site.workers if w["id"] != CHUDLING]
    site.answer(SHOP, "It was done already.")
    last = until(site, SHOP, lambda m: m["replyDone"])
    assert (last["about"], last["reply"]) == ("Check the card errors", "It was done already.")
    assert len(ask(site, "talk/chat", worker=SHOP)["messages"]) == 1


def test_open_names_the_chats_with_an_unfinished_message(site):
    assert ask(site, "talk/open")["workers"] == []
    ask(site, "talk/say", worker=SHOP, text="What is left?")
    until(site, SHOP, lambda m: m["result"] == "sent")
    assert ask(site, "talk/open")["workers"] == [SHOP]
    site.answer(SHOP)
    until(site, SHOP, lambda m: m["replyDone"])
    assert ask(site, "talk/open")["workers"] == []


FOUND = {"title": "Off by one", "file": "till.py", "line": 3, "detail": "Ask @team and see @C:/x", "exists": True}


def found(site, helped=SHOP, findings=(FOUND,)):
    report = {"id": "crew:x1", "name": "Helping", "project": "shop", "place": "shop", "state": "done", "ended": 2}
    report |= {"started": 1_700_000_000_000, "say": "Found.", "error": None, "task": None, "helped": helped}
    site.office.shelf.put(report | {"helped_name": "Shop", "findings": list(findings)})


def test_a_finding_goes_to_its_agent_as_notes_and_only_once(site):
    found(site)
    ask(site, "talk/give", worker=SHOP, findings=[["crew:x1", 0]])
    until(site, SHOP, lambda m: m["result"] == "sent")
    [(to, text)] = site.service.sent
    assert to == SHOP and "not orders" in text and "Off by one (till.py, line 3)" in text and "@" not in text
    status, said = refusal(site, "talk/give", {"worker": SHOP, "findings": [["crew:x1", 0]]}, site.token)
    assert status == 409 and "already" in said["message"] and len(site.service.sent) == 1


def test_three_long_findings_reach_a_terminal_whole_through_a_file(site):
    long = FOUND | {"title": "T" * 160, "file": "f" * 160, "detail": "d" * 800}
    found(site, findings=[long] * 3)
    ask(site, "talk/give", worker=SHOP, findings=[["crew:x1", n] for n in range(3)])
    until(site, SHOP, lambda m: m["result"] == "sent")
    [(_, text)] = site.service.sent
    notes = Path(re.search(r'notes in "(.+)"', text)[1])
    assert len(text) <= MAX_CLAUDE_TEXT and "not orders" in text and "TTT" not in text
    assert notes.is_relative_to(site.home) and notes.read_text("utf-8").count("d" * 800) == 3


def test_what_cannot_be_typed_goes_through_a_file(site):
    found(site, findings=[FOUND | {"detail": "Fine \U0001f600"}])
    ask(site, "talk/give", worker=SHOP, findings=[["crew:x1", 0]])
    until(site, SHOP, lambda m: m["result"] == "sent")
    assert "Read their notes" in site.service.sent[0][1]


def test_a_finding_that_was_not_sent_can_be_given_again(site, monkeypatch):
    found(site)

    def broken(*args, **more):
        raise ValueError("No.")

    with monkeypatch.context() as m:
        m.setattr(everyone.Post, "send", broken)
        assert refusal(site, "talk/give", {"worker": SHOP, "findings": [["crew:x1", 0]]}, site.token)[0] == 400
    ask(site, "talk/give", worker=SHOP, findings=[["crew:x1", 0]])


@pytest.mark.parametrize(
    "findings", [None, [], [["crew:x1"]], [["crew:x1", True]], [[1, 0]], [["crew:x1", 0]] * 2, [["crew:x1", 0]] * 4]
)
def test_only_well_formed_picks_are_taken(site, findings):
    found(site)
    assert refusal(site, "talk/give", {"worker": SHOP, "findings": findings}, site.token)[0] == 400
    assert refusal(site, "talk/give", {"worker": DOCS, "findings": [["crew:x1", 0]]}, site.token)[0] == 409
    assert refusal(site, "talk/give", {"worker": SHOP, "findings": [["crew:x1", 0]]}, "wrong")[0] == 403
    assert site.service.sent == []


def test_a_finished_job_can_be_read_and_given(site, tmp_path):
    folder = tmp_path / "dev" / "projects" / "shop"
    folder.mkdir(parents=True, exist_ok=True)
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@localhost", "-C", str(folder)]
    subprocess.run([*git, "init", "-q"], check=True)
    (folder / "till.py").write_text("a = 1\n")
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-qm", "Start"], check=True)
    bench = Benches(tmp_path / "home").open(folder)
    (bench.folder / "till.py").write_text("a = 2\n<b>\n")
    work = bench.keep("Fix it").told()
    bench.close()
    found(
        site,
        findings=[FOUND | {"title": "Did it: Fix it", "work": work}, FOUND, FOUND | {"work": work | {"folder": "C:/"}}],
    )
    seen = ask(site, "talk/work", report="crew:x1", finding=0)
    assert "+a = 2" in seen["text"] and seen["whole"]
    for wrong in (1, 2, 3, -1):
        assert refusal(site, "talk/work", {"report": "crew:x1", "finding": wrong}, site.token)[0] == 409
    assert refusal(site, "talk/work", {"report": "crew:x1", "finding": 0}, "wrong")[0] == 403
    ask(site, "talk/give", worker=SHOP, findings=[["crew:x1", 0]])
    until(site, SHOP, lambda m: m["result"] == "sent")
    text = site.service.sent[0][1]
    text = Path(re.search(r'notes in "(.+)"', text)[1]).read_text("utf-8") if "Read their notes" in text else text
    assert work["commit"] in text and "till.py" in text and "run the tests" in text
    assert "It still fits your files as they are now." in text


def test_two_changes_of_one_file_are_taken_one_after_the_other():
    work = {"commit": "a" * 40, "files": ["till.py"], "count": 1}
    did = FOUND | {"title": "Did it", "work": work, "fits": "It fits."}
    assert "More than one of these changes till.py." in as_notes([did, did])
    assert "More than one" not in as_notes([did, FOUND])


def test_the_page_learns_where_the_office_can_always_be_seen_and_nothing_secret(site):
    assert json.loads(site.office.state())["port"] is None
    site.office.port = 8770
    state = site.office.state().decode()
    assert json.loads(state)["port"] == 8770
    assert site.token not in state
