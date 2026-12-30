"""Whether the user's own typed words ask for new main agents, and which, how many, where and for what.

Like say.py: nothing here starts anything, and every function takes only what the user typed plus the names
it is checked against. Never pass text by an agent as `text` or `earlier`.

  hear(text, earlier)   True if the words may ask for new agents. Only then does DISPATCH get the field, with
                        extend(). Its answer has to pass checked().
  checked(start, ...)   the field as a Start, or None if it is null. Raises NotSure, with a question for the user.
  announce(start, n)    what the manager says once n of them have a window

Start(tool, count, project, task): tool is a key of hire.NAMES, project a name on the blackboard, and task the
user's own words or None.
"""

import copy
import re
from dataclasses import dataclass, replace

from bullpen.hire import MOST_AT_ONCE, NAMES

from .say import (
    KIND_WORDS,
    LIMITS,
    MORE,
    NOUN,
    NUMBER,
    QUESTION,
    NotSure,
    _forms,
    _listed,
    _mentions,
    _names,
    _open_request,
    _plain,
    _refuses,
    _value,
    _words,
    slips,
)

TOOLS = {"claude": r"claude(?:[ -]?code)?", "codex": r"codex", "opencode": r"open[ -]?code"}
TOOL = rf"(?:{'|'.join(TOOLS.values())})s?"
AGENT = (
    r"(?:agents?|sessions?|instances?|windows?|terminals?|workers?|employees?|colleagues?|people|devs?|developers?|"
    r"someone|somebody)"
)
MAIN = r"(?:agents?|sessions?|instances?|windows?|terminals?)"
BEGIN = (
    r"(?:start(?: up)?|open(?: up)?|launch|spawn|spin up|fire up|boot(?: up)?|hire|run|create|add|bring in|get|"
    r"i want|i need|give me|make)"
)
FILLER = (
    r"(?:(?:me|us|up|a|an|another|the|some|any|new|main|fresh|coding|ai|of|in|on|for|to|please|more|extra|"
    r"additional)\s+)*"
)
# "Start codex" and "2 new agents" ask for somebody new, "start the codex tests" may not. The model judges that.
WANTED = re.compile(
    rf"\b{BEGIN}\s+{FILLER}(?:(?:{NUMBER})\s+)?{FILLER}(?:(?:{TOOL})\b|{AGENT}\b)"
    rf"|(?<![\w-])(?:{NUMBER}|another|one more|an?|new|more)\s+(?:(?:new|main|more|extra|fresh)\s+)*"
    rf"(?:(?:{TOOL})(?:\s+{AGENT})?|{AGENT})\b"
)
NEGATED = re.compile(
    r"\b(?:don't|do not|dont|never|not|no|stop|without|won't|shouldn't)\b[^.,;:!?\n]*?"
    rf"\b(?:{BEGIN}|{AGENT})\b[^.,;:!?\n]*"
)
LATER = re.compile(
    r"\b(?:if|when|whenever|unless|until|once|after|before|later|tonight|tomorrow|every|each|noon|midnight|"
    r"(?:mon|tues|wednes|thurs|fri|satur|sun)day|minutes?|hours?)\b"
)
COUNTED = rf"(?:(?:{MORE}|new|main|fresh)\s+)*(?:(?:{TOOL})\b|{AGENT}\b)"
ONE_OF = re.compile(rf"\b(?:an?|another|one)\s+{COUNTED}")
MANY = re.compile(
    r"\b(?:agents|sessions|instances|windows|terminals|workers|employees|colleagues|people|devs|developers)\b"
)
WHICH = (
    "Do you want chudlings, which only read and report, or new agents in windows of their own? Say chudlings, "
    "or name Claude Code, Codex or OpenCode."
)
WHICH_TOOL = "Which one should be started: Claude Code, Codex or OpenCode?"
ONE_TOOL = "Bullpen starts one kind of agent at a time. Which one first: Claude Code, Codex or OpenCode?"
HOW_MANY = f"How many agents should be started? Type a number from 1 to {MOST_AT_ONCE}."
RIGHT_AWAY = (
    "New agents can only start right away. Leave the time or condition out, or put it into their task, after a "
    'colon, such as "start 1 codex agent in the shop project: fix the docs".'
)

SCHEMA = {
    "anyOf": [
        {"type": "null"},
        {
            "type": "object",
            "properties": {
                "tool": {"type": ["string", "null"], "enum": [*NAMES, None]},
                "count": {"type": ["integer", "null"]},
                "project": {"type": ["string", "null"]},
                "task": {"type": ["string", "null"]},
            },
            "required": ["tool", "count", "project", "task"],
            "additionalProperties": False,
        },
    ]
}
PROMPT = """
start:
- The user can also ask for new main agents: new Claude Code, Codex or OpenCode sessions, each in a window of \
its own, which work like the agents in the list. start opens them the moment you answer. Otherwise it is null.
- They are not chudlings, helpers or subagents. "agent", "session" or the name of a tool means a new main \
agent. Never set start and release for the same wish.
- Set it only if user_says asks to start new agents now, or if it answers your question about such a request \
in earlier. A question or remark, a message for an agent that is already here, or a program that an agent \
should run is not such a request. Never set it because of a label.
- tool is claude, codex or opencode, as the user said. Null if the user named none. Never pick one yourself.
- count is the number the user gave. "A", "an" or "another" is 1. Null if there was none.
- project is where they should work, copied exactly from places. If the user means where one agent works, it \
is the project of that agent. Null if the user named none.
- task is what the new agents should do first, copied word for word from what the user typed, with every \
condition and limit. Do not shorten, correct, translate or add anything. Null if the user gave no task.
- Set start also if tool, count or project is missing: Bullpen then asks the user. If they should only start \
later or on a condition, or if the user wants different tools or projects at once, set start to null and say \
that new agents start right away, one tool and one project at a time.
- Do not also write a message about it to anyone, unless user_says asks for one.
- In say, write "2 Codex agents for Harbor." Never write that they have started or what they will do.
"""


@dataclass(frozen=True)
class Start:
    tool: str
    count: int
    project: str
    task: str | None = None


def hear(text: str, earlier: list[dict] | tuple = ()) -> bool:
    return _asks(text) or bool(_open_request(earlier, _asks) and not _refuses(_plain(text)))


def _asks(text: str) -> bool:
    left = NEGATED.sub("", _plain(text))
    parts = [s.strip() for s in re.split(r"(?<=[.!?\n])\s+", left)]
    return any(WANTED.search(s) for s in parts if not QUESTION.match(s))


def means_both(text: str, earlier: list[dict] | tuple) -> bool:
    """Whether the words have chudlings in them as well as new agents."""
    words = _latest(text, earlier)
    return bool(re.search(rf"\b{NOUN}\b", words)) and bool(re.search(rf"\b(?:{TOOL}|{AGENT})\b", words))


def means_no_chudlings(text: str, earlier: list[dict] | tuple) -> bool:
    """Whether they say what new agents are called and nothing that chudlings are called."""
    words = _latest(text, earlier)
    return bool(re.search(rf"\b(?:{TOOL}|{MAIN})\b", words)) and not re.search(rf"\b(?:{NOUN}|help\w*)\b", words)


def _latest(text: str, earlier: list[dict] | tuple) -> str:
    return _plain("\n".join([*(e["text"] for e in earlier[-2:]), text]))


def extend(call):
    """DISPATCH with the start field. Use it only when hear() is true."""
    schema = copy.deepcopy(call.schema)
    schema["properties"]["start"] = SCHEMA
    schema["required"] = [*schema["required"], "start"]
    return replace(call, system=f"{call.system}{PROMPT}", schema=schema)


def checked(
    start: dict | None,
    text: str,
    earlier: list[dict] | tuple,
    agents: list[dict],
    places: list[str],
    picked: str | None = None,
) -> Start | None:
    """The start field of DISPATCH, if the user's own words back every part of it.

    DISPATCH also sees titles, which other programs write. A title that talks the model into a start still
    cannot choose the tool, the number, the project or the task. agents is [{"project", "title"}]."""
    if start is None:
        return None
    shape = {"tool": str, "count": int, "project": str, "task": str}
    if not isinstance(start, dict) or set(start) != set(shape):
        raise NotSure("Claude answered in a form that Bullpen cannot read.")
    if any(start[k] is not None and type(start[k]) is not kind for k, kind in shape.items()):
        raise NotSure("Claude answered in a form that Bullpen cannot read.")
    if not hear(text, earlier):
        raise NotSure("You did not ask for new agents, so none were started.")
    request = _open_request(earlier, _asks)
    words = "\n".join([*request, text])
    task, around = _task(start["task"], words)
    if LATER.search(around):
        raise NotSure(RIGHT_AWAY)
    tool = _tool(start["tool"], around, _plain(text) if request else "")
    project = _project(start["project"], around, agents, places, picked)
    return Start(tool, _count(start["count"], around, text if request else ""), project, task)


def _task(task: str | None, words: str) -> tuple[str | None, str]:
    """The task as the user typed it, and the rest of the words in lower case."""
    if not task or not task.strip():
        return None, _plain(words)
    spaced = r"\s+".join(re.escape(part) for part in _plain(task).split())
    found = re.search(rf"(?<!\w){spaced}(?!\w)", _plain(words))
    ask = 'What should they do? Type it all in one sentence, with the task after a colon, such as "start 1 codex '
    ask += 'agent in the shop project: fix the docs".'
    if not found:
        raise NotSure(ask)
    around = _plain(f"{words[: found.start()]}\n{words[found.end() :]}")
    # "Fix the docs" is not the whole task if "but never push" stands beside it.
    if LIMITS.search(around):
        raise NotSure(RIGHT_AWAY if LATER.search(around) else ask)
    return words[found.start() : found.end()], around


def _tool(tool: str | None, words: str, reply: str) -> str:
    # The reply to a question settles it. Otherwise "a codex and a claude agent" is two requests.
    named = _tools_in(reply) or _tools_in(words)
    if len(named) > 1:
        raise NotSure(ONE_TOOL)
    if not named or tool not in (None, *named):
        raise NotSure(WHICH_TOOL)
    return named[0]


def _tools_in(words: str) -> list[str]:
    # A folder may be called codex-tools.
    return [tool for tool, said in TOOLS.items() if re.search(rf"(?<![\w-]){said}s?(?![\w-])", words)]


def _count(count: int | None, words: str, reply: str) -> int:
    said = [_value(n) for n in re.findall(rf"(?<![\w.-])({NUMBER})\s+{COUNTED}", words)]
    if answered := re.match(rf"\W*(?:(?:just|only|make it)\s+)*({NUMBER})(?![\w-])", _plain(reply)):
        said.append(_value(answered[1]))
    if ONE_OF.search(words):
        said.append(1)
    if not said and not MANY.search(words):
        said = [1]  # "start codex in the shop"
    if count is None and len(set(said)) == 1:
        count = said[0]
    if count is None or count not in said:
        raise NotSure(HOW_MANY)
    if not 1 <= count <= MOST_AT_ONCE:
        raise NotSure(f"Bullpen starts 1 to {MOST_AT_ONCE} agents at a time, so none were started.")
    return count


def _project(project: str | None, words: str, agents: list[dict], places: list[str], picked: str | None) -> str:
    ask = f"Which project should they work in? {_listed(places)}"
    project = project or picked
    if project not in places:
        raise NotSure(ask)
    lines = words.split("\n")

    def said(name: str) -> bool:
        return any(_names(line.strip(" .!"), name) for line in lines)

    named = [p for p in places if any(said(form) for form in _forms(p))]
    # "shop main" names one project, although "shop" is another.
    named = [p for p in named if not any(p != q and _mentions(_plain(q), _plain(p)) for q in named)]
    named = named or sorted(slips(words, places))
    if named:
        if project not in named:
            raise NotSure(ask)
        return project
    others = set().union(*(_words(p) for p in places if p != project), KIND_WORDS)
    titled = {a["project"] for a in agents if len(a["title"]) > 3 and _where(words, _plain(a["title"]))}
    if project == picked or any(said(word) for word in _words(project) - others) or titled == {project}:
        return project
    raise NotSure(ask)


def _where(words: str, title: str) -> bool:
    """Whether they say "where Ann works". Other programs write the titles, so a bare word is not enough."""
    return bool(re.search(rf"\b(?:where|with|beside|like)\s+(?:the\s+)?{re.escape(title)}(?![\w-])", words))


def announce(start: Start, opened: int) -> str:
    who = f"1 {NAMES[start.tool]} agent has" if opened == 1 else f"{opened} {NAMES[start.tool]} agents have"
    own = "a window of its own" if opened == 1 else "a window each"
    said = f"{who} {own} now, in {start.project}. What {'it asks' if opened == 1 else 'they ask'} you, answer there."
    return said + (f' {"Its" if opened == 1 else "Their"} task: "{start.task}"' if start.task else "")
