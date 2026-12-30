"""The installed Claude Code with an empty home folder, a made-up key and an API on this PC.

Nothing here uses the user's login, settings, sessions or plan.
"""

import json
import os
import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import psutil

from bullpen.answer import console

EXE = shutil.which("claude.exe") or next(iter(Path.home().glob(".local/bin/claude.exe")), None)
KEY = "sk-ant-api03-" + "invented-" * 8


class Api:
    """Takes down every request. Answers a message with "Reply 1", "Reply 2" and so on."""

    def __init__(self):
        self.bodies = []
        api = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                if not self.path.split("?")[0].endswith("/messages"):
                    return self.answer(b'{"input_tokens": 1}', "application/json")
                api.bodies.append(body)
                self.answer(reply(f"Reply {len(api.bodies)}").encode(), "text/event-stream")

            def do_GET(self):
                self.answer(b"{}", "application/json")

            do_HEAD = do_GET

            def answer(self, out, kind):
                self.send_response(200)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(out)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def reply(text: str) -> str:
    usage = {"input_tokens": 1, "output_tokens": 1}
    message = {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-haiku-4-5", "content": []}
    message |= {"stop_reason": None, "stop_sequence": None, "usage": usage}
    events = [
        {"type": "message_start", "message": message},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None}, "usage": usage},
        {"type": "message_stop"},
    ]
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)


def surroundings(home: Path, api: Api) -> dict[str, str]:
    return {
        "ANTHROPIC_BASE_URL": api.url,
        "ANTHROPIC_API_KEY": KEY,
        "USERPROFILE": str(home),
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "DISABLE_AUTOUPDATER": "1",
    }


class Terminals:
    """Hidden windows with Claude Code. Closes only those it opened."""

    def __init__(self, home: Path, api: Api):
        self.home, self.shells, self.started = home, [], []
        self.folder = home / "empty"
        self.folder.mkdir()
        (home / ".claude").mkdir(exist_ok=True)
        trusted = {"hasTrustDialogAccepted": True, "hasCompletedProjectOnboarding": True}
        known = {"hasCompletedOnboarding": True, "theme": "dark", "customApiKeyResponses": {"approved": [KEY[-20:]]}}
        known["projects"] = {self.folder.as_posix(): trusted, str(self.folder): trusted}
        (home / ".claude.json").write_text(json.dumps(known), "utf-8")
        dropped = ("CLAUDE", "ANTHROPIC", "BULLPEN")
        self.env = {k: v for k, v in os.environ.items() if not k.upper().startswith(dropped)}
        self.env |= surroundings(home, api)

    def open(self, *more: str, size=(120, 40)) -> dict:
        """Starts one session and returns it as an agent of the office."""
        command = [str(EXE), "--strict-mcp-config", "--tools", "", "--model", "haiku", "--permission-mode", "manual"]
        line = f"mode con cols={size[0]} lines={size[1]} & {subprocess.list2cmdline([*command, *more])}"
        hidden = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE)
        self.shells.append(
            subprocess.Popen(
                f'cmd.exe /d /s /c "{line}"',
                cwd=self.folder,
                env=self.env,
                creationflags=subprocess.CREATE_NEW_CONSOLE,
                startupinfo=hidden,
            )
        )
        shell = psutil.Process(self.shells[-1].pid)
        found = until(lambda: [p for p in shell.children() if _called(p) == "claude.exe"])
        self.started.append(found[0])
        os.environ[console.ALLOWLIST] = ",".join(str(p.pid) for p in self.started)
        return self.agent(found[0])

    def agent(self, process: psutil.Process) -> dict:
        file = self.home / f".claude/sessions/{process.pid}.json"

        def session():
            try:
                return json.loads(file.read_text("utf-8"))["sessionId"]
            except (FileNotFoundError, json.JSONDecodeError):
                return None

        id = f"claude:{until(session)}:{process.pid}"
        return {"id": id, "name": f"Window {len(self.started)}", "kind": "claude", "state": "idle"} | {
            "detail": {"pid": process.pid}
        }

    def screen(self, agent: dict) -> str:
        process = psutil.Process(agent["detail"]["pid"])
        return "\n".join(console.read_screen(process.pid, process.create_time()))

    def close(self):
        for shell in self.shells:
            if shell.poll() is None:
                for p in psutil.Process(shell.pid).children(recursive=True):
                    p.kill()
                shell.kill()
            shell.wait()


def _called(process: psutil.Process) -> str | None:
    try:
        return process.name().lower()
    except psutil.NoSuchProcess:  # `mode` runs before Claude Code and may end while it is looked at
        return None


def until(check, seconds=40):
    deadline = time.monotonic() + seconds
    while not (found := check()):
        assert time.monotonic() < deadline, "Claude Code did not get there in time"
        time.sleep(0.1)
    return found
