"""Where a chudling that changes code works: its own copy of the project, so that nobody's files are touched.

benches = Benches(home)      ends what a Bullpen that is gone left behind
bench = benches.open(folder) a worktree under ~/.bullpen/bench of the project as it is now, with what is not committed
                             yet in files that git knows, or None if the folder has no git history of its own
bench.keep(title)            makes one commit of what changed and returns Work, or None if nothing did. Its check
                             says what Bullpen could tell of it without running anything
bench.close()                removes the copy
change(project, commit)      a kept change as text
fits(project, commit)        whether it can still be taken over, in words for the agent

The project gets objects in its git store and one ref per kept change under refs/chudlings/, which `git branch` does
not list and `git push` does not send. No branch, index or file of the user is changed, and no hook runs.

Whoever works in a copy may write any file in it, so git must run nothing that is named or stored there: no filter of
.gitattributes, and no settings of a repository inside the copy.
"""

import ast
import json
import logging
import os
import re
import shutil
import sys
import tempfile
import time
import tomllib
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

import psutil

from bullpen.project.workspace import AS_BULLPEN, CannotPrepare, _must, git, open_existing

log = logging.getLogger("bullpen")

MOST_NAMED = 12
MOST_SHOWN = 200_000
MOST_BYTES = 20_000_000
LEFT_INDEX_SECONDS = 3600
COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
PLAIN = ("--no-color", "--no-ext-diff", "--no-textconv")
# A link in the project could lead a helper out of its copy.
NO_LINKS = ("-c", "core.symlinks=false")
MOST_CHECKED = 40
READS = {".py": ast.parse, ".json": json.loads, ".toml": tomllib.loads}
CALLED = {".py": f"Python {sys.version_info.major}.{sys.version_info.minor}", ".json": "JSON", ".toml": "TOML"}
A_TEST = re.compile(r"^[ \t]*(?:(?:async )?def test|(?:test|it)\()", re.M)
CONFLICT = re.compile(r"^(?:<{7}|>{7}) ", re.M)


def careful(folder: Path) -> tuple[str, ...]:
    """Settings for git in a copy. A filter often is a script of the project, which was changed there.

    Files are filtered neither on their way in nor out, so what git knows and what is on the disk stay the same."""
    found = git(folder, "config", "--name-only", "-z", "--get-regexp", r"^filter\.")
    if found.returncode > 1:
        raise CannotPrepare(f"The settings of git in {folder} could not be read.")
    names = {key.split(".", 1)[1].rpartition(".")[0] for key in found.stdout.split("\0") if key.count(".") > 1}
    if any("=" in name for name in names):
        raise CannotPrepare("A filter in the settings of git has a name that cannot be turned off.")
    off = ("clean=", "smudge=", "process=", "required=false")
    return *NO_LINKS, *(word for name in sorted(names) for o in off for word in ("-c", f"filter.{name}.{o}"))


def has_inner_git(folder: Path) -> bool:
    """Whether a repository was put inside the copy. Git would follow the settings of that one too."""

    def lost(error: OSError):
        raise CannotPrepare(f"The copy could not be looked through ({error.strerror}).") from error

    return any(
        name.lower() == ".git" and Path(at) != folder
        for at, folders, files in os.walk(folder, onerror=lost)
        for name in (*folders, *files)
    )


@dataclass(frozen=True)
class Work:
    """A change that is in no branch. files are the first few, of `count` in all."""

    commit: str
    folder: str
    files: list[str]
    count: int
    added: int
    removed: int
    check: str = ""

    def told(self) -> dict:
        return asdict(self)


def _is_bullpen(pid: int) -> bool:
    """Whether a Bullpen may run under this number. Windows gives the number of one that is gone to something else."""
    try:
        return psutil.Process(pid).name().lower().startswith(("python", "bullpen"))
    except psutil.NoSuchProcess:
        return False
    except psutil.Error:
        return True


class Benches:
    def __init__(self, home: Path):
        self.root = home / ".bullpen" / "bench"
        self._sweep()

    def _sweep(self) -> None:
        """A copy whose Bullpen is gone has nobody who would finish it. Its name says whose it is."""
        try:
            left = list(os.scandir(self.root))
        except FileNotFoundError:
            return
        except OSError as e:  # nobody can do a job then, but the office opens
            log.error("The folder for copies cannot be read: %s", e)
            return
        for entry in left:
            pid = entry.name.partition("-")[0]
            if entry.is_dir(follow_symlinks=False):
                if pid.isascii() and pid.isdecimal() and not _is_bullpen(int(pid)):
                    self._remove(Path(entry.path))
            elif pid == "index" and time.time() - entry.stat(follow_symlinks=False).st_mtime > LEFT_INDEX_SECONDS:
                Path(entry.path).unlink(missing_ok=True)

    def open(self, project: Path) -> "Bench | None":
        space = open_existing(project)
        if space.mode != "branches":
            return None
        try:
            self.root.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise CannotPrepare(f"The folder for copies could not be made ({e.strerror}).") from e
        folder = self.root / f"{os.getpid()}-{project.name}-{uuid.uuid4().hex[:8]}"
        base = self._as_it_is(project, space.base) if space.dirty else space.base
        try:
            _must(project, "worktree", "add", "-q", "--detach", str(folder), base, before=careful(project))
        except CannotPrepare:
            self._remove(folder, project)
            raise
        return Bench(self, project, folder, base)

    def _as_it_is(self, project: Path, head: str) -> str:
        """A commit of the files as they are. It uses a copy of the index, because an agent may use git meanwhile."""
        index = project / _must(project, "rev-parse", "--git-path", "index").strip()
        own = self.root / f"index-{uuid.uuid4().hex}"
        try:
            shutil.copyfile(index, own)
            _must(project, "add", "-u", index=own)
            tree = _must(project, "write-tree", index=own).strip()
        except OSError as e:
            raise CannotPrepare(f"The state of {project} could not be read ({e.strerror}).") from e
        finally:
            own.unlink(missing_ok=True)
        return _must(project, "commit-tree", tree, "-p", head, "-m", "As it was", before=AS_BULLPEN).strip()

    def _remove(self, folder: Path, project: Path | None = None) -> None:
        """Only ever a folder of its own making, right under its root."""
        if folder.parent != self.root:
            raise ValueError(f"{folder} is not a copy of Bullpen")
        try:
            project = project or Path(_must(folder, "rev-parse", "--path-format=absolute", "--git-common-dir").strip())
            git(project, "worktree", "remove", "--force", str(folder))
        except CannotPrepare as e:
            log.warning("A copy could not be taken out of its project. %s", e)
        if folder.exists():
            shutil.rmtree(folder, ignore_errors=True)
        if folder.exists():
            log.warning("The copy %s could not be removed", folder)


class Bench:
    def __init__(self, benches: Benches, project: Path, folder: Path, base: str):
        self.benches, self.project, self.folder, self.base = benches, project, folder, base
        self.link = (folder / ".git").read_bytes()

    def keep(self, title: str) -> Work | None:
        file = self.folder / ".git"
        # It says which settings git follows here, and those can start programs.
        if file.is_symlink() or not file.is_file() or file.read_bytes() != self.link:
            raise CannotPrepare("The copy is no longer tied to its project.")
        if has_inner_git(self.folder):
            raise CannotPrepare("There is another git repository inside the copy now.")
        safe = careful(self.folder)

        def here(*args: str) -> str:
            return _must(self.folder, *args, before=(*AS_BULLPEN, *safe))

        here("add", "-A")
        changed = here("diff", *PLAIN, "--cached", "--name-only", "--no-renames", "-z", self.base)
        paths = [self.folder / name for name in changed.split("\0") if name]
        if sum(p.stat().st_size for p in paths if p.is_file()) > MOST_BYTES:
            raise CannotPrepare(f"The changed files are larger than {MOST_BYTES // 10**6} MB.")
        tree = here("write-tree").strip()
        if tree == here("rev-parse", f"{self.base}^{{tree}}").strip():
            return None
        commit = here("commit-tree", tree, "-p", self.base, "-m", title).strip()
        _must(self.project, "update-ref", f"refs/chudlings/{commit[:12]}", commit)
        counted = _must(self.project, "diff", *PLAIN, "--numstat", "--no-renames", "-z", self.base, commit)
        files, added, removed = [], 0, 0
        for entry in filter(None, counted.split("\0")):
            plus, minus, name = entry.split("\t", 2)
            files.append(name)
            added, removed = added + (int(plus) if plus != "-" else 0), removed + (int(minus) if minus != "-" else 0)
        check = checked(self.project, self.base, commit, files)
        return Work(commit, str(self.project), files[:MOST_NAMED], len(files), added, removed, check)

    def close(self) -> None:
        self.benches._remove(self.folder, self.project)


def checked(project: Path, base: str, commit: str, files: list[str]) -> str:
    """What can be said of a change by reading it. A fault that was there before is not one of the change."""
    wrong, fine, tests = [], 0, 0
    for name in files[:MOST_CHECKED]:
        old, new = (_text(project, at, name) for at in (base, commit))
        tests += len(A_TEST.findall(new or "")) - len(A_TEST.findall(old or ""))
        if new is None:
            continue
        kind = Path(name).suffix.lower()
        if CONFLICT.search(new) and not CONFLICT.search(old or ""):
            wrong.append(f"{name} has the marks of a merge conflict in it.")
        elif kind in READS and (line := _fault(kind, new)) is not None:
            if old is None or _fault(kind, old) is None:
                wrong.append(f"{name} cannot be read as {CALLED[kind]}{f', see line {line}' if line else ''}.")
        else:
            fine += kind in READS
    if tests < 0:
        wrong.append("It leaves fewer tests than there were.")
    if wrong:
        return f"Careful: {' '.join(wrong)}"
    if fine:
        return f"The syntax of {fine} changed file{'' if fine == 1 else 's'} is fine. Nothing was run."
    return "Nothing was run."


def _text(project: Path, commit: str, name: str) -> str | None:
    found = git(project, "cat-file", "blob", f"{commit}:{name}")
    return None if found.returncode else found.stdout.removeprefix("\ufeff")


def _fault(kind: str, text: str) -> int | None:
    """The line where it stops making sense, 0 if that is not known, or None if it can be read."""
    try:
        READS[kind](text)
    except (ValueError, SyntaxError, RecursionError, MemoryError) as e:
        return getattr(e, "lineno", None) or 0
    return None


def _known(project: Path, commit: str) -> None:
    if not COMMIT.fullmatch(commit):
        raise CannotPrepare("That is no change of a chudling.")
    known = _must(project, "for-each-ref", "--format=%(objectname)", f"refs/chudlings/{commit[:12]}").split()
    if known != [commit]:
        raise CannotPrepare("This change is no longer in the project.")


def fits(project: Path, commit: str) -> str:
    _known(project, commit)
    with tempfile.TemporaryDirectory() as folder:
        patch = Path(folder) / "change.patch"
        _must(project, "diff", *PLAIN, "--binary", "--full-index", f"--output={patch}", f"{commit}^", commit)
        if not git(project, "apply", "--check", str(patch)).returncode:
            return "It still fits your files as they are now."
        if not git(project, "apply", "--check", "-R", str(patch)).returncode:
            return "Your files have this already, so there may be nothing left to do."
    return (
        "Your files have changed at these places since, so it does not go in by itself. Take over by hand what holds."
    )


def change(project: Path, commit: str) -> tuple[str, bool]:
    """The change as text, and whether it is whole."""
    _known(project, commit)
    text = _must(project, "show", *PLAIN, "--format=", commit)
    return text[:MOST_SHOWN], len(text) <= MOST_SHOWN
