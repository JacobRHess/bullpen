"""From an HTTP request to real consoles and back, with stand-ins for Claude Code."""

import http.client
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

import bullpen.answer
from bullpen.answer import console
from bullpen.answer.http import TOKEN_HEADER
from bullpen.answer.service import AnswerService
from bullpen.manager.broadcast import Broadcast
from bullpen.manager.http import OfficeApi
from bullpen.manager.manager import Manager

TARGET = Path(__file__).with_name("loudspeaker_target.py")
PLACES = (Path(bullpen.answer.__file__).parents[2] / "tests", Path(__file__).parent)
SCREENS = next(p / "fixtures/claude" for p in PLACES if (p / "fixtures/claude").is_dir())


@pytest.fixture
def sessions(tmp_path, monkeypatch):
    (tmp_path / ".claude/sessions").mkdir(parents=True)
    (tmp_path / ".claude/projects/x").mkdir(parents=True)
    hidden = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE)
    started = {}
    monkeypatch.setenv(console.ALLOWLIST, "")
    try:
        for sid, mode in (("s-ann", "idle"), ("s-bob", "idle"), ("s-eve", "prompt")):
            command = [sys._base_executable, str(TARGET), str(tmp_path), sid, str(SCREENS), mode]
            started[sid] = subprocess.Popen(command, creationflags=subprocess.CREATE_NEW_CONSOLE, startupinfo=hidden)
        monkeypatch.setenv(console.ALLOWLIST, ",".join(str(p.pid) for p in started.values()))
        deadline = time.monotonic() + 15
        while len(list((tmp_path / ".claude/sessions").iterdir())) < len(started):
            assert all(p.poll() is None for p in started.values())
            assert time.monotonic() < deadline
            time.sleep(0.05)
        yield tmp_path, {sid: p.pid for sid, p in started.items()}
    finally:
        for p in started.values():
            p.kill()
            p.wait()


def test_ask_everyone(sessions):
    home, pids = sessions
    outsider = {"id": f"claude:s-out:{os.getpid()}", "detail": {"pid": os.getpid()}}
    workers = [{"id": f"claude:{s}:{pid}", "detail": {"pid": pid}} for s, pid in pids.items()]
    workers = [w | {"name": w["id"], "kind": "claude", "state": "idle"} for w in [*workers, outsider]]
    service = AnswerService(lambda: {"workers": workers}, home / "answers.log", home)
    broadcast = Broadcast(service, lambda: {"workers": workers}, home)
    manager = Manager(lambda: {"workers": workers}, home, broadcast, run=pytest.fail)

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            api.handle_post(self)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    api = OfficeApi(service, f"127.0.0.1:{server.server_port}", broadcast, manager)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()

    def post(route, **body):
        connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=60)
        origin = f"http://127.0.0.1:{server.server_port}"
        headers = {"Origin": origin, "Content-Type": "application/json", "X-Bullpen": "1", TOKEN_HEADER: api._token}
        connection.request("POST", f"/api/loudspeaker/{route}", json.dumps(body), headers)
        return json.loads(connection.getresponse().read())

    try:
        ann, bob, eve, out = post("audience")["agents"]
        assert (ann["can"], bob["can"], eve["can"], out["can"]) == (True, True, False, False)
        assert "waiting for your answer" in eve["why"]

        began = time.monotonic()
        first = post("send", ids=None, text="How is it going?")["id"]
        assert post("send", ids=None, text="How is it going?")["id"] == first
        assert time.monotonic() - began < 1
        deadline = time.monotonic() + 40
        items = []
        while not items or not all(i["replyDone"] for i in items):
            assert time.monotonic() < deadline, items
            time.sleep(0.1)
            items = post("status", id=first)["items"]
        ann, bob, eve, out = items
        assert (ann["result"], ann["reply"]) == ("sent", "Reply from s-ann"), items
        assert (bob["result"], bob["reply"]) == ("sent", "Reply from s-bob")
        assert (eve["result"], eve["reply"]) == ("skipped", None)
        assert (out["result"], out["reply"]) == ("skipped", None)
        assert not (home / "touched").exists()
        for sid in ("s-ann", "s-bob"):
            lines = (home / f".claude/projects/x/{sid}.jsonl").read_text("utf-8").splitlines()
            assert [json.loads(line)["type"] for line in lines] == ["user", "assistant"]
    finally:
        server.shutdown()
        server.server_close()
