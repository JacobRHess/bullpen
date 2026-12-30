"""A stand-in for Ollama on a port of its own: what is installed and loaded, and answers word by word."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

GB = 2**30


class FakeOllama:
    def __init__(self, sizes: dict[str, float], context: int = 8192):
        self.models = {n: {"size": int(s * GB), "capabilities": ["completion"]} for n, s in sizes.items()}
        self.context, self.loaded, self.asked, self.log = context, [], [], []
        self.say = lambda body: "I would take the smaller one."
        self.thinks = ""
        self.pause, self.most = 0.0, 9
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                rows = [{"name": n, "digest": n, **m} for n, m in outer.models.items()]
                if self.path == "/api/ps":
                    rows = [
                        {"name": n, "size": outer.models[n]["size"], "size_vram": outer.models[n]["size"]}
                        | {"context_length": outer.context}
                        for n in outer.loaded
                    ]
                self.answer({"models": rows})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                name = body["model"]
                if self.path == "/api/show":
                    made = f"FROM {outer.models[name].get('file', name)}\n"
                    more = {"capabilities": outer.models[name]["capabilities"], "parameters": "", "modelfile": made}
                    return self.answer(more)
                if self.path == "/api/generate":
                    if body.get("keep_alive") == 0:
                        outer.log.append(f"unload {name}")
                        outer.loaded.remove(name)
                    else:
                        outer.log.append(f"load {name}")
                        outer.loaded = [*outer.loaded, name][-outer.most :]
                    return self.answer({"done": True, "load_duration": 3_000_000_000})
                outer.asked.append(body)
                outer.log.append(f"ask {name}")
                self.send_response(200)
                self.end_headers()
                try:
                    if outer.thinks and body.get("think"):
                        self.part({"message": {"thinking": outer.thinks}, "done": False})
                    for word in outer.say(body).split(" "):
                        self.part({"message": {"content": word + " "}, "done": False})
                        time.sleep(outer.pause)
                    self.part({"message": {}, "done": True, "done_reason": "stop", "eval_count": 9})
                except OSError:
                    outer.log.append(f"cut {name}")

            def part(self, what):
                self.wfile.write(json.dumps(what).encode() + b"\n")
                self.wfile.flush()

            def answer(self, what):
                body = json.dumps(what).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.address = self.server.server_address[:2]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
