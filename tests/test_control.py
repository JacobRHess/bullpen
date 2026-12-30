"""The programs of two computers, all of them stand-ins. See control_there.py."""

import json
import re
import threading
import time
import urllib.request
from types import SimpleNamespace

import psutil
import pytest
from control_there import FAST, GB, MUSE, SMART, site_with_both, two_computers
from test_sending import post, refused

from bullpen.control import _hands as hands
from bullpen.control import control as control_module
from bullpen.control import here as here_module
from bullpen.control import there as there_module
from bullpen.control.control import LOST, Control, Diary
from bullpen.far.more_desks import MOST, CodexInFolder, MoreDesks, NoDesk
from bullpen.manager.manager import Refused


@pytest.fixture
def both(tmp_path, monkeypatch):
    both = two_computers(tmp_path, monkeypatch.setattr)
    both.workers, both.opened = [], []
    both.places = [SimpleNamespace(name="shop", folder=tmp_path)]
    both.control = Control(
        lambda: {"workers": [*both.workers, *(both.evo.computer._workers or [])]},
        tmp_path,
        places=lambda: both.places,
        machines=both.machines,
        open_window=lambda *args: both.opened.append(args) or [77],
        alive=lambda pid: True,
    )
    monkeypatch.setattr("bullpen.control.control.ALIVE_SECONDS", 0)
    yield both
    both.control.close()


def order(computer, act, what=None, **more):
    return {"computer": computer, "act": act} | ({"what": what} if what else {}) | more


def result(both, id, seconds=15):
    until = time.time() + seconds
    while both.control.result(id)["state"] == "doing" and time.time() < until:
        time.sleep(0.02)
    return both.control.result(id)


def do(both, *args, **more):
    return result(both, both.control.press(order(*args, **more))["doing"])


def ask(both, *args, **more):
    return both.control.press(order(*args, **more))["ask"]


def seen(both, slug):
    both.control.now()
    return next(c for c in both.control.view()["computers"] if c["slug"] == slug)


def test_no_usual_port_is_left_in_what_the_stand_in_runs(both):
    text = there_module.program()
    [ports] = re.findall(r"^OLLAMA, AGENTS, COMFY, WEB = (.*)$", text, re.M)
    assert set(ports.split(", ")) == {str(both.far_web.port)} and both.pc.ollama == both.pc.comfy == both.web.port
    assert text.count("11435") == text.count("11437") == 0, "nothing goes past the gate"


# What runs ----------------------------------------------------------------------------------------------------------


def test_both_computers_say_what_runs(both):
    both.far_web.loaded = {FAST: 23 * GB}
    both.evo.write("busy", {FAST: True})
    evo, pc = seen(both, "evo"), seen(both, "pc")
    assert evo["errors"] == [] and pc["errors"] == [] and evo["trouble"] == ""
    assert {p["key"]: p["state"] for p in evo["programs"]} == dict.fromkeys(hands.UNITS, "on")
    assert 7190 < evo["programs"][0]["for"] < 7260 and evo["programs"][0]["memory"] == 1000000
    [fast] = [m for m in evo["models"] if m["loaded"]]
    assert fast["name"] == FAST and 1400 < fast["loaded"]["left"] < 1510 and fast["busy"] is True
    assert evo["chip"]["uses"] == [f"{FAST} is answering."]
    assert evo["projects"] == ["work", "local-ai", "nettrack"] and evo["tools"]["codex"] == "out"
    assert {"Docker", "Tailscale", "Ollama", "open-webui"} <= {e["name"] for e in evo["elsewhere"]}
    assert {p["key"]: p["state"] for p in pc["programs"]} == {
        "ollama": "on",
        "comfyui": "on",
        "claude-remote": "on",
    }


def test_a_computer_that_is_off_says_so_and_keeps_what_was_seen(both):
    assert seen(both, "evo")["known"]
    both.evo.off = True
    both.machines[1].rest()
    with pytest.raises(Refused, match="EVO does not answer"):
        both.control.press(order("evo", "stop", "comfyui"))
    assert "does not answer" in both.control.view()["computers"][1]["trouble"]
    assert both.evo.acts() == []


def test_what_cannot_be_seen_is_not_said_to_be_idle(both):
    both.web.loaded = {FAST: 5 * GB}
    assert "cannot see whether" in seen(both, "pc")["chip"]["uses"][0]
    both.web.up = False
    both.control.seen["pc"].at = 0
    pc = seen(both, "pc")
    assert pc["models"] is None and pc["comfy"] is None and pc["errors"] == ["comfy", "models"]


def test_a_picture_that_has_the_chip_and_one_that_waits_are_told_apart(both):
    both.far_web.running = ["a"]
    assert seen(both, "evo")["chip"]["waits"] == ["A picture of ComfyUI waits for its turn."]
    both.evo.write("turns", {"pictures_run": True, "chats_wait": True})
    both.control.seen["evo"].at = 0
    chip = seen(both, "evo")["chip"]
    assert chip["uses"] == ["ComfyUI is making a picture."] and chip["waits"] == ["A chat waits for its turn."]


# Only what is on the list -------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad",
    [
        order("evo", "stop", "docker"),
        order("evo", "stop", "ssh"),
        order("evo", "stop", "gate"),
        order("evo", "stop", "comfyui; reboot"),
        order("evo", "disable", "comfyui"),
        order("evo", "free", "ollama"),
        order("nowhere", "stop", "comfyui"),
        order("evo", "open"),
        order("evo", "open", tool="bash", project="work"),
        order("evo", "stop", "comfyui", task="x"),
        order("evo", "stop", ["comfyui"]),
        {"computer": "evo", "act": "stop", "what": "comfyui", "command": "ls"},
        {},
        [],
    ],
)
def test_nothing_else_can_be_asked_for(both, bad):
    with pytest.raises(Refused):
        both.control.press(bad)
    assert both.evo.acts() == [] and both.pc.did == [] and both.far_web.asked == []


def test_the_other_end_has_a_list_of_its_own(both):
    evo = both.machines[1]
    assert evo.act({"do": "unit", "act": "stop", "what": "docker"})["state"] == "unsure"
    assert evo.act({"do": "unit", "act": "mask", "what": "comfyui"})["state"] == "unsure"
    assert evo.act({"do": "model", "act": "load", "what": "x$(reboot)"})["state"] == "failed"
    assert both.evo.acts() == [] and both.far_web.asked == []


# Start, stop, restart -----------------------------------------------------------------------------------------------


def test_stop_and_start_on_the_other_computer(both):
    said = do(both, "evo", "stop", "comfyui")
    assert said["state"] == "done" and "still off" in said["result"] and both.evo.acts() == ["stop comfyui.service"]
    with pytest.raises(Refused, match="not running"):
        both.control.press(order("evo", "stop", "comfyui"))
    said = do(both, "evo", "start", "comfyui")
    assert said["state"] == "done" and re.fullmatch(
        r"Started\. It answered (after \d+ s|within a second)\.", said["result"]
    )
    with pytest.raises(Refused, match="runs already"):
        both.control.press(order("evo", "start", "comfyui"))


def test_one_that_does_not_come_up_is_not_called_started(both):
    both.evo.unit("comfyui.service", state="inactive", broken=True)
    both.far_web.up = False
    said = do(both, "evo", "start", "comfyui")
    assert said["state"] == "failed" and said["result"].startswith("Did not come up: ")
    assert "no module named torch" in said["result"]


def test_what_systemd_refuses_is_said(both):
    both.evo.unit("opencode-web.service", refuses=True)
    said = do(both, "evo", "stop", "opencode")
    assert said["state"] == "failed" and "masked" in said["result"]


def test_a_connection_that_breaks_is_not_called_done(both, monkeypatch):
    monkeypatch.setattr(there_module, "ACT_SECONDS", 0.0)
    said = do(both, "evo", "stop", "opencode")
    assert said["state"] == "unsure" and "before the result was known" in said["result"]


def test_whose_work_it_would_interrupt_is_said_and_asked_once_more(both):
    both.far_web.running, both.far_web.waiting = ["a"], ["b", "c"]
    asked = ask(both, "evo", "stop", "comfyui")
    assert (
        asked["words"].startswith("Stop ComfyUI on the EVO? It is making a picture")
        and "2 pictures wait" in asked["words"]
    )
    assert both.evo.acts() == []
    with pytest.raises(Refused, match="too old"):
        both.control.press(order("evo", "restart", "comfyui"), asked["id"])
    asked = ask(both, "evo", "stop", "comfyui")
    done = both.control.press(order("evo", "stop", "comfyui"), asked["id"])
    assert result(both, done["doing"])["state"] == "done" and both.evo.acts() == ["stop comfyui.service"]
    with pytest.raises(Refused, match="too old"):
        both.control.press(order("evo", "stop", "comfyui"), asked["id"])


def test_what_began_after_the_question_is_asked_about_too(both):
    both.far_web.waiting = ["b"]
    asked = ask(both, "evo", "stop", "comfyui")
    both.far_web.running = ["a"]
    again = both.control.press(order("evo", "stop", "comfyui"), asked["id"])
    assert "It is making a picture" in again["ask"]["words"] and both.evo.acts() == []


def test_the_conversations_in_claude_remote_are_named(both):
    base = {"kind": "claude", "page": "https://claude.ai/code/session_x", "detail": {}}
    both.workers = [
        base | {"id": "far:evo:claude:a:1", "name": "Tidy the lab", "state": "working", "place": "EVO"},
        base | {"id": "claude:b:2", "name": "On the PC", "state": "idle"},
    ]
    words = ask(both, "evo", "restart", "claude-remote")["words"]
    assert "Tidy the lab is at work in it" in words and "On the PC" not in words
    words = ask(both, "pc", "restart", "claude-remote")["words"]
    assert "On the PC is open in it" in words and "Tidy" not in words


def test_the_pc_ends_what_would_start_it_again_first(both):
    root = str(here_module.COMFY)
    keeper = both.pc.made("powershell.exe", "powershell.exe", "-File", f"{root}\\start-comfyui.ps1")
    both.pc.running.insert(0, keeper)
    said = do(both, "pc", "stop", "comfyui")
    assert said["state"] == "done" and both.pc.did == ["end powershell.exe", "end python.exe"]
    said = do(both, "pc", "start", "comfyui")
    assert said["state"] == "done" and both.pc.did[-1] == "schtasks.exe /run /tn ComfyUI"


def test_a_restart_leaves_the_keeper_to_do_it(both, monkeypatch):
    root = str(here_module.COMFY)
    both.pc.running.insert(
        0, both.pc.made("powershell.exe", "powershell.exe", "-File", f"{root}\\start-comfyui.ps1")
    )
    ended = both.pc.end
    both.pc.end = lambda p: (
        ended(p),
        both.pc.running.append(both.pc.made("python.exe", root + "/x/python.exe", "ComfyUI/main.py")),
    )
    assert do(both, "pc", "restart", "comfyui")["state"] == "done"
    assert both.pc.did == ["end python.exe"]


def test_on_the_pc_too_only_a_look_makes_it_done(both):
    both.pc.returns = True
    said = do(both, "pc", "stop", "ollama")
    assert said["state"] == "failed" and "runs again" in said["result"]
    both.pc.returns, both.pc.dead = False, True
    said = do(both, "pc", "restart", "ollama")
    assert said["state"] == "failed" and said["result"].startswith("Did not come up")


def test_other_programs_of_the_same_name_are_left_alone():
    def p(name, *cmdline):
        return here_module.Seen(1, name, 0, 0, cmdline)

    others = [
        p("ollama.exe", "ollama.exe", "run", "fast"),
        p("python.exe", "python.exe", "main.py"),
        p("python.exe", "C:/other/ComfyUI/python.exe", "C:/other/ComfyUI/main.py"),
        p("claude.exe", "claude.exe", "fix the remote-control"),
        p("powershell.exe", "powershell.exe", "-File", "D:/x/backup.ps1"),
        p("opencode-cli.exe", "opencode-cli.exe", "serve"),
        p("powershell.exe", "powershell.exe", "-Command", "cat start-comfyui.ps1 | more"),
    ]
    for key in here_module.UP_SECONDS:
        assert here_module.of(key, others) == ([], [])


def test_a_bullpen_that_may_not_touch_a_program_does_not_end_it(monkeypatch):
    monkeypatch.setenv("BULLPEN_ONLY_PIDS", "1")
    with pytest.raises(here_module.CannotDo, match="may only touch"):
        here_module.end(here_module.Seen(123456, "x", 0, 0, ()))


# Models -------------------------------------------------------------------------------------------------------------


def test_load_and_unload(both):
    said = do(both, "evo", "load", FAST)
    assert said["state"] == "done" and "It takes 34 GB." in said["result"]
    asked = {"model": FAST, "stream": False, "options": {"num_ctx": 32768}}
    assert both.far_web.asked == [("/api/show", {"model": FAST}), ("/api/generate", asked)]
    with pytest.raises(Refused, match="loaded already"):
        both.control.press(order("evo", "load", FAST))
    both.evo.write("busy", {FAST: False})
    assert do(both, "evo", "unload", FAST)["result"] == "Unloaded."
    with pytest.raises(Refused, match="not loaded"):
        both.control.press(order("evo", "unload", FAST))
    with pytest.raises(Refused, match="not installed"):
        both.control.press(order("evo", "load", "nobody:1b"))


def test_what_does_not_fit_is_not_loaded_and_what_would_have_to_go_is_named(both):
    both.far_web.loaded = {FAST: 34 * GB}
    both.evo.write("chip", {"used": 70 * GB, "total": 120 * GB})
    with pytest.raises(Refused, match=re.escape(f"First unload {FAST} (34 GB)")):
        both.control.press(order("evo", "load", SMART))
    both.evo.write("chip", {"used": 110 * GB, "total": 120 * GB})
    with pytest.raises(Refused, match="does not fit even without the other models"):
        both.control.press(order("evo", "load", SMART))
    assert both.far_web.asked == []


def test_a_third_model_and_a_model_for_the_agents(both):
    both.far_web.loaded = {FAST: GB, SMART: GB}
    words = ask(both, "evo", "load", MUSE)["words"]
    assert "keeps 2 models there at most" in words and FAST in words
    with pytest.raises(Refused, match="for the agents"):
        both.control.press(order("evo", "load", "agents:qwen4-35b"))


def test_the_gate_is_told_of_before_a_model_is_loaded(both):
    both.evo.write("turns", {"pictures_run": True, "chats_wait": False})
    fast = next(m for m in seen(both, "evo")["models"] if m["name"] == FAST)
    assert fast["fit"]["can"] and "the gate lets it in after that" in fast["fit"]["words"]


@pytest.mark.parametrize("own, tokens", [(8192, 8192), (None, 32768)])
def test_a_model_is_never_loaded_for_more_than_a_talk_needs(both, own, tokens):
    both.far_web.reads = own
    do(both, "evo", "load", FAST)
    assert both.far_web.asked[-1][1]["options"] == {"num_ctx": tokens}


def test_a_load_waits_for_a_local_ai_that_is_answering(both, monkeypatch):
    monkeypatch.setattr(control_module, "LOCK_SECONDS", 0.05)
    lock = threading.Lock()
    both.control.lock_of = lambda slug: lock
    with lock:
        assert "A local AI is answering" in do(both, "evo", "load", FAST)["result"]
    assert do(both, "evo", "load", FAST)["state"] == "done"


def test_what_goes_to_the_slow_memory_is_asked(both, monkeypatch):
    monkeypatch.setattr(psutil, "virtual_memory", lambda: SimpleNamespace(total=64 * GB, available=50 * GB))
    assert "main memory, which is slow" in ask(both, "pc", "load", FAST)["words"]


def test_a_model_that_answers_somebody_is_asked_about(both):
    both.far_web.loaded = {FAST: 23 * GB}
    both.evo.write("busy", {FAST: True})
    chat = {"id": "far:evo:opencode:x", "name": "Fix the graph", "kind": "opencode", "state": "working"}
    both.workers = [chat | {"detail": {"model": FAST}}]
    assert ask(both, "evo", "unload", FAST)["words"].endswith(f"{FAST} is answering Fix the graph.")
    both.evo.write("busy", {FAST: None})
    assert "cannot see whether" in ask(both, "evo", "unload", FAST)["words"]


def test_a_yes_that_changes_nothing_is_not_called_done(both):
    both.far_web.lazy = True
    said = do(both, "evo", "load", FAST)
    assert said["state"] == "failed" and "not in its list" in said["result"]
    both.far_web.lazy, both.far_web.refuse = False, "model requires more system memory"
    assert "requires more system memory" in do(both, "evo", "load", FAST)["result"]


# ComfyUI ------------------------------------------------------------------------------------------------------------


def test_the_memory_the_job_and_the_queue_of_comfyui(both):
    web = both.far_web
    assert do(both, "evo", "free", "comfyui")["result"] == "ComfyUI holds 0.2 GB now, 9.0 GB before."
    assert do(both, "evo", "free", "comfyui")["state"] == "unsure", "nothing changed that time"
    web.running, web.waiting = ["a"], ["b", "c"]
    asked = ask(both, "evo", "job", "comfyui")
    web.running = ["a", "z"]
    done = both.control.press(order("evo", "job", "comfyui"), asked["id"])
    assert result(both, done["doing"])["result"] == "The job was stopped." and web.running == ["z"]
    asked = ask(both, "evo", "queue", "comfyui")
    done = both.control.press(order("evo", "queue", "comfyui"), asked["id"])
    assert result(both, done["doing"])["result"] == "2 taken out of the queue." and web.waiting == []
    assert [path for path, _ in web.asked] == ["/free", "/free", "/interrupt", "/queue"]


def test_the_job_that_was_asked_about_and_no_other_is_stopped(both):
    both.far_web.running = ["a"]
    asked = ask(both, "evo", "job", "comfyui")
    both.far_web.running = ["b"]
    done = both.control.press(order("evo", "job", "comfyui"), asked["id"])
    assert "had ended already" in result(both, done["doing"])["result"] and both.far_web.running == ["b"]


# Somebody new -------------------------------------------------------------------------------------------------------


def test_a_new_agent_on_the_pc_goes_through_hire(both, tmp_path):
    said = do(both, "pc", "open", tool="codex", project="shop", task="Fix the docs")
    assert both.opened == [("codex", 1, tmp_path, {tmp_path}, "Fix the docs")] and "window is open" in said["result"]
    for bad in ({"project": "elsewhere"}, {"project": "shop", "task": "/clear"}):
        with pytest.raises(Refused):
            both.control.press(order("pc", "open", tool="codex", **bad))
    both.control.alive = lambda pid: False
    assert do(both, "pc", "open", tool="codex", project="shop")["state"] == "failed"


def test_a_new_conversation_there_stays_and_can_be_put_away(both, tmp_path):
    said = do(both, "evo", "open", tool="claude", project="nettrack")
    assert "Claude in nettrack is in the room of EVO" in said["result"]
    [desk] = seen(both, "evo")["desks"]
    assert desk["id"] == "far:evo:claude-desk:1"
    again = MoreDesks("EVO", "evo", None, tmp_path / ".bullpen")
    assert [d.where for d in again.desks.values()] == ["nettrack"]
    assert do(both, "evo", "away", desk["id"])["state"] == "done" and seen(both, "evo")["desks"] == []
    with pytest.raises(Refused, match="not logged in"):
        both.control.press(order("evo", "open", tool="codex", project="nettrack"))
    with pytest.raises(Refused, match="not a project folder"):
        both.control.press(order("evo", "open", tool="claude", project="../.ssh"))


def test_the_desks_there_never_put_text_into_a_command(tmp_path):
    desks = MoreDesks("EVO", "evo", None, tmp_path)
    codex = desks.open("codex", "local-ai")
    assert codex.command() == 'env -C "$HOME/work/local-ai" codex exec --json --sandbox read-only -'
    for bad in ('a"; reboot', "..", "a/b", "$(x)", "-x", "a\nb"):
        with pytest.raises(NoDesk):
            desks.open("claude", bad)
    for _ in range(MOST - 1):
        desks.open("opencode", "")
    with pytest.raises(NoDesk, match="Put one away"):
        desks.open("claude", "")


def test_what_codex_there_says(tmp_path):
    desk, note, parts = CodexInFolder("EVO", None, tmp_path / "k.json"), SimpleNamespace(result=""), []
    id = "11111111-2222-4333-8444-555555555555"
    assert desk.hear({"type": "thread.started", "thread_id": id}, note, parts) is None and note.result == "sent"
    desk.hear({"type": "item.completed", "item": {"type": "agent_message", "text": "Done."}}, note, parts)
    assert parts == ["Done."] and desk.hear({"type": "turn.completed"}, note, parts) == ""
    assert f"resume {id} -" in desk.command()
    assert desk.hear({"type": "turn.failed", "error": {"message": "No plan"}}, note, parts) == "No plan"


# The list of what was done ------------------------------------------------------------------------------------------


def test_the_list_outlives_a_restart_and_does_not_make_up_an_end(both, tmp_path):
    do(both, "evo", "stop", "opencode")
    file = tmp_path / ".bullpen/control.jsonl"
    entry = json.loads(file.read_text().splitlines()[-1])
    file.write_text(file.read_text() + json.dumps(entry | {"id": "x", "state": "doing", "result": ""}) + "\n{bro")
    first, second = Diary(file).newest()
    assert first["state"] == "unsure" and first["result"] == LOST
    assert second["words"] == "Stop OpenCode web on the EVO" and second["state"] == "done"


def test_a_task_is_not_in_the_list(both, tmp_path):
    do(both, "pc", "open", tool="codex", project="shop", task="A private matter")
    assert "private" not in (tmp_path / ".bullpen/control.jsonl").read_text()


# Through the server -------------------------------------------------------------------------------------------------


@pytest.fixture
def site(tmp_path, monkeypatch):
    site = site_with_both(tmp_path, monkeypatch.setattr)
    link = site.api.new_link()
    site.address, key = link.split("/#key=")
    site.token = post(site.address, "/api/answer/open", {"key": key})["token"]
    yield site
    site.office.control.close()
    site.close()


def test_every_press_needs_the_token(site):
    body = order("evo", "stop", "opencode")
    assert refused(site.address, "/api/control/press", body) == 403
    assert refused(site.address, "/api/control/press", body, "x" * 43) == 403
    assert refused(site.address, "/api/control/press", body, site.token, **{"X-Bullpen": None}) == 403
    assert refused(site.address, "/api/control/press", body | {"command": "ls"}, site.token) == 400
    assert site.both.evo.acts() == []
    done = post(site.address, "/api/control/press", body, site.token)
    assert result(SimpleNamespace(control=site.office.control), done["doing"])["state"] == "done"
    seen = json.load(urllib.request.urlopen(f"{site.address}/api/control"))
    assert seen["log"][0]["result"].startswith("Stopped")


def test_the_first_task_goes_to_the_new_one_and_nowhere_else(site):
    body = order("evo", "open", tool="claude", project="nettrack", task="Tidy the notes")
    done = post(site.address, "/api/control/press", body, site.token)
    said = result(SimpleNamespace(control=site.office.control), done["doing"], 30)
    assert "It has its task" in said["result"]
    assert (site.both.evo.folder / "told").read_text() == "Tidy the notes"
    [command] = site.both.evo.commands
    assert 'env -C "$HOME/work/nettrack" claude -p' in command and "Tidy" not in command


def test_a_server_without_computers_touches_nothing(tmp_path):
    control = Control(lambda: {"workers": []}, tmp_path)
    assert control.view() == {"computers": [], "log": []}
    with pytest.raises(Refused, match="does not know that computer"):
        control.press(order("pc", "stop", "ollama"))
