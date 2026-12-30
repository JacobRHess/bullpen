"""What the page says about the models and ComfyUI on another computer. test_far.py has the rig."""

import json
import sqlite3
import threading
import time
from types import SimpleNamespace

import pytest
from test_far import There, there  # noqa: F401

from bullpen.brain import read_brain
from bullpen.far import _helper, progress

SLOT = {"task": 7, "prompt": 45382, "kept": 44510, "wrote": 0}


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(progress.time, "time", lambda: now[0])
    return now


def test_a_run_goes_from_reading_to_writing_to_done(clock):
    runs = progress.Runs()
    assert runs.look(None, "") is None
    [step] = runs.look(SLOT, ' for "Plan"')
    assert step["title"] == 'Reading what it was asked for "Plan"' and step["running"]
    clock[0] += 10
    [step] = runs.look(SLOT | {"wrote": 1280}, ' for "Plan"')
    assert step["title"] == 'Writing for "Plan"'
    assert step["text"] == (
        "Has written 1,280 tokens, about 128 a second\nRead 45,382 tokens, 44,510 of them known from before"
    )
    [step] = runs.look(None, "")
    assert (step["title"], step["running"], step["ended"]) == ('Wrote for "Plan"', False, 1010000)
    assert runs.look(None, "") is None


def test_the_next_task_is_a_new_step_and_only_so_many_are_kept(clock):
    runs = progress.Runs()
    for n in range(progress.MOST_RUNS + 5):
        steps = runs.look(SLOT | {"task": n}, "")
    assert len(steps) == progress.MOST_RUNS and [s["running"] for s in steps].count(True) == 1


@pytest.mark.parametrize("odd", [{"wrote": -1}, {"prompt": "9"}, {"task": 1.5}, {"kept": True}])
def test_odd_figures_are_refused(odd):
    with pytest.raises(ValueError):
        progress.Runs().look(SLOT | odd, "")


def job(id, start, end, last="execution_success", **more):
    events = [["execution_start", start], [last, end]]
    return {"id": id, "events": events, "words": ["A fox", "A fox"], "error": None, "pictures": 1} | more


def test_the_picture_steps(there):  # noqa: F811
    done = [job("a", 1000, 41000), job("b", 50000, 50010), job("c", 60000, 61000, "execution_error", error="No room")]
    jobs = {"done": done, "running": [{"id": "d", "at": 70000, "words": ["A crow"]}]}
    there.answer["comfyui"] |= {"jobs": jobs, "stamp": [1, "d"]}
    seen = there.look()
    a, b, c, d, more = read_brain(there.home, seen["comfyui"])["steps"]
    assert (a["title"], a["text"], a["pictures"]) == ("Made a picture", "A fox", [])
    assert c["failed"] and c["result"] == "No room"
    assert d["running"] and d["title"] == "Making a picture, usually takes about 40 seconds"
    assert d["at"] == 70000 and (more["kind"], more["text"]) == ("note", "2 more jobs wait for a turn")
    there.answer["comfyui"] |= {"jobs": None, "waiting": 0, "bar": [9, 20]}
    seen = there.look()["comfyui"]
    *_, d = read_brain(there.home, seen)["steps"]
    assert d["title"] == "Making a picture, step 9 of 20, usually takes about 40 seconds"
    assert seen["activity"] == "Making an image, step 9 of 20"


def test_a_picture_that_waits_for_the_chip_says_so(there):  # noqa: F811
    jobs = {"done": [job("a", 1000, 80000)], "running": [{"id": "d", "at": 70000, "words": []}]}
    there.answer["comfyui"] |= {"jobs": jobs, "stamp": [1, "d"], "waiting": 0}
    there.answer["turns"] = {"pictures_run": False, "chats_wait": False}
    seen = there.look()["comfyui"]
    assert seen["activity"] == "Waiting for the graphics chip"
    [_, d] = read_brain(there.home, seen)["steps"]
    assert (d["title"], d["at"]) == ("Waiting for the graphics chip, a model has it", 80000)


@pytest.mark.parametrize("bar", [[21, 20], [-1, 20], ["9", 20], [9], "ab"])
def test_an_odd_bar_is_refused_and_hides_nobody_else(there, bar):  # noqa: F811
    there.answer["comfyui"]["bar"] = bar
    assert "comfyui" not in there.look()
    assert [f.split(":")[0] for f in there.computer.faults] == ["ComfyUI"]


def chat(there, *content, **more):  # noqa: F811
    """What the OpenCode chat there says next, as steps."""
    session = there.answer["opencode"]["sessions"][0]
    session["messages"][0]["data"] = {"content": list(content)}
    session |= more
    worker = there.look()["opencode:ses_abcd1234"]
    return worker, read_brain(there.home, worker, there.computer.transcripts[worker["id"]])["steps"][1:]


BEGUN = {"created": 5, "completed": None}


def test_a_chat_shows_how_far_its_answer_is_before_its_words_come(there, clock):  # noqa: F811
    model, text = there.answer["ollama"][0], {"type": "text", "text": "", "time": BEGUN}
    model |= {"name": "fast", "slot": SLOT}
    worker, [live] = chat(there)
    assert live["title"] == "Reading what it was asked, 45,382 tokens so far" and live["running"]
    assert worker["activity"] == "Reading what it was asked"
    clock[0] += 10
    model["slot"] = SLOT | {"wrote": 300}
    worker, [live] = chat(there, text)
    assert live["title"] == "Writing its answer, 300 tokens so far, about 30 a second"
    clock[0] += 10
    model["slot"] = SLOT | {"wrote": 600}
    worker, [again] = chat(there, text)
    assert "600 tokens" in again["title"] and (again["id"], again["at"]) == (live["id"], live["at"])
    worker, [_, live] = chat(there, {"type": "reasoning", "text": "", "time": BEGUN})
    assert live["title"].startswith("Thinking, 600 tokens")
    model |= {"busy": False, "slot": None}
    done = {"type": "text", "text": "All of it.", "time": {"created": 5, "completed": 9}}
    worker, [said] = chat(there, done, busy=False)
    assert (said["text"], said["at"], worker["state"]) == ("All of it.", 5, "idle")


def test_a_chat_that_waits_for_the_chip_or_its_model_says_so(there):  # noqa: F811
    model = there.answer["ollama"][0]
    model |= {"name": "fast", "busy": False}
    there.answer["turns"] = {"pictures_run": True, "chats_wait": True}
    worker, [live] = chat(there)
    assert live["title"] == worker["activity"] == "Waiting for the graphics chip, ComfyUI has it"
    model |= {"loading": True, "busy": None}
    worker, [live] = chat(there)
    assert live["title"] == worker["activity"] == "Loading the model"
    assert next(w for w in there.computer._workers if w["kind"] == "ollama")["activity"] == "Being loaded"


def test_nobody_guesses_which_of_two_chats_a_model_answers(there):  # noqa: F811
    there.answer["ollama"][0] |= {"name": "fast", "slot": SLOT}
    first = there.answer["opencode"]["sessions"][0]
    there.answer["opencode"]["sessions"].append(first | {"id": "ses_other567"})
    worker, live = chat(there)
    assert live == [] and worker["activity"] == "Thinking"


def test_a_tool_call_that_is_still_going_is_shown_as_such(there):  # noqa: F811
    there.answer["ollama"][0] |= {"name": "fast", "slot": SLOT}
    call = {"type": "tool", "id": "c1", "name": "bash", "time": {"created": 7000, "completed": None}}
    worker, [step] = chat(
        there, call | {"state": {"status": "running", "input": {"command": "make", "description": "Build it"}}}
    )
    assert (step["title"], step["running"], step["at"]) == ("Build it", True, 7000)
    assert worker["activity"] == "Build it"


def test_a_subagent_of_opencode_stands_under_its_chat(there):  # noqa: F811
    first = there.answer["opencode"]["sessions"][0]
    sub = first | {"id": "ses_below567", "parent_id": first["id"], "title": "Look around", "asked": 123}
    there.answer["opencode"]["sessions"] += [sub, sub | {"id": "ses_alone567", "parent_id": "ses_gone4567"}]
    seen = there.look()
    below = seen["opencode:ses_below567"]
    assert below["parent"] == "far:evo:opencode:ses_abcd1234" and below["since"] == 123 and "door" not in below
    assert "opencode:ses_alone567" not in seen and "ses_below567" not in there.computer.windows
    assert [s["text"] for s in read_brain(there.home, below)["steps"]] == ["Make a plan", "Here is the plan."]
    there.answer["opencode"]["sessions"][1]["parent_id"] = "../../x"
    there.look()
    assert there.computer.faults == ["OpenCode: ValueError: a session has an odd id"]


def test_what_still_ran_when_it_was_last_seen_is_not_said_to_go_on(there):  # noqa: F811
    there.answer["ollama"][0]["slot"] = SLOT
    worker = there.look()["ollama:fast:7b"]
    [step] = read_brain(there.home, worker | {"stale": 5})["steps"]
    assert (step["running"], step["outcome"]) == (False, "was still going when last seen")
    [step] = read_brain(there.home, worker)["steps"]
    assert step["running"]
    there.answer["ollama"][0]["name"] = "fast"
    worker, _ = chat(there)
    last = read_brain(there.home, worker | {"stale": 5})["steps"][-1]
    assert (last["kind"], last["text"]) == ("note", "When last seen: Reading what it was asked, 45,382 tokens so far")


def test_a_model_names_the_one_chat_it_works_for(there):  # noqa: F811
    model = there.answer["ollama"][0]
    model["name"] = "fast:latest"
    there.look()
    there.answer["ollama"][0] = model | {"slot": SLOT | {"wrote": 5}}
    seen = there.look()
    [step] = read_brain(there.home, seen["ollama:fast:latest"])["steps"]
    assert step["title"] == 'Writing for "Plan"'
    assert read_brain(there.home, seen["ollama:big:70b"])["steps"] == []


def test_a_name_from_there_never_becomes_a_path(tmp_path):
    file = progress.file_for(tmp_path, "ollama:../../x")
    assert file.parent == tmp_path / "progress" and ".." not in file.name


def test_the_other_side_reads_a_slot_of_either_kind():
    slot = {"id_task": 7, "n_prompt_tokens": 13, "n_prompt_tokens_cache": 2, "n_prompt_tokens_processed": 7}
    assert _helper.figures(slot) is None
    slot["next_token"] = [{"n_decoded": 4}]
    assert _helper.figures(slot) == {"task": 7, "prompt": 9, "kept": 2, "wrote": 4}
    assert _helper.figures(slot | {"next_token": {"n_decoded": 4}})["wrote"] == 4
    assert _helper.figures({"is_processing": True}) is None


def test_the_other_side_sends_the_jobs_only_when_the_queue_changed(monkeypatch):
    workflow = {"6": {"inputs": {"text": "A fox", "seed": 1}}, "9": {"inputs": {"text": ["6", 0]}}}
    messages = [["execution_start", {"timestamp": 5}], ["execution_success", {"timestamp": 9}]]
    past = {"a": {"prompt": [1, "a", workflow], "outputs": {"9": {"images": [{}]}}, "status": {"messages": messages}}}
    queue = {"queue_running": [[2, "b", workflow, {"create_time": 10}, []]], "queue_pending": []}
    bars = ["\r 40%|####      | 8/20 [00:06<00:09,  1.2it/s]", "\r 45%|####5     | 9/20 [00:07<00:09,  1.2it/s]"]
    log = {"entries": [{"m": m} for m in ["Prompt executed in 3.0 seconds", "got prompt", *bars, "Loading: 1/3 ["]]}
    monkeypatch.setattr(
        _helper, "local", lambda port, path: {"/queue": queue, "/internal/logs/raw": log}.get(path, past)
    )
    monkeypatch.setattr(_helper.os, "readlink", lambda path: "/home/x/ComfyUI", raising=False)
    procs = {4: {"args": ["python", "main.py"], "name": "python3", "started": 1}}
    found = _helper.comfyui(procs, {"comfyui": None})
    assert found["jobs"]["running"] == [{"id": "b", "at": 10, "words": ["A fox"]}]
    assert found["bar"] == [9, 20]
    log["entries"].append({"m": "Prompt executed in 9.0 seconds"})
    assert _helper.bar(8188) is None
    [step, _] = progress.picture_steps(found["jobs"])
    assert (step["at"], step["ended"], step["text"]) == (5, 9, "A fox")
    assert _helper.comfyui(procs, {"comfyui": found["stamp"]})["jobs"] is None


LOCKS = """1: FLOCK  ADVISORY  WRITE 2720 00:1d:23276 0 EOF
1: -> FLOCK  ADVISORY  READ 2755 00:1d:23276 0 EOF
2: FLOCK  ADVISORY  READ 2755 00:1d:23275 0 EOF
3: POSIX  ADVISORY  WRITE 99 00:1d:23276 0 EOF
4: FLOCK  ADVISORY  WRITE 99 00:1d:5 0 EOF
"""


def test_the_other_side_sees_who_has_the_chip(monkeypatch):
    names = {"gpu.lock": 23276, "chat.lock": 23275, "due.lock": 23277}
    monkeypatch.setattr(_helper.glob, "glob", lambda pattern: [f"/run/gpu-turns/{n}" for n in names])
    monkeypatch.setattr(_helper.os, "stat", lambda path: SimpleNamespace(st_ino=names[path.rsplit("/", 1)[1]]))
    monkeypatch.setattr(_helper, "read", lambda path: LOCKS.encode())
    assert _helper.turns({}, {}) == {"pictures_run": True, "chats_wait": True}
    monkeypatch.setattr(_helper, "read", lambda path: LOCKS.splitlines()[2].encode())
    assert _helper.turns({}, {}) == {"pictures_run": False, "chats_wait": False}
    monkeypatch.setattr(_helper.glob, "glob", lambda pattern: [])
    assert _helper.turns({}, {}) is None


def test_the_other_side_answers_as_soon_as_a_file_changes(tmp_path):
    file = tmp_path / "a.jsonl"
    file.write_text("1")
    _helper.SEEN.clear()
    _helper.watch(str(file)), _helper.watch(str(tmp_path / "not there yet"))
    began = time.monotonic()
    _helper.wait(0.4)
    assert time.monotonic() - began >= 0.4
    threading.Timer(0.3, file.write_text, ["12"]).start()
    began = time.monotonic()
    _helper.wait(5)
    assert time.monotonic() - began < 2
    _helper.SEEN.clear()


def opencode_there(home):
    """OpenCode's own list as it is on the EVO, with a chat at work, its subagent, and older ones that rest."""
    folder = home / ".local/share/opencode"
    folder.mkdir(parents=True)
    db = sqlite3.connect(folder / "opencode.db")
    db.executescript(
        "create table session (id, parent_id, title, directory, time_created, time_updated);"
        "create table message (id, session_id, time_created, data);"
        "create table part (id, message_id, session_id, time_created, time_updated, data);"
    )
    now = int(time.time() * 1000)
    for id, parent, ago, over in (
        ("ses_busy", None, 60_000, None),
        ("ses_below", "ses_busy", 5_000, None),
        ("ses_over", "ses_busy", 4_000, 1),
        ("ses_rest1", None, 1_000, 1),
        ("ses_rest2", None, 2_000, 1),
        ("ses_dead", None, 9_000_000, None),
    ):
        db.execute("insert into session values (?, ?, 'x', '/x', 1, ?)", (id, parent, now - ago))
        reply = {"role": "assistant", "modelID": "fast", "time": {"created": 2, "completed": over}}
        for n, data in enumerate(({"role": "user"}, reply)):
            db.execute("insert into message values (?, ?, ?, ?)", (f"{id}{n}", id, n + 7, json.dumps(data)))
        part = {"type": "text", "text": "", "time": {"start": 8}}
        db.execute("insert into part values (?, ?, ?, 8, 8, ?)", (f"{id}p", f"{id}1", id, json.dumps(part)))
    db.commit()
    db.close()


def test_the_other_side_puts_chats_at_work_before_those_that_rest(tmp_path, monkeypatch):
    opencode_there(tmp_path)
    monkeypatch.setattr(_helper, "HOME", str(tmp_path))
    window = {"args": ["opencode"], "parent": 1, "started": time.time() - 9999}
    found = _helper.opencode({5: window, 6: window}, {"opencode_desk": None, "opencode": {}})
    sessions = {s["id"]: s for s in found["sessions"]}
    assert list(sessions) == ["ses_busy", "ses_rest1", "ses_below"]
    assert sessions["ses_below"]["parent_id"] == "ses_busy" and sessions["ses_busy"]["asked"] == 7
    [part] = sessions["ses_busy"]["messages"][0]["data"]["content"]
    assert part == {"type": "text", "text": "", "time": {"created": 8, "completed": None}}
    assert _helper.opencode({5: window}, {"opencode_desk": None, "opencode": {}})["sessions"][0]["id"] == "ses_busy"
    _helper.SEEN.clear()
