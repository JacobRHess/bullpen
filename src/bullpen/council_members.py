"""Who can sit on a council, and how each of them is asked. Nobody here gets a tool that can change anything.

  Claude    claude -p without tools. With a project it may read, list and search that one folder, like the
            chudlings, with the same files closed.
  Codex     codex exec in its read-only sandbox, without its shell, apps, plugins and subagents, so it cannot
            read the disk either.
  OpenCode  opencode run with every permission denied and a home of its own. It never sees the user's keys or
            settings there, so only its free models answer and no session appears in the user's list.
  Ollama    the local API, which has no tools.

No text reaches a command line. The question and the material go in through standard input or HTTP.
"""

import http.client
import json
import os
import re
import subprocess
import tempfile
import threading
import urllib.error
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import psutil

from .collect import ask_local
from .crew.closed import CannotCheck, Closed
from .crew.crew import MOST_TYPED, SECRET_FILES, Process, amount, tokens
from .hire import CannotStart, environment, program
from .manager import digest
from .manager.manager import ManagerError, explain, find_claude
from .transcripts import describe_tool

OLLAMA = "127.0.0.1", 11434
CLAUDES = (("sonnet", "Claude Sonnet"), ("opus", "Claude Opus"), ("haiku", "Claude Haiku"))
CHAIR = "claude:sonnet"
FREE = "-free"
# Those whose providers promise to keep nothing come first. https://opencode.ai/docs/zen/ (2026-12-24)
LIKED = ("deepseek", "hy4")
KEY = re.compile(r"(_key|apikey|token|secret|password|credentials?)$", re.I)
QUOTED = 300
LOOK_SECONDS = 30
LOG_SECONDS = 1
LOGGED = re.compile(r'level=ERROR .*?error\.error="((?:[^"\\]|\\.)*)"')
LOCAL_WORDS = 2500
LOCAL_CONTEXT = 8192, 32_768
NO_CODEX_TOOLS = (
    "shell_tool unified_exec apps plugins hooks multi_agent multi_agent_v2 browser_use computer_use in_app_browser "
    "image_generation view_image tool_suggest sleep_tool"
).split()


class NoAnswer(Exception):
    """This member gave no usable answer. The message tells the user why."""


@dataclass(frozen=True)
class Member:
    id: str
    kind: str
    name: str
    model: str | None
    uses: str
    default: bool = False
    # Whether it is also chosen by itself when the council gets project files.
    with_project: bool = False


@dataclass(frozen=True)
class Call:
    orders: str
    material: dict
    budget: float
    schema: dict | None = None
    folder: Path | None = None
    # What the chudlings may not read there either, besides the names in SECRET_FILES.
    closed: Closed | None = None

    def prompt(self) -> str:
        # Claude Code opens a file that a prompt names as @path. In JSON the escape means the same.
        return json.dumps(self.material, ensure_ascii=False).replace("@", "\\u0040")


@dataclass
class Reply:
    text: str = ""
    data: dict | None = None
    cost: float | None = None
    tokens: dict | None = None
    model: str | None = None


@dataclass(eq=False)
class Talk:
    """One question to one member while it runs. Another thread may end it at any time."""

    session: str
    stopped: bool = False
    partial: str = ""
    doing: str | None = None
    # What a local model thinks before it answers, as far as it has come.
    thought: str = ""
    # Something that went wrong while it still tries.
    trouble: str | None = None
    _held: list = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    @contextmanager
    def hold(self, running) -> Iterator:
        """`running` has a stop(). It is called when this talk ends early, even if that was a moment ago."""
        with self._lock:
            self._held.append(running)
            late = self.stopped
        if late:
            running.stop()
        try:
            yield running
        finally:
            with self._lock:
                self._held.remove(running)

    def stop(self) -> None:
        with self._lock:
            self.stopped = True
            held = list(self._held)
        for running in held:
            running.stop()

    def pids(self) -> set[int]:
        """The programs of this talk and what they started."""
        with self._lock:
            roots = [r.pid for r in self._held if isinstance(r, Process)]
        found = set(roots)
        for pid in roots:
            try:
                found |= {p.pid for p in psutil.Process(pid).children(recursive=True)}
            except psutil.NoSuchProcess:
                continue
        return found


def own_environment(**more: str) -> dict[str, str]:
    """Without keys: with one in the environment a tool could bill it instead of using the plan.

    And without the folder of the shell that started Bullpen, which OpenCode would take for its project."""
    env = environment(dict(os.environ), "claude")
    return {k: v for k, v in env.items() if not KEY.search(k) and k.upper() not in ("PWD", "OLDPWD")} | more


def object_in(text: str) -> dict:
    """The JSON object in a model's text, which may have a fence or a sentence around it."""
    start, end = text.find("{"), text.rfind("}")
    try:
        found = json.loads(text[start : end + 1]) if start >= 0 else None
    except ValueError:
        found = None
    if not isinstance(found, dict):
        raise NoAnswer("Its answer came in a form that Bullpen cannot read.")
    return found


def events(process: Process) -> Iterator[dict]:
    for raw in process.lines():
        if raw.strip():
            event = json.loads(raw)
            if isinstance(event, dict):
                yield event


class Members:
    """Finds who is there, and asks them. `home` is the user's folder."""

    def __init__(self, home: Path, start: Callable[..., Process] = Process):
        self.home, self.start = home, start
        self.one_local = threading.Lock()
        self.look = Talk("")

    # Who is there -------------------------------------------------------------

    def find(self) -> tuple[list[Member], dict[str, str]]:
        """Everyone who could sit on a council, and why a whole tool cannot. Asks no model anything."""
        found, missing = [], {}
        for name, look in (
            ("Claude Code", self.claudes),
            ("Codex", self.codexes),
            ("OpenCode", self.opencodes),
            ("Ollama", self.ollamas),
        ):
            try:
                found += look()
            except ManagerError:
                missing[name] = "claude.exe is not on this PC."
            except (CannotStart, NoAnswer) as e:
                missing[name] = str(e)
            except (OSError, ValueError, LookupError, TypeError, AttributeError, http.client.HTTPException) as e:
                missing[name] = f"It could not be asked ({type(e).__name__})."
        return found, missing

    def claudes(self) -> list[Member]:
        find_claude(self.home)
        uses = "Uses your Claude plan"
        return [Member(f"claude:{m}", "claude", name, m, uses, m == "sonnet", m == "sonnet") for m, name in CLAUDES]

    def codexes(self) -> list[Member]:
        program("codex")
        return [Member("codex", "codex", "Codex", None, "Uses your ChatGPT plan", True, True)]

    def opencodes(self) -> list[Member]:
        # Without a refresh it lists the models of the day it was built, and those that are gone cannot answer.
        with self.opencode_home() as (env, empty):
            process = self.start([*program("opencode"), "models", "--pure", "--refresh"], "", empty, env)
            late = threading.Timer(LOOK_SECONDS, process.stop)
            late.start()
            try:
                with self.look.hold(process):
                    lines = [raw.decode("utf-8", "replace").strip() for raw in process.lines()]
            finally:
                late.cancel()
                process.close()
        models = [m for m in lines if re.fullmatch(rf"opencode/[\w.-]+{FREE}", m)]
        if not models:
            raise NoAnswer("It lists no free model right now.")
        best = next((m for like in LIKED for m in models if like in m), models[0])
        uses = "Free model in the cloud. Some of these providers keep what they get or train on it"
        return [
            Member(f"opencode:{m}", "opencode", f"OpenCode {m.partition('/')[2]}", m, uses, m == best) for m in models
        ]

    def ollamas(self) -> list[Member]:
        try:
            # Its list takes some seconds when it has not been asked for a while.
            installed, running = (
                json.loads(ask_local("http://{}:{}/api/{}".format(*OLLAMA, what), LOOK_SECONDS))["models"]
                for what in ("tags", "ps")
            )
        except urllib.error.URLError as e:
            raise NoAnswer("It is not running.") from e
        loaded = {m["name"] for m in running}
        models = {}
        for m in installed:
            local = not m.get("remote_host") and not m["name"].endswith("cloud")
            if local and "completion" in m.get("capabilities", ["completion"]):
                models.setdefault(m["digest"], m["name"])
        if not models:
            raise NoAnswer("It has no model that can answer.")
        best = next((n for n in models.values() if n in loaded), next(iter(models.values())))
        uses = "Runs on this PC and uses its graphics card"
        return [
            Member(f"ollama:{n}", "ollama", n.rpartition("/")[2], n, uses, n == best, n == best)
            for n in models.values()
        ]

    # Asking -------------------------------------------------------------------

    def ask(self, member: Member, call: Call, talk: Talk) -> Reply:
        asked = {"claude": self.claude, "codex": self.codex, "opencode": self.opencode, "ollama": self.ollama}
        try:
            return asked[member.kind](member, call, talk)
        except (ManagerError, CannotStart) as e:
            raise NoAnswer(str(e)) from e
        except OSError as e:
            raise NoAnswer(f"{member.name} could not be reached ({type(e).__name__}).") from e
        except ValueError as e:
            raise NoAnswer(f"{member.name} wrote something that Bullpen cannot read.") from e

    def claude_command(self, member: Member, call: Call, session: str) -> list[str]:
        """With a project, call.closed is needed: without it nobody has looked what must stay closed there."""
        if call.folder and call.closed is None:
            raise NoAnswer("Bullpen did not check which project files must stay closed.")
        bare = self.claude_line(member, call, session, [])
        room = MOST_TYPED - len(subprocess.list2cmdline(bare))
        try:
            more = call.closed.rules(room, call.folder) if call.folder else []
        except CannotCheck as e:
            raise NoAnswer(f"It was not asked. {e}") from e
        return self.claude_line(member, call, session, more)

    def claude_line(self, member: Member, call: Call, session: str, more: list[str]) -> list[str]:
        command = [str(find_claude(self.home)), "-p", "--safe-mode", "--restricted"]
        command += ["--tools", "Read,Grep,Glob" if call.folder else ""]
        command += ["--permission-mode", "dontAsk", "--permission-prompts", "none", "--strict-mcp-config"]
        command += ["--disable-slash-commands", "--no-chrome", "--no-session-persistence", "--session-id", session]
        closed = {"permissions": {"deny": [f"Read(**/{name})" for name in SECRET_FILES] + more}}
        command += ["--settings", json.dumps(closed), "--model", member.model]
        command += ["--max-budget-usd", f"{call.budget:.2f}"]
        command += ["--output-format", "stream-json", "--include-partial-messages", "--verbose"]
        if call.schema:
            command += ["--json-schema", json.dumps(call.schema)]
        return [*command, "--system-prompt", call.orders]

    def claude(self, member: Member, call: Call, talk: Talk) -> Reply:
        reply, result = Reply(), None
        with tempfile.TemporaryDirectory(prefix="bullpen-council-", ignore_cleanup_errors=True) as empty:
            command = self.claude_command(member, call, talk.session)
            process = self.start(command, call.prompt(), call.folder or Path(empty), own_environment())
            said = ""
            try:
                with talk.hold(process):
                    for event in events(process):
                        kind = event.get("type")
                        if kind == "system" and event.get("subtype") == "init":
                            reply.model = event.get("model")
                        elif kind == "stream_event":
                            self.claude_part(event.get("event") or {}, talk)
                        elif kind == "assistant":
                            for block in (event.get("message") or {}).get("content") or []:
                                if block.get("type") == "tool_use" and block["name"] != "StructuredOutput":
                                    talk.doing = describe_tool(block["name"], block.get("input") or {})
                        elif kind == "result":
                            result = event
                            break
            finally:
                said = process.close()
        if result is None:
            raise NoAnswer(f"Claude Code ended without an answer. {quoted(said)}")
        reply.cost, reply.tokens = amount(result.get("total_cost_usd")), tokens(result)
        if result.get("subtype") == "error_max_budget_usd":
            raise Spent(f"It used up its ${call.budget:.2f} before it could answer.", reply.cost)
        if result.get("is_error") or result.get("subtype") != "success":
            raise Spent(explain(result), reply.cost)
        reply.text, reply.data = str(result.get("result") or ""), result.get("structured_output")
        if call.schema and not isinstance(reply.data, dict):
            raise Spent("Its answer came in a form that Bullpen cannot read.", reply.cost)
        return reply

    @staticmethod
    def claude_part(event: dict, talk: Talk) -> None:
        if event.get("type") == "message_start":
            talk.partial = ""
        elif event.get("type") == "content_block_delta" and event["delta"].get("type") == "text_delta":
            talk.partial, talk.doing = talk.partial + event["delta"]["text"], None

    @staticmethod
    def codex_command(schema: Path | None) -> list[str]:
        command = [*program("codex"), "exec", "--json", "--sandbox", "read-only", "--ephemeral"]
        command += ["--ignore-user-config", "--ignore-rules", "--skip-git-repo-check", "--color", "never"]
        for feature in NO_CODEX_TOOLS:
            command += ["--disable", feature]
        for setting in (
            'web_search="disabled"',
            'approval_policy="never"',
            "agents.enabled=false",
            "project_doc_max_bytes=0",
        ):
            command += ["--config", setting]
        if schema:
            command += ["--output-schema", str(schema)]
        return [*command, "-"]

    def codex(self, member: Member, call: Call, talk: Talk) -> Reply:
        reply, wrong = Reply(), ""
        with tempfile.TemporaryDirectory(prefix="bullpen-council-", ignore_cleanup_errors=True) as temp:
            empty, form = Path(temp, "room"), None
            empty.mkdir()
            if call.schema:
                form = Path(temp, "form.json")
                form.write_text(json.dumps(call.schema), encoding="utf-8")
            prompt = f"{call.orders}\nThe JSON object:\n{call.prompt()}"
            process, ended = self.start(self.codex_command(form), prompt, empty, own_environment()), False
            try:
                with talk.hold(process):
                    for event in events(process):
                        kind, item = event.get("type"), event.get("item") or {}
                        if kind == "item.completed" and item.get("type") == "agent_message":
                            reply.text = talk.partial = item["text"]
                        elif kind == "turn.completed":
                            used, ended = event.get("usage") or {}, True
                            reply.tokens = {"input": used.get("input_tokens"), "output": used.get("output_tokens")}
                        elif kind in ("error", "turn.failed"):
                            wrong = str(event.get("message") or (event.get("error") or {}).get("message") or "")
            finally:
                said = process.close()
        if not ended or not reply.text.strip():
            raise NoAnswer(f"Codex gave no answer. {quoted(wrong or said)}")
        if call.schema:
            reply.data = object_in(reply.text)
        return reply

    @contextmanager
    def opencode_home(self, orders: str = "") -> Iterator[tuple[dict[str, str], Path]]:
        """An environment in which OpenCode finds no login, no settings and no tools, and an empty folder."""
        council = {"mode": "primary", "prompt": orders, "permission": {"*": "deny"}}
        config = {"share": "disabled", "autoupdate": False, "enabled_providers": ["opencode"]}
        # Its list of models is large, so that one stays from call to call.
        cache = self.home / ".bullpen" / "council-opencode"
        cache.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="bullpen-council-", ignore_cleanup_errors=True) as temp:
            places = {f"XDG_{k}_HOME": str(Path(temp, k.lower())) for k in ("DATA", "CONFIG", "STATE")}
            env = {k: v for k, v in own_environment().items() if not k.upper().startswith("OPENCODE")}
            env |= places | {"XDG_CACHE_HOME": str(cache), "OPENCODE_DISABLE_CLAUDE_CODE": "1"}
            env["OPENCODE_CONFIG_CONTENT"] = json.dumps(config | {"agent": {"council": council}})
            empty = Path(temp, "room")
            empty.mkdir()
            env["PWD"] = str(empty)
            yield env, empty

    def opencode(self, member: Member, call: Call, talk: Talk) -> Reply:
        if not member.model.endswith(FREE):
            raise NoAnswer("Only OpenCode's free models may sit on a council.")
        orders = call.orders
        if call.schema:
            orders += "\nAnswer with one JSON object and nothing else. It has to fit this schema: "
            orders += json.dumps(call.schema)
        parts, reply, wrong = {}, Reply(), ""
        with self.opencode_home(orders) as (env, empty):
            command = [*program("opencode"), "run", "--pure", "--agent", "council", "--format", "json"]
            command += ["--title", "Council", "--model", member.model]
            command += ["--dir", str(empty)]
            process, over = self.start(command, call.prompt(), empty, env), threading.Event()
            logs = Path(env["XDG_DATA_HOME"], "opencode", "log")
            threading.Thread(target=self.watch, args=(logs, process, talk, over), daemon=True).start()
            try:
                with talk.hold(process):
                    for event in events(process):
                        part = event.get("part") or {}
                        if event.get("type") == "text":
                            parts[part["id"]] = part["text"]
                            talk.partial = "\n\n".join(parts.values())
                        elif event.get("type") == "step_finish":
                            used = part.get("tokens") or {}
                            reply.tokens = {"input": used.get("input"), "output": used.get("output")}
                            reply.cost = amount(part.get("cost"))
                        elif event.get("type") == "error":
                            error = event.get("error") or {}
                            wrong = str((error.get("data") or {}).get("message") or error.get("name") or "")
            finally:
                over.set()
                said = process.close()
        reply.text, reply.model = "\n\n".join(parts.values()), member.model
        if wrong or not reply.text.strip():
            raise NoAnswer(f"OpenCode gave no answer. {quoted(talk.trouble or wrong or said)}")
        if call.schema:
            reply.data = object_in(reply.text)
        return reply

    @staticmethod
    def watch(logs: Path, process: Process, talk: Talk, over: threading.Event) -> None:
        """OpenCode only tells its log when a model refuses, and then tries again for ever. A limit ends it here."""
        while not over.wait(LOG_SECONDS):
            said = "".join(f.read_text("utf-8", "replace") for f in logs.glob("*.log"))
            if found := LOGGED.findall(said):
                talk.trouble = found[-1]
                if re.search(r"\blimit\b", talk.trouble, re.I):
                    return process.stop()

    def ollama(self, member: Member, call: Call, talk: Talk) -> Reply:
        prompt = call.prompt()
        # About three characters to a token, on the safe side, or Ollama drops the start of the prompt unasked.
        need = (len(call.orders) + len(prompt)) // 3 + LOCAL_WORDS
        if need > LOCAL_CONTEXT[1]:
            raise NoAnswer("There is too much to read for a model on this PC.")
        body = {
            "model": member.model,
            "stream": True,
            "messages": [{"role": "system", "content": call.orders}, {"role": "user", "content": prompt}],
            "options": {"num_ctx": max(LOCAL_CONTEXT[0], need), "num_predict": LOCAL_WORDS},
            "keep_alive": "2m",
        } | ({"format": call.schema} if call.schema else {})
        talk.doing = "Waiting for the graphics card"
        while not self.one_local.acquire(timeout=0.2):
            if talk.stopped:
                raise NoAnswer("It was stopped.")
        try:
            talk.doing = "Loading its model"
            return self.local(member, body, call, talk)
        finally:
            self.one_local.release()

    def local(self, member: Member, body: dict, call: Call, talk: Talk) -> Reply:
        # Thinking first takes these models minutes, and not every model knows the word.
        shown = self.post("/api/show", {"model": member.model}, talk)
        if "thinking" in json.loads(b"".join(shown)).get("capabilities", []):
            body = body | {"think": False}
        text, last = self.written(body, talk)
        used = {"input": last.get("prompt_eval_count"), "output": last.get("eval_count")}
        reply = Reply(text, None, None, used, member.model)
        if call.schema:
            reply.data = object_in(text)
        elif last.get("done_reason") == "length":
            reply.text += " [cut]"
        return reply

    def written(self, body: dict, talk: Talk, at: tuple[str, int] | None = None) -> tuple[str, dict]:
        """The whole answer and what Ollama said of it at the end. talk has it word by word."""
        text, last = "", {}
        for raw in self.post("/api/chat", body, talk, at):
            if raw.strip():
                last = json.loads(raw)
                if last.get("error"):
                    raise NoAnswer(f"Ollama gave no answer. {quoted(str(last['error']))}")
                message = last.get("message") or {}
                talk.thought += message.get("thinking") or ""
                text += message.get("content") or ""
                talk.partial, talk.doing = text, None
        if not last.get("done") or not text.strip():
            raise NoAnswer("Ollama ended without an answer.")
        return text, last

    def post(self, path: str, body: dict, talk: Talk, at: tuple[str, int] | None = None) -> Iterator[bytes]:
        """at is the Ollama of another computer, as its Computer reaches it."""
        line = Line(http.client.HTTPConnection(*(at or OLLAMA)))
        try:
            with talk.hold(line):
                line.http.request("POST", path, json.dumps(body), {"Content-Type": "application/json"})
                answer = line.http.getresponse()
                if answer.status != 200:
                    raise NoAnswer(f"Ollama refused. {quoted(answer.read(2000).decode('utf-8', 'replace'))}")
                yield from answer
        except (http.client.HTTPException, AttributeError) as e:  # http.client trips over a line cut under it
            raise NoAnswer("Ollama ended the conversation.") from e
        finally:
            line.http.close()


class Spent(NoAnswer):
    """No answer, but it cost something."""

    def __init__(self, message: str, cost: float | None):
        super().__init__(message)
        self.cost = cost


class Line:
    """A connection to Ollama. Cutting it makes Ollama stop generating."""

    def __init__(self, connection: http.client.HTTPConnection):
        self.http = connection
        connection.connect()
        self.socket = connection.sock

    def stop(self) -> None:
        try:
            self.socket.shutdown(2)
        except OSError:  # it is closed already
            pass


def quoted(said: str) -> str:
    said = digest.short(" ".join(said.split()), QUOTED)
    return f"It said: {said}" if said else "It did not say why."
