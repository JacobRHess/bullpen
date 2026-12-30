"""Stand-ins for two computers: a pretend systemctl, ssh, Ollama and ComfyUI. Nothing real is reached.

uv run python tests/control_there.py [port]    the whole page with them, for a look in the browser. It prints links
"""

import json
import re
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

from bullpen.control import _hands as hands
from bullpen.control import here as here_module
from bullpen.control.here import Here, Seen
from bullpen.control.there import There
from bullpen.far.computers import Computer

GB = 2**30
QUICK = "UP_SECONDS, STEADY_SECONDS, DOWN_SECONDS, FREE_SECONDS = 1, 0.1, 0.1, 1"
FAST, SMART, MUSE = "fast:qwen4-35b", "smart:gpt-oss-120b", "muse-uncensored:latest"
DOORS = re.compile(r"^OLLAMA, AGENTS, COMFY, WEB = .*$", re.M)


class Pretend(ThreadingHTTPServer):
    """Ollama and ComfyUI in one. asked has everything that would have changed something."""

    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Door)
        self.port = self.server_address[1]
        self.models = {FAST: 34 * GB, SMART: 61 * GB, MUSE: 19 * GB, "agents:qwen4-35b": 34 * GB}
        self.loaded, self.running, self.waiting, self.holds = {}, [], [], 9 * GB
        self.asked, self.refuse, self.lazy, self.up = [], None, False, True
        self.reads = 262144
        threading.Thread(target=self.serve_forever, daemon=True).start()


class Door(BaseHTTPRequestHandler):
    def do_GET(self):
        s = self.server
        until = time.strftime("%Y-%m-%dT%H:%M:%S.123456789+00:00", time.gmtime(time.time() + 1500))
        ps = [
            {"name": n, "size": size, "size_vram": size, "context_length": 4096, "expires_at": until}
            for n, size in s.loaded.items()
        ]
        entry = [[0, id, {}, {"create_time": time.time() * 1000}] for id in s.running]
        self.reply(
            {
                "/api/ps": {"models": ps},
                "/api/tags": {"models": [{"name": n, "size": z} for n, z in s.models.items()]},
                "/queue": {"queue_running": entry, "queue_pending": [[1, id, {}, {}] for id in s.waiting]},
                "/system_stats": {"devices": [{"torch_vram_total": s.holds}]},
                "/api/version": {},
                "/": {},
            }.get(self.path)
        )

    def do_POST(self):
        s, body = self.server, json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        s.asked.append((self.path, body))
        if s.refuse:
            return self.reply({"error": s.refuse}, 500)
        if self.path == "/api/show":
            return self.reply({"parameters": f"temperature 1\nnum_ctx {s.reads}"} if s.reads else {})
        if s.lazy:
            return self.reply({})
        if self.path == "/api/generate":
            if "keep_alive" in body:
                s.loaded.pop(body["model"], None)
            else:
                s.loaded[body["model"]] = s.models[body["model"]]
        elif self.path == "/free":
            s.holds = GB // 4
        elif self.path == "/interrupt":
            s.running = [r for r in s.running if r != body["prompt_id"]]
        elif self.path == "/queue":
            s.waiting = []
        self.reply({})

    def reply(self, answer, code=200):
        data = json.dumps(answer).encode()
        self.send_response(code if answer is not None and self.server.up else 503)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_):
        pass


SSH = """
import os, sys, json, types, subprocess, time
folder, port = sys.argv[1], int(sys.argv[2])
os.getuid = lambda: 1000
code = sys.stdin.read(int(sys.argv[3]))
real = subprocess.run
def run(argv, **more):
    if argv[0] not in ("systemctl", "journalctl", "docker"):
        raise AssertionError(argv)
    more.pop("env", None)
    return real([sys.executable, folder + "/systemctl.py", folder, *argv], **more)
subprocess.run = run
# The rest of a Linux computer is not on this one.
code = code.replace('\\nif __name__ == "__main__":\\n    main()\\n', '''
helper.HOME = folder
helper.processes = lambda: {}
busy = lambda: json.load(open(folder + "/busy.json")).items()
helper.ollama = lambda *_: [{"name": n, "loaded": True, "busy": b} for n, b in busy()]
helper.machine = lambda *_: {"busy": 12, **json.load(open(folder + "/chip.json"))}
helper.system = lambda *_: {"cpu": 5, **json.load(open(folder + "/chip.json"))}
helper.turns = lambda *_: json.load(open(folder + "/turns.json"))
helper.find = lambda name: name
main()
''')
exec(compile(code, "hands", "exec"), {"__name__": "there", "folder": folder})
"""
SYSTEMCTL = """
import json, pathlib, sys, time
folder, name, *args = sys.argv[1:]
file = pathlib.Path(folder, "units.json")
units = json.loads(file.read_text())
if name == "docker":
    print("open-webui|Up 3 hours")
elif name == "journalctl":
    print("ComfyUI: no module named torch")
elif "Environment" in args:
    print("Environment=HOME=/x OLLAMA_MAX_LOADED_MODELS=2")
elif "show" in args:
    blocks = []
    for unit in [a for a in args if a.endswith(".service")]:
        u = units.get(unit)
        if not u:
            blocks.append(f"Id={unit}\\nLoadState=not-found\\nActiveState=inactive")
            continue
        at = f"@{int(u['at'])}" if u["state"] == "active" else ""
        blocks.append(f"Id={unit}\\nLoadState=loaded\\nActiveState={u['state']}\\nSubState=x\\nResult=success\\n"
            f"NRestarts={u.get('restarts', 0)}\\nMemoryCurrent=1000000\\nActiveEnterTimestamp={at}")
    print("\\n\\n".join(blocks))
else:
    [act, unit] = [a for a in args if a != "--user"]
    with open(pathlib.Path(folder, "acts"), "a") as f:
        f.write(f"{act} {unit}\\n")
    if units[unit].get("refuses"):
        sys.exit("Unit is masked.")
    broken = units[unit].get("broken")
    units[unit] |= {"state": "inactive" if act == "stop" else "failed" if broken else "active", "at": time.time()}
    file.write_text(json.dumps(units))
"""


CLAUDE = """
import json, pathlib, sys
pathlib.Path(sys.argv[1], "told").write_text(sys.stdin.read())
print(json.dumps({"type": "system", "subtype": "init"}))
print(json.dumps({"type": "result", "result": "It is tidy."}))
"""


class Evo:
    """A Computer whose ssh is a small Python on this PC, with the real text that Bullpen sends over."""

    def __init__(self, home: Path, web: Pretend):
        self.folder, self.web = home / "evo", web
        for name in ("local-ai", "nettrack", ".hidden"):
            (self.folder / "work" / name).mkdir(parents=True)
        (self.folder / ".claude").mkdir()
        (self.folder / ".claude/.credentials.json").touch()
        (self.folder / "systemctl.py").write_text(SYSTEMCTL)
        units = [*hands.UNITS.values(), *hands.WATCHED.values()]
        self.write("units", {u: {"state": "active", "at": time.time() - 7200} for u in units})
        self.write("chip", {"used": 40 * GB, "total": 120 * GB})
        self.write("turns", {"pictures_run": False, "chats_wait": False})
        self.write("busy", {})
        (home / ".bullpen").mkdir(exist_ok=True)
        self.computer = Computer("EVO", "evo", home, self.start)
        self.off, self.commands = False, []

    def write(self, name, what):
        (self.folder / f"{name}.json").write_text(json.dumps(what))

    def unit(self, unit, **more):
        units = json.loads((self.folder / "units.json").read_text())
        units[unit] |= more
        self.write("units", units)

    def acts(self):
        file = self.folder / "acts"
        return file.read_text().splitlines() if file.exists() else []

    def start(self, command, port=None):
        if self.off:
            raise OSError("Connection refused")
        if " claude -p " in command:
            self.commands.append(command)
            pipes = dict.fromkeys(("stdin", "stdout", "stderr"), subprocess.PIPE)
            return subprocess.Popen([sys.executable, "-c", CLAUDE, str(self.folder)], **pipes)
        size = int(re.search(r"stdin\.read\((\d+)\)", command)[1])
        line = [sys.executable, "-c", SSH, str(self.folder), str(self.web.port), str(size)]
        pipes = dict.fromkeys(("stdin", "stdout", "stderr"), subprocess.PIPE)
        return subprocess.Popen(line, **pipes)


class Pc(Here):
    """This PC with invented programs. Ending and starting only changes the list."""

    def __init__(self, web: Pretend):
        super().__init__(lambda: {"name": "Card", "util": 12, "used": 4096, "total": 16384}, web.port, web.port)
        self.did, self.returns, self.dead = [], False, False
        self.pid = 100
        root = str(here_module.COMFY)
        self.running = [
            self.made("ollama app.exe", "ollama app.exe"),
            self.made("ollama.exe", "ollama.exe", "serve"),
            self.made("python.exe", f"{root}\\python_embeded\\python.exe", "-s", "ComfyUI/main.py"),
            self.made("claude.exe", "claude.exe", "remote-control", "--name", "MAIN"),
        ]
        self.processes = lambda: list(self.running)
        self.end, self.launch, self.run = self.ended, self.launched, self.ran

    def made(self, name, *cmdline):
        self.pid += 1
        return Seen(self.pid, name, time.time() - 3600 + self.pid, 1, cmdline)

    def ended(self, seen):
        self.did.append(f"end {seen.name}")
        if not self.returns:
            self.running = [p for p in self.running if p.pid != seen.pid]

    def launched(self, argv, folder=None):
        self.did.append(argv[0])
        if not self.dead:
            self.running += [self.made("ollama app.exe", "ollama app.exe"), self.made("ollama.exe", "x", "serve")]

    def ran(self, argv):
        self.did.append(" ".join(argv))
        if argv[0] == "schtasks.exe" and not self.dead:
            root = str(here_module.COMFY)
            self.running.append(self.made("python.exe", f"{root}\\python_embeded\\python.exe", "ComfyUI\\main.py"))


def port_into(web: Pretend) -> str:
    """The line with the ports, for the stand-in. No usual port may be left in what is run."""
    return f"OLLAMA, AGENTS, COMFY, WEB = {web.port}, {web.port}, {web.port}, {web.port}"


def two_computers(home: Path, patch) -> SimpleNamespace:
    """patch(object, name, value) replaces something for the time of a test."""
    from bullpen.control import there as there_module

    web, far_web = Pretend(), Pretend()
    text = there_module.program

    def program():
        code, n = DOORS.subn(port_into(far_web), text())
        assert n == 1
        return code.replace("UP_SECONDS, STEADY_SECONDS, DOWN_SECONDS, FREE_SECONDS = 90, 6, 3, 20", QUICK)

    patch(there_module, "program", program)
    patch(here_module, "installed", lambda key: key != "opencode")
    patch(here_module, "memory_of", lambda seen: 5 * GB)
    for name, seconds in {"STEADY_SECONDS": 0.1, "DOWN_SECONDS": 0.1}.items():
        patch(here_module, name, seconds)
    patch(hands, "PAUSE", 0.05)
    patch(hands, "FREE_SECONDS", 1)
    patch(here_module, "UP_SECONDS", dict.fromkeys(here_module.UP_SECONDS, 1.5))
    pc, evo = Pc(web), Evo(home, far_web)
    return SimpleNamespace(pc=pc, evo=evo, web=web, far_web=far_web, machines=[pc, There(evo.computer)])


def site_with_both(home: Path, patch, **more):
    """The whole server of talk_site.py with the two computers."""
    from functools import partial

    from talk_site import Site

    from bullpen import server

    both = two_computers(home, patch)
    computer = both.evo.computer
    patch(server, "answering", partial(server.answering, far=[computer], machines=both.machines))
    site = Site(home, patch, **more)
    staff = site.staff
    site.staff = lambda: [*staff(), *(computer._workers or [])]
    computer.workers = lambda: computer._workers or []
    computer._link = SimpleNamespace(poll=lambda: 0)
    site.both = both
    return site


def main():
    import tempfile

    from bullpen import server

    port = int(sys.argv[1]) if len(sys.argv) > 1 else 9700
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
        site = site_with_both(Path(home), setattr, think=5)
        both = site.both
        both.far_web.loaded = {FAST: 23 * GB}
        both.far_web.running, both.far_web.waiting = ["j1"], ["j2", "j3"]
        both.web.running, both.web.holds = [], 9 * GB
        both.evo.write("busy", {FAST: True})
        both.evo.write("turns", {"pictures_run": False, "chats_wait": False})
        look = server.Server(("127.0.0.1", port), server.make_handler(site.office, site.api))
        threading.Thread(target=look.serve_forever, daemon=True).start()
        print(json.dumps({"look": f"http://127.0.0.1:{port}/"}), flush=True)
        for line in sys.stdin:
            word = line.strip()
            if word == "link":
                print(site.api.new_link(), flush=True)
            elif word == "off":
                both.evo.off = True
                both.machines[1].rest()
                print("ok", flush=True)
            elif word == "broken":
                both.evo.unit("comfyui.service", broken=True, state="inactive")
                print("ok", flush=True)
            elif word == "acts":
                did = {"evo": both.evo.acts(), "pc": both.pc.did, "asked": both.far_web.asked + both.web.asked}
                print(json.dumps(did), flush=True)
            elif word == "quit":
                break
        look.shutdown()
        site.office.control.close()
        site.close()


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).parent))
    main()
