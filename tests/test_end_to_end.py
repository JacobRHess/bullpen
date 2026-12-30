"""From an HTTP request to key events in a real console, with a stand-in for Claude Code."""

import http.client
import json
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from bullpen.answer import console
from bullpen.answer.http import TOKEN_HEADER, AnswerApi
from bullpen.answer.service import AnswerService

TARGET = Path(__file__).with_name("service_target.py")
SID = "11111111-2222-3333-4444-555555555555"
CALL = {"type": "tool_use", "id": "a", "name": "Bash", "input": {"command": "echo hi > one.txt"}}


@pytest.fixture
def session(tmp_path, monkeypatch):
    (tmp_path / ".claude/sessions").mkdir(parents=True)
    (tmp_path / ".claude/projects/x").mkdir(parents=True)
    entry = {"type": "assistant", "message": {"content": [CALL]}}
    (tmp_path / f".claude/projects/x/{SID}.jsonl").write_text(json.dumps(entry) + "\n")
    early = tmp_path / "session.json"
    hidden = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE)
    command = [sys._base_executable, str(TARGET), str(early), SID, str(tmp_path / "got.txt")]
    process = subprocess.Popen(command, creationflags=subprocess.CREATE_NEW_CONSOLE, startupinfo=hidden)
    monkeypatch.setenv(console.ALLOWLIST, str(process.pid))
    try:
        deadline = time.monotonic() + 15
        while not early.exists():
            assert process.poll() is None and time.monotonic() < deadline
            time.sleep(0.05)
        assert json.loads(early.read_text())["pid"] == process.pid
        (tmp_path / f".claude/sessions/{process.pid}.json").hardlink_to(early)
        yield tmp_path, process.pid
    finally:
        process.kill()
        process.wait()


def test_answer_a_permission_and_send_a_message(session):
    home, pid = session
    worker = f"claude:{SID}:{pid}"
    state = {"workers": [{"id": worker, "detail": {"pid": pid}}]}
    service = AnswerService(lambda: state, home / "answers.log", home)

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            api.handle_post(self)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    api = AnswerApi(service, f"127.0.0.1:{server.server_port}")
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()

    def post(route, **body):
        connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=60)
        origin = f"http://127.0.0.1:{server.server_port}"
        headers = {"Origin": origin, "Content-Type": "application/json", "X-Bullpen": "1", TOKEN_HEADER: api._token}
        body = json.dumps({"worker": worker} | body)
        connection.request("POST", f"/api/answer/{route}", body, headers)
        return json.loads(connection.getresponse().read())

    try:
        prompt = post("view")["prompt"]
        assert prompt["kind"] == "permission", prompt
        answer = {"fingerprint": prompt["fingerprint"], "option": "1"}
        done = post("reply", **answer)
        assert done["result"] == "sent", done
        assert post("reply", **answer)["result"] == "changed"
        assert done["prompt"]["takes_text"], done
        fingerprint = post("view")["prompt"]["fingerprint"]
        done = post("reply", fingerprint=fingerprint, text="naïve žluťoučký 日本")
        assert done["result"] == "sent", done
        assert (home / "got.txt").read_text("utf-8") == "naïve žluťoučký 日本"
        assert "naïve" not in (home / "answers.log").read_text("utf-8")
    finally:
        server.shutdown()
        server.server_close()
