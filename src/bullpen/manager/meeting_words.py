"""Whether the user's own typed words ask for a meeting, and with whom, about what.

hear(text, agents, picked, stage) -> Wish, STOP, STOP_FIRST, or None if the words are about something else.
STOP_FIRST means that more was typed than to stop. Raises NotSure, with a question for the user, if they ask
for a meeting that is not clear. It needs no model call. stage is that of the meeting of now, if there is one.
agents is [{"id", "name", "project", "kind", "state"}], the sessions that could take part, and picked the
id of the agent that this chat is about. Never pass text by an agent as text: names only ever get compared.
"""

import re
from dataclasses import dataclass

from bullpen.crew.say import POLITE, _plain

from .meeting import MOST
from .stop_words import angry_no, means_stop, steady

ROUNDS = r"(?:,?\s+(?:in|for|with)\s+(?P<rounds>one|two|1|2)\s+rounds?)?"
NAMES = r"(?P<names>[^:?!\n]+?)"
MEETING = r"(?:(?:short|quick|little|small|new)\s+)?(?:meeting|huddle|get-together|round table)"
# These need two. To decide or to figure something out, each could do alone.
TALK = (
    r"(?:meet(?: up)?|have (?:a |another )?(?:short |quick )?(?:meeting|talk|chat|huddle|discussion)|talk|discuss|"
    r"debate|confer|huddle|compare notes|agree|argue|"
    r"(?:decide|settle|figure (?:it )?out|work (?:it )?out)(?= together| with each other| among themselves))"
)
TOGETHER = (
    r"(?:\s+(?:together|with each other|with one another|to each other|to one another|among themselves|it over))?"
)
ABOUT = (
    r"(?:\s*:\s*|\s+(?:about|on|over|regarding)\s+|\s+(?:to|and)\s+(?:discuss|decide|settle|talk about|"
    r"talk over|figure out|work out|agree on|debate|compare)\s+|\s+(?=(?:whether|if|how|what|which|who|why)\b))"
)
TOPIC = rf"(?:{ABOUT}(?P<topic>.+?))?"
ASKS = [
    re.compile(rf"{POLITE}{pattern}{ROUNDS}", re.S)
    for pattern in (
        rf"(?:start|hold|call|set up|open|arrange|have|begin|make|do)\s+(?:a|an|the|another)\s+{MEETING}"
        rf"\s+(?:with|between|of|for|among)\s+{NAMES}{TOPIC}",
        rf"(?:let|have|get|make|ask|tell)\s+{NAMES}\s+(?:to\s+)?(?:please\s+)?{TALK}{TOGETHER}{TOPIC}",
        rf"(?:let|have|get|make|ask|tell)\s+{NAMES}\s+(?:to\s+)?(?:discuss|debate)\s+(?P<topic>.+?)",
        rf"(?:bring|put|get|call|gather)\s+{NAMES}\s+together(?:\s+for\s+a\s+{MEETING})?{TOPIC}",
        rf"{NAMES}\s+should\s+{TALK}{TOGETHER}{TOPIC}",
        rf"{NAMES}\s+should\s+(?:discuss|debate)\s+(?P<topic>.+?)",
    )
]
WITHOUT_NAMES = re.compile(
    rf"{POLITE}(?:start|hold|call|set up|open|arrange|have|begin)\s+(?:a|an|another)\s+{MEETING}(?P<topic>{ABOUT}.+)?",
    re.S,
)
# As likely a remark about a meeting as a wish for one, so it never starts one.
WITHOUT_VERB = re.compile(rf"{POLITE}(?:a\s+)?{MEETING}\s+(?:with|between|of)\s+{NAMES}{TOPIC}", re.S)
REMARK = re.compile(
    r"n't\b|\b(?:is|are|was|were|be|been|has|have|had|did|does|went|goes|not|never|no|needed|helped|failed|seems?)\b"
)
STOP, STOP_FIRST = "stop", "stop first"
BEFORE = (
    r"(?:(?:hey|hi|oh|ok|okay|please|pls|now|manager|then|just|also|actually|sorry|no|nope|nah|wait|go ahead and|"
    r"can you|could you|can we|let's|never ?mind)[\s,.!;:]+)*"
)
ENDS = r"(?:stop|kill|end|cancel|call off|break up|finish|abort|quit|halt)"
THE = r"(?:(?:the|this|that|their|our|my|a)\s+)?"
STOPS = re.compile(rf"{BEFORE}{ENDS}\s+{THE}{MEETING}")
# The rest is only for while there is a meeting. Then stopping is always safe, and a model call would be too late.
ITS = rf"{THE}(?:{MEETING}|talk|discussion|conversation|debate|chat)"
STOPS_NOW = re.compile(
    rf"{BEFORE}(?:{ENDS}\s+{ITS}|(?:call|break)\s+{ITS}\s+(?:off|up)|no (?:more )?{MEETING}|"
    rf"{ITS}\s+(?:is|should be)\s+(?:off|over|cancell?ed))"
    r"(?P<more>\s*$|\s*[.,;:!].*|\s+(?:and|then|but|between|with|of|about|on|over|right|at|before|because|it|i)\b.*)",
    re.S,
)
IT = (
    r"(?:\s+(?:it|that|this|them|everything|everyone|all(?: of (?:it|them))?|now|right now|immediately|talking|"
    r"asking))*"
)
SHORT = re.compile(
    rf"{BEFORE}(?:(?:stop|kill|cancel|abort|quit|halt|end|scrap|scratch|drop){IT}|"
    r"call (?:it|that|this|them|it all) off|"
    r"call off(?: (?:it|that|this))?|never ?mind(?: (?:it|that|this))?|forget (?:about )?(?:it|that|this)|"
    r"(?:that's )?enough)"
)
# Before anybody is asked, every no counts, whatever comes after it.
NO = re.compile(
    r"(?:(?:oh|ok|okay|please|sorry|hey|hm+|manager)[\s,.!;:]+)*(?:no|nope|nah|wait|hold (?:on|off|it)|stop|cancel|"
    r"abort|halt|never ?mind|forget (?:it|that|this)|don't|do not|dont|not|actually|scratch that|leave (?:it|them))\b"
)
GO_ON = re.compile(
    r"(?:no (?:problem|worries|rush|need|hurry|objections?)|not bad|"
    r"(?:don't|do not|dont) (?:worry|stop|cancel|wait|hurry))\b"
)
AND_MORE = re.compile(r"\s*[.,;:!]\s*\w|\s+(?:and|then|but)\b")
SPLIT = re.compile(r"\s*(?:,\s*(?:and|&)\s+|,|&|\+|\band\b|\bwith\b|\bplus\b|\bversus\b|\bvs\.?)\s*")
EVERYONE = re.compile(
    r"(?:all|everyone|everybody|them all|all of them|all (?:the |my |of the |of my )?(?:agents|workers|sessions)|"
    r"every (?:agent|worker|session)|the (?:whole )?(?:team|office))(?: who(?:'s| is| are)? (?:idle|free))?"
)
SPEAKERS = {"i", "we", "you", "they"}
PICKED = {"it", "this", "this one", "that one", "him", "her", "them"}
KINDS = {"claude": "claude", "claude code": "claude", "codex": "codex", "opencode": "opencode", "open code": "opencode"}
TRIM = re.compile(r"^(?:the|my|our|both|agents?)\s+|\s+(?:agents?|sessions?|workers?|one|project|team|desk)$")
LATER = re.compile(
    r"^\W*(?:if|when|once|after|before|as soon as|tomorrow|later|tonight|at \d)\b"
    r"|\b(?:tomorrow|tonight|later(?: today)?|in (?:\d+|an?|half an) (?:min\w*|hours?)|every (?:day|hour|morning|week)|"
    r"(?:when|once|after|as soon as) (?:they|he|she|it|everyone|everybody|you|i)\b.*|"
    r"(?<!for )(?:on|next|this) (?:(?:mon|tues|wednes|thurs|fri|satur|sun)day|week|month|morning|afternoon|evening))$"
)
CONDITION = r"\b(?:when|whenever|once|after|before|until|till|unless|if|as soon as|while)\b"
# "ports when the build is done" sets a time. "what to do after the release" is a topic.
A_TIME = re.compile(CONDITION)
ASKING = re.compile(r"\b(?:what|how|why|which|who|whose|whether|where)\b|^(?:when|if)\b")
AN_EVENT = re.compile(
    rf"(?!^){CONDITION}.*\b(?:done|finished|ready|over|green|merged|completed?|passe[sd]|through|idle|free|back)$", re.S
)
TWO_SENTENCES = re.compile(r"[.!?;]\s+\S")
TAKEN_BACK = re.compile(
    r"(?:,|\b(?:and|but|or))\s+(?:(?:and|but|or|please|then|well|oh)[\s,]+)*(?:(?:don't|do not|dont|never ?mind|nope|"
    r"actually|(?:just |only )?(?:kidding|joking)|not (?:yet|now|today|really)|no wait)\b|no$|no,|wait$|"
    r"(?:wait|hold|stop|cancel|forget|scratch|drop) (?:it|on|off|that|this|the meeting)\b|"
    r"(?:is|would|does|should|will|can|how much (?:is|would|does|will)) (?:it|that|this|they)\b)"
    r"|\b(?:not (?:yet|now|today|really|needed|necessary)|just kidding|never ?mind|forget it|cancel that|no wait)$"
)
MORE_ROUNDS = re.compile(
    r"\b(?:for|in|with) (?:\d+|three|four|five|six|seven|eight|nine|ten|many|several|more) rounds?$"
)
ONE_ORDER = re.compile(
    r"(?:[.;,]|\band|\bthen)\s+(?:then\s+|please\s+)?(?:tell|message|release|send|start|ask)\b", re.S
)
EXAMPLE = 'Type it in one line, like "let Harbor and Pier talk about the login page".'


@dataclass(frozen=True)
class Wish:
    ids: list[str]
    topic: str
    rounds: int = 1


class NotSure(Exception):
    """The words ask for a meeting that is not clear. The message asks the user."""


def hear(text: str, agents: list[dict], picked: str | None = None, stage: str | None = None) -> Wish | str | None:
    said = re.sub(r"(?:[\s.!?]|,?\s+(?:please|pls|now|thanks|thank you)(?=[\s.!?]*$))+$", "", text.strip())
    plain = _plain(said)
    if STOPS.fullmatch(plain) or (stage and SHORT.fullmatch(plain)):
        return STOP
    if stage and (means_stop(text, "meeting|talk|chat|discussion|huddle", stage == "gathering") or angry_no(text)):
        return STOP
    calm = steady(said) if stage else plain
    if stage and (ended := STOPS_NOW.fullmatch(plain) or STOPS_NOW.fullmatch(calm)):
        return STOP_FIRST if AND_MORE.match(ended["more"]) or ONE_ORDER.search(ended["more"]) else STOP
    if stage == "gathering" and NO.match(calm) and not GO_ON.match(calm):
        return STOP if len(calm.split()) < 3 else STOP_FIRST
    if text.rstrip().endswith("?") and not re.match(r"(?:\w+,?\s+)?(?:can|could|will|would) (?:you|we)\b", plain):
        return None
    asked = None
    for found in (m for pattern in ASKS if (m := pattern.fullmatch(plain))):
        ids = _who(found["names"], agents, picked)
        if ids is None:  # one name and no other: "ask Harbor to talk about the login" is a message
            continue
        if asked is None or (found["topic"] and not asked[0]["topic"]):
            asked = (found, ids)
    if asked is None:
        if _only_mentions(plain, agents, picked):
            raise NotSure(f"That did not start a meeting. {EXAMPLE}")
        if WITHOUT_NAMES.fullmatch(plain) and "together" not in plain:
            raise NotSure(f"Who should meet? {EXAMPLE}")
        return None
    found, ids = asked
    about = found["topic"] or ""
    timed = A_TIME.search(about)
    if LATER.search(plain) or AN_EVENT.search(about) or (timed and not ASKING.search(about[: timed.start() + 5])):
        raise NotSure(
            "A meeting can only start right away. Type it again when they should meet. If the time is part of the "
            "topic, use the meeting panel."
        )
    if not about:
        raise NotSure(f"What should they talk about? {EXAMPLE}")
    if TAKEN_BACK.search(about):
        raise NotSure(
            "It is not clear whether they should meet, so no meeting was started. If those words are part of the "
            "topic, use the meeting panel."
        )
    if MORE_ROUNDS.search(about):
        raise NotSure("A meeting has one or two rounds of reactions. Type it again with one of those.")
    if ONE_ORDER.search(about):
        raise NotSure("That is more than one order. Type the meeting alone, and the rest after it.")
    if TWO_SENTENCES.search(about):
        raise NotSure(f"I take only one sentence for a meeting. {EXAMPLE} For a longer topic, use the meeting panel.")
    if len(ids) > MOST:
        raise NotSure(f"That would be {len(ids)} agents, and a meeting has room for {MOST}. Name those who matter.")
    topic = said[found.start("topic") : found.end("topic")].strip()
    return Wish(ids, topic, 2 if found["rounds"] in ("two", "2") else 1)


def _only_mentions(plain: str, agents: list[dict], picked: str | None) -> bool:
    found = WITHOUT_VERB.fullmatch(plain)
    if not found or REMARK.search(plain):
        return False
    try:
        return _who(found["names"], agents, picked) is not None
    except NotSure:
        return False


def _who(names: str, agents: list[dict], picked: str | None) -> list[str] | None:
    """The ids that are meant, or None if this names fewer than two."""
    names = names.strip().removeprefix("both ").strip()
    if EVERYONE.fullmatch(names):
        free = [a["id"] for a in agents if a["state"] == "idle"]
        if len(free) < 2:
            raise NotSure("Fewer than two agents are idle right now, so there is nobody to meet.")
        return free
    ids, rest = [], names
    # A title can hold an "and" itself, so whole titles come first.
    for a in sorted(agents, key=lambda a: -len(a["name"])):
        name = _plain(" ".join(a["name"].split()))
        if len(name) < 3 or not (at := re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", rest)):
            continue
        if sum(_plain(" ".join(b["name"].split())) == name for b in agents) > 1:
            raise NotSure(f'There is more than one "{a["name"][:60]}". Pick them in the meeting panel instead.')
        if any(b["id"] != a["id"] and _is_called(b, name) for b in agents):
            raise NotSure(
                f'"{a["name"][:60]}" is the title of one agent and also fits another. Pick them in the meeting panel '
                "instead."
            )
        ids.append(a["id"])
        rest = f"{rest[: at.start()]},{rest[at.end() :]}"
    parts = [p for p in SPLIT.split(rest) if p and p not in ("the", "both", "agent", "agents")]
    if len(ids) + len(parts) < 2 or SPEAKERS.intersection(parts):
        return None
    found = {p: _one(p, agents, picked) for p in parts}
    # Words that name nobody at all are not about agents: "let the build and the tests talk to the API".
    if not ids and not any(found.values()):
        return None
    for part, those in found.items():
        if len(those) != 1:
            why = "Nobody here fits" if not those else "More than one agent fits"
            raise NotSure(f'{why} "{part[:60]}". {_here(agents)}')
        ids += those
    ids = list(dict.fromkeys(ids))
    if len(ids) < 2:
        raise NotSure(f"Those are the same agent, and a meeting needs two. {_here(agents)}")
    return ids


def _is_called(agent: dict, name: str) -> bool:
    """Whether the project or the kind of this agent is called the same as the title of another."""
    return _spaced(agent["project"] or "") == _spaced(name) or KINDS.get(name) == agent["kind"]


def _one(part: str, agents: list[dict], picked: str | None) -> list[str]:
    part = TRIM.sub("", TRIM.sub("", part)).strip()
    if part in PICKED:
        return [picked] if picked else []
    by = (
        lambda a: _plain(a["project"] or "") == part or _spaced(a["project"] or "") == part,
        lambda a: _mentions(_spaced(a["name"]), _spaced(part)),
        lambda a: KINDS.get(part) == a["kind"],
    )
    return next((ids for fits in by if (ids := [a["id"] for a in agents if fits(a)])), []) if part else []


def _spaced(text: str) -> str:
    return " ".join(re.sub(r"[-_.]+", " ", _plain(text)).split())


def _mentions(name: str, part: str) -> bool:
    return len(part) > 2 and bool(re.search(rf"(?<!\w){re.escape(part)}(?!\w)", name))


def _here(agents: list[dict]) -> str:
    names = [a["name"][:40] for a in agents if a["state"] == "idle"][:8]
    return f"Idle right now: {', '.join(names)}." if names else "Nobody is idle right now."
