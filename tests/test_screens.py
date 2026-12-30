import json
import time

from talk_site import CHUDLING, DESKTOP, SHOP, Site, stamp

from bullpen.screens import MOST_LINES, last_lines


def step(kind, text="", **more):
    return {"kind": kind, "text": text, "title": text, "at": None, "tool": "X", "result": "", "failed": False} | more


def test_the_newest_lines_stand_in_their_order_and_thoughts_are_left_out():
    steps = [
        step("did", "Run the tests", running=True),
        step("said", "**Done** with `it`"),
        step("thought", "Hm"),
        step("did", "Edit a.py", failed=True),
        step("told", "Go\non"),
    ]
    assert last_lines(steps)["lines"] == [
        {"kind": "told", "text": "Go on"},
        {"kind": "failed", "text": "Edit a.py"},
        {"kind": "said", "text": "Done with it"},
        {"kind": "doing", "text": "Run the tests"},
    ]
    assert len(last_lines(step("said", str(n)) for n in range(99))["lines"]) == MOST_LINES


def test_a_password_does_not_get_onto_the_wall():
    assert "hunter2secret" not in json.dumps(last_lines([step("said", "password = hunter2secret")]))


def test_the_wall_has_everybody_and_is_only_sent_when_something_changed(tmp_path, monkeypatch):
    site = Site(tmp_path, monkeypatch.setattr)
    try:
        site.log(SHOP, {"type": "user", "uuid": "u", "timestamp": stamp(), "message": {"content": "Paint it blue"}})
        first = json.loads(site.office.wall(""))
        assert {w["id"] for w in site.workers} == set(first["screens"])
        assert first["screens"][SHOP]["lines"][-1] == {"kind": "told", "text": "Paint it blue"}
        assert first["screens"][CHUDLING]["lines"] and first["screens"][DESKTOP] == {}
        assert json.loads(site.office.wall(first["v"])) == {"v": first["v"]}
        site.answer(SHOP, "It is blue.")
        site.office.state()
        again = json.loads(site.office.wall(first["v"]))
        assert again["screens"][SHOP]["lines"][-1] == {"kind": "said", "text": "It is blue."}
    finally:
        site.close()


def test_forty_agents_are_read_fast_and_the_next_look_reads_nothing(tmp_path, monkeypatch):
    site = Site(tmp_path, monkeypatch.setattr, chudlings=0)
    try:
        for n in range(40):
            id = f"claude:s-many{n}:{100 + n}"
            site.workers.append(dict(site.workers[0], id=id))
            site.transcripts[id] = site.file(id)
            for k in range(300):
                block = [{"type": "text", "text": f"Line {k} " + "word " * 60}]
                message = {"content": block, "stop_reason": "end_turn", "usage": {}}
                site.log(id, {"type": "assistant", "uuid": f"{k}", "timestamp": stamp(), "message": message})
        site.office.state()
        reads = []
        real = site.office.screens.read
        monkeypatch.setattr(site.office.screens, "read", lambda *a: reads.append(a) or real(*a))
        began = time.perf_counter()
        body = site.office.wall("")
        first = time.perf_counter() - began
        assert len(reads) >= 40 and len(body) < 120_000
        reads.clear()
        began = time.perf_counter()
        site.office.wall("")
        print(f"first {first * 1000:.0f} ms, then {(time.perf_counter() - began) * 1000:.0f} ms, {len(body)} bytes")
        assert not [r for r in reads if "s-many" in str(r)]
    finally:
        site.close()
