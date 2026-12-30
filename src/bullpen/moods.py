"""How the newest finished step of a subagent went, for its chudling to cheer or slump about.

Only what the tool recorded counts. A test run counts as passed when its output says so and names no failure:
an exit code alone says little about "pytest | tail".
"""

import logging
import re
from collections.abc import Iterable
from pathlib import Path

from .brain import claude_backwards, codex_backwards
from .far.ids import inner

log = logging.getLogger("bullpen")

LINES = 80
SHELLS = {"Bash", "PowerShell", "exec", "exec_command", "shell", "shell_command"}
CUT = "more characters not shown]"
RUNNERS = {"pytest", "py.test", "unittest", "vitest", "jest", "mocha", "rspec", "phpunit", "ctest"}
# Each starts another program: at once, after its own word, or with -m.
STARTERS = {"env", "time", "timeout", "sudo", "nohup", "exec", "command", "call", "cross-env", "xvfb-run", "winpty"}
STARTERS |= {"npx", "bunx", "pnpx", "uvx", "do", "then", "else", "if", "while", "until", "!"}
WITH_WORD = dict.fromkeys(("uv", "poetry", "pipenv", "hatch", "pdm", "rye", "coverage"), "run") | {"bundle": "exec"}
PYTHONS = {"python", "python3", "py"}
PACKAGES, BETWEEN = {"npm", "pnpm", "yarn", "bun"}, {"run", "run-script", "exec", "dlx", "x"}
TOOLCHAINS = {"cargo", "go", "dotnet", "swift", "deno", "mix"}
BUILDS = {"mvn", "mvnw", "gradle", "gradlew"}
HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1.*?(?:\n\s*\2\b|\Z)", re.S)
QUOTED = re.compile(r"\"((?:\\.|[^\"\\])*)\"|'([^']*)'", re.S)
COLOURS = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
# Codex runs a command from inside a script or a list of arguments.
GIVEN = re.compile(r"\b(?:cmd|command)[\"']?\s*:\s*(\[[^\]]*\]|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|`[^`]*`|[^\n]+)")
PASSED = re.compile(
    r"\b[1-9]\d* (?:tests? )?pass(?:ed|ing)\b|^(?:\S{1,2} )?pass [1-9]|^ok\s+\S"
    r"|\btest result: ok\b|\bBUILD SUCCESS|\bPassed!",
    re.M,
)
FAILED = re.compile(
    r"\b[1-9]\d* (?:tests? )?(?:failed|failing|failures?|errors?)\b|^(?:\S{1,2} )?fail [1-9]|^(?:FAIL|FAILED|not ok)\b"
    r"|\b(?:failures|errors|failed)[:=]\s*[1-9]|\btest result: FAILED|\bBUILD FAIL",
    re.M | re.I,
)


def commands(tool: str, text: str) -> list[str]:
    if tool in ("Bash", "PowerShell"):
        return [text]
    found = []
    for given in GIVEN.findall(text):
        if given[0] == "[":
            words = re.findall(r"\"((?:\\.|[^\"\\])*)\"", given)
            given = words[-1] if len(words) == 3 and words[1].startswith("-") else " ".join(words)
        elif given[0] in "\"'`":
            given = given[1:-1]
        found.append(re.sub(r"\\(.)", lambda m: "\n" if m[1] == "n" else m[1], given))
    return found


def program(word: str) -> str:
    return re.sub(r"\.(?:exe|cmd|bat)$", "", re.split(r"[\\/]", word)[-1].lower())


def runs_tests(command: str) -> bool:
    """Whether one of its programs is a test runner. A test runner that is only mentioned is none."""
    text = re.sub(r"[\\`]\r?\n", " ", HEREDOC.sub("", command))
    text = QUOTED.sub(lambda m: re.sub(r"[\s;&|(){}]", "_", m[1] or m[2] or "_"), text)
    return any(starts_tests(part.split()) for part in re.split(r"[;\n|&(){}]", text))


def starts_tests(words: list[str]) -> bool:
    words = [w for w in words if not re.match(r"(?:\$env:)?\w+=", w)]
    through, wanted, option = STARTERS, False, False
    while words:
        word, *words = words
        name, value = program(word), option
        option = False
        if name in RUNNERS or wanted and re.match(r"test(?::|$)", word):
            return True
        if name in BUILDS:
            return "test" in words
        if name == "node":
            return "--test" in words
        if name in PYTHONS or name in WITH_WORD:
            before = WITH_WORD.get(name, "-m")
            if before not in words or any(w.endswith(".py") for w in words[: words.index(before)]):
                return False
            words = words[words.index(before) + 1 :]
        elif name in PACKAGES or name in TOOLCHAINS:
            through, wanted = BETWEEN if name in PACKAGES else set(), True
        elif word[0] in "-+":
            option = word[0] == "-" and "=" not in word
        elif not value and name not in through and not re.fullmatch(r"\d+[smh]?", word):
            return False
    return False


def mood(step: dict) -> str | None:
    if step["running"] or step["result"] is None:
        return None
    if step["failed"]:
        return "fail"
    if step["tool"] not in SHELLS or step["result"].endswith(CUT):
        return None
    if not any(runs_tests(c) for c in commands(step["tool"], step["text"])):
        return None
    result = COLOURS.sub("", step["result"])
    if FAILED.search(result):
        return "fail"
    return "pass" if PASSED.search(result) else None


def latest(newest_first: Iterable[dict]) -> dict | None:
    """{id, mood} of the newest finished step, or None if there is nothing to feel about it."""
    step = next((s for s in newest_first if s["kind"] == "did" and not s["running"]), None)
    how = mood(step) if step else None
    return {"id": step["id"], "mood": how} if how else None


READERS = {"claude-sub": claude_backwards, "codex": codex_backwards}


class Moods:
    """Reads the end of a subagent's transcript, and only when it has changed."""

    def __init__(self):
        self.known: dict[str, tuple] = {}

    def mark(self, workers: list[dict], transcripts: dict[str, Path]) -> None:
        now = {}
        for w in workers:
            path, read = transcripts.get(w["id"]), READERS.get(inner(w["id"]).partition(":")[0])
            if "parent" not in w or not path or not read or w.get("stale"):
                continue
            try:
                st = path.stat()
                stamp = (path, st.st_size, st.st_mtime_ns)
                before = self.known.get(w["id"])
                felt = before[1] if before and before[0] == stamp else latest(read(path, {"limit": LINES}, True))
            except Exception:  # the collector already reports a transcript that cannot be read
                log.warning("Could not see how the last step of %s went", w["id"], exc_info=True)
                continue
            now[w["id"]] = (stamp, felt)
            if felt:
                w["step"] = felt
        self.known = now
