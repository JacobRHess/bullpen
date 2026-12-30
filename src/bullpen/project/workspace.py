"""The folders a team works in: a new project, or worktrees of one that is there, and the TEAM.md in each.

Nothing here deletes, merges, checks out, pushes or commits anything in a project that was there before. Git runs
as a list of arguments, without a shell, without hooks and never with a question.
"""

import hashlib
import os
import shutil
import subprocess
from dataclasses import dataclass
from itertools import count
from pathlib import Path
from typing import NamedTuple

ROOT = Path("D:/dev/projects")
GIT_SECONDS, TIPS_SECONDS = 60, 5
QUOTED = 200
MOST_TRIES = 9
CAREFUL = ("-c", "core.hooksPath=NUL", "-c", "core.fsmonitor=false")
AS_BULLPEN = ("-c", "user.name=Bullpen", "-c", "user.email=bullpen@localhost", "-c", "commit.gpgsign=false")


@dataclass(frozen=True)
class Workspace:
    """mode new: an empty project made for the team. branches: worktrees of a repo. shared: all in one folder."""

    folder: Path
    mode: str
    base: str | None = None
    dirty: int = 0


@dataclass(frozen=True)
class Tree:
    folder: Path
    branch: str | None


class CannotPrepare(Exception):
    """The message is for the user, and says what was already made."""


def git(
    folder: Path, *args: str, before: tuple[str, ...] = (), seconds: float = GIT_SECONDS, index: Path | None = None
):
    """index is a file to use instead of the project's own index."""
    exe = shutil.which("git.exe")
    if not exe:
        raise CannotPrepare("Git is not installed on this PC, and a team needs it to work side by side.")
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env |= {"GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"} | ({"GIT_INDEX_FILE": str(index)} if index else {})
    try:
        return subprocess.run(
            [exe, *CAREFUL, *before, "-C", str(folder), *args],
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=seconds,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired as e:
        raise CannotPrepare(f"Git did not finish in {folder} within {seconds:g} seconds.") from e
    except OSError as e:
        raise CannotPrepare(f"Git could not be started ({e.strerror}).") from e


def _must(folder: Path, *args: str, **more) -> str:
    done = git(folder, *args, **more)
    if done.returncode:
        said = " ".join((done.stderr or done.stdout).split())[:QUOTED]
        raise CannotPrepare(f"Git refused in {folder}: {said or f'exit code {done.returncode}'}")
    return done.stdout


def shown(folder: Path) -> str:
    return folder.as_posix()


def open_new(root: Path, name: str, typed: bool = False) -> Workspace:
    """Makes the folder, which is also how the name is claimed. typed: the user chose this name themselves."""
    for n in range(1, MOST_TRIES + 1):
        folder = root / (name if n == 1 else f"{name}-{n}")
        try:
            folder.mkdir()
            break
        except FileExistsError:
            if typed:
                raise CannotPrepare(
                    f"{shown(folder)} is already there, and nobody works in it now. Give the new project another "
                    "name, or open an agent in that folder first."
                ) from None
        except OSError as e:
            raise CannotPrepare(f"{shown(folder)} could not be made ({e.strerror}).") from e
    else:
        raise CannotPrepare(f"There are {MOST_TRIES} projects called {name} already. Give this one another name.")
    if folder.resolve().parent != root.resolve():
        raise CannotPrepare(f"{shown(folder)} is not really in {shown(root)}, so nobody was sent there.")
    try:
        _must(folder, "init", "-q", "-b", "main")
        _must(folder, "commit", "-q", "--allow-empty", "-m", "Start", before=AS_BULLPEN)
        base = _must(folder, "rev-parse", "--verify", "HEAD").strip()
    except CannotPrepare as e:
        raise CannotPrepare(f"{e} The new folder {shown(folder)} is still there.") from e
    return Workspace(folder, "new", base)


def open_existing(folder: Path) -> Workspace:
    """Reads only. The user's own checkout stays as it is in every mode."""
    top = git(folder, "rev-parse", "--show-toplevel")
    if top.returncode:
        if "not a git repository" in top.stderr:
            return Workspace(folder, "shared")
        raise CannotPrepare(f"Git refused in {shown(folder)}: {' '.join(top.stderr.split())[:QUOTED]}")
    if not Path(top.stdout.strip()).samefile(folder):
        return Workspace(folder, "shared")
    head = git(folder, "rev-parse", "-q", "--verify", "HEAD^{commit}")
    if head.returncode:
        return Workspace(folder, "shared")
    return Workspace(folder, "branches", head.stdout.strip(), _dirty(folder))


def _dirty(folder: Path) -> int:
    told = iter(_must(folder, "--no-optional-locks", "status", "--porcelain=v1", "-z").split("\0"))
    n = 0
    for entry in told:
        if entry:
            n += 1
            if "R" in entry[:2] or "C" in entry[:2]:
                next(told, None)  # where it was before
    return n


def tree(space: Workspace, key: str, joins: bool) -> Tree:
    if space.mode == "shared":
        return Tree(space.folder, None)
    if space.mode == "new" and joins:
        return Tree(space.folder, "main")
    under = "team-" if _refs(space.folder, "refs/heads/team", exact=True) else "team/"
    for n in count(1):
        own = key if n == 1 else f"{key}-{n}"
        folder, branch = space.folder.parent / f"{space.folder.name}-wt-{own}", f"{under}{own}"
        if not os.path.lexists(folder) and not _refs(space.folder, f"refs/heads/{branch}"):
            break
        if n == MOST_TRIES:
            raise CannotPrepare(f"There are {MOST_TRIES} worktrees for {key} in {shown(space.folder.parent)} already.")
    _must(space.folder, "worktree", "add", "-q", "--no-track", "-b", branch, str(folder), space.base)
    return Tree(folder, branch)


def _refs(folder: Path, name: str, exact: bool = False) -> bool:
    found = _must(folder, "for-each-ref", "--format=%(refname)", name).split()
    return name in found if exact else bool(found)


class Tip(NamedTuple):
    """The last commit on a branch. Only ever compare the subject: agents write it."""

    commit: str
    subject: str


def tips(folder: Path, branches: list[str]) -> dict[str, Tip]:
    refs = {f"refs/heads/{b}": b for b in branches}
    args = ("--no-optional-locks", "for-each-ref", "--format=%(refname) %(objectname) %(subject)", *refs)
    lines = [line.split(" ", 2) for line in _must(folder, *args, seconds=TIPS_SECONDS).splitlines()]
    return {refs[ref]: Tip(commit, subject) for ref, commit, subject in lines if ref in refs}


def brief_name(space: Workspace, id: str) -> str:
    """TEAM.md, unless the project has a file of that name on disk or in its last commit."""
    taken = os.path.lexists(space.folder / "TEAM.md")
    if not taken and space.base:
        taken = git(space.folder, "cat-file", "-e", f"{space.base}:TEAM.md").returncode == 0
    return f"TEAM-{id}.md" if taken else "TEAM.md"


def write_brief(folder: Path, name: str, text: str, known: str | None = None, spare: str = "") -> tuple[str, str]:
    """Returns the name and the sha256 of what was written. A file that is not Bullpen's own, or was changed since,
    stays as it is: known is the sha256 of the last version, and spare the name to use instead."""
    data = text.encode()
    sha = hashlib.sha256(data).hexdigest()
    try:
        if known is not None and _sha(folder / name) == known:
            _replace(folder / name, data)
            return name, sha
        name = spare if known is not None else name
        with open(folder / name, "xb") as f:
            f.write(data)
    except OSError as e:
        raise CannotPrepare(f"{shown(folder / name)} could not be written ({e.strerror}).") from e
    return name, sha


def _sha(file: Path) -> str | None:
    if file.is_symlink() or not file.is_file():
        return None
    return hashlib.sha256(file.read_bytes()).hexdigest()


def _replace(file: Path, data: bytes) -> None:
    new = file.with_name(f"{file.name}.new")
    with open(new, "xb") as f:
        f.write(data)
    os.replace(new, file)


def keep_out_of_commits(folder: Path, name: str) -> None:
    """In .git/info/exclude, which belongs to this PC only and also counts in the worktrees."""
    file = folder / _must(folder, "rev-parse", "--git-path", "info/exclude").strip()
    line = f"/{name}".encode()
    try:
        file.parent.mkdir(exist_ok=True)
        with open(file, "a+b") as f:
            f.seek(0)
            old = f.read()
            if line not in old.splitlines():
                f.write((b"" if not old or old.endswith(b"\n") else b"\n") + line + b"\n")
    except OSError as e:
        raise CannotPrepare(f"{shown(file)} could not be changed ({e.strerror}).") from e
