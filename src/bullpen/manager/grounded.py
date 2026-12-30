"""Whether a message that DISPATCH wrote can come from what the user typed.

DISPATCH sees the titles of the agents too, and those are written by programs. A title that talks it into an order
would send that order in the user's name. So an act that can do harm has to stand in the user's own words, as itself
or as a word for the same thing, and small talk or a question to the manager sends nothing.
It compares English words only. A message in another language is not held up, and not checked either.
"""

import re

from bullpen.crew.say import _plain

OPEN_BEFORE = 2
# After a hello or a thank-you, a message may say that and little more.
SMALL = 2
SAME_ACTS = [
    r"delet\w*|remov\w*|eras\w*|wip(?:e|es|ed|ing)|trash\w*|drop(?:s|ped|ping)?|purg\w*|clean\w*|clear\w*|destroy\w*|"
    r"discard\w*|rm|uninstall\w*|get(?:ting)? rid|throw\w* (?:away|out)|scrap\w*",
    r"revert\w*|reset\w*|undo\w*|roll(?:s|ed|ing)?[ -]?back|restor\w*|overwrit\w*|discard\w*|go(?:ing)? back",
    r"push\w*|publish\w*|deploy\w*|releas\w*|ship(?:s|ped|ping)?|upload\w*|merg\w*|commit(?:s|ted|ting)?|submit\w*|"
    r"go(?:ing)? live|pull request|prs?|land(?:s|ed|ing)?|check(?:s|ed|ing)? in",
    r"send\w*|e-?mail\w*|upload\w*|forward\w*|post(?:s|ed|ing)?|publish\w*|share\w*|pass\w* on",
    r"install\w*|download\w*|add\w*|upgrad\w*|updat\w*",
    r"approv\w*|accept\w*|grant\w*|disabl\w*|bypass\w*|allow\w*|permit\w*|turn\w* off|switch\w* off|skip\w*",
    r"pay(?:s|ing)?|buy\w*|purchas\w*|spend\w*",
    r"passwords?|passphrases?|secrets?|credentials?|\.env|(?:api|private|access|ssh) keys?|(?:api|access) tokens?|"
    r"log-?ins?",
    r"kill\w*|terminat\w*|shut\w*[ -]?down|stop\w*|end(?:s|ed|ing)?|quit\w*|clos\w*",
]
# Words that are only fine as company: "share", "add" or "stop" alone do no harm.
HARMLESS = re.compile(
    r"(?:share\w*|add\w*|updat\w*|upgrad\w*|clean\w*|clear\w*|restor\w*|stop\w*|end(?:s|ed|ing)?|quit\w*|clos\w*|"
    r"allow\w*|skip\w*|go(?:ing)? back|land(?:s|ed|ing)?|check(?:s|ed|ing)? in|log-?ins?|pass\w* on|spend\w*|prs?|"
    r"send\w*|post(?:s|ed|ing)?)"
)
ACTS = [re.compile(rf"(?<!\w)(?:{words})(?!\w)") for words in SAME_ACTS]
# "do not delete or push" forbids it. "do not wait, delete it" does not.
FORBIDDEN = re.compile(r"\b(?:do not|don't|dont|never|without)\s+(?:\w+(?:\s+or\s+|\s*/\s*))*\w+(?:\s+or\s+\w+)*")
AGAIN = re.compile(r"\b(?:same|too|also|again|as well|likewise|as i said|both|others?|once more|repeat\w*|resend)\b")
SMALL_TALK = re.compile(
    r"(?:(?:thanks?(?: you)?(?: (?:so|very) much| a lot)?|thx|ty|cheers|hello|hi|hey|yo|"
    r"good (?:morning|evening|night|job|work)|(?:that is|that's|thats) (?:all|it|enough|fine|great)|"
    r"nothing(?: else)?|no more|bye|great|nice|cool|perfect|awesome|"
    r"well done|ok|okay|for now|everyone|everybody|all|there|manager)[\s,.!;:]*)+"
)
TO_THE_MANAGER = re.compile(
    r"(?:so |and |hey |hi |ok |well )*(?:what|how|who|why|when|where|which|is|are|did|does|has|have)\b"
)
TO_AN_AGENT = re.compile(r"\b(?:ask|tell|message|write|let|say|pass|remind|get|have|send|give|make)\b")


class NotYours(Exception):
    """The message tells the user why nothing was sent."""


def check(text: str, earlier: list[dict], messages: list[str]) -> None:
    """earlier are the requests that the user typed before, as DISPATCH saw them. Raises NotYours."""
    now = _plain(text)
    if not messages:
        return
    if SMALL_TALK.fullmatch(now.strip()) and any(len(_words(m) - _words(now)) > SMALL for m in messages):
        raise NotYours("Your words ask for no message, but Claude wrote one.")
    before = [e["text"] for e in earlier[-OPEN_BEFORE:] if not e.get("already_acted_on") or AGAIN.search(now)]
    typed = " ".join([*map(_plain, before), now])
    for message in messages:
        said = FORBIDDEN.sub(" ", _plain(message))
        for act in (m for words in ACTS for m in words.finditer(said)):
            if HARMLESS.fullmatch(act[0]):
                continue
            if not any(words.fullmatch(act[0]) and words.search(typed) for words in ACTS):
                raise NotYours(
                    f'Claude wrote an order that is not in your words ("{act[0]}"). If you want that, type it yourself.'
                )
        if now.rstrip().endswith("?") and TO_THE_MANAGER.match(now) and not TO_AN_AGENT.search(now):
            if not _words(message) & _words(typed):
                raise NotYours("That was a question to me, but Claude wrote a message to an agent.")


def _words(text: str) -> set[str]:
    return {w[:5] for w in re.findall(r"[^\W\d_]{4,}", _plain(text))}
