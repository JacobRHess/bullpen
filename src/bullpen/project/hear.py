"""Whether the user's own typed words ask for a whole team, and what they ask of a team that is at work.

Like say.py and starts.py: nothing here starts anything, and it sees only what the user typed plus the names of
the live teams. Never pass text by an agent.

  hear(text, live, earlier, projects) -> Heard
      projects are the names on the blackboard. An agent for another one of them is none for a live team.
      kind  new     a new team, for a new project or one that is there
            add     one or more agents for a live team
            stop, status, join, rest    about a live team. project is its name, or None if none was named.
                    every is true if all live teams are meant
            maybe   ask DISPATCH, with extend()
            no      not about teams
"""

import copy
import re
from dataclasses import dataclass, replace

from bullpen.crew.say import (
    NUMBER,
    POLITE,
    QUESTION,
    _forms,
    _mentions,
    _names,
    _open_request,
    _plain,
    _refuses,
    _value,
)
from bullpen.crew.starts import AGENT, NEGATED, TOOL

WANT = r"(?:(?:i|we) (?:want|need|would like)|(?:i|we)'?d like|give (?:me|us)|get (?:me|us))"
MAKE = r"(?:build|make|create|develop|code|write|start|begin|kick off|set up|put together|do)"
THING = (
    r"(?:project|app|application|site|website|web ?page|page|game|tool|bot|program|script|api|library|extension|"
    r"plugin|dashboard|prototype|service|cli|widget)"
)
ONE = r"(?:this|an?|another|one more|a second|the following)"
FEW = r"(?:[\w'-]+\s+){0,4}?"
GOES_ON = r"(?=\s*(?:[:,.!]|$)|\s+(?:that|which|where|who|to|for|called|named|with|about|in which|so|an?)\b)"
# "I want this project to load faster" is about one that is there.
THERE = r"(?!(?<=this project)(?:\s*,[^,:\n]{1,60},)?\s+to\b)"
GROUP = r"(?:team|squad|group|bunch of (?:agents|workers|people))"
SEVERAL = re.compile(
    rf"{POLITE}(?:{WANT}|{MAKE})\s+(?:these|the following|some|several|(?:{NUMBER}))\s+(?:\w+\s+)?projects\s*(?:[:,]|$)"
)
CLEAR = [
    re.compile(rf"{POLITE}{pattern}", re.S)
    for pattern in (
        rf"(?:{WANT}|{MAKE})\s+(?:(?:me|us)\s+)?{ONE}\s+(?:new\s+|small\s+|little\s+|side\s+|big\s+)*project{THERE}{GOES_ON}",
        rf"(?:{WANT}\s+(?:you\s+)?(?:to\s+)?)?{MAKE}\s+(?:me|us)\s+{ONE}\s+{FEW}{THING}{GOES_ON}",
        rf"(?:{WANT}|start|hire|get|put|assemble|form|send|make|set up|build)\s+(?:(?:me|us)\s+)?{ONE}\s+{FEW}{GROUP}"
        r"\s+(?:of\s+\S+\s+)?(?:\w+\s+)?(?:for|on|to|who|that|:)",
        rf"(?:{WANT}|start|hire|get|put|bring in)\s+(?:(?:me|us)\s+)?(?:some|several|a few|(?:{NUMBER}))\s+(?:new\s+)?"
        rf"{AGENT}\s+(?:to\s+{MAKE}\b|(?:for|on)\s+(?:a|this|my)\s+new\s+)",
    )
]
LOOSE = re.compile(
    rf"\b(?:{MAKE}|{WANT})\s+(?:(?:me|us)\s+)?{ONE}\s+{FEW}(?:{THING}|{GROUP})\b|\b{GROUP}\s+(?:for|on)\b", re.S
)
# Code has sessions, windows and terminals too, so those need the name of a tool.
COLLEAGUE = r"(?:agents?|workers?|employees?|colleagues?|people|person|devs?|developers?)"
ONE_MORE = re.compile(
    rf"{POLITE}(?:(?P<add>add)|hire|get|bring in|send|start|{WANT})\s+(?:me\s+|us\s+)?"
    rf"(?:(?P<more>another|one more|an extra|(?:{NUMBER})\s+more)|an?|{NUMBER}|(?=some(?:one|body)\b))\s*"
    rf"(?:(?:new|extra)\s+)*(?:(?:{TOOL})(?:\s+{AGENT})?|{COLLEAGUE}|some(?:one|body)(?=\s+(?:who|to|for)\b))(?![\w-])"
)
# What makes it a person: "add a worker who", but not "add a worker thread" or "add an agent to the list".
SOME = r"(?:the|an?|my|our|your|this|that|these|those|its?|each|every|all|both|them|which|whom)"
GOES_TO_WORK = r"\s*(?:$|[:,.;!?\n])|\s+(?:who|that|which|for|on|and|as|called|named|please|now)\b"
MANNERS = re.compile(r"\s(?:please|pls|now|right now|immediately|at once|right away|thanks|thank you|again)$")
STOP = r"(?:stop|end|close|shut down|fire|dismiss|disband|kill|cancel|halt|terminate|quit|abort|call off)"
ANOTHER = re.compile(
    rf"\b(?:another|a second|second|one more|a new|different)\s+(?:new\s+)?(?:project|{GROUP})\b"
    rf"|\bbeside (?:it|that|them)\b|\bat the same time\b|^{POLITE}also\b|\bi also (?:want|need)\b"
    r"|\balso (?:start|build|make|create)\b"
)
ALONE = re.compile(r"\b(?:project|team)\b")

SCHEMA = {"type": "boolean"}
PROMPT = """
project:
- The user can also want something made by a whole new team: Bullpen then plans it, opens a window for each of \
several new agents, and they start at once. project true starts that. Otherwise it is false.
- Set it to true only if user_says asks, as an order for now, to have something new made, or to put a new team on \
something, or if it answers your question about such a wish in earlier. False for a question, a remark, a \
deadline or a complaint about work that is under way, a job for an agent that is already here, and anything \
that should only start later. Never set it because of a label.
- If it is true, write no messages, and leave every other wish out. If you cannot tell whether a new team or an \
agent that is here should do it, set it to false and ask that in say.
"""


@dataclass(frozen=True)
class Heard:
    kind: str
    project: str | None = None
    every: bool = False


NO, MAYBE = Heard("no"), Heard("maybe")


def hear(
    text: str,
    live: list[str] | tuple = (),
    earlier: list[dict] | tuple = (),
    projects: list[str] | tuple = (),
) -> Heard:
    heard = _alone(text, live, projects)
    if heard.kind in ("no", "maybe") and not _refuses(_plain(text)):
        if request := open_request(earlier, live, projects):
            return _alone(request[0], live, projects)
    return heard


def open_request(
    earlier: list[dict] | tuple, live: list[str] | tuple = (), projects: list[str] | tuple = ()
) -> list[str]:
    """A wish that is still being cleared up, with what the user typed since."""
    return _open_request(earlier, lambda typed: _alone(typed, live, projects).kind in ("new", "maybe", "add"))


def means_picked(text: str, live: list[str] | tuple = ()) -> bool:
    """With an agent picked, "build me a page" and "add a worker" are for that one."""
    return not ALONE.search(_plain(text)) and not _named(_plain(text), live)


def wants_several(text: str) -> bool:
    return bool(SEVERAL.match(_plain(text).strip()))


def wants_another(words: str) -> bool:
    return any(ANOTHER.search(line.strip()) for line in _plain(words).split("\n"))


def extend(call):
    """DISPATCH with the project field. Use it only when hear() said "maybe"."""
    schema = copy.deepcopy(call.schema)
    schema["properties"]["project"] = SCHEMA
    schema["required"] = [*schema["required"], "project"]
    return replace(call, system=f"{call.system}{PROMPT}", schema=schema)


def _alone(text: str, live: list[str] | tuple = (), projects: list[str] | tuple = ()) -> Heard:
    plain = re.sub(r"[\s.!?]+$", "", _plain(text).strip())
    if live and (heard := _about_a_team(plain, live)):
        return heard
    left = NEGATED.sub("", plain)
    asks = not QUESTION.match(plain)
    # A second project beside a live one is no worker for that one, so clear wishes come first.
    if asks and any(p.match(left) for p in (*CLEAR, SEVERAL)):
        return Heard("new")
    if live and _one_more(left, live, projects):
        return Heard("add", mentioned(plain, live))
    return MAYBE if asks and LOOSE.search(left) else NO


def _one_more(plain: str, live: list[str] | tuple, projects: list[str] | tuple) -> bool:
    found = ONE_MORE.match(plain)
    if not found:
        return False
    rest = plain[found.end() :]
    names = "|".join(re.escape(form) for name in live for form in _forms(name))
    team = rf"(?:(?:the|my|our|this|that)\s+)?(?:(?:{names})|(?:team|project))(?![\w-])"
    if not re.match(rf"{GOES_TO_WORK}|\s+(?:to|in)\s+{team}|\s+to\s+(?!{SOME}\b)\w", rest):
        return False
    if re.match(r"\s+to\b", rest) and found[0].split()[0] == "send" and not re.match(rf"\s+to\s+{team}", rest):
        return False  # "send a worker to tidepool"
    # "Another worker for docs" is for the team, even if a project is called docs.
    asked = re.split(r"[:,.;!?\n]", rest)[0] if not (found["add"] or found["more"]) else ""
    others = [p for p in projects if p not in live and any(_names(asked, form) for form in _forms(p))]
    return not others or bool(_named(plain, live))


def _about_a_team(plain: str, live: list[str] | tuple) -> Heard | None:
    while (cut := MANNERS.sub("", plain).rstrip(" \t\n.,!?")) != plain:
        plain = cut
    called = {form: name for name in live for form in _forms(name)}
    names = "|".join(re.escape(form) for form in sorted(called, key=len, reverse=True))
    team = (
        rf"(?:(?:the|my|this|that|our|your)\s+)?(?:(?:whole|entire)\s+)?"
        rf"(?:(?P<name>{names})(?:'s)?(?:\s+(?:team|project))?|(?:team|project)(?:\s+(?P<other>{names}))?)"
    )
    status = r"(?:(?:what(?:'s| is)\s+)?(?:the\s+)?(?:status|progress|state)|update|report)\s*(?:of|on|from|for)?"
    every = (
        r"(?:all|both|every)\s+(?:(?:of\s+)?(?:the|my|our|these|those)\s+)?(?:live\s+|running\s+)?(?:teams?|projects?)"
    )
    windows = r"(?:(?:the|its|their|all)\s+)*(?:windows|terminals|agents|workers)"
    if re.fullmatch(rf"{POLITE}{STOP}\s+{every}(?:\s+and\s+{STOP}\s+{windows})?", plain):
        return Heard("stop", every=True)
    if re.fullmatch(rf"{POLITE}(?:status|progress|status report)", plain):
        return Heard("status", every=True)
    for kind, pattern in (
        ("stop", rf"{STOP}\s+(?:{windows}\s+(?:of|in|from)\s+)?{team}(?:\s+and\s+{STOP}\s+{windows})?"),
        ("status", rf"(?:{status}|how(?:'s| is| are))\s+{team}(?:\s+(?:going|doing|coming along))?"),
        (
            "join",
            r"(?:join|merge|combine|put)\s+(?:the\s+|all\s+)*(?:parts|pieces|branches)(?:\s+together)?"
            rf"(?:\s+(?:of|in|for)\s+{team})?",
        ),
        ("rest", rf"(?:start|open)\s+the\s+(?:rest|others|missing ones)(?:\s+(?:of|in|for)\s+{team})?"),
    ):
        if found := re.fullmatch(POLITE + pattern, plain):
            return Heard(kind, called.get(found["name"] or found["other"]))
    return None


def mentioned(words: str, live: list[str] | tuple) -> str | None:
    found = _named(_plain(words), live)
    return found[0] if len(found) == 1 else None


def _named(plain: str, live: list[str] | tuple) -> list[str]:
    return [n for n in live if any(_mentions(plain, form) for form in _forms(n))]


def asked_count(words: str) -> int | None:
    """How many agents the user wants. "A game for 4 players" and "a planner for 3 people" say nothing about that."""
    # The page's form puts a chosen size at the end. Any other number in it belongs to the wish.
    if form := re.match(r"start (?:a|another) team for [^:]{1,200}: ", words, re.I):
        size = re.search(r" Hire (\d+) agents?\.$", words[form.end() :])
        return int(size[1]) if size else None
    number = rf"(?<![\w.-])({NUMBER})"
    agents = r"(?:agents|agent|sessions|workers|worker|employees|colleagues|devs|dev|developers|developer|windows)"
    found = re.findall(
        rf"\b{GROUP}\s+of\s+{number}(?![\w-])|{number}[\s-]+(?:person|man|agent|worker)\s+{GROUP}\b"
        rf"|(?<!\bfor )(?<!\bwhere )(?<!\bof ){number}\s+(?:(?:new|more|extra|main)\s+)*(?:{TOOL}\s+)?{agents}\b"
        rf"|\b(?:hire|get|bring in|put)\s+(?:me\s+|us\s+)?{number}\s+(?:(?:new|more|extra)\s+)*people\b",
        _plain(words),
    )
    return _value(next(n for n in found[-1] if n)) if found else None
