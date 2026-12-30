"""Which files of a project stay closed to the helpers, besides those that SECRET_FILES in crew.py names.

closed_files(folder, names) looks through the folder and returns Closed. It closes
  - what git ignores there, because that is where people keep what must not be shared,
  - files with what looks like a key, a token or a password in them,
  - what it could not check: files over MAX_BYTES, unreadable ones, links, and all it had no time left for.
CannotCheck means that git could not say what it ignores, so nobody should be sent there.

It looks for typical shapes only, and only once before a release. A secret of an unusual shape stays open.
A password of any shape counts if it stands beside a name such as password, so a file with an invented one is
closed as well. That costs the helpers a file, and the other mistake would cost the user a password.
"""

import json
import math
import os
import re
import subprocess
import time
from collections import Counter, deque
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path

from bullpen.files import open_shared
from bullpen.manager import digest
from bullpen.redact import TOKENS

MAX_BYTES = 1_000_000
SECONDS = 5
GIT_SECONDS = 10
MAX_KNOWN = 50_000
NAMED, IGNORED, SECRET, UNCHECKED = "named", "ignored", "secret", "unchecked"
WHY = {
    NAMED: "by name",
    IGNORED: "ignored by git",
    SECRET: "with what looks like a password or key inside",
    UNCHECKED: "that could not be checked",
}

KEY_FILE = re.compile(r"-----BEGIN (?:[A-Z0-9]+ ){0,3}PRIVATE KEY(?: BLOCK)?-----|^PuTTY-User-Key-File-\d", re.M)
# Python finds a plain beginning fast, but not one behind \b, so that part is looked at second.
TOKEN = [(re.compile(shape.removeprefix(r"\b")), re.compile(shape)) for shape in TOKENS]
LOGIN = re.compile(r"\b[a-z][a-z0-9+.-]{1,20}://[^\s/@:\"'<>{}$]{0,100}:([^\s/@\"'<>{}$]{8,200})@", re.I)
ASSIGNED = re.compile(
    r"""(?<![\w.-])(?P<name>[A-Za-z_][\w.-]{0,80})["']?\]?[ \t]*(?:=>|:=|=|:)[ \t]*"""
    r"""(?:(?P<quote>["'`])(?P<quoted>[^\s"'`]{8,2000})(?P=quote)"""
    r"""|(?P<bare>[\w+/=.~-]{16,2000})(?=[ \t]*(?:[\#;,]|\r?$)))""",
    re.M,
)
PASSWORD_NAME = re.compile(r"pass(?:word|wd|phrase|code)?s?$|pwd$", re.I)
PASSWORD = re.compile(r"password|passwd|passphrase|passcode|pwd|(?<![a-z0-9])pass|secret", re.I)
# Up to three other lines may stand between the name and its value, as in YAML and Terraform.
BELOW = (
    r"""["']?[ \t]*[:=,]?\s{0,30}(?:\{\s{0,30})?(?:["']?[\w.-]{1,40}["']?[ \t]*[:=][^\n]{0,200}\n\s{0,30}){0,3}"""
    r"""["']?(?:value|default)["']?[ \t]*[:=][ \t]*"""
)
# What follows the name when one is written down. The rules above only know long ones and those in quotes.
WRITTEN = [
    re.compile(p, re.I)
    for p in (
        r"""["']?\]?[ \t]*(?:=>|:=|=|:)[ \t]*(?P<quote>["'`])(?P<text>[^"'`\r\n]{4,200})(?P=quote)""",
        r"""["']?[ \t]*[:=][ \t]*(?P<bare>[^\s"'`,;&]{4,200})(?=[ \t]*(?:[\#;,&"'`\r\n]|\Z))""",
        r"""(?:\s[^<>]{0,200})?>\s*(?P<text>[^<>\r\n]{4,200}?)\s*</""",
        r"""["']\s+value=["'](?P<text>[^"'\r\n]{4,200})["']""",
        BELOW + r"""(?P<quote>["'])(?P<text>[^"'\r\n]{4,200})(?P=quote)""",
        BELOW + r"""(?P<bare>[^\s"'`,;&]{4,200})""",
        r"""["']?[ \t]*:[ \t]*[|>][+-]?\d?[ \t]*\r?\n[ \t]+(?P<text>[^\s"'][^\r\n]{3,200})""",
    )
]
# In these a bare word is a variable or a type, elsewhere it is the password itself.
CODE = re.compile(
    r"\.(?:[cm]?[jt]sx?|py[iw]?|go|rs|java|kts?|c|cc|cpp|cs|h|hpp|php|rb|swift|dart|lua|scala|vue|svelte|sql|"
    r"graphql|proto)$",
    re.I,
)
# What stands beside the name when no password is written down: a template, a call, a type, a word for the reader.
NO_PASSWORD = re.compile(
    r"\$\{|\$\(|^\$\w|^%\w+%$|\{\{|^<.*>$|[({\[]|^(?:https?:|\.{0,2}/|!)"
    r"|^(?:true|false|null|none|nil|undefined|string|str|text|varchar|required|optional|disabled|enabled|empty)\b"
    r"|^[^\d]*(?:pass(?:word|wort|phrase|code)|secret)[^\d]*$",
    re.I,
)
A_PATH = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+")
SECRET_NAME = re.compile(
    r"secret|token|passw|passphrase|pwd|credential|auth|private|api_?key|access_?key|account_?key|signing|(?:^|_)key$",
    re.I,
)
# These are long and random too, and every project is full of them.
CHECKSUM = re.compile(
    r"integrity|hash|sha\d*(?:$|_)|checksum|digest|commit|rev(?:ision)?$|etag|fingerprint|uuid|guid|public|resolved",
    re.I,
)
INVENTED = re.compile(r"example|your|placeholder|change_?me|dummy|redacted|x{4}|\*{3}|\.{3}|1234567|abcdefg", re.I)


class CannotCheck(Exception):
    """The message is for the user."""


@dataclass
class Closed:
    """files and folders are relative paths with forward slashes, each with the reason for closing it."""

    files: dict[str, str] = field(default_factory=dict)
    folders: dict[str, str] = field(default_factory=dict)

    def counts(self) -> dict[str, dict[str, int]]:
        def of(kind: dict[str, str]) -> dict[str, int]:
            found = Counter(kind.values())
            return {why: found[why] for why in WHY if found[why]}

        return {"files": of(self.files), "folders": of(self.folders)}

    def say(self) -> str:
        if not self.files and not self.folders:
            return "no files had to be closed"
        both = [many(len(self.files), "file"), many(len(self.folders), "whole folder")]
        total = " and ".join(b for b in both if b)
        reasons = Counter([*self.files.values(), *self.folders.values()])
        return f"{total} closed ({', '.join(f'{reasons[why]} {words}' for why, words in WHY.items() if reasons[why])})"

    def rules(self, room: int, folder: Path) -> list[str]:
        """Read rules for all but what the name rules close already, in at most `room` characters.

        If there are too many, whole folders are closed instead of the files in them."""
        files = {p for p, why in self.files.items() if why != NAMED}
        folders = {p for p, why in self.folders.items() if why != NAMED}
        top = anchor(folder)
        while (
            rules := [file_rule(f, top) for f in sorted(files)] + [folder_rule(f, top) for f in sorted(folders)]
        ) and (len(json.dumps(json.dumps(rules))) > room):
            saved = Counter()
            for path in files | folders:
                if "/" in path:
                    saved[path.rpartition("/")[0]] += len(path)
            if not saved:
                raise CannotCheck("It has too many files that must stay closed.")
            whole = max(saved, key=lambda p: (saved[p], p))
            files = {p for p in files if not p.startswith(f"{whole}/")}
            folders = {p for p in folders if not p.startswith(f"{whole}/")} | {whole}
        return rules


def many(n: int, what: str) -> str:
    return f"{n:,} {what}{'' if n == 1 else 's'}" if n else ""


def spelled(path: str) -> str:
    """As a pattern. ? stands for any one character, so nothing in a file's name can change what the rule means."""
    return re.sub(r"[^\w./-]", "?", path)


def anchor(folder: Path) -> str:
    """The folder as the start of a rule. Without it, a rule for a.py would close every a.py in the project."""
    drive, path = os.path.splitdrive(folder.as_posix())
    if not re.fullmatch("[A-Za-z]:", drive):
        raise CannotCheck("It is not on a drive of this PC.")
    return f"//{drive[0].lower()}{spelled(path)}"


def file_rule(path: str, top: str) -> str:
    return f"Read({top}/{spelled(path)})"


def folder_rule(path: str, top: str) -> str:
    return f"Read({top}/{spelled(path)}/**)"


def randomness(text: str) -> float:
    """Bits for each character. English words have about 3, random letters and digits over 4."""
    return -sum(n / len(text) * math.log2(n / len(text)) for n in Counter(text).values())


def is_secret(name: str, value: str) -> bool:
    if not (re.search(r"\d", value) and re.search(r"[A-Za-z]", value)) or INVENTED.search(value):
        return False
    if re.search(r"[$<>{}()]|^(?:https?:|sha\d+[-:]|\.{0,2}/)", value):
        return False  # a template, an address, a checksum or a path
    name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|[.-]", "_", name)
    if PASSWORD_NAME.search(name):
        return True
    if SECRET_NAME.search(name) and len(value) >= 16:
        return randomness(value) > 3
    if len(value) < 32 or CHECKSUM.search(name):
        return False
    if re.fullmatch(r"[0-9a-fA-F]+", value):
        return randomness(value) > 3
    return bool(re.fullmatch(r"[\w+/=.~-]+", value) and re.search(r"[a-z]", value) and re.search(r"[A-Z]", value)) and (
        randomness(value) > 4
    )


def is_password(found: re.Match, code: bool) -> bool:
    written = found.groupdict()
    bare = written.get("bare")
    value = bare or written["text"]
    if INVENTED.search(value) or NO_PASSWORD.search(value):
        return False
    letters, digits = bool(re.search(r"[^\W\d_]", value)), bool(re.search(r"\d", value))
    if bare and code:
        return letters and digits and not A_PATH.fullmatch(value)
    return letters and digits or len(value) >= 6


def has_secret(data: bytes, code: bool = False) -> bool:
    """code says that this is a program, where a bare word beside "password" is mostly a variable."""
    # Without the zeros, UTF-16 reads like any other text.
    text = data.replace(b"\0", b"").decode("utf-8", "replace")
    if KEY_FILE.search(text):
        return True
    for hint, token in TOKEN:
        if hint.search(text) and any(
            re.search(r"\d", m[0]) and not INVENTED.search(m[0]) for m in token.finditer(text)
        ):
            return True
    if any(not INVENTED.search(m[1]) for m in LOGIN.finditer(text)):
        return True
    if any(is_secret(m["name"], m["quoted"] or m["bare"]) for m in ASSIGNED.finditer(text)):
        return True
    return any(
        is_password(found, code)
        for name in PASSWORD.finditer(text)
        for shape in WRITTEN
        if (found := shape.match(text, name.end()))
    )


def in_repository(folder: Path) -> bool:
    """As git sees it: a folder .git without a HEAD is none."""
    return any((p / ".git").is_file() or (p / ".git/HEAD").is_file() for p in (folder, *folder.parents))


def ignored_by_git(folder: Path) -> tuple[set[str], set[str]]:
    """The ignored files and folders, relative to `folder`."""
    command = ["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", str(folder), "ls-files", "-z"]
    command += ["--others", "--ignored", "--exclude-standard", "--directory"]
    try:
        done = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=GIT_SECONDS,
            env={k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")},
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        raise CannotCheck(f"Git could not say which files it ignores ({type(e).__name__}).") from e
    if done.returncode:
        said = digest.line(done.stderr.decode("utf-8", "replace"), 200)
        raise CannotCheck(f"Git could not say which files it ignores. It said: {said}")
    found = [p for p in done.stdout.decode("utf-8", "surrogateescape").split("\0") if p]
    if any(p in ("./", "/") for p in found):
        raise CannotCheck("Git ignores this whole folder.")
    return {p for p in found if not p.endswith("/")}, {p.rstrip("/") for p in found if p.endswith("/")}


class Checker:
    """Remembers what it found in each file, so that the next release only reads what has changed."""

    def __init__(self, names: list[str], seconds: float = SECONDS, most: int = MAX_BYTES):
        self.folder_names = [n.removesuffix("/**").lower() for n in names if n.endswith("/**")]
        self.file_names = [n.lower() for n in names if "/" not in n]
        self.seconds, self.most = seconds, most
        self.known: dict[str, tuple[tuple[int, int], bool]] = {}

    def __call__(self, folder: Path) -> Closed:
        closed, until = Closed(), time.monotonic() + self.seconds
        files, folders = ignored_by_git(folder) if in_repository(folder) else (set(), set())
        # Nearest folders first: when time runs out, the deep ones are the ones that stay closed.
        left = deque([(folder, "")])
        while left:
            here, at = left.popleft()
            if time.monotonic() > until:
                closed.folders |= {p.rstrip("/"): UNCHECKED for _, p in [(here, at), *left] if p}
                if not at:
                    raise CannotCheck("Its files could not be checked in time.")
                break
            try:
                entries = sorted(os.scandir(here), key=lambda e: e.name)
                if at and any(e.name.lower() == ".git" for e in entries):
                    # A repository in here has its own list, which the outer one does not know.
                    more, whole = ignored_by_git(here)
                    files |= {at + p for p in more}
                    folders |= {at + p for p in whole}
            except (OSError, CannotCheck):
                if not at:
                    raise CannotCheck("Its folder could not be read.") from None
                closed.folders[at.rstrip("/")] = UNCHECKED
                continue
            for entry in entries:
                self._entry(entry, at + entry.name, files, folders, closed, left, until)
        return closed

    def _entry(self, entry, path: str, files, folders, closed: Closed, left: deque, until: float) -> None:
        name = entry.name.lower()
        if entry.is_symlink() or entry.is_junction():
            # It could be a second name for a closed file.
            closed.files[path] = UNCHECKED
        elif entry.is_dir(follow_symlinks=False):
            if name in self.folder_names:
                if name != ".git":  # every project has one, so it says nothing to the user
                    closed.folders[path] = NAMED
            elif path in folders:
                closed.folders[path] = IGNORED
            else:
                left.append((Path(entry.path), f"{path}/"))
        elif any(fnmatchcase(name, pattern) for pattern in self.file_names):
            closed.files[path] = NAMED
        elif path in files:
            closed.files[path] = IGNORED
        elif why := self._look(entry, until):
            closed.files[path] = why

    def _look(self, entry, until: float) -> str | None:
        try:
            st = entry.stat(follow_symlinks=False)
            stamp, known = (st.st_size, st.st_mtime_ns), self.known.get(entry.path)
            if st.st_size > self.most:
                return UNCHECKED
            if known is None or known[0] != stamp:
                if time.monotonic() > until:
                    return UNCHECKED
                with open_shared(Path(entry.path)) as f:
                    data = f.read(self.most + 1)
                if len(data) > self.most:
                    return UNCHECKED
                known = stamp, has_secret(data, bool(CODE.search(entry.name)))
                if len(self.known) >= MAX_KNOWN:
                    self.known.clear()
                self.known[entry.path] = known
        except OSError:
            return UNCHECKED
        return SECRET if known[1] else None
