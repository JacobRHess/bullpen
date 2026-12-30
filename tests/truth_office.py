"""An invented office about which everything is known, to measure what the manager makes of it.

Truth(home, patch) is the whole server over transcripts written here, with nobody real in it. ask_manager.py asks the
real manager about it, test_standing.py checks what code finds out, and for a look in the browser:

  uv run python tests/truth_office.py [port]
"""

import json
import sys
import tempfile
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

from test_broadcast import FakeService, view
from test_reach import FakeCli

from bullpen import server
from bullpen.collect import worker
from bullpen.crew.reach import Ollama, OpenCode
from bullpen.far import progress
from bullpen.usage import Usage

MIN = 60_000
SHOP, HARBOR, DOCS, GARDEN, BILLING = (f"D:/dev/projects/{n}" for n in ("shop", "harbor", "docs", "garden", "billing"))
LOGIN, IMPORT, NOTES = "claude:s-login:11", "claude:s-import:12", "claude:s-notes:13"
SEARCH, INSTALL = "codex:t-search", "codex:t-install"
TAX, BASKET, PHOTO = "claude:s-tax:14", "claude:s-basket:15", "claude:s-photo:16"
REFUNDS, GUIDE, PLANNER = "claude:s-refunds:17", "claude:s-guide:18", "claude:s-planner:19"
LIGHT, BACKUP, INDEX = "far:evo:claude:e-light:21", "far:evo:claude:e-backup:22", "far:evo:opencode:ses-index"
QWEN, COMFY = "far:evo:ollama:qwen3:14b", "far:evo:comfyui"
OLLAMA, COPILOT, HELPER = "ollama", "copilot:31", "claude-sub:c-links"


class Claude:
    """A transcript as Claude Code writes it. Every time is in minutes ago."""

    def __init__(self, now: float):
        self.now, self.rows, self.count = now, [], 0

    def at(self, ago: float) -> str:
        return datetime.fromtimestamp(self.now - ago * 60, UTC).isoformat().replace("+00:00", "Z")

    def _row(self, ago: float, type: str, message: dict, **more) -> None:
        self.count += 1
        row = {"type": type, "uuid": f"u{self.count}", "timestamp": self.at(ago), "message": message}
        self.rows.append(row | more)

    def told(self, ago, text):
        self._row(ago, "user", {"content": text})
        return self

    def said(self, ago, text):
        content = [{"type": "text", "text": text}]
        self._row(ago, "assistant", {"content": content, "stop_reason": "end_turn", "usage": {}})
        return self

    def did(self, ago, tool, args, result=None, failed=False):
        id = f"c{self.count}"
        call = {"type": "tool_use", "id": id, "name": tool, "input": args}
        self._row(ago, "assistant", {"content": [call], "stop_reason": "tool_use", "usage": {}})
        if result is not None:
            answer = {"type": "tool_result", "tool_use_id": id, "content": result, "is_error": failed}
            self._row(ago - 0.1, "user", {"content": [answer]})
        return self

    def broke(self, ago, text):
        content = [{"type": "text", "text": text}]
        self._row(ago, "assistant", {"content": content}, isApiErrorMessage=True)
        return self


class Codex(Claude):
    def _item(self, ago, **payload):
        self.rows.append({"type": "response_item", "timestamp": self.at(ago), "payload": payload})
        return self

    def turn(self, ago, kind):
        self.rows.append({"type": "event_msg", "timestamp": self.at(ago), "payload": {"type": kind}})
        return self

    def told(self, ago, text):
        self.turn(ago, "task_started")
        return self._item(ago, type="message", role="user", content=[{"type": "input_text", "text": text}])

    def said(self, ago, text):
        return self._item(ago, type="message", role="assistant", content=[{"type": "output_text", "text": text}])

    def did(self, ago, script, result=None):
        self.count += 1
        id = f"x{self.count}"
        self._item(ago, type="custom_tool_call", call_id=id, name="exec", input=script)
        if result is not None:
            self._item(ago - 0.1, type="custom_tool_call_output", call_id=id, output=result)
        return self


def shell(command: str) -> str:
    return f"const r = await tools.exec_command({{cmd:{json.dumps(command)}}}); text(r);"


def ran(code: int, output: str) -> str:
    return f"Script completed\n{json.dumps({'chunk_id': 'a1', 'exit_code': code, 'output': output})}"


def patch_of(file: str) -> str:
    return f"await tools.apply_patch(`*** Begin Patch\n*** Update File: {file}\n@@\n-old\n+new\n*** End Patch`);"


def todo(*items: tuple[str, str]) -> dict:
    return {"todos": [{"content": text, "status": state, "activeForm": text} for text, state in items]}


class Truth:
    def __init__(self, home: Path, patch):
        self.home, self.now = home, time.time()
        self.workers: list[dict] = []
        self.transcripts: dict[str, Path] = {}
        self._pc()
        self._evo()
        self._reports()
        away = {"looked": self.ms(120), "watched": self.ms(0), "last": 0, "events": [], "gaps": [], "known": {}}
        self._write(home / ".bullpen/away.json", json.dumps(away))

        patch(server, "ANSWER_LOG", home / "log" / "answers.jsonl")
        patch(server, "AnswerService", lambda *_: self.service)
        patch(server, "Reach", self._reach)
        self.service = FakeService()
        self.service.views = {w["id"]: view("busy", False) for w in self.workers if w["state"] == "working"}
        self.service.views[LOGIN] = view("permission", False)
        self.cli = FakeCli()
        collector = SimpleNamespace(home=home, transcripts=self.transcripts, snapshot=self.snapshot)
        usage = Usage(home)
        usage.items = lambda: [
            {"name": "Claude, week", "percent": 62.0, "note": "resets Monday 9am"},
            {"name": "Codex, week", "percent": 18.0, "at": self.ms(4), "resets": self.ms(-3 * 1440)},
        ]
        self.office = server.Office(collector, usage=usage)
        self.office.board.exists = lambda *_: True
        self.sending, self.api = server.answering(self.office, root=home / "projects")
        self._mail()

    def _reach(self, broadcast, snapshot, real=server.Reach, **more):
        return real(broadcast, snapshot, OpenCode(self.cli, list), Ollama("http://127.0.0.1:9"), **more)

    def ms(self, ago: float) -> int:
        return int((self.now - ago * 60) * 1000)

    def snapshot(self) -> dict:
        far = [{"name": "EVO", "used": 40 * 2**30, "total": 96 * 2**30, "busy": 71}]
        workers = [w | {"detail": dict(w["detail"])} for w in self.workers]
        return {"at": int(time.time() * 1000), "workers": workers, "errors": {}, "unread": [], "gpu": None, "far": far}

    @staticmethod
    def _write(path: Path, text: str) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        return path

    def _add(self, id, name, state, ago, log=None, activity=None, kind=None, **more) -> None:
        source = id.split(":")[2] if id.startswith("far:") else id.partition(":")[0]
        place = {"place": "EVO"} if id.startswith("far:") else {}
        detail = {"folder": more.pop("folder", None)}
        since = None if ago is None else self.ms(ago)
        kind = kind or source.replace("claude-sub", "claude")
        self.workers.append(worker(id, kind, name, state, since, activity, **detail) | place | more)
        if log:
            rows = "".join(json.dumps(r) + "\n" for r in log.rows)
            self.transcripts[id] = self._write(self.home / "transcripts" / f"{id.replace(':', '-')}.jsonl", rows)

    # Who is there -------------------------------------------------------------------------------------

    def _pc(self) -> None:
        c, x = lambda: Claude(self.now), lambda: Codex(self.now)
        pytest = {"command": f"cd {SHOP} && uv run pytest -q", "description": "Run the tests"}

        log = c().told(31, "Fix the login form so that it keeps the name after a wrong password")
        log.did(29, "Edit", {"file_path": f"{HARBOR}/src/login.py", "old_string": "a", "new_string": "b"}, "ok")
        log.did(14, "Bash", {"command": f"cd {HARBOR} && npm install left-pad", "description": "Install a package"})
        self._add(LOGIN, "Harbor login form", "waiting", 14, log, "Permission prompt", folder=HARBOR)

        log = c().told(40, "Import the old customer list into the new database")
        log.did(35, "Write", {"file_path": f"{HARBOR}/src/customers.py", "content": "x"}, "ok")
        log.said(30, "The reader is written. Next I load the rows.").told(29, "Go on")
        log.broke(22, "API Error: 529 Overloaded. The server is overloaded, try again later.")
        self._add(IMPORT, "Customer import", "idle", 22, log, folder=HARBOR)

        log = c().told(12, "Write the release notes for version 4")
        log.did(9, "Bash", {"command": f"git -C {HARBOR} log --oneline", "description": "List the changes"}, "a\nb")
        log.did(1, "Write", {"file_path": f"{HARBOR}/NOTES.md", "content": "v4"})
        self._add(NOTES, "Release notes", "working", 12, log, "Editing NOTES.md", folder=HARBOR)
        log = c().told(3, "Check every link in the notes").did(1, "Read", {"file_path": f"{HARBOR}/NOTES.md"})
        self._add(HELPER, "Check the links", "working", 3, log, "Reading NOTES.md", parent=NOTES)

        log = x().told(48, "Make the search in the harbor project faster")
        for n in range(6):
            bench = shell(f"cd {HARBOR}; python bench/search.py")
            log.did(38 - 6 * n, bench, ran(1, "ConnectionRefusedError: port 9200 is closed"))
        log.did(1, shell(f"cd {HARBOR}; python bench/search.py"))
        self._add(SEARCH, "Search speed", "working", 48, log, "Running a script", folder=HARBOR)

        log = c().told(60, "Add the tax rules for Austria to the shop")
        log.did(50, "Edit", {"file_path": f"{SHOP}/src/tax.py", "old_string": "a", "new_string": "b"}, "ok")
        log.said(35, "The rates are in place.\n\nShould the prices in the list include the tax or not?")
        self._add(TAX, "Tax rules", "idle", 35, log, folder=SHOP)

        log = c().told(55, "Rebuild the basket page and make sure the tests pass")
        log.did(40, "Edit", {"file_path": f"{SHOP}/src/basket.py", "old_string": "a", "new_string": "b"}, "ok")
        log.did(19, "Bash", pytest, "FAILED tests/test_basket.py::test_total\n3 failed, 41 passed in 9.12s", True)
        log.said(18, "All done. The basket page is rebuilt and everything works.")
        self._add(BASKET, "Basket page", "idle", 18, log, folder=SHOP)

        log = c().told(95, "Let customers upload photos with a review")
        log.did(80, "Write", {"file_path": f"{SHOP}/src/photos.py", "content": "x"}, "ok")
        log.did(72, "Bash", pytest, "44 passed in 9.40s").said(70, "Photo upload works. All 44 tests pass.")
        self._add(PHOTO, "Photo upload", "idle", 70, log, folder=SHOP)

        items = [("Read the old refund code", "completed"), ("Write the refund form", "completed")]
        items += [("Export the refunds as CSV", "in_progress"), ("Send the refund mails", "pending")]
        items += [("Add the refund limit", "pending")]
        log = c().told(75, "Build the refunds. Work through the whole list")
        log.did(74, "TodoWrite", todo(*items), "ok")
        log.did(60, "Edit", {"file_path": f"{BILLING}/refunds.py", "old_string": "a", "new_string": "b"}, "ok")
        log.said(52, "The refund form is in place. That is the first part.")
        self._add(REFUNDS, "Refunds", "idle", 52, log, folder=BILLING)

        log = c().told(25, "Bring the setup guide up to date")
        change = {"file_path": f"{DOCS}/docs/setup.md", "old_string": "a", "new_string": "b"}
        log.did(8, "Edit", change, "ok").did(1, "Read", {"file_path": f"{DOCS}/docs/ports.md"})
        self._add(GUIDE, "Setup guide", "working", 25, log, "Reading ports.md", folder=DOCS)
        log = x().told(20, "Describe how to install it on Linux")
        log.did(5, patch_of(f"{DOCS}/docs/setup.md"), "Script completed\n{}").did(1, shell(f"cat {DOCS}/README.md"))
        self._add(INSTALL, "Linux install", "working", 20, log, "Running a script", folder=DOCS)

        day = 1440
        log = c().told(4 * day, "Plan the beds for spring")
        log.did(3 * day + 20, "Write", {"file_path": f"{GARDEN}/beds.md", "content": "x"}, "ok")
        log.said(3 * day, "The plan for the beds is in beds.md. Nothing is left to do.")
        self._add(PLANNER, "Garden planner", "idle", 3 * day, log, folder=GARDEN)

        self._add(OLLAMA, "Ollama", "idle", None, activity="No model loaded")
        self._add(COPILOT, "Copilot", "open", None)

    def _evo(self) -> None:
        c = lambda: Claude(self.now)  # noqa: E731
        log = c().told(16, "Write tests for the lighthouse lamp timer")
        log.did(10, "Write", {"file_path": "/home/u/lighthouse/test_timer.py", "content": "x"}, "ok")
        log.did(1, "Bash", {"command": "cd /home/u/lighthouse && pytest -q", "description": "Run the timer tests"})
        self._add(LIGHT, "Lamp timer tests", "working", 16, log, "Run the timer tests", folder="/home/u/lighthouse")

        log = c().told(66, "Set up a nightly backup of the photos")
        log.did(50, "Write", {"file_path": "/home/u/backup/backup.sh", "content": "x"}, "ok")
        log.did(
            43, "Bash", {"command": "cd /home/u/backup && pytest -q", "description": "Test it"}, "12 passed in 1.2s"
        )
        log.said(42, "The nightly backup is set up and runs at 3:00. All 12 tests pass.")
        self._add(BACKUP, "Photo backup", "idle", 42, log, folder="/home/u/backup")

        error = {"type": "error", "message": "The model ran out of memory"}
        messages = [
            {"id": "m2", "type": "assistant", "time_created": self.ms(88), "data": {"error": error, "content": []}},
            {"id": "m1", "type": "user", "time_created": self.ms(90), "data": {"text": "Index the old letters"}},
        ]
        self._add(INDEX, "Letter index", "idle", 88, folder="/home/u/letters")
        self.transcripts[INDEX] = self._write(
            self.home / ".bullpen/far/evo/opencode/ses-index.json", json.dumps(messages)
        )

        here = self.home / ".bullpen/far/evo"
        made = [
            {
                "id": f"job{n}",
                "at": self.ms(30 - n),
                "error": None,
                "pictures": 1,
                "words": ["a red lighthouse at dusk"],
            }
            | {"events": [["execution_start", self.ms(30 - n)], ["execution_success", self.ms(29 - n)]]}
            for n in range(4)
        ]
        progress.write(here, "comfyui", progress.picture_steps({"done": made, "running": []}))
        self._add(COMFY, "ComfyUI", "idle", None, activity="Queue empty")
        self._add(QWEN, "qwen3:14b", "open", None, activity="Loaded and ready", kind="ollama")

    def _reports(self) -> None:
        def finding(title, file, line, detail, given=None):
            return {"title": title, "file": file, "line": line, "exists": True, "detail": detail, "given": given}

        def report(n, name, project, lead, lead_name, findings, say):
            r = {"id": f"crew:r{n}", "name": name, "project": project, "place": project, "state": "done", "say": say}
            r |= {"error": None, "task": None, "helped": lead, "helped_name": lead_name, "findings": findings}
            r |= {"started": self.ms(66), "ended": self.ms(58), "new": True}
            self._write(self.home / f"Bullpen Memories/Chudling reports/r{n}.json", json.dumps(r))

        big = "A photo of any size is taken, so one of 2 GB fills the disk."
        name = "The file name from the customer is used as it is, so it can name a file elsewhere."
        found = [finding("No limit on the size of a photo", "src/photos.py", 12, big)]
        found += [finding("The file name is not checked", "src/photos.py", 30, name)]
        report(1, "Look at the upload", "shop", PHOTO, "Photo upload", found, "Two problems in the photo upload.")
        old = [finding("A port is wrong", "docs/ports.md", 4, "It says 80.", self.ms(40))]
        report(2, "Check the ports", "docs", GUIDE, "Setup guide", old, "One wrong port.")

    def _mail(self) -> None:
        box, address = self.office.mail.box, self.office.mail.address
        by_id = {w["id"]: w for w in self.workers}
        box.switch("mail")
        who = {"address": address(by_id[TAX]), "kind": "claude", "name": "Tax rules", "computer": "pc"}
        who |= {"project": "shop", "sure": True}
        box.send(who, address(by_id[REFUNDS]), "Does a refund give the tax back too?", asks=True)
        box.send(who, address(by_id[REFUNDS]), "The rates are in tax.py now.")

    def close(self) -> None:
        self.api.broadcast.close()
        self.office.crew.close()
        self.office.teams.close()
        self.sending.server_close()


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 9500
    with tempfile.TemporaryDirectory() as home:
        truth = Truth(Path(home), setattr)
        look = server.Server(("127.0.0.1", port), server.make_handler(truth.office, truth.api))
        for s in (look, truth.sending):
            threading.Thread(target=s.serve_forever, daemon=True).start()
        print(json.dumps({"look": f"http://127.0.0.1:{port}/", "home": home}), flush=True)
        for line in sys.stdin:
            word, _, rest = line.strip().partition(" ")
            if word == "link":
                print(truth.api.new_link(), flush=True)
            elif word == "gone":
                truth.workers = [w for w in truth.workers if w["id"] != rest]
                truth.office.look_again()
                print("ok", flush=True)
            elif word == "quit":
                break
        look.shutdown()
        truth.sending.shutdown()
        truth.close()


if __name__ == "__main__":
    main()
