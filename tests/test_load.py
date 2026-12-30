import http.client
import json
import os
import socket
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from bullpen import collect
from bullpen import load as module
from bullpen.collect import Collector
from bullpen.far import _helper
from bullpen.far.computers import chip_load, system_load
from bullpen.load import LONGEST, History, Load, points
from bullpen.server import Office, Server, make_handler

GB = 2**30
CARD = {"name": "Card", "util": 30, "used": 4096, "total": 16384}


def figures(value):
    return dict.fromkeys(module.FIELDS, value)


@pytest.fixture
def load(tmp_path, monkeypatch):
    collector = Collector(tmp_path)
    collector.read_gpu = lambda: CARD
    far = SimpleNamespace(name="EVO", slug="evo", measured=(0.0, None, None))
    monkeypatch.setattr(module.psutil, "virtual_memory", lambda: SimpleNamespace(total=64 * GB, available=48 * GB))
    monkeypatch.setattr(module.psutil, "cpu_percent", lambda: 12.0)
    load = Load(collector)
    load.far = [(far, History(far.name))]
    return load


def test_a_time_without_readings_is_left_out_and_one_without_a_figure_says_none():
    rows = [(100, 10, 1, 1, None), (102, 20, 1, 1, None), (111, 50, 1, 1, 7)]
    assert points(rows, 5) == [[100, 15, 1, 1, None], [110, 50, 1, 1, 7]]


def test_now_is_the_latest_reading_on_every_range_and_not_an_average():
    history = History("x")
    for at, value in ((1000, 0), (1005, 0), (1010, 90)):
        history.add(at, figures(value), {})
    for seconds in module.RANGES:
        seen = history.view(seconds, 1011)
        assert seen["now"] == (90,) * 4 and seen["peak"] == [90] * 4 and seen["average"] == [30] * 4
    assert history.view(3600, 1011)["points"][-1][1] < 90


def test_an_average_is_never_shown_above_the_peak():
    history = History("x")
    for at in (1000, 1005):
        history.add(at, figures(54.46), {})
    seen = history.view(900, 1006)
    assert round(seen["average"][0]) == round(seen["peak"][0]) == 54


def test_an_old_reading_is_not_called_now():
    history = History("x")
    assert history.view(900, 0)["now"] is None and history.view(900, 0)["peak"] == [None] * 4
    history.add(1000, figures(5), {})
    seen = history.view(900, 1100)
    assert seen["now"] is None and seen["last"] == 1000


def test_more_than_a_day_is_forgotten():
    history = History("x")
    history.add(0, figures(1), {})
    history.add(LONGEST + 1, figures(1), {})
    assert len(history.rows) == 1


def test_a_clock_that_was_wrong_leaves_nothing_behind_once_it_is_right():
    history = History("x")
    for at in (1000, 9_000_000, 9_000_005, 1005):
        history.add(at, {"cpu": 1}, {})
    assert [r[0] for r in history.rows] == [1005]
    history.add(1010, {"cpu": 1}, {})
    assert len(history.view(900, 1010)["points"]) == 2


def test_this_pc_and_the_others_are_measured_and_nothing_counts_twice(load):
    load.look(1000)
    [(far, history)] = load.far
    assert not history.rows
    far.measured = (
        time.monotonic(),
        {"busy": 80, "used": 30 * GB, "total": 120 * GB},
        {"cpu": None, "used": 60 * GB, "total": 120 * GB},
    )
    load.look(1005)
    load.look(1010)
    assert load.here.rows[0] == (1000, 12.0, 30, 25, 25)
    assert list(history.rows) == [(1005, None, 80, 50, 25)]


def test_a_silent_graphics_card_hides_no_other_figure(load):
    def silent():
        raise ValueError("no card")

    load.collector.read_gpu = silent
    load.look(1000)
    assert load.here.rows[0] == (1000, 12.0, None, 25, None)


def test_figures_that_only_stand_in_are_a_gap(load, monkeypatch):
    monkeypatch.setattr(collect, "GPU_EVERY_SECONDS", 0)
    load.look(1000)

    def slow():
        raise subprocess.TimeoutExpired("nvidia-smi", 5)

    load.collector.read_gpu = slow
    load.look(1005)
    assert load.collector._gpu[1] == CARD
    assert [row[2] for row in load.here.rows] == [30, None]


def test_one_slow_answer_counts_once_for_everybody_who_asks(tmp_path, monkeypatch):
    collector, begun = Collector(tmp_path), threading.Event()
    collector._gpu = (time.monotonic() - 1000, CARD, None)

    def slow():
        begun.set()
        time.sleep(0.2)
        raise subprocess.TimeoutExpired("nvidia-smi", 5)

    collector.read_gpu = slow
    first = threading.Thread(target=collector.gpu)
    first.start()
    begun.wait(5)
    assert collector.gpu() == CARD
    first.join()
    assert collector._gpu[2] is None


def test_a_reading_from_before_the_pc_slept_is_not_called_new(load):
    [(far, history)] = load.far
    far.measured = (time.monotonic() - 8 * 3600, {"busy": 97, "used": 1, "total": 2}, None)
    load.look(time.time())
    assert not history.rows


def test_a_second_start_leaves_the_copies_of_the_first(tmp_path):
    copy = tmp_path / ".bullpen" / "far" / "evo" / "kept.jsonl"
    copy.parent.mkdir(parents=True)
    copy.write_text("x")
    (tmp_path / ".bullpen" / "computers.json").write_text('[{"name": "EVO", "ssh": "nobody.invalid"}]')
    env = os.environ | dict.fromkeys(("USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA"), str(tmp_path))
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        code = "from bullpen.server import main; main()"
        run = [sys.executable, "-c", code, "--no-browser", "--port", str(taken.getsockname()[1])]
        done = subprocess.run(run, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    assert done.returncode and b"Error" in done.stderr
    assert copy.exists()


@pytest.mark.parametrize("busy", [-1, 101, "5", None, float("nan"), True])
def test_odd_shares_from_another_computer_are_refused(busy):
    with pytest.raises(ValueError):
        chip_load({"busy": busy, "used": 1, "total": 2})


@pytest.mark.parametrize(("used", "total"), [(3, 2), (-1, 2), (0, 0), (1, 1 << 60), ("1", 2), (1.5, 2)])
def test_odd_amounts_of_memory_are_refused(used, total):
    with pytest.raises(ValueError):
        system_load({"cpu": 1, "used": used, "total": total})


def test_the_helper_reads_the_processor_between_two_looks(monkeypatch):
    files = {"/proc/meminfo": b"MemTotal: 100 kB\nMemFree: 1 kB\nMemAvailable: 40 kB\n"}
    monkeypatch.setattr(_helper, "read", files.__getitem__)
    monkeypatch.setattr(_helper, "TICKS", {})
    files["/proc/stat"] = b"cpu 0 0 0 0 0 0 0 0 0 0\ncpu0 1\n"
    assert _helper.system({}, {}) == {"cpu": None, "used": 60 * 1024, "total": 100 * 1024}
    files["/proc/stat"] = b"cpu 20 0 5 70 5 0 0 0 20 0\ncpu0 1\n"
    assert _helper.system({}, {})["cpu"] == pytest.approx(25)
    files["/proc/stat"] = b"cpu 9020 0 5 70 4 0 0 0 20 0\ncpu0 1\n"
    assert _helper.system({}, {})["cpu"] == 100


def test_a_light_look_reads_nothing_but_the_load(monkeypatch, capsys):
    def never(*_):
        raise AssertionError("looked at more than the load")

    for name in ("processes", "claude", "ollama", "opencode", "comfyui"):
        monkeypatch.setattr(_helper, name, never)

    def machine(procs, ask):
        return {"busy": 1}

    def system(procs, ask):
        return {"cpu": 2}

    monkeypatch.setattr(_helper, "machine", machine)
    monkeypatch.setattr(_helper, "system", system)
    monkeypatch.setattr(sys, "stdin", ['{"only": "load"}\n'])
    _helper.main()
    assert json.loads(capsys.readouterr().out) == {"machine": {"busy": 1}, "system": {"cpu": 2}, "errors": {}}


@pytest.mark.parametrize(
    ("path", "host", "status"),
    [
        ("/api/load?seconds=900", None, 200),
        ("/api/load?seconds=900", "evil.example", 403),
        ("/api/load?seconds=901", None, 404),
        ("/api/load", None, 404),
    ],
)
def test_the_page_can_ask_for_it(tmp_path, path, host, status):
    office = Office(Collector(tmp_path))
    office.load.here.add(time.time(), figures(5), {"ram": GB})
    server = Server(("127.0.0.1", 0), make_handler(office))
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    try:
        connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
        connection.request("GET", path, headers={"Host": host} if host else {})
        answer = connection.getresponse()
        body = answer.read()
        assert answer.status == status
        if status == 200:
            [here] = json.loads(body)["computers"]
            assert here["name"] == "This PC" and here["now"] == [5] * 4 and here["totals"] == {"ram": GB}
        connection.close()
    finally:
        server.shutdown()
        server.server_close()
