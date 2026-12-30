import hashlib
import json
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from bullpen import server as web
from bullpen.ending import StillOpen
from bullpen.history import memories
from bullpen.memorizer import CannotMemorize, Memorizer, ask_claude, fenced, safe_name, working_folder
from bullpen.server import Office, Server, answering, make_handler

SECRET = "sk-ant-abcdefghijklmnop1234567890"
AT = "2026-01-05T09:00:00.000Z"


def lines(path: Path, rows: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return path


def person(id="claude:s1:7", kind="claude", name="Fix the shop", state="idle", **more):
    return {"id": id, "kind": kind, "name": name, "state": state, "detail": {"model": "m"}} | more


def claude(home: Path) -> Path:
    use = {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "pytest", "description": "Run tests"}}
    came = {"type": "tool_result", "tool_use_id": "t1", "content": "2 passed"}
    path = lines(
        home / ".claude/projects/p/s1.jsonl",
        [
            {
                "type": "user",
                "timestamp": AT,
                "cwd": "D:/dev/projects/shop",
                "message": {"content": f"Fix it. API_KEY={SECRET}"},
            },
            {"type": "assistant", "timestamp": AT, "message": {"content": [use]}},
            {"type": "user", "timestamp": AT, "message": {"content": [came]}},
            {
                "type": "assistant",
                "timestamp": AT,
                "message": {"content": [{"type": "text", "text": "Fixed ```it```"}]},
            },
        ],
    )
    lines(home / ".claude/projects/p/s1/subagents/agent-a.jsonl", [{"type": "user", "message": {"content": "Look"}}])
    return path


def codex(home: Path) -> Path:
    said = {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "Done here"}]}
    asked = {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Port it"}]}
    rows = [{"timestamp": AT, "type": "session_meta", "payload": {"cwd": "D:/dev/tools/port"}}]
    return lines(
        home / "rollout.jsonl", rows + [{"timestamp": AT, "type": "response_item", "payload": p} for p in (asked, said)]
    )


def opencode(home: Path) -> None:
    path = home / ".local/share/opencode/opencode.db"
    path.parent.mkdir(parents=True)
    db = sqlite3.connect(path)
    db.execute("create table session_v2 (id, parent_id, time_busy, time_idle, directory)")
    db.execute("insert into session_v2 values ('ses', null, 1, 2, 'D:/dev/scratch/bot')")
    db.execute("create table session_part (message_id, ordinal, data)")
    db.execute("create table session_message (id, session_id, type, seq, time_created, data)")
    for n, (kind, data) in enumerate(
        [("user", {"text": "Build a bot"}), ("assistant", {"content": [{"type": "text", "text": "Built"}]})]
    ):
        db.execute(
            "insert into session_message values (?, 'ses', ?, ?, 1767600000000, ?)",
            (f"m{n}", kind, n, json.dumps(data)),
        )
    db.commit()
    db.close()


class Writer:
    def __init__(self):
        self.read = []

    def __call__(self, prompt):
        self.read.append(json.loads(prompt))
        return {"summary": "The shop is\nfixed.", "handoff": "## Goal\n\nFix the shop."}


def finish(m: Memorizer, *args) -> dict:
    return wait_for(m.start(*args))


def wait_for(job: dict) -> dict:
    until = time.monotonic() + 10
    while job["state"] in ("reading", "writing"):
        assert time.monotonic() < until
        time.sleep(0.01)
    return job


def fingerprint(home: Path) -> dict:
    files = [f for f in home.rglob("*") if f.is_file() and "Bullpen Memories" not in f.parts]
    return {f: (hashlib.sha256(f.read_bytes()).hexdigest(), f.stat().st_mtime_ns) for f in files}


def test_a_claude_session_is_filed_whole_and_left_as_it_was(tmp_path):
    path, before = claude(tmp_path), fingerprint(tmp_path)
    write = Writer()
    job = finish(Memorizer(tmp_path, write), person(), path, "shop")
    assert (job["state"], job["note"]) == ("saved", "The shop is fixed.")
    folder = Path(job["folder"])
    assert folder.parent == tmp_path / "Bullpen Memories/shop"
    assert sorted(f.name for f in folder.iterdir()) == ["details.json", "handoff.md", "original.zip", "transcript.md"]
    said = (folder / "transcript.md").read_text(encoding="utf-8")
    assert said.index("Fix it.") < said.index("pytest") < said.index("2 passed") < said.index("Fixed ```it```")
    with zipfile.ZipFile(folder / "original.zip") as z:
        assert z.namelist() == ["s1.jsonl", "s1/subagents/agent-a.jsonl"]
        assert z.read("s1.jsonl") == path.read_bytes()
    details = json.loads((folder / "details.json").read_text(encoding="utf-8"))
    assert (details["folder"], details["resume"]) == ("D:/dev/projects/shop", "claude --resume s1")
    handoff = (folder / "handoff.md").read_text(encoding="utf-8")
    assert "claude --resume s1" in handoff and "Fix the shop." in handoff
    index = (tmp_path / "Bullpen Memories/INDEX.md").read_text(encoding="utf-8")
    assert "[Fix the shop](<shop/" in index and index.endswith("The shop is fixed.\n")
    assert fingerprint(tmp_path) == before


def test_claude_never_reads_a_key(tmp_path):
    write = Writer()
    finish(Memorizer(tmp_path, write), person(name=f"Use {SECRET}"), claude(tmp_path), "shop")
    [read] = write.read
    assert SECRET not in json.dumps(read) and read["asked"][0].startswith("Fix it.")
    assert [next(iter(s)) for s in read["latest_steps"]] == ["told", "did", "said"]


def test_a_codex_session(tmp_path):
    job = finish(Memorizer(tmp_path, Writer()), person("codex:c1", "codex"), codex(tmp_path), None)
    folder = Path(job["folder"])
    assert folder.parent.name == "No project"
    details = json.loads((folder / "details.json").read_text(encoding="utf-8"))
    assert (details["folder"], details["resume"]) == ("D:/dev/tools/port", "codex resume c1")
    assert "Done here" in (folder / "transcript.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("id", ["opencode:ses", "opencode:"])
def test_an_opencode_session(tmp_path, id):
    opencode(tmp_path)
    before = fingerprint(tmp_path)
    folder = Path(finish(Memorizer(tmp_path, Writer()), person(id, "opencode"), None, "bot")["folder"])
    details = json.loads((folder / "details.json").read_text(encoding="utf-8"))
    assert (details["folder"], details["session"]) == ("D:/dev/scratch/bot", "ses")
    with zipfile.ZipFile(folder / "original.zip") as z:
        assert [r["data"].get("text") for r in json.loads(z.read("ses.json"))] == ["Build a bot", None]
    assert fingerprint(tmp_path) == before


def test_a_long_session_is_kept_whole_and_read_in_part(tmp_path):
    rows = [{"type": "user", "timestamp": AT, "message": {"content": f"Step {i} {'x' * 900}"}} for i in range(8000)]
    write = Writer()
    job = finish(Memorizer(tmp_path, write), person(), lines(tmp_path / "s1.jsonl", rows), None)
    assert (Path(job["folder"]) / "transcript.md").read_text(encoding="utf-8").count("## Told") == 8000
    [read] = write.read
    assert read["asked"][0].startswith("Step 0 ") and read["asked"][-1].startswith("Step 7999 ")
    assert read["steps_left_out"] > 7000 and len(json.dumps(read)) < 300_000


@pytest.mark.parametrize(
    "name", ["..\\..\\Windows", "../../up", "C:\\x", "CON", "nul.txt", "a" * 400, " . . ", "x\0y\u202e", "](<..>)"]
)
def test_no_name_leads_out_of_the_folder(tmp_path, name):
    m = Memorizer(tmp_path, Writer())
    folder = Path(finish(m, person(name=name), claude(tmp_path), name)["folder"])
    assert folder.resolve().parent.parent == (tmp_path / "Bullpen Memories").resolve()
    assert (tmp_path / "Bullpen Memories/INDEX.md").read_text(encoding="utf-8").count("\n") == 1
    assert safe_name(name) == safe_name(safe_name(name)) or safe_name(name).startswith("_")


@pytest.mark.parametrize(
    "who",
    [
        {"state": "working"},
        {"state": "waiting"},
        {"state": "open"},
        {"stale": 5},
        {"id": "claude-sub:a"},
        {"id": "ollama:x"},
    ],
)
def test_only_someone_idle_with_a_session_fits(tmp_path, who):
    m = Memorizer(tmp_path, Writer())
    with pytest.raises(CannotMemorize):
        m.start(person(**who), claude(tmp_path), None)
    assert m.jobs == [] and not m.root.exists()


def test_without_claude_the_transcript_is_still_saved_and_it_says_so(tmp_path):
    def fails(prompt):
        raise CannotMemorize("Claude is over its limit")

    job = finish(Memorizer(tmp_path, fails), person(), claude(tmp_path), "shop")
    assert job["state"] == "partly" and "no handoff: Claude is over its limit" in job["note"]
    assert sorted(f.name for f in Path(job["folder"]).iterdir()) == ["details.json", "original.zip", "transcript.md"]


def test_nothing_half_done_looks_finished(tmp_path):
    job = finish(Memorizer(tmp_path, Writer()), person(), tmp_path / "gone.jsonl", None)
    assert (job["state"], job["folder"]) == ("failed", None) and "no longer there" in job["note"]
    empty = finish(Memorizer(tmp_path, Writer()), person(), lines(tmp_path / "e.jsonl", []), None)
    assert empty["state"] == "failed" and "empty" in empty["note"]


def test_one_agent_is_not_memorized_twice_at_once(tmp_path):
    go = threading.Event()
    m = Memorizer(tmp_path, lambda prompt: go.wait(10) and Writer()(prompt))
    path = claude(tmp_path)
    m.start(person(), path, None)
    with pytest.raises(CannotMemorize, match="right now"):
        m.start(person(), path, None)
    go.set()


def test_a_fence_is_longer_than_any_in_the_text():
    assert fenced("a ```` b").startswith("`````\n")


def test_claude_is_not_asked_through_a_command_script(monkeypatch):
    monkeypatch.setattr("bullpen.memorizer.shutil.which", lambda name: r"C:\x\claude.cmd")
    with pytest.raises(CannotMemorize):
        ask_claude("{}")


# The server ------------------------------------------------------------------


@pytest.fixture
def office(tmp_path, monkeypatch):
    class Fake:
        home, transcripts = tmp_path, {"claude:s1:7": claude(tmp_path)}

        def snapshot(self):
            return {"workers": [person(), person("claude:s2:8", state="working")]}

    monkeypatch.setattr("bullpen.board.folder_exists", lambda *a: True)
    opened = []
    monkeypatch.setattr(web.os, "startfile", opened.append, raising=False)
    o = Office(Fake(), memorizer=Memorizer(tmp_path, Writer()))
    monkeypatch.setattr("bullpen.server.ANSWER_LOG", tmp_path / "log" / "answers.jsonl")
    sending, api = answering(o)
    look = Server(("127.0.0.1", 0), make_handler(o, api))
    for s in (sending, look):
        threading.Thread(target=s.serve_forever, daemon=True).start()
    o.host, o.token, o.look_host, o.opened = api.host, api._token, f"127.0.0.1:{look.server_port}", opened
    yield o
    for s in (sending, look):
        s.shutdown()
        s.server_close()


def post(office, path, body, host=None, **changed):
    host = host or office.host
    headers = {"Host": host, "Origin": f"http://{host}", "X-Bullpen": "1", "X-Bullpen-Token": office.token}
    headers |= {"Content-Type": "application/json"} | {k.replace("_", "-"): v for k, v in changed.items()}
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    ask = urllib.request.Request(f"http://{host}{path}", data, {k: v for k, v in headers.items() if v is not None})
    try:
        with urllib.request.urlopen(ask) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def test_the_page_can_file_someone_and_open_the_folder(office):
    status, body = post(office, "/api/memorize", {"id": "claude:s1:7"})
    assert status == 200
    until = time.monotonic() + 10
    while office.memorizer.jobs[0]["state"] != "saved" and time.monotonic() < until:
        time.sleep(0.01)
    office.taken = 0
    [job] = json.loads(office.state())["memories"]
    assert job["state"] == "saved"
    assert post(office, "/api/memorize/open", {"n": json.loads(body)["n"]})[0] == 200
    assert office.opened == [Path(job["folder"])]
    for n in (99, "1", None, True, "C:\\Windows"):
        assert post(office, "/api/memorize/open", {"n": n})[0] == 409
    assert set(office.opened) == {Path(job["folder"])}


def test_the_busy_and_the_unknown_are_refused_in_words(office):
    status, body = post(office, "/api/memorize", {"id": "claude:s2:8"})
    assert (status, json.loads(body)["message"]) == (409, "It is not idle. Try again when it has finished.")
    assert post(office, "/api/memorize", {"id": ["x"]})[0] == 409


@pytest.mark.parametrize(
    "changed",
    [
        {"Origin": None},
        {"Origin": "http://evil.example"},
        {"Origin": "null"},
        {"X_Bullpen_Token": None},
        {"X_Bullpen_Token": "wrong"},
        {"Host": "evil.example"},
    ],
)
def test_no_other_website_can_do_it(office, changed):
    assert post(office, "/api/memorize", {"id": "claude:s1:7"}, **changed)[0] == 403
    assert office.memorizer.jobs == []


def test_the_page_to_look_at_cannot_memorize(office):
    for path, body in (("/api/memorize", {"id": "claude:s1:7"}), ("/api/memorize/open", {"n": 1})):
        assert post(office, path, body, host=office.look_host)[0] == 404
    assert office.memorizer.jobs == [] and office.opened == []


def test_odd_requests_are_refused(office):
    for body in (b"[1]", b"{", b"[" * 4000, b"\xff"):
        assert post(office, "/api/memorize", body)[0] == 400
    assert post(office, "/api/memorize", b"{}" + b" " * 70_000)[0] == 413
    assert post(office, "/api/memorize", {"id": "claude:s1:7", "x": 1})[0] == 400
    assert post(office, "/api/state", {})[0] == 404
    assert office.memorizer.jobs == []


HOSTILE = "![x](https://evil.example/?a) <img src=https://evil.example>"


def test_nothing_that_an_agent_or_a_model_wrote_loads_when_a_memory_is_opened(tmp_path):
    from bullpen.history import memories, page

    def write(prompt):
        return {"summary": f"Done {HOSTILE}", "handoff": f"## Goal\n\n{HOSTILE}"}

    m = Memorizer(tmp_path, write)
    job = finish(m, person() | {"name": f"Till {HOSTILE}"}, claude(tmp_path), "shop")
    texts = [(Path(job["folder"]) / f).read_text(encoding="utf-8") for f in ("handoff.md", "transcript.md")]
    for text in [*texts, (m.root / "INDEX.md").read_text(encoding="utf-8")]:
        assert "evil.example" in text and not re.search(r"(?<!\\)(<img|!\[)", text)
    [saved] = memories(m.root)["memories"]
    assert saved["summary"] == f"Done {HOSTILE}" and HOSTILE in page(m.root, saved["key"], "handoff")["text"]


def slow(tmp_path, closed):
    go = threading.Event()

    def write(prompt):
        go.wait(10)
        return Writer()(prompt)

    return go, Memorizer(tmp_path, write, lambda home, worker, unchanged: closed.append(worker["id"]))


def test_the_user_can_keep_it_open_while_it_is_being_saved(tmp_path):
    closed = []
    go, m = slow(tmp_path, closed)
    job = m.start(person(), claude(tmp_path), "shop")
    assert job["keep"] == "yes" and m.keep(job["n"])["keep"] == "kept"
    go.set()
    wait_for(job)
    assert closed == [] and job["state"] == "saved" and not job["closed"]
    assert job["note"].endswith("It is still open, as you asked.") and job["keep"] is None
    with pytest.raises(CannotMemorize, match="too late"):
        m.keep(job["n"])


def test_once_the_closing_begins_nobody_is_told_that_it_stays(tmp_path):
    asked = []

    def close(home, worker, unchanged):
        with pytest.raises(CannotMemorize, match="too late"):
            m.keep(1)
        asked.append(worker["id"])

    m = Memorizer(tmp_path, Writer(), close)
    job = finish(m, person(), claude(tmp_path), "shop")
    assert asked == ["claude:s1:7"] and job["closed"] and job["keep"] is None


def sits(office, stage="asking", here=True):
    held = {"stage": stage, "people": [{"id": "claude:s1:7", "here": here}]}
    office.meeting = SimpleNamespace(status=lambda: held)
    return held


def test_nobody_in_a_meeting_is_memorized_or_closed(office, monkeypatch):
    sits(office)
    status, said = post(office, "/api/memorize", {"id": "claude:s1:7"})
    assert status == 409 and "in a meeting" in json.loads(said)["message"] and office.memorizer.jobs == []
    ended = []
    monkeypatch.setattr("bullpen.server.close", lambda *a: ended.append(a))
    with pytest.raises(StillOpen, match="in a meeting now"):
        office.close(office.collector.home, person(), lambda: True)
    assert ended == []


@pytest.mark.parametrize("stage, here", [("done", True), ("stopped", True), ("asking", False)])
def test_a_meeting_that_is_over_or_was_left_holds_nobody(office, stage, here):
    sits(office, stage, here)
    assert post(office, "/api/memorize", {"id": "claude:s1:7"})[0] == 200


def test_the_page_can_keep_one_open(office):
    asked = []
    office.memorizer.keep = lambda n: asked.append(n) or {"n": n, "keep": "kept"}
    assert post(office, "/api/memorize/keep", {"n": 3})[0] == 200 and asked == [3]
    del office.memorizer.keep
    for n in (3, "1", None, True):
        assert post(office, "/api/memorize/keep", {"n": n})[0] == 409


def test_a_name_with_a_hash_or_part_at_its_end_is_still_found(tmp_path):
    m = Memorizer(tmp_path, lambda text: {"summary": "Done.", "handoff": "x"})
    path = claude(tmp_path)
    for name in ("Fix #12", "Resume download.part"):
        m.memorize({"keep": None}, person(name=name), path, "shop")
    assert "Fix %2312>)" in (m.root / "INDEX.md").read_text(encoding="utf-8")
    assert sorted(x["title"] for x in memories(m.root)["memories"]) == ["Fix #12", "Resume download.part"]


def test_it_goes_on_in_the_folder_where_it_began(tmp_path):
    path = claude(tmp_path)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"type": "user", "cwd": "D:/dev/projects/shop/src", "message": {"content": "On"}}) + "\n")
    assert working_folder(person(), path, tmp_path, "s1") == "D:/dev/projects/shop"
