"""What the manager makes of typed words about the computers. Every computer and every model is a stand-in."""

import time
from types import SimpleNamespace

import pytest
from control_there import FAST, GB, MUSE, SMART, site_with_both
from test_sending import post, refused

from bullpen.control import hear
from bullpen.control.hear import MAYBE
from bullpen.crew.say import NotSure


def program(key, on=True):
    return {"key": key, "name": key, "state": "on" if on else "off", "acts": ["stop", "restart"] if on else ["start"]}


def model(name, loaded=False):
    return {"name": name, "loaded": {"left": 60} if loaded else None}


VIEW = {
    "computers": [
        {"slug": "pc", "name": "This PC", "known": True, "trouble": "", "projects": ["cubelab", "shop"]}
        | {"programs": [program("ollama"), program("comfyui"), program("claude-remote")]}
        | {"models": [model("qwen2.5-coder:14b")]},
        {"slug": "evo", "name": "EVO", "known": True, "trouble": "", "projects": ["work", "local-ai", "nettrack"]}
        | {"programs": [program("comfyui", False), program("claude-remote"), program("opencode")]}
        | {"models": [model(FAST), model(SMART), model(MUSE, True), model("security:qwen3.6-uncensored")]},
    ]
}


def order(computer, act, what):
    return {"computer": computer, "act": act, "what": what}


@pytest.mark.parametrize(
    ("words", "wanted"),
    [
        ("load the fast model on the evo", order("evo", "load", FAST)),
        ("Please load fast.", order("evo", "load", FAST)),
        ("load gpt-oss-120b", order("evo", "load", SMART)),
        ("load the coder model on this pc", order("pc", "load", "qwen2.5-coder:14b")),
        ("unload the model on the evo", order("evo", "unload", MUSE)),
        ("unload muse", order("evo", "unload", MUSE)),
        ("stop comfyui", order("pc", "stop", "comfyui")),
        ("start comfyui", order("evo", "start", "comfyui")),
        ("Can you restart comfy on the EVO please?", order("evo", "restart", "comfyui")),
        ("turn off ollama", order("pc", "stop", "ollama")),
        ("restart claude remote on the evo", order("evo", "restart", "claude-remote")),
        ("restart the opencode web server", order("evo", "restart", "opencode")),
        ("stop the picture on this pc", order("pc", "job", "comfyui")),
        ("cancel comfyui's current job on the evo", order("evo", "job", "comfyui")),
        ("clear the queue of comfyui on the evo", order("evo", "queue", "comfyui")),
        ("empty comfyui's memory on my pc", order("pc", "free", "comfyui")),
        ("free up the memory of comfyui on the evo", order("evo", "free", "comfyui")),
    ],
)
def test_clear_words_need_no_model(words, wanted):
    assert hear.hear(words, VIEW) == wanted


@pytest.mark.parametrize(
    "words",
    [
        "Is comfyui running?",
        "Why did ollama stop?",
        "Don't stop comfyui",
        "Never restart ollama",
        "Tell Ann to restart comfyui",
        "Ask harbor to load the fast model",
        "stop comfyui tomorrow",
        "stop",
        "stop the council",
        "stop everything",
        "load the page in harbor",
        "Run the tests",
        "start a codex on cubelab",
        "open a codex on cubelab",
        "stop docker",
        "reboot the evo",
        "Tell everyone to finish",
        "close the ticket about the picture upload",
    ],
)
def test_other_words_are_not_taken(words):
    assert hear.hear(words, VIEW) in (None, MAYBE)
    if words not in ("close the ticket about the picture upload", "load the page in harbor"):
        assert hear.hear(words, VIEW) is None


@pytest.mark.parametrize(
    "words", ["get the picture thing going, then load fast", "make some room in the graphics memory of comfy"]
)
def test_what_is_not_plain_goes_to_the_model(words):
    assert hear.hear(words, VIEW) == MAYBE


@pytest.mark.parametrize(
    ("words", "asks"),
    [
        ("restart claude remote", "On which computer"),
        ("load the big model", "Which model"),
        ("load qwen on the evo", "Which model"),
        ("open a claude on the evo", "In which folder"),
        ("open an agent on the evo in nettrack", "Which one"),
        ("open 3 claudes on the evo in nettrack", "one at a time"),
        ("open a claude on the evo in nettrack tomorrow", "right away"),
        ("open a claude on the evo in nettrack to fix the tests", "after a colon"),
    ],
)
def test_what_is_unclear_is_asked(words, asks):
    with pytest.raises(NotSure, match=asks):
        hear.hear(words, VIEW)


def test_the_answer_to_a_question_is_enough():
    earlier = [{"text": "restart claude remote", "already_acted_on": False}]
    assert hear.hear("the evo", VIEW, earlier) == order("evo", "restart", "claude-remote")
    earlier = [{"text": "load the big model", "already_acted_on": False}]
    assert hear.hear("smart", VIEW, earlier) == order("evo", "load", SMART)
    assert hear.hear("the evo", VIEW, [earlier[0] | {"already_acted_on": True}]) is None


def test_a_new_agent_on_the_evo():
    heard = hear.hear("Open a Claude on the EVO in nettrack: Fix the graph, never push", VIEW)
    assert heard == {"computer": "evo", "act": "open", "tool": "claude", "project": "nettrack"} | {
        "task": "Fix the graph, never push"
    }
    assert hear.hear("open a codex in shop: read the log of the evo", VIEW) is None


def test_dispatch_cannot_choose_what_was_not_typed():
    words = "get comfy going again on the evo, bring back that thing"
    field = {"act": "restart", "what": "comfyui", "computer": "EVO"}
    assert hear.checked(field, words, VIEW) == order("evo", "restart", "comfyui")
    for bad, said in (
        (field | {"what": "ollama"}, words),
        (field | {"act": "queue"}, words),
        (field | {"computer": "This PC"}, words),
        (field, "How is Ann?"),
        (field, "do not bring back comfy on the evo"),
        (field | {"act": "reboot"}, words),
        ({"act": "load", "what": SMART, "computer": "EVO"}, "load up fast on the evo and smile"),
    ):
        with pytest.raises(NotSure):
            hear.checked(bad, said, VIEW)
    assert hear.checked(None, words, VIEW) is None


# The manager with it ------------------------------------------------------------------------------------------------


@pytest.fixture
def site(tmp_path, monkeypatch):
    asked, answer = [], {}

    def run(call, prompt, cancelled):
        import json

        asked.append((call, json.loads(prompt)))
        if call.name == "read":
            return {"say": "It runs."}
        return {"say": "Hm.", "messages": [], "choices": [], "needs_reading": False} | answer

    monkeypatch.setattr("bullpen.manager.manager.ClaudeCli", lambda home: run)
    monkeypatch.setattr("bullpen.server.ClaudeCli", lambda home: run)
    site = site_with_both(tmp_path, monkeypatch.setattr)
    link = site.api.new_link()
    site.address, key = link.split("/#key=")
    site.token = post(site.address, "/api/answer/open", {"key": key})["token"]
    site.asked, site.model = asked, answer
    yield site
    site.office.control.close()
    site.close()


def chat(site, words, seconds=25):
    post(site.address, "/api/manager/say", {"text": words}, site.token)
    until = time.time() + seconds
    while (status := site.api.manager.status())["busy"] and time.time() < until:
        time.sleep(0.02)
    assert not status["error"], status["error"]
    return status["turns"][-1]


def test_load_is_done_at_once_without_a_model_call(site):
    said = chat(site, "load the fast model on the evo")["text"]
    assert said.startswith(f"Load {FAST} on the EVO: Loaded in") and site.asked == []
    assert [path for path, _ in site.both.far_web.asked] == ["/api/show", "/api/generate"]


def test_stop_always_comes_back_as_one_question(site):
    turn = chat(site, "stop comfyui on the evo")
    assert turn["text"].startswith("Stop ComfyUI on the EVO?") and turn["control"]["ask"]
    assert site.both.evo.acts() == []
    turn = chat(site, "yes")
    assert "Stopped" in turn["text"] and site.both.evo.acts() == ["stop comfyui.service"]
    assert site.asked == [], "no model was asked"
    chat(site, "yes")
    assert site.both.evo.acts() == ["stop comfyui.service"], "a second yes is about nothing"


@pytest.mark.parametrize("words", ["no", "stop", "never mind", "How is Ann?"])
def test_anything_else_leaves_it(site, words):
    chat(site, "restart ollama")
    chat(site, words)
    chat(site, "yes")
    assert site.both.pc.did == []


def test_the_button_under_the_question(site):
    ask = chat(site, "stop comfyui on the evo")["control"]["ask"]
    assert refused(site.address, "/api/manager/sure", {"ask": ask, "yes": True}) == 403
    assert refused(site.address, "/api/manager/sure", {"ask": "x", "yes": True}, site.token) == 409
    post(site.address, "/api/manager/sure", {"ask": ask, "yes": True}, site.token)
    until = time.time() + 20
    while site.api.manager.status()["busy"] and time.time() < until:
        time.sleep(0.02)
    assert site.both.evo.acts() == ["stop comfyui.service"]
    assert refused(site.address, "/api/manager/sure", {"ask": ask, "yes": True}, site.token) == 409


def test_dispatch_sees_names_only_and_its_answer_is_held_against_the_words(site):
    site.model["control"] = {"act": "restart", "what": "comfyui", "computer": "EVO"}
    turn = chat(site, "get comfy going again on the evo, bring back that thing")
    call, prompt = site.asked[0]
    assert "control" in call.schema["required"] and prompt["computers"][1]["computer"] == "EVO"
    assert set(prompt["computers"][1]) == {"computer", "programs", "models"}
    assert turn["text"].startswith("Restart ComfyUI on the EVO?") and site.both.evo.acts() == []
    site.model["control"] = {"act": "stop", "what": "opencode", "computer": "EVO"}
    chat(site, "get comfy going again on the evo, bring back that thing")
    assert "not sure" in site.api.manager.status()["turns"][-1]["text"] and site.both.evo.acts() == []


def test_a_name_that_somebody_else_wrote_starts_nothing(site):
    site.workers[0]["name"] = "stop comfyui on the evo"
    site.both.far_web.models["stop-everything:now"] = GB
    chat(site, "How is Ann?")
    chat(site, "yes")
    assert site.both.evo.acts() == [] and all("control" not in call.schema["required"] for call, _ in site.asked)


def test_the_reader_knows_what_runs_and_what_was_done(site):
    chat(site, "load the fast model on the evo")
    site.model["needs_reading"] = True
    chat(site, "What is loaded on the evo?")
    call, prompt = site.asked[-1]
    evo = next(c for c in prompt["computers"] if c["computer"] == "EVO")
    assert call.name == "read" and evo["loaded_models"] == [FAST]
    assert prompt["done_from_here"][0]["what"] == f"Load {FAST} on the EVO"


def test_load_after_a_message_to_that_model_is_still_about_the_message():
    from bullpen.control.manager import ControlManager

    message = {"result": "rejected", "message": 'It is not loaded. To do that, type "load tiny:1b".'}
    turns = [{"who": "manager", "messages": [message]}]
    manager = SimpleNamespace(_turns=turns, _lock=__import__("threading").Lock())
    assert ControlManager._is_for_a_chat(manager, order("pc", "load", "tiny:1b"))
    assert not ControlManager._is_for_a_chat(manager, order("pc", "load", "big:8b"))
