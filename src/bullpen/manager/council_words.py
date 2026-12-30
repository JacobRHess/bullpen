"""Whether the user's own typed words put a question to the council.

hear(text, names, stage) -> Question, STOP, STOP_FIRST, or None if the words are about something else.
names are the titles and projects in the office, because one of them may be called council too. stage is
"soon" while a council is about to start, "running", or None. Raises NotSure, with a question for the user.
It needs no model call. Never pass text by an agent as text: names only ever get compared.
"""

import re
from dataclasses import dataclass

from bullpen.crew.say import POLITE, _plain

from .meeting_words import AND_MORE, BEFORE, ENDS, GO_ON, NO, SHORT, STOP, STOP_FIRST, TAKEN_BACK
from .stop_words import angry_no, means_stop, steady

NAMED = (
    r"(?:council|councill|counci|councl|councli|conucil|cuoncil|concil|cuncil|coucil|counil|councel|counsil|ocuncil|"
    r"coundil|councile)"
)
COUNCIL = rf"(?:(?:the|teh|hte|a|an|another|my|our|your)\s+)?(?:new\s+)?{NAMED}(?:\s+of\s+(?:the\s+)?models)?"
WEIGH = (
    r"(?:decide|discuss|debate|judge|settle|vote|answer|consider|compare|look (?:at|into)|think|talk|weigh in|"
    r"figure out|work out|give (?:its|their) (?:view|opinion|verdict))"
)
LINK = r"(?:\s*[:,]\s*|\s+(?:about|on|over|regarding)\s+|\s+)"
Q = r"(?P<question>\S.*)"
ASKS = [
    re.compile(rf"{POLITE}{pattern}", re.S)
    for pattern in (
        rf"(?:ask|consult|poll|query)\s+{COUNCIL}(?:{LINK}{Q}|[\s.!?]*)",
        rf"(?:let|have|get|make)\s+{COUNCIL}\s+(?={WEIGH}\b){Q}",
        rf"(?:hold|start|call|convene|open|summon|gather|assemble)(?:\s+up)?\s+{COUNCIL}(?:{LINK}{Q}|[\s.!?]*)",
        rf"(?:put|take|bring)\s+(?:this|it|that)\s+(?:to|before)\s+{COUNCIL}(?:{LINK}{Q}|[\s.!?]*)",
        rf"(?:put|take|bring)\s+(?P<question>(?!(?:this|it|that)\b)\S.*?)\s+(?:to|before)\s+{COUNCIL}[.!]*",
        rf"{NAMED}\s*[:,]\s*{Q}",
        # Said in haste, as in "COUNCIL TABS OR SPACES". A remark about the council has a verb first and asks nothing.
        rf"{NAMED}\s+(?!(?:is|was|has|had|said|says|did|does|are|were|of|panel|room)\b)"
        r"(?P<question>\S.*(?:\bor\b.*|\bversus\b.*|\bvs\b.*|\?\s*))",
    )
]
STOPS = re.compile(
    rf"{BEFORE}(?:{ENDS}\s+{COUNCIL}|(?:call|break)\s+{COUNCIL}\s+(?:off|up)|no\s+council)"
    r"(?P<more>\s*[.!]*$|\s*[.,;:!].*|\s+(?:and|then|but)\b.*)",
    re.S,
)
ABOUT = re.compile(r"(?:about|on|over|regarding)\s+(?!whether\b|if\b)")
POINTS = re.compile(
    r"(?:(?:about|on|over|regarding|to (?:decide|discuss|settle))\s+)?(?:this|that|it|them|these|those)\W*"
)
THE_LAST = re.compile(
    r"\b(?:what|why|how)\s+(?:it|they|the council|you)\s+(?:said|decided|thought|chose|meant|voted|ranked)\b"
)
NOT_NOW = re.compile(
    r"(?:tomorrow|tonight|later|when|once|after|before|as soon as|in (?:\d+|an?|half an) (?:min\w*|hours?)|"
    r"at \d+)\b(?!\s+(?:should|do|does|can|could|would|is|are|will)\b)"
)
ONE_ORDER = re.compile(r"(?:\b(?:and|then)|[.;,])\s+(?:then\s+|please\s+)?(?:tell|message|let|release)\s+\w+", re.S)
EXAMPLE = 'Type it in one go, like "ask the council whether tabs or spaces are better".'
SEES = "The council sees only the words you type, not this chat and no files."


@dataclass(frozen=True)
class Question:
    text: str


class NotSure(Exception):
    """The words are about a council that is not clear. The message asks the user."""


def hear(text: str, names: list[str], stage: str | None = None) -> Question | str | None:
    said = text.strip()
    plain = _plain(said)
    bare = re.sub(r"(?:[\s.!?]|,?\s+(?:please|pls|now|thanks|thank you)(?=[\s.!?]*$))+$", "", plain)
    if ended := STOPS.fullmatch(plain):
        if stage is None:
            raise NotSure("No council is running or about to start.")
        return STOP_FIRST if AND_MORE.match(ended["more"]) else STOP
    if stage and (SHORT.fullmatch(bare) or means_stop(said, "council|models", stage == "soon") or angry_no(said)):
        return STOP
    if stage and (ended := STOPS.fullmatch(calm := steady(said))):
        return STOP_FIRST if AND_MORE.match(ended["more"]) else STOP
    if stage == "soon" and NO.match(calm) and not GO_ON.match(calm):
        return STOP if len(calm.split()) < 3 else STOP_FIRST
    found = next((m for pattern in ASKS if (m := pattern.fullmatch(plain))), None)
    if found is None:
        return None
    if any("council" in name and name in plain for name in map(_plain, names)):
        raise NotSure(
            'Something in the office is called council too, so it is not clear whom you mean. Press "Ask the '
            'council" for the council of models, or drop the agent on me to talk about that one.'
        )
    question = said[found.start("question") : found.end("question")].strip() if found["question"] else ""
    asked = _plain(question)
    if not asked.strip(" .!?"):
        raise NotSure(f"What should the council answer? {EXAMPLE}")
    if POINTS.fullmatch(asked):
        raise NotSure(f"{SEES} Type the whole question. {EXAMPLE}")
    if THE_LAST.search(asked):
        raise NotSure(
            "That would start a new council, and it knows nothing of the last one. The last one is in its panel."
        )
    if NOT_NOW.match(asked):
        raise NotSure(f"A council can only start right away. {EXAMPLE}")
    if TAKEN_BACK.search(asked):
        raise NotSure(
            "It is not clear whether you want a council, so none was started. If those words belong to the question, "
            "use the council panel."
        )
    if ONE_ORDER.search(asked):
        raise NotSure("That is more than one order. Type the question for the council alone, and the rest after it.")
    if about := ABOUT.match(asked):
        question = question[about.end() :]
    return Question(question)
