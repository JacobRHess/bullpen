"""A short, redacted account of the office for the READ call of the manager. DISPATCH never sees it.

Tool inputs, tool results and thoughts are left out: they are where secrets and other people's text
mostly are. Redaction by pattern is a second net, not a promise.
"""

import json
import logging
import re
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from bullpen.brain import read_brain
from bullpen.far.ids import inner
from bullpen.redact import clean, redact

log = logging.getLogger("bullpen")

MAX_CHARS = 24_000
MAX_NAME = 100
MAX_HELPERS = 5
MAX_TOPICS = 30
# Characters per quoted text and steps per agent, from roomy to tight. The first that fits is used.
DETAIL = ((700, 8), (350, 5), (150, 3), (60, 1))
STATES = ("waiting", "working", "idle", "open")
TALKERS = ("claude", "codex")


def short(text: str, limit: int) -> str:
    # Redaction comes first: half a key is no longer recognised as one.
    text = redact(clean(text))
    return text if len(text) <= limit else f"{text[:limit]} [cut]"


def line(text: str, limit: int) -> str:
    """For names and titles, which must not look like more than one field."""
    return short(" ".join(text.split()), limit)


def distinct(names: dict[str, str]) -> dict[str, str]:
    """A name for each id that no other id has. The page words it the same way."""
    lines = {id: line(name, MAX_NAME) for id, name in names.items()}
    groups: dict[str, list[str]] = {}
    for id, name in lines.items():
        groups.setdefault(name, []).append(id)
    for name, ids in groups.items():
        if len(ids) == 1:
            continue
        ends = [re.sub(r"\W", "", id) for id in ids]
        count = 4
        while len({end[-count:] for end in ends}) < len(ids) and count < max(map(len, ends)):
            count += 1
        lines |= {id: f"{name} (id ends in {end[-count:]})" for id, end in zip(ids, ends, strict=True)}
    return lines


def ago(at, now: float) -> str | None:
    """`at` is an ISO time or milliseconds, as in the transcripts."""
    if not at:
        return None
    then = datetime.fromisoformat(at).timestamp() if isinstance(at, str) else at / 1000
    minutes = max(0, int((now - then) // 60))
    if minutes < 1:
        return "under a minute"
    if minutes < 120:
        return f"{minutes} min"
    return f"{minutes // 60} hours" if minutes < 48 * 60 else f"{minutes // 1440} days"


def recent(worker: dict, home: Path, read: Callable, now: float) -> dict:
    try:
        brain = read(home, worker)
    except Exception as e:  # one unreadable transcript is reported as such, the others still count
        log.error("manager could not read a transcript: %s", type(e).__name__)
        return {"unreadable": True}
    steps = brain.get("steps")
    if steps is None:
        return {"unreadable": True}
    told = [s for s in steps if s["kind"] == "told"]
    said = [s for s in steps if s["kind"] == "said"]
    found = {}
    if request := brain.get("task") or (told[-1]["text"] if told else None):
        found["last_request"] = request
    if said:
        found["last_said"], found["last_said_ago"] = said[-1]["text"], ago(said[-1]["at"], now)
    found["steps"] = [
        s["text"] if s["kind"] == "note" else s["title"] + outcome(s)
        for s in steps
        if s["kind"] in ("did", "made", "note")
    ]
    return found


def outcome(step: dict) -> str:
    return " (still running)" if step.get("running") else " (failed)" if step.get("failed") else ""


def entry(
    worker: dict,
    name: str,
    helpers: list[dict],
    project: str | None,
    found: dict,
    text: int,
    steps: int,
    now: float,
    known: dict | None = None,
) -> dict:
    """known is what code found out about this one, ready to be shown."""
    out = {
        "name": name,
        "tool": worker["detail"].get("tool") or worker["kind"],
        "computer": worker.get("place"),
        "project": project,
        "state": worker["state"],
        "state_for": ago(worker["since"], now),
        "doing": short(worker["activity"], MAX_NAME) if worker["activity"] else None,
        "last_request": short(found["last_request"], text) if found.get("last_request") else None,
        "last_said": short(found["last_said"], text) if found.get("last_said") else None,
        "last_said_ago": found.get("last_said_ago"),
        "recent_steps": [short(s, MAX_NAME) for s in found.get("steps", [])[-steps:]],
        "activity_could_not_be_read": found.get("unreadable"),
        "helpers": [
            {"name": line(h["name"], MAX_NAME), "doing": short(h["activity"] or "", MAX_NAME)}
            for h in helpers[:MAX_HELPERS]
        ],
        "helpers_not_shown": max(0, len(helpers) - MAX_HELPERS),
    } | (known or {})
    return {k: v for k, v in out.items() if v}


def size(value) -> int:
    return len(json.dumps(value, ensure_ascii=False))


def build(
    snapshot: dict,
    home: Path,
    read: Callable = read_brain,
    limit: int = MAX_CHARS,
    names: dict[str, str] | None = None,
    known: Callable[[str, int], dict] = lambda id, text: {},
) -> dict:
    """names has a distinct name for every worker that is no subagent, and maybe for others too. known(id, text) is
    what code found out about one of them, in texts of about that many characters."""
    now = time.time()
    workers = snapshot["workers"]
    helpers: dict[str, list[dict]] = {}
    for w in workers:
        if "parent" in w:
            helpers.setdefault(w["parent"], []).append(w)
    mains = sorted((w for w in workers if "parent" not in w), key=lambda w: STATES.index(w["state"]))
    names = names or distinct({w["id"]: w["name"] for w in mains})
    topics = snapshot.get("topics", [])
    project = {id: line(t["name"], MAX_NAME) for t in topics if t["project"] for id in t["workers"]}
    found = {w["id"]: recent(w, home, read, now) if has_transcript(w) or keeps_steps(w) else {} for w in mains}

    office = {
        "agents_in_total": len(mains),
        "projects": [
            {
                "name": line(t["name"], MAX_NAME),
                "busy_agents": t["active"],
                "agents": len(t["workers"]),
            }
            for t in topics
            if t["project"]
        ][:MAX_TOPICS],
        "could_not_look_at": sorted(snapshot.get("errors", {})),
    }
    for text, steps in DETAIL:
        agents = [
            entry(
                *(w, names[w["id"]], helpers.get(w["id"], []), project.get(w["id"]), found[w["id"]], text, steps, now),
                known(w["id"], text),
            )
            for w in mains
        ]
        if size(office | {"agents": agents}) <= limit:
            return office | {"agents": agents, "agents_not_shown": 0}
    while agents and size(office | {"agents": agents, "agents_not_shown": len(mains)}) > limit:
        agents.pop()
    return office | {"agents": agents, "agents_not_shown": len(mains) - len(agents)}


def has_transcript(worker: dict) -> bool:
    return inner(worker["id"]).partition(":")[0] in (*TALKERS, "opencode", "claude-desk", "opencode-desk")


def keeps_steps(worker: dict) -> bool:
    """Models and the picture maker of another computer, of which Bullpen wrote down what it saw."""
    return worker["id"] != inner(worker["id"]) and inner(worker["id"]).partition(":")[0] in ("ollama", "comfyui")
