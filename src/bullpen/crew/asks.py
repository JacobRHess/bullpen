"""Plain questions that need no DISPATCH call, because they can only be answered and lead to no action.

hear(text) is "usage" or "next" if code knows the answer, "read" if READ should answer at once, or None: ask DISPATCH.
Only whole sentences count. "Who is stuck, and tell them to stop" has more in it, so it is None.
"""

import re

POLITE = r"(?:(?:hey|hi|ok|okay|please|manager|so|and|can you|could you|give me|show me|tell me|i want|i need)[, ]+)*"
SHORT = r"(?:the |a |an |my |your |quick |short |full )*"
WHEN = r"(?: (?:right )?now| today| so far| at the moment| currently)?"
STUCK = r"(?:stuck|blocked|waiting(?: for me)?|failing)"
USAGE = [
    rf"{SHORT}(?:claude |codex )?(?:usage|limits?|quota|budget)(?: (?:left|remaining|status|report))?",
    r"(?:how much|what)(?:'s| is| of)?(?: my| the| our)?(?: claude| codex)?(?: usage| limits?| quota| plan| budget)?"
    r"(?: do i(?: still)? have| have i got| is| are)?(?: still)?(?: left| remaining)",
    r"how(?:'s| is| are)(?: my| the| our)(?: claude| codex)?(?: usage| limits?| quota)(?: doing| looking)?",
    r"what(?:'s| is| are)(?: my| the| our)(?: claude| codex)?(?: usage| limits?| quota)",
]
NEXT = [
    r"what (?:should|do|can|must) i (?:need to |have to )?(?:do|look at|work on|take care of|handle)(?: first| next)?",
    r"what(?:'s| is) (?:next|(?:my |the )?next (?:step|thing)(?: for me)?|there to do|left to do|to do|on my list)",
    r"what(?: still)? (?:needs|has) to be done(?: next| first| still)?",
    r"(?:my |the )?(?:to-?do|to do)(?: list)?",
    r"where (?:should|do) i start",
]
READ = [
    rf"{SHORT}(?:tl;?dr|summary|overview|status|report|status report|recap|rundown|update)"
    r"(?: of (?:everyone|everything|all))?",
    rf"(?:who|what|which one|which ones)(?:'s| is| are)? {STUCK}",
    rf"is (?:anyone|anybody|someone|somebody) {STUCK}",
    r"(?:who|what) needs (?:me|help|my help|attention|my attention|something|an answer)",
    r"what (?:needs|requires)(?: more)? (?:help|power|attention)",
    r"what(?:'s| is) (?:everyone|everybody|the office|the team) (?:doing|up to|working on)",
    r"what (?:are they|are they all|are you all) (?:doing|up to|working on)",
    r"what(?:'s| is) (?:going on|happening|up|new)",
    r"(?:what did i|what have i|did i|have i) miss(?:ed)?(?: anything| something)?",
    r"what happened(?: while i was (?:away|gone|out)| since i left)?",
    r"while i was (?:away|gone|out)",
    r"(?:catch|fill) me (?:up|in)",
    r"what (?:did|have) (?:the |my |our )?(?:chudlings|helpers|swarm) (?:find|found|report|reported)(?: out)?",
]


def hear(text: str) -> str | None:
    plain = " ".join(text.lower().replace("\u2019", "'").split())
    plain = re.sub(r"\bwhos\b", "who's", re.sub(r"\bwhats\b", "what's", plain)).strip(" .!?")
    plain = re.sub(r",? (?:please|thanks|thank you)$", "", plain)
    for kind, patterns in (("usage", USAGE), ("next", NEXT), ("read", READ)):
        if any(re.fullmatch(f"{POLITE}(?:{p}){WHEN}", plain) for p in patterns):
            return kind
    return None


def left(items: list[dict] | None, clock) -> str:
    """The usage figures in words. items are those of Reports.facts(), and clock words a time in ms."""
    if items is None:
        return "Bullpen is still reading the usage. Ask again in a moment."
    if not items:
        return "No tool on this PC reports its usage."
    return "\n".join(_line(i, clock) for i in items)


def _line(i: dict, clock) -> str:
    if "problem" in i:
        return f"{i['name']}: could not be read."
    if "left" in i:
        said = f"{i['name']}: {round(i['left'])}% left"
    else:
        said = f"{i['name']}: {i['amount']}" if "amount" in i else f"{i['name']}: {i.get('note', 'no figure')}"
    resets = f", resets {clock(i['resets'])}" if i.get("resets") else ""
    return f"{said}{resets}."
