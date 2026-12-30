"""The newest short thought of every worker, in its own words, from the end of its transcript. Read-only.

Nothing in here is made up: a thought is a passage the agent wrote, or else the name of the step it is on.
"""

import logging
import re
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from .brain import STOPPED, claude_backwards, codex_backwards, opencode_backwards
from .far.ids import inner
from .redact import clean, redact

log = logging.getLogger("bullpen")

MAX_WORDS = 300
MAX_DOING = 120
# Long enough for anything `clip` in brain.py leaves over.
READ_CHARS = 6000
CLIPPED = re.compile(r"\n\[[\d,]+ more characters not shown\]\Z")
# What it said so many steps ago is no longer what it is busy with.
FRESH_STEPS = 10
READERS = 12
CLAUDE_LINES, CODEX_LINES, OPENCODE_MESSAGES = 80, 250, 12

TOOLS = {
    "Read": "read",
    "Grep": "search",
    "Glob": "search",
    "ToolSearch": "search",
    "Edit": "edit",
    "Write": "edit",
    "NotebookEdit": "edit",
    "apply_patch": "edit",
    "WebSearch": "web",
    "WebFetch": "web",
    "web_search": "web",
    "Agent": "send",
    "Task": "send",
    "Workflow": "send",
    "SendMessage": "send",
    "send_message": "send",
    "spawn_agent": "send",
    "followup_task": "send",
    "AskUserQuestion": "ask",
    "request_user_input": "ask",
    "wait": "wait",
    "ComfyUI": "make",
    "Ollama": "say",
}
SHELLS = {"Bash", "PowerShell", "exec", "exec_command", "shell", "shell_command"}
# The start of a command, or of one that follows another, with the variables set for it.
# Lengths have an end, so that no odd text takes long.
START = r"(?:^|[;&|(`]\s*|\n\s*)(?:\w{1,40}=\S{0,200}\s+)*"
FOLDER = r"(?:[^\s;&|(`]{0,200}[\\/])?"
PYTHON = rf"{FOLDER}py(?:thon[\d.]*)?(?:\.exe)?\s+(?:-(?!m\b)\S+\s+)*-m\s+(?:coverage\s+run\s+-m\s+)?"
RUNNER = (
    rf"(?:(?:uv|poetry|pipenv|hatch)\s+run\s+(?:-\S+\s+)*(?:{PYTHON})?|{PYTHON}"
    r"|(?:npx|bunx|npm|pnpm|yarn|bun)\s+(?:(?:exec|run|dlx)\s+)?(?:-\S+\s+)*|(?:time|sudo)\s+|timeout\s+\S+\s+)*"
)
COMMANDS = [
    (kind, re.compile(START + pattern, re.I))
    for kind, pattern in (
        (
            "test",
            rf"{RUNNER}{FOLDER}(?:pytest|unittest|vitest|jest|mocha|ctest|playwright\s+test)(?:\.exe)?(?![\w./\\=-])",
        ),
        ("test", rf"{RUNNER}(?:npm|pnpm|yarn|bun|cargo|go|dotnet|deno|mvn|gradle|make|node)\s+(?:run\s+|--)?test\b"),
        ("edit", r"(?:[^;&|\n]{0,80}[\s.])?apply_patch\b"),
        ("edit", r"(?:cat|echo|printf)\b[^;&|\n]*(?<![\d&>])>>?(?!\s*(?:&|/dev/null|\$null))"),
        ("edit", r"(?:tee|Set-Content|Add-Content|Out-File|(?:sed|perl)\s+(?:-\S+\s+)*-\w*i)\b"),
        ("web", r"(?:curl|wget|Invoke-WebRequest|iwr)\b"),
        ("search", r"(?:rg|grep|findstr|Select-String|git grep)\b"),
        ("read", r"(?:cat|head|tail|type|Get-Content|sed -n)\s"),
    )
]
# A shell that was only started to run what is between the quotes.
WRAPPED = re.compile(
    r"""^\s*(?:\S*[\\/])?(?:bash|sh|zsh|pwsh|powershell)(?:\.exe)?\s+(?:-\S+\s+)*-(?:\w*c|Command)\s+(["'])(.*)\1\s*$""",
    re.I | re.S,
)
HEREDOC = re.compile(r"""<<-?\s*(["']?)(\w+)\1([^\n]*)\n.*?(?:^\s*\2\s*$|\Z)""", re.M | re.S)
QUOTED = re.compile(r"""@(["'])\s*\n.*?\n\1@|"(?:\\.|[^"\\])*"|'[^']*'""", re.S)
COMMENT = re.compile(r"(?:^|(?<=\s))#[^\n]*", re.M)
# After a search, only what passes its matches on. Anything else could have printed the result.
ONLY_SEARCH = re.compile(
    r"^(?:cd\s[^;&|\n]*(?:;|&&)\s*)?(?:[^;&|\n]*\|\s*)?(?:rg|grep|findstr|Select-String|git grep)\b"
    r"(?:[^;&|\n]|>&[12])*"
    r"(?:\|\s*(?:head|tail|sort|uniq|Select-Object)\b[^;&|\n]*)*$",
    re.I,
)
COUNTS = re.compile(r"\s(?:-(?!-)\w*[cLqv]\w*|--(?:count|files-without-match|quiet|invert-match)\S*)(?=\s|$)")
CODEX_COMMAND = re.compile(r"""\bcmd["']?\s*:\s*(["'`])((?:\\.|(?!\1).)+)\1""", re.S)
# Titles that leave out what was run or looked for.
BARE = {"Running a command", "Running a script", "Searching files", "Browsing the web"}
NO_MATCH = re.compile(
    r"^\s*(?:\([^()\n]*\bno (?:output|content|results?)\b[^()\n]*\)"
    r"|no\b[^\n]{0,60}\b(?:found|match\w*|results?|output)\b"
    r"|nothing\b|found (?:0|no)\b|0 (?:match|result|file)\w*|0\s*$)",
    re.I,
)
# Only a sentence that says so outright, and has no word in it that could take it back.
FOUND = re.compile(
    r"^(?:(?:I(?:'ve| have)? |we(?:'ve| have)? )?(?:just )?found (?:it(?=\W*$|[:,])|(?!it\b|out\b)\w)"
    r"|the root cause is (?:the|a|an|that|in)\b)",
    re.I,
)
TAKEN_BACK = re.compile(
    r"\b(?:no|not|none|nothing|nobody|never|neither|zero|0|without|un(?:known|clear|sure|solved)|still|yet|if|whether|"
    r"maybe|perhaps|might|may|could|would|probably|possibly|likely|seems?|mystery|hard|difficult|cannot|\w+n['\u2019]t)\b",
    re.I,
)
SENTENCE = re.compile(r"(?<=[.!?:])\s+")
FENCE = re.compile(r"^\s*(?:```|~~~)")
MARKS = re.compile(r"^\s*(?:#{1,6}\s+|[-*+]\s+|>\s?|\d+[.)]\s+)")
LINK = re.compile(r"!?\[([^\]\n]{0,300})\]\([^)\s]{0,1000}\)")
CODE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")
# Two stars are also a power, a glob and a keyword argument. Those stay. The same rules are in words.js.
BOLD = re.compile(r"(?<![\w*/\\])\*\*(?=[^\s*/])([^*]+)(?<=[^\s*/])\*\*(?![\w*/])")


def cut(text: str, most: int) -> str:
    if len(text) <= most:
        return text
    short = text[: most - 3]
    head, space, _ = short.rpartition(" ")
    return (head if space and len(head) > most * 0.6 else short).rstrip(" ,;:.") + "..."


def hidden(text: str) -> str:
    """Without secrets. Where a text was cut, the last word goes too, because half a secret is not recognised."""
    whole = CLIPPED.sub("", text)
    if whole != text or len(whole) > READ_CHARS:
        whole = whole[:READ_CHARS].rpartition(whole[:READ_CHARS].split()[-1])[0] if whole.strip() else ""
    return redact(clean(whole))


def unmarked(line: str) -> str:
    """A line without the Markdown marks around its words. What stands in backticks stays as it is."""
    kept = []

    def keep(found: re.Match) -> str:
        kept.append(found[2])
        return f"\0{len(kept) - 1}\0"

    line = BOLD.sub(r"\1", LINK.sub(r"\1", CODE.sub(keep, line)))
    return re.sub(r"\0(\d+)\0", lambda found: kept[int(found[1])], line)


def one_line(lines: list[str]) -> str:
    return cut(re.sub(r"\s+", " ", " ".join(lines)).strip(), MAX_WORDS)


def words_of(text: str) -> str:
    """The opening of a passage as one line, without Markdown, code blocks and tables."""
    lines, code = [], False
    for line in hidden(text).splitlines():
        if FENCE.match(line):
            code = not code
            continue
        if code or line.lstrip().startswith("|") or not line.strip(" -*_=#"):
            continue
        lines.append(unmarked(MARKS.sub("", line)).strip())
        if sum(map(len, lines)) > MAX_WORDS:
            break
    return one_line(lines)


def passage_of(text: str) -> str:
    """Its words, or if it is nothing but a code block or a table, what stands in that."""
    if words := words_of(text):
        return words
    lines = (line for line in hidden(text).splitlines() if not FENCE.match(line) and line.strip(" -|:*_=#"))
    return one_line(
        [" ".join(line.strip().strip("|").split("|")) if line.lstrip().startswith("|") else line for line in lines]
    )


def command_of(step: dict) -> str:
    text = step.get("text") or ""
    if step.get("tool") == "exec" and (found := CODEX_COMMAND.search(text)):
        return found[2].replace("\\n", "\n").replace('\\"', '"').replace("\\\\", "\\")
    return text


def bare(command: str) -> str:
    """Only the commands, without what is quoted, written into a file or commented."""
    if wrapped := WRAPPED.match(command):
        command = wrapped[2]
    ran = COMMENT.sub("", QUOTED.sub('""', HEREDOC.sub(r"\3\n", command)))
    return "\n".join(" ".join(line.split()) for line in ran.splitlines() if line.strip())


def says_found(words: str) -> bool:
    return any(FOUND.match(x) and not x.endswith("?") and not TAKEN_BACK.search(x) for x in SENTENCE.split(words))


def has_matches(step: dict) -> bool:
    """Whether a search that is over came back with something."""
    if not step.get("result_lines") or step.get("outcome") == STOPPED or NO_MATCH.match(step["result"]):
        return False
    if step.get("tool") not in SHELLS:
        return True
    if step["tool"] not in ("Bash", "PowerShell"):
        return False  # Codex puts lines of its own around every result
    ran = bare(command_of(step))
    return bool(ONLY_SEARCH.match(ran)) and not COUNTS.search(ran)


def sort_of(step: dict) -> str | None:
    """Which picture a step gets. None for what the harness noted, which is not the agent's own step."""
    kind = step["kind"]
    if kind == "note":
        return "failed" if step["text"].startswith("Stopped: ") else None
    if kind == "thought":
        return "think"
    if kind == "said":
        return "found" if says_found(words_of(step["text"])) else "say"
    if kind == "told":
        return "told"
    if step.get("failed"):
        return "failed"
    if kind == "made":
        return "make"
    tool = step.get("tool") or ""
    if tool in SHELLS:
        ran = bare(command_of(step))
        return next((name for name, pattern in COMMANDS if pattern.search(ran)), "run")
    return TOOLS.get(tool, "run")


def doing(step: dict) -> str:
    title = step.get("title") or "Working"
    if title in BARE:
        what = next((x.strip() for x in command_of(step).splitlines() if x.strip()), "")
        # Codex wraps a command in a script. If the command cannot be told, the script would only confuse.
        if what and (step.get("tool") != "exec" or command_of(step) != step.get("text")):
            title = f"{title}: {what}"
    return cut(re.sub(r"\s+", " ", hidden(title)), MAX_DOING)


def glance(steps: Iterable[dict]) -> dict:
    """What the newest steps, newest first, say about now: its last words, its current step, and a picture."""
    newest = words = running = None
    done = 0
    for step in steps:
        kind = step["kind"]
        if kind == "told":
            break  # whatever is older was about something else
        if kind == "note" and not sort_of(step):
            continue
        newest = newest or step
        if kind in ("thought", "said"):
            if text := passage_of(step["text"]):
                words = {"by": kind, "text": text, "at": step["at"]}
                break
        elif kind != "note":
            running = running or (step if step.get("running") else None)
            done += 1
            if done >= FRESH_STEPS:
                break
    if not newest:
        return {}
    current = running or newest
    sort = sort_of(current)
    if sort == "search" and not running and has_matches(current):
        sort = "found"
    now = at = None
    if current["kind"] == "note":
        now, at = cut(words_of(current["text"]), MAX_DOING), current["at"]
    elif current["kind"] not in ("thought", "said"):
        now, at = doing(current), current["at"]
        if current.get("failed"):
            now = f"{now}, failed"
    return {"kind": sort, "words": words, "now": now, "at": at}


def thought_of(worker: dict, seen: dict) -> dict | None:
    """The bubble of one worker: `text` in its own words if `by` is thought or said, else the step it is on."""
    state, activity = worker["state"], worker.get("activity")
    active = state in ("working", "waiting")
    words, now, kind = seen.get("words"), seen.get("now"), seen.get("kind")
    if state == "waiting":
        # What it needs comes first. Its words are one click away.
        return {"kind": "ask", "by": "does", "text": activity or "Waiting for you", "now": now, "at": None}
    if worker.get("still"):
        kind, now = "wait", activity
    elif active and not now:
        now = activity
        kind = kind or ("think" if activity == "Thinking" else "run")
    if words:
        return {
            "kind": kind,
            "by": words["by"],
            "text": words["text"],
            "now": now if active else None,
            "at": words["at"],
        }
    if active and now:
        return {"kind": kind, "by": "does", "text": now, "now": None, "at": seen.get("at")}
    return None


class Thoughts:
    digest = staticmethod(glance)

    def __init__(self, home: Path):
        self.db = home / ".local/share/opencode/opencode.db"
        self.seen: dict[str, tuple[tuple, dict]] = {}

    def add(self, workers: list[dict], transcripts: dict[str, Path], crew: Callable[[str], dict | None]) -> str | None:
        """Gives each worker its `thought`, if it has one. Returns what went wrong if one could not be read."""
        for w in workers:
            w.pop("thought", None)
        here = [w for w in workers if "stale" not in w]
        faults, kept = [], {}

        def think(w: dict) -> dict | Exception | None:
            try:
                return thought_of(w, self.look(w, transcripts, crew, kept))
            except Exception as e:  # one bad transcript must not silence the others
                return e

        # Opening a file is what takes long here, mostly in the virus scanner.
        with ThreadPoolExecutor(READERS) as pool:
            for w, thought in zip(here, pool.map(think, here), strict=True):
                if isinstance(thought, Exception):
                    fault = f"{type(thought).__name__}: {thought}"
                    log.warning("Could not read the thoughts of %s: %s", w["id"], fault)
                    faults.append(f"{w.get('name', w['id'])}: {fault}")
                elif thought:
                    w["thought"] = thought
        self.seen = kept
        rest = f" (and {len(faults) - 1} more)" if len(faults) > 1 else ""
        return faults[0] + rest if faults else None

    def look(self, w: dict, transcripts: dict, crew: Callable[[str], dict | None], kept: dict) -> dict:
        source, _, rest = inner(w["id"]).partition(":")
        if source == "crew":
            brain = crew(w["id"])
            return self.digest(reversed(brain["steps"])) if brain else {}
        if source.endswith("-desk"):  # on another computer
            source, rest = w["kind"], w["session"]
        path = transcripts.get(w["id"]) or (self.db if source == "opencode" and rest else None)
        if path is None:
            return {}
        live = w["state"] in ("working", "waiting")
        stamp = (path, live, *self.stamp(path))
        known = self.seen.get(w["id"])
        if not known or known[0] != stamp:
            known = (stamp, self.read(source, path, rest, live))
        kept[w["id"]] = known
        return known[1]

    def stamp(self, path: Path) -> tuple:
        stamps = []
        for file in (path, path.with_name(f"{path.name}-wal")) if path == self.db else (path,):
            if file == path or file.exists():
                st = file.stat()
                stamps.append((st.st_size, st.st_mtime_ns))
        return tuple(stamps)

    @staticmethod
    def read(source: str, path: Path, session: str, live: bool, digest: Callable = glance) -> dict:
        if source == "opencode":
            steps = opencode_backwards(path, session, {"limit": OPENCODE_MESSAGES}, live)
        elif source == "codex":
            steps = codex_backwards(path, {"limit": CODEX_LINES}, live)
        else:
            steps = claude_backwards(path, {"limit": CLAUDE_LINES}, live)
        with closing(steps):
            return digest(steps)


def sorted_steps(brain: dict) -> dict:
    """The same brain, with the picture of each step for the trail at its top."""
    steps: Iterator[dict] = (s | {"sort": sort_of(s)} for s in brain.get("steps") or [])
    return brain | {"steps": list(steps)} if brain.get("steps") else brain
