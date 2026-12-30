"""Runs on the other computer, sent there for one message to OpenCode. Nothing is installed, and it ends with the
answer or as soon as the connection does.

It reads one line of JSON {folder, session, title, agent, text} and then lines {allow: id, yes: bool}. It writes lines:
{session}, {took: true} once OpenCode has the message, {text}, {ask: {id, what, detail}} when OpenCode wants permission,
{answered: id}, and at last {end: why}, which is "" if all went well, or {gone: true}.
"""

import base64
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import traceback
import urllib.error
import urllib.parse
import urllib.request

SAID_NO = "The user refused this. Do not try it another way. Go on without it, and say what you could not do."
MAX_DETAIL = 20_000
START_SECONDS = 60


SPEAKING = threading.Lock()


def say(**line):
    with SPEAKING:
        sys.stdout.write(json.dumps(line) + "\n")
        sys.stdout.flush()


class Server:
    def __init__(self, folder):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        password = secrets.token_urlsafe(24)
        self.login = "Basic " + base64.b64encode(f"opencode:{password}".encode()).decode()
        self.folder, self.session = folder, None
        self.process = subprocess.Popen(
            [shutil.which("opencode") or "opencode", "serve", "--hostname", "127.0.0.1", "--port", str(self.port)],
            cwd=folder,
            env=os.environ | {"OPENCODE_SERVER_PASSWORD": password, "OPENCODE_SERVER_USERNAME": "opencode"},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        threading.Timer(START_SECONDS, self.give_up).start()
        self.up = False
        said = b""
        for line in self.process.stdout:
            said = line
            if b"listening" in line:
                self.up = True
                break
        if not self.up:
            raise OSError(f"OpenCode could not be started. {said.decode('utf-8', 'replace').strip()[:300]}")
        threading.Thread(target=self.process.stdout.read, daemon=True).start()

    def give_up(self):
        if not self.up:
            self.process.kill()

    def ask(self, path, body=None, seconds=None):
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}?directory={urllib.parse.quote(self.folder)}",
            None if body is None else json.dumps(body).encode(),
            {"Authorization": self.login, "Content-Type": "application/json"},
        )
        return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=seconds)

    def json(self, path, body=None):
        with self.ask(path, body) as r:
            return json.load(r)


def why(error):
    return str((error.get("data") or {}).get("message") or error.get("name") or "It gave no reason.")


def events(server, session, stream):
    mine = set()
    for line in stream:
        if not line.startswith(b"data:"):
            continue
        event = json.loads(line[5:])
        kind, about = event.get("type"), event.get("properties") or {}
        if kind == "permission.asked":
            more = about.get("metadata") or {}
            detail = more.get("command") or "\n".join([*(about.get("patterns") or []), str(more.get("diff") or "")])
            say(
                ask={
                    "id": about["id"],
                    "what": str(about.get("permission")),
                    "detail": str(detail)[: MAX_DETAIL + 1],
                }
            )
        elif kind == "permission.replied":
            say(answered=about.get("requestID"))
        elif kind == "question.asked":
            asked = "\n".join(str(q.get("question")) for q in about.get("questions") or [])
            say(text=f"It asked you: {asked}\nAnswer with your next message.")
            server.ask(f"/question/{about['id']}/reject", {}).close()
        elif about.get("sessionID") != session:
            continue
        elif kind == "message.updated" and about["info"].get("role") == "assistant":
            mine.add(about["info"]["id"])
            say(took=True)
        elif kind == "message.part.updated":
            part = about["part"]
            done = part.get("type") == "text" and (part.get("time") or {}).get("end")
            if done and part["messageID"] in mine and part["text"].strip():
                say(text=part["text"].strip())


def answers(server):
    for line in sys.stdin:
        reply = json.loads(line)
        body = {"reply": "once"} if reply["yes"] is True else {"reply": "reject", "message": SAID_NO}
        try:
            server.ask(f"/permission/{urllib.parse.quote(reply['allow'], safe='')}/reply", body).close()
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            say(answered=reply["allow"])
    # The connection is gone, and with it whoever could say yes or no. Without the abort, the conversation would
    # look busy for good.
    if server.session:
        try:
            server.ask(f"/session/{server.session}/abort", {}, seconds=5).close()
        except OSError:
            pass
    server.process.kill()
    os._exit(1)


def main():
    order = json.loads(sys.stdin.readline())
    server = Server(order["folder"] or os.getcwd())
    try:
        threading.Thread(target=answers, args=(server,), daemon=True).start()
        session = order["session"]
        if session:
            try:
                server.json(f"/session/{session}")
            except urllib.error.HTTPError as e:
                if e.code != 404:
                    raise
                return say(gone=True)
        else:
            session = server.json("/session", {"title": order["title"]})["id"]
        server.session = session
        say(session=session)
        stream = server.ask("/event")
        stream.readline()
        threading.Thread(target=events, args=(server, session, stream), daemon=True).start()
        body = {"parts": [{"type": "text", "text": order["text"]}]}
        if order["agent"]:
            body["agent"] = order["agent"]
        try:
            answer = server.json(f"/session/{session}/message", body)
        except urllib.error.HTTPError as e:
            return say(end=f"HTTP {e.code} {e.read(300).decode('utf-8', 'replace')}")
        said = [p["text"].strip() for p in answer["parts"] if p.get("type") == "text" and not p.get("synthetic")]
        error, finish = answer["info"].get("error"), answer["info"].get("finish")
        end = why(error) if error else "It reached the longest answer it may give." if finish == "length" else ""
        say(end=end, last="\n\n".join(filter(None, said)))
    finally:
        server.process.kill()


try:
    main()
except Exception:
    traceback.print_exc()
    os._exit(1)
# Ends at once, because the thread that reads stdin would hold up an ordinary end.
os._exit(0)
