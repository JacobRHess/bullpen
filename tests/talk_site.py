"""The whole server with invented staff that really answers, for test_talk.py and for a look in the browser:

  uv run python tests/talk_site.py [port] [chudlings]

It touches no real agent: the terminals, OpenCode, Ollama and the helpers are all fakes.
"""

import json
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

from test_broadcast import FakeService, view
from test_crew import Fake
from test_reach import SERVICE, FakeCli, FakeOllama
from test_reach import said as ollama_said

from bullpen import server
from bullpen.crew.reach import Ollama, OpenCode

SHOP, DOCS, STUCK = "claude:s-shop:11", "claude:s-docs:12", "claude:s-stuck:13"
CHUDLING, PORT, ODA, IDLE_OLLAMA = "claude-sub:c1", "codex:t-1", "opencode:ses_one", "ollama"
# Nothing listens on this port. A test once stopped pictures of the real ComfyUI through its usual one.
COMFY, DESKTOP = "comfyui:1", "claude-desktop:5"
ANSWER = "Two things are left: the **card form** and `total.js`. All 42 tests pass."


def worker(id, kind, name, state="idle", **more):
    since = int(time.time() * 1000) - 240_000
    return {"id": id, "kind": kind, "name": name, "state": state, "since": since, "activity": None, "detail": {}} | more


class Terminals(FakeService):
    """Every invented agent reads what it is sent, writes it to its transcript, and answers when told to."""

    def __init__(self, site):
        super().__init__()
        self.site, self.count = site, 0
        self.on_send = self.hear

    def hear(self, id, text):
        self.count += 1
        self.site.log(
            id, {"type": "user", "uuid": f"u{self.count}", "message": {"content": text}, "timestamp": stamp()}
        )
        if self.site.think is not None:
            self.site.set(id, "working")
            threading.Timer(self.site.think, self.site.answer, (id,)).start()


class Helper(Fake):
    def __init__(self, *args):
        super().__init__(*args)
        self.told = []

    def tell(self, text):
        self.told.append(json.loads(text)["user_says"])
        return True

    def lines(self):
        while (line := self.out.get()) is not None:
            yield line


def stamp():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class Site:
    """think is after how many seconds an agent answers by itself. None waits for answer()."""

    def __init__(self, home: Path, patch, think: float | None = None, chudlings: int = 0):
        self.home, self.think = home, think
        self.workers = [
            worker(SHOP, "claude", "Rebuild the checkout page"),
            worker(DOCS, "claude", "Move the docs to the new site", "working"),
            worker(STUCK, "claude", "Sort the invoices", "waiting"),
            worker(CHUDLING, "claude", "Check the card errors", "working", parent=SHOP),
            worker(PORT, "codex", "Port the scripts to Python"),
            worker(ODA, "opencode", "Tidy the config files"),
            worker(IDLE_OLLAMA, "ollama", "Ollama", activity="No model loaded"),
            worker(COMFY, "comfyui", "ComfyUI"),
            worker(DESKTOP, "claude-desktop", "Claude desktop app", "open"),
        ]
        self.workers += [
            worker(f"claude-sub:x{n}", "claude", f"Look at part {n + 1}", "working", parent=DOCS)
            for n in range(chudlings)
        ]
        self.shop = home / "dev/projects/shop"
        self.shop.mkdir(parents=True)
        readable = [w["id"] for w in self.workers if w["id"].startswith(("claude:", CHUDLING))]
        self.transcripts = {id: self.file(id) for id in readable}
        for f in self.transcripts.values():
            f.parent.mkdir(parents=True, exist_ok=True)
            block = {"type": "tool_use", "id": "1", "name": "Bash", "input": {"command": "ls /d/dev/projects/shop/src"}}
            step = {
                "type": "assistant",
                "uuid": "a0",
                "timestamp": stamp(),
                "message": {"content": [block], "usage": {}},
            }
            f.write_text(json.dumps(step) + "\n")
        self.service = Terminals(self)
        self.service.views[DOCS] = view("busy", False)
        self.service.views[STUCK] = view("permission", False)
        self.ollama = ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
        self.ollama.installed = [
            {"name": name, "size": gb * 2**30, "capabilities": ["completion"]}
            for name, gb in (("tiny:1b", 2), ("big:8b", 5))
        ]
        self.ollama.loaded, self.ollama.asked, self.ollama.code = [], [], 200
        self.ollama.lines = [ollama_said("Hello, "), ollama_said("I am small."), ollama_said("", done=True)]
        self.ollama.gate = threading.Event()
        self.ollama.gate.set()
        self.cli, self.started = FakeCli(), []

        patch(server, "ANSWER_LOG", home / "log" / "answers.jsonl")
        patch(server, "REFRESH_SECONDS", 0)
        patch(server, "AnswerService", lambda *_: self.service)
        patch(server, "Reach", self.reach)
        patch(sys.modules["bullpen.crew.crew"], "find_claude", lambda home: home / "claude.exe")
        collector = SimpleNamespace(home=home, transcripts=self.transcripts)
        collector.snapshot = lambda: {"at": int(time.time() * 1000), "errors": {}, "gpu": None, "workers": self.staff()}
        self.office = server.Office(collector, usage=SimpleNamespace(items=list))
        self.office.board.exists = lambda *_: True
        self.office.crew.run = self.helper
        self.office.crew.real = lambda path: self.shop
        self.sending, self.api = server.answering(self.office)
        for s in (self.ollama, self.sending):
            threading.Thread(target=s.serve_forever, args=(0.01,), daemon=True).start()

    def reach(self, broadcast, snapshot, real=server.Reach, **more):
        ollama = Ollama(f"http://127.0.0.1:{self.ollama.server_port}")
        return real(broadcast, snapshot, OpenCode(self.cli, lambda: [SERVICE]), ollama, **more)

    def helper(self, *args):
        self.started.append(Helper(*args))
        return self.started[-1]

    def staff(self):
        return [dict(w) for w in self.workers]

    def set(self, id, state):
        found = next(w for w in self.workers if w["id"] == id)
        found |= {"state": state, "since": int(time.time() * 1000)}

    def free(self, id):
        self.service.views[id] = view()
        self.set(id, "idle")

    def file(self, id):
        return self.home / ".claude/projects/p" / f"{id.split(':')[1]}.jsonl"

    def log(self, id, entry):
        if id.startswith("claude:"):
            with open(self.file(id), "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(entry) + "\n")

    def answer(self, id, text=ANSWER):
        block = [{"type": "text", "text": text}]
        message = {"content": block, "stop_reason": "end_turn", "usage": {}}
        self.log(id, {"type": "assistant", "uuid": f"a{time.time()}", "timestamp": stamp(), "message": message})
        self.set(id, "idle")

    def close(self):
        self.ollama.gate.set()
        self.api.broadcast.close()
        self.office.crew.close()
        for s in (self.sending, self.ollama):
            s.shutdown()
            s.server_close()


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 9041
    chudlings = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    with tempfile.TemporaryDirectory() as home:
        site = Site(Path(home), setattr, think=5, chudlings=chudlings)
        look = server.Server(("127.0.0.1", port), server.make_handler(site.office, site.api))
        threading.Thread(target=look.serve_forever, daemon=True).start()
        site.office.crew.release(1, "Look for a missing test", "shop")
        helper = site.office.crew.reports()[0]["id"]
        print(json.dumps({"look": f"http://127.0.0.1:{port}/", "helper": helper, "home": home}), flush=True)
        for line in sys.stdin:
            word, _, rest = line.strip().partition(" ")
            if word == "link":
                print(site.api.new_link(), flush=True)
            elif word == "free":
                site.free(rest)
            elif word == "load":
                later = "2099-01-01T00:00:00+00:00"
                site.ollama.loaded = [{"name": rest, "context_length": 2048, "expires_at": later}]
                site.workers = [w for w in site.workers if w["id"] != IDLE_OLLAMA]
                site.workers.append(worker(f"ollama:{rest}", "ollama", rest, "open", activity="Loaded and ready"))
            elif word == "quit":
                break
        look.shutdown()
        site.close()


if __name__ == "__main__":
    main()
