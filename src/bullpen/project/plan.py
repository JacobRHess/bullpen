"""From the user's words to the parts of a team: one model call without tools, and every check on its answer.

PLAN sees the user's words, which tools are installed and what the projects are called. It never sees a title, an
agent, a file or a reply. checked() turns its answer into a Plan or refuses it whole: it raises NotSure with a
question for the user, or ManagerError.
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path

from bullpen.crew.say import NotSure, _forms, _listed, _names, _plain
from bullpen.crew.starts import TOOLS, _tools_in
from bullpen.hire import NAMES
from bullpen.manager import digest
from bullpen.manager.manager import UNREADABLE, Call, ManagerError, form
from bullpen.memorizer import RESERVED

MOST_PARTS, FEWEST_PARTS = 5, 2
MOST_PROJECTS = 40
LONGEST = {"goal": 200, "shared": 4000, "task": 2000, "role": 16, "say": 600}
MOST_OWNED, LONGEST_OWNED = 20, 200
NAME = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
KEY = re.compile(r"[a-z]{2,16}")
ALL_TOOLS = re.compile(r"\b(?:all|every|each|mix)\b(?:\s+(?:one|of|a|my|the|your|three))*\s+(?:ai\s+)?tools?\b")
NOT_THIS_TOOL = re.compile(
    rf"\b(?:no|not|without|except|don't use|do not use|instead of)\s+(?:{'|'.join(TOOLS.values())})s?\b"
)


def nullable(schema: dict) -> dict:
    return {"anyOf": [{"type": "null"}, schema]}


SCHEMA = form(
    say={"type": "string"},
    team=nullable(
        form(
            project=form(is_new={"type": "boolean"}, name={"type": "string"}),
            goal={"type": "string"},
            shared={"type": "string"},
            workers={
                "type": "array",
                "items": form(
                    key={"type": "string"},
                    role={"type": "string"},
                    task={"type": "string"},
                    tool={"type": "string", "enum": list(NAMES)},
                    owns={"type": "array", "items": {"type": "string"}},
                    joins={"type": "boolean"},
                ),
            },
        )
    ),
)
PLAN = Call("plan", (Path(__file__).parent / "plan.txt").read_text("utf-8"), SCHEMA)


@dataclass(frozen=True)
class Part:
    key: str
    role: str
    tool: str
    task: str
    owns: tuple[str, ...]
    joins: bool


@dataclass(frozen=True)
class Plan:
    is_new: bool
    name: str
    goal: str
    shared: str
    parts: tuple[Part, ...]
    say: str


def prompt(
    words: str, earlier: list[str], tools: list[str], projects: list[str], asked: int | None, team_now: dict | None
) -> str:
    content = {
        "user_says": words,
        "earlier": earlier,
        "tools": tools,
        "projects": projects[:MOST_PROJECTS],
        "workers_asked": asked,
        "team_now": team_now,
    }
    return json.dumps(content, ensure_ascii=False)


def redacted(team_now: dict | None) -> dict | None:
    """The model of an earlier call wrote most of it."""
    if team_now is None:
        return None
    workers = [w | {k: digest.redact(w[k]) for k in ("role", "task")} for w in team_now["workers"]]
    return team_now | {k: digest.redact(team_now[k]) for k in ("goal", "shared")} | {"workers": workers}


def named_tools(words: str) -> list[str]:
    return _tools_in(NOT_THIS_TOOL.sub("", _plain(words)))


def named_projects(words: str, projects: list[str]) -> list[str]:
    lines = [line.strip(" .!") for line in _plain(words).split("\n")]
    return [p for p in projects if any(_names(line, form) for line in lines for form in _forms(p))]


def refuse_what_cannot_be(words: str, tools: list[str], asked: int | None) -> None:
    """What the user's words alone already rule out, before the call costs anything."""
    if asked is not None and asked > MOST_PARTS:
        raise NotSure(f"A team has at most {MOST_PARTS} agents. How many should it be?")
    if gone := [NAMES[t] for t in named_tools(words) if t not in tools]:
        raise NotSure(f"{' and '.join(gone)} {'is' if len(gone) == 1 else 'are'} not installed on this PC.")
    if not tools:
        raise NotSure("None of Claude Code, Codex and OpenCode is installed on this PC, so nobody can be hired.")


def checked(
    answer: dict, words: str, tools: list[str], projects: list[str], asked: int | None, team_now: dict | None
) -> Plan:
    """words are all that the user typed about this wish. team_now is what PLAN got, or None for a new team."""
    say, team = _fields(answer, "say", "team")
    say = _text(say, "say") or "What exactly should be made?"
    if team is None:
        raise NotSure(say)
    project, goal, shared, workers = _fields(team, "project", "goal", "shared", "workers")
    is_new, name = _fields(project, "is_new", "name")
    if type(is_new) is not bool or not isinstance(name, str) or not isinstance(workers, list):
        raise ManagerError(UNREADABLE)
    if team_now:
        if name != team_now["project"]:
            raise ManagerError("Claude planned these agents for another project.")
        is_new = False
    elif is_new:
        if not (3 <= len(name) <= 40 and NAME.fullmatch(name)) or "-wt-" in name or RESERVED.match(name):
            raise ManagerError("Claude chose a name that cannot be a folder.")
    elif name not in projects or name not in named_projects(words, projects):
        raise NotSure(f"Which project should they work in? {_listed(projects)}")
    here = team_now["workers"] if team_now else []
    parts = [_part(w) for w in workers]
    _count(len(parts), asked, len(here))
    keys = [p.key for p in parts] + [w["key"] for w in here]
    if len(set(keys)) != len(keys):
        raise ManagerError("Claude gave two parts the same name.")
    _tools(parts, words, tools)
    goal, shared = _text(goal, "goal"), _text(shared, "shared")
    if not goal:
        raise ManagerError(UNREADABLE)
    return Plan(is_new, name, goal, shared, _settled(parts, here), say)


def _fields(value, *names: str) -> tuple:
    if not isinstance(value, dict) or set(value) != set(names):
        raise ManagerError(UNREADABLE)
    return tuple(value[n] for n in names)


def _text(value, field: str) -> str:
    if not isinstance(value, str):
        raise ManagerError(UNREADABLE)
    text = digest.clean(value)
    if len(text) > LONGEST[field]:
        raise ManagerError("Claude wrote a plan that is too long to hand over. Say it shorter, or in smaller parts.")
    return text


def _part(worker) -> Part:
    key, role, task, tool, owns, joins = _fields(worker, "key", "role", "task", "tool", "owns", "joins")
    if not isinstance(key, str) or not KEY.fullmatch(key) or key == "main" or RESERVED.match(key):
        raise ManagerError("Claude gave a part a name that cannot be a folder.")
    if not isinstance(role, str) or tool not in NAMES or type(joins) is not bool or not isinstance(owns, list):
        raise ManagerError(UNREADABLE)
    role = digest.line(digest.clean(role), 100)
    # It goes on a command line, after --name.
    if not 1 <= len(role) <= LONGEST["role"] or not role[0].isalpha():
        raise ManagerError("Claude gave an agent a name that does not fit on its badge.")
    if not (task := _text(task, "task")):
        raise ManagerError(UNREADABLE)
    kept = [o for o in owns[:MOST_OWNED] if isinstance(o, str) and _inside(o)]
    return Part(key, role[0].upper() + role[1:], tool, task, tuple(o.replace("\\", "/") for o in kept), joins)


def _inside(path: str) -> bool:
    parts = path.replace("\\", "/").split("/")
    shown = digest.clean(path) == path and not set(path) & set("\n\t:|`")
    return shown and 0 < len(path) <= LONGEST_OWNED and bool(parts[0]) and ".." not in parts


def _count(planned: int, asked: int | None, here: int) -> None:
    if here:
        if here + planned > MOST_PARTS:
            raise NotSure(f"A team has at most {MOST_PARTS} agents, and {here} are there already.")
        if planned != (asked or 1):
            raise ManagerError(f"You asked for {asked or 1} more, but Claude planned {planned}.")
        return
    if asked is not None and planned != asked:
        raise ManagerError(f"You asked for {asked} agents, but Claude planned {planned}.")
    if not FEWEST_PARTS <= planned <= MOST_PARTS:
        raise ManagerError(f"Claude planned {planned} agents, but a team has {FEWEST_PARTS} to {MOST_PARTS}.")


def _tools(parts: list[Part], words: str, tools: list[str]) -> None:
    named, used = named_tools(words), {p.tool for p in parts}
    if used - set(tools):
        raise ManagerError("Claude planned an agent whose program is not installed.")
    allowed = set(tools) if ALL_TOOLS.search(_plain(words)) else {"claude", *named}
    if used - allowed:
        raise ManagerError("Claude planned an agent of a kind that you did not ask for.")
    # Asked for beside Claude Code, or it would be the only one.
    if left_out := [NAMES[t] for t in named if t not in used and t != "claude"]:
        raise NotSure(f"What should {' and '.join(left_out)} do in this team?")


def _settled(parts: list[Part], here: list[dict]) -> tuple[Part, ...]:
    """Exactly one joins, and nothing is owned twice."""
    joiners = [p for p in parts if p.joins]
    if here:
        joiner = None
    elif len(joiners) == 1 and (joiners[0].tool == "claude" or all(p.tool != "claude" for p in parts)):
        joiner = joiners[0]
    else:
        joiner = next((p for p in parts if p.tool == "claude"), parts[0])

    def same(path: str) -> str:
        return path.rstrip("/").lower()

    owned = [same(o) for p in parts for o in {same(o): o for o in p.owns}.values()]
    owned += [same(o) for w in here for o in w["owns"]]
    return tuple(
        Part(p.key, p.role, p.tool, p.task, tuple(o for o in p.owns if owned.count(same(o)) == 1), p is joiner)
        for p in parts
    )
