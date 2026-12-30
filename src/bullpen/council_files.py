"""What a council may see of a project: a list of its files and the text of those that fit the question.

Every member gets the same excerpt, so none of them needs a tool to look at the disk. Files that crew.py keeps
closed to the helpers are neither listed nor read. Neither is what git ignores or what has a password inside, if
the caller gives what closed.py found. What looks like a password in the others is hidden.
"""

import os
import re
from collections.abc import Callable
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath

from .crew.closed import Closed
from .crew.crew import SECRET_FILES
from .redact import SECRETS, clean, hide_slashed

MOST_CHARS = 30_000
MOST_OF_ONE = 9_000
MOST_LISTED = 200
MOST_SEEN = 3_000
MOST_READ = 500
LARGEST = 200_000
# Of a long file only the start is searched, for the longest words of the question.
MOST_SEARCHED = 60_000
MOST_WORDS = 40
SPARE = 2_000
SKIPPED = {"node_modules", "__pycache__", "venv", "dist", "build", "target", "vendor", "site-packages"}
CLOSED_FOLDERS = {name.removesuffix("/**") for name in SECRET_FILES if name.endswith("/**")}
CLOSED_NAMES = [name for name in SECRET_FILES if not name.endswith("/**")]
FIRST = ("readme", "plan.", "pyproject.toml", "package.json", "cargo.toml", "go.mod")
# Words that follow "password is" or "token =" in ordinary prose and code. Nobody's secret is exactly one of them.
ORDINARY = set(
    "a about after all also always an and any are as at be because been before being best better but by can cannot "
    "checked compared correct created deleted different do done empty encoded encrypted entered expired fine for from "
    "generated given good hashed if in invalid it its kept left long lost made missing more must needed never new no "
    "not now of ok on once one only optional or plain read recoverable required reset reversible safe salted sent "
    "set shared short should shown so still stored strong stronger that the their then there this to too typed "
    "unique unknown up use used valid weak what when where which who why will with without wrong you your "
    "none null true false str string int bool bytes self undefined "
    "aes argon2 argon2id bcrypt hs256 md5 pbkdf2 rs256 rsa scrypt sha1 sha256 sha512".split()
)


def ordinary(value: str) -> bool:
    return value.strip(" \t.,;:!?*_`()'\"\u2019\u201d").lower() in ORDINARY or bool(
        re.fullmatch(r"[A-Za-z_.]+\(\)[.)]?", value)
    )


def hide(text: str) -> str:
    """redact.redact, but an answer about passwords stays readable: it would hide the word after "password is"."""
    for pattern, to in SECRETS:
        text = pattern.sub(lambda m, to=to: m[0] if m.re.groups and ordinary(m[0][len(m[1]) :]) else m.expand(to), text)
    return hide_slashed(text)


def closed(name: str) -> bool:
    """Whether crew.py keeps a file or folder of this name closed. The case does not matter on Windows."""
    name = name.lower()
    return name in CLOSED_FOLDERS or any(fnmatchcase(name, pattern) for pattern in CLOSED_NAMES)


def never() -> bool:
    return False


def files_in(folder: Path, over: Callable[[], bool] = never, barred: Closed | None = None) -> list[Path]:
    """Real files only: a link could lead out of the folder."""
    barred = barred or Closed()

    def path(f: Path) -> str:
        return f.relative_to(folder).as_posix()

    found = []
    for at, folders, names in os.walk(folder):
        here = Path(at)
        folders[:] = sorted(
            f
            for f in folders
            if not f.startswith(".")
            and f.lower() not in SKIPPED
            and not closed(f)
            and path(here / f) not in barred.folders
            and not (here / f).is_symlink()
            and not (here / f).is_junction()
        )
        found += [
            here / n
            for n in sorted(names)
            if not closed(n) and path(here / n) not in barred.files and not (here / n).is_symlink()
        ]
        if len(found) >= MOST_SEEN or over():
            break
    return found[:MOST_SEEN]


def text_of(path: Path) -> str | None:
    """None if it is no text, too large, or cannot be opened."""
    try:
        if path.stat().st_size > LARGEST:
            return None
        raw = path.read_bytes()
    except OSError:
        return None
    if b"\0" in raw[:8000]:
        return None
    return raw.decode("utf-8", "replace")


def worth(name: str, text: str, words: set[str]) -> int:
    path, low = name.lower(), text.lower()
    first = 8 if PurePosixPath(path).name.startswith(FIRST) and "/" not in path else 0
    return first + sum(6 * (w in path) + min(low.count(w), 5) for w in words)


def front(text: str, limit: int) -> str:
    """The start of a text with some spare, cut between lines or words: half a key is not recognised as one."""
    if len(text) <= limit + SPARE:
        return text
    part = text[: limit + SPARE]
    return part[: max(part.rfind("\n"), 0)] or part.rsplit(None, 1)[0]


def excerpt(folder: Path, question: str, over: Callable[[], bool] = never, barred: Closed | None = None) -> dict:
    """{listed, not_listed, files: [{path, text}]}, the files that fit the question best first.

    Once over() is true it stops reading and chooses from what it has read."""
    paths = {f.relative_to(folder).as_posix(): f for f in files_in(folder, over, barred)}
    asked = {w.lower() for w in re.findall(r"\w{3,}", question)}
    words = set(sorted(asked, key=lambda w: (-len(w), w))[:MOST_WORDS])
    by_name = sorted(paths, key=lambda n: (-worth(n, "", words), n.count("/"), n))
    texts, fits = {}, {}
    for name in by_name[:MOST_READ]:
        if over():
            break
        if (text := text_of(paths[name])) and text.strip():
            texts[name], fits[name] = text[:MOST_SEARCHED], worth(name, text[:MOST_SEARCHED], words)
    files, room = [], MOST_CHARS
    for name in sorted(texts, key=lambda n: (-fits[n], n.count("/"), n)):
        if room < 500:
            break
        limit = min(room, MOST_OF_ONE)
        start = front(texts[name], limit)
        text = hide(clean(start))
        whole = len(text) <= limit and len(start) == len(texts[name]) < MOST_SEARCHED
        cut = text if whole else f"{text[:limit]} [cut]"
        files.append({"path": hide(name), "text": cut})
        room -= len(cut)
    listed = [hide(n) for n in list(paths)[:MOST_LISTED]]
    return {"listed": listed, "not_listed": len(paths) - len(listed), "files": files}
