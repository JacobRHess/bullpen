"""The blackboard: which projects agents are on, judged by the folders their recent tool calls touched."""

import json
import logging
import re
import time
from collections import Counter
from collections.abc import Callable
from itertools import islice
from pathlib import Path

from .transcripts import lines_backwards

# After the name comes a slash, or the end of the path. A full stop there ends a sentence, not the name.
PROJECT = re.compile(
    r"(?:\b([a-z]):|/([a-z]))[\\/]+dev[\\/]+(projects|tools|scratch)[\\/]+"
    r"""([\w-](?:[\w.-]*[\w-])?)(?=[\\/]|\.?(?:[\s"'`,;:)\]}&|<>]|$))""",
    re.I,
)
RECENT_LINES = 5000
RECENT_CALLS = 60
# A busy transcript changes all the time, but its project hardly ever does.
RECOUNT_SECONDS = 15
AGENTS = {"claude", "claude-sub", "codex", "opencode"}
log = logging.getLogger("bullpen")


def folder_exists(drive: str, kind: str, name: str) -> bool:
    return Path(f"{drive}:/dev/{kind}/{name}").is_dir()


def projects_in(
    path: Path, exists: Callable[[str, str, str], bool] = folder_exists, folders: Counter | None = None
) -> Counter:
    """folders, if given, also counts the real folders, in which a worktree is not its project."""
    seen, calls = Counter(), 0
    for d in islice(lines_backwards(path), RECENT_LINES):
        if d.get("type") == "assistant":
            content = (d.get("message") or {}).get("content")
            inputs = (
                [b.get("input") for b in content if b.get("type") == "tool_use"] if isinstance(content, list) else []
            )
        elif d.get("type") == "response_item":
            inputs = [d["payload"].get("arguments") or d["payload"].get("input")]
        else:
            continue
        for value in filter(None, inputs):
            calls += 1
            found = PROJECT.findall(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False))
            # Once per call, and a worktree such as shop-wt-login counts as its project.
            names = {(a or b, kind, name.split("-wt-")[0].lower()) for a, b, kind, name in found}
            if folders is not None:
                real = {(a or b, kind.lower(), name.lower()) for a, b, kind, name in found}
                folders.update({f"{d.upper()}:/dev/{k}/{n}" for d, k, n in real if exists(d, k, n)})
            # Agents also write invented paths, in tests for example, so the folder has to be real.
            seen.update({name for drive, kind, name in names if exists(drive, kind, name)})
        if calls >= RECENT_CALLS:
            break
    return seen


def bosses_first(workers: list[dict]) -> list[dict]:
    """A subagent can stand before the one that started it, whose project it takes over."""
    parents = {w["id"]: w.get("parent") for w in workers}

    def depth(w: dict) -> int:
        above, boss = 0, w.get("parent")
        while boss and above < len(workers):
            above, boss = above + 1, parents.get(boss)
        return above

    return sorted(workers, key=depth)


class Board:
    def __init__(self, exists: Callable[[str, str, str], bool] = folder_exists):
        self.exists = exists
        self.counts: dict[str, tuple[float, tuple, Counter]] = {}
        self.folders: dict[str, Counter] = {}

    def _projects(self, id: str, path: Path) -> Counter:
        st = path.stat()
        stamp = (path, st.st_size, st.st_mtime_ns)
        counted, seen, projects = self.counts.get(id, (0, None, None))
        if seen is None or (seen != stamp and time.monotonic() - counted > RECOUNT_SECONDS):
            folders = Counter()
            projects = projects_in(path, self.exists, folders)
            self.folders[id] = folders
            self.counts[id] = (time.monotonic(), stamp, projects)
        return projects

    def folder(self, id: str, project: str | None) -> Path | None:
        found = project and self._folder(id, project)
        return Path(found) if found else None

    def _folder(self, id: str, project: str) -> str | None:
        """Where this one works on the project: the folder itself or one of its worktrees."""
        seen = self.folders.get(id, Counter()).most_common()
        return next((f for f, _ in seen if f.rsplit("/", 1)[1].split("-wt-")[0] == project), None)

    def topics(
        self, workers: list[dict], transcripts: dict[str, Path], known: dict[str, tuple[str, str]] | None = None
    ) -> tuple[list[dict], str | None]:
        """The topics, busiest first, and what went wrong if some transcript could not be read.

        known has the project and folder of agents that Bullpen started, for as long as they have touched nothing."""
        given = known or {}
        self.counts = {id: c for id, c in self.counts.items() if id in transcripts}
        self.folders = {id: c for id, c in self.folders.items() if id in self.counts}
        topics, named, faults = {}, {}, []
        busy: dict[tuple, Counter] = {}
        for w in bosses_first(workers):
            if w["id"].partition(":")[0] not in AGENTS:
                continue
            top = []
            if path := transcripts.get(w["id"]):
                try:
                    top = self._projects(w["id"], path).most_common(1)
                except Exception as e:  # one bad transcript must not wipe the whole board
                    log.warning("Could not read %s for the blackboard: %s: %s", path, type(e).__name__, e)
                    faults.append(f"{path.name}: {type(e).__name__}: {e}")
            if top:
                name, known = top[0][0], True
            elif w["id"] in given:
                name, known = given[w["id"]][0], True
            else:
                name, known = named.get(w.get("parent"), (w["name"], False))
            named[w["id"]] = (name, known)
            fresh = {"name": name, "project": known, "active": 0, "workers": [], "folders": Counter()}
            topic = topics.setdefault((name, known), fresh)
            active = w["state"] in ("working", "waiting") and "stale" not in w
            topic["active"] += active
            topic["workers"].append(w["id"])
            folder = self._folder(w["id"], name) or (given[w["id"]][1] if w["id"] in given and not top else None)
            if known and folder:
                topic["folders"][folder] += 1
                if active:
                    busy.setdefault((name, known), Counter())[folder] += 1
        # Where somebody works right now is where a helper is of use.
        for key, folders in busy.items():
            topics[key]["folders"] = folders
        rest = f" (and {len(faults) - 1} more)" if len(faults) > 1 else ""
        ranked = sorted(topics.values(), key=lambda t: (-t["active"], -len(t["workers"]), t["name"]))
        return ranked, faults[0] + rest if faults else None
