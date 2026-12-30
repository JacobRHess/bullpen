"""Stop, however it is typed: angry, repeated, misspelt or with other words around it.

  steady(text)         the words in lower case with repeats, stretched letters and typing mistakes of the few words
                       that stop something taken out. "STOPPP sotp" becomes "stop"
  means_stop(text, about)  whether these are only words to stop, and none for anything else
Use them only while something is under way that the user can stop. At any other time "top" may be a typing mistake
for something else, and "no" an answer.
"""

import re

from bullpen.crew.say import _plain

STOPPERS = {"stop", "cancel", "abort", "kill", "halt", "quit", "end", "enough", "scrap", "undo"}
NOES = {"no", "nope", "nah", "wait", "never", "mind", "dont", "don't", "hold", "forget", "not"}
# These are words of their own, one letter away from one that stops.
OTHER_WORDS = set(
    "top tops shop shops step steps stoop stomp atop soap spot spots stoop slop strop swop sop chop camel canal "
    "counsel halts hat hilt malt salt hall till kiln skill bill fill hill mill pill will ill about abbot quiet quite "
    "quilt suit quip meeting greeting".split()
)
SHORTHAND = {
    "nvm": "never mind",
    "nm": "never mind",
    "teh": "the",
    "hte": "the",
    "plz": "please",
    "pls": "please",
    "canx": "cancel",
    "nevermind": "never mind",
}
CURSES = re.compile(
    r"(?:wtf|omg|ff+s|f+u+c+k\w*|damn\w*|god|goddamn\w*|jesus|christ|hell|bloody|shit\w*|argh+|ugh+|aa+h*|dude|bro)"
)
AROUND = set(
    "it that this them these those all everything everyone everybody now right immediately please the a an my our of "
    "just oh ok okay hey manager i said say mean meant told you to and at once asap already make me us so on off out "
    "talking asking voting thinking working going starting call calling whole thing for sake what is no more "
    "stopping quickly fast that's thats let's really yes do sorry can could will would".split()
)


def steady(text: str) -> str:
    plain = re.sub(r"\bs\W{1,2}t\W{1,2}o\W{1,2}p\b", "stop", _plain(text))
    out: list[str] = []
    for word in re.findall(r"[a-z']+|[^\sa-z']+", plain):
        word = _spelled(word)
        if word and (not out or out[-1] != word):
            out.append(word)
    # "stop! stop! stop!" too
    said = re.sub(r"\b(\w+)(?:[\s,.!?;:]+\1\b)+", r"\1", " ".join(out))
    return re.sub(r"\s+([,.!?;:]+)", r"\1", said).strip()


def means_stop(text: str, about: str = "", noes: bool = False) -> bool:
    """about is a pattern for what is under way. With noes, a no alone counts as well."""
    said = steady(text)
    if said.endswith("?") and not re.match(r"\W*(?:can|could|will|would|stop|no|cancel|kill)\b", said):
        return False
    words = re.findall(r"[a-z']+", re.sub(rf"\b(?:{about})\b", " ", said) if about else said)
    if re.search(r"\d", text) or not words or not set(words) <= STOPPERS | NOES | AROUND:
        return False
    if {"dont", "don't", "not", "never"} & set(words) and not {"mind"} & set(words):
        return noes and not STOPPERS & set(words)
    return bool(STOPPERS & set(words)) or "never mind" in " ".join(words) or (noes and bool(NOES & set(words)))


def angry_no(text: str) -> bool:
    """A no that is no answer to a question: shouted, stretched or repeated."""
    said = steady(text).strip(" .!?")
    loud = text.upper() == text or re.search(r"(\w)\1\1|!|\bno\W+no\b", text, re.I)
    return bool(loud) and said in ("no", "nope", "nah", "no wait", "wait no", "oh no", "no please")


def _spelled(word: str) -> str:
    if word in OTHER_WORDS or CURSES.fullmatch(word):
        return "" if CURSES.fullmatch(word) else word
    if word in SHORTHAND:
        return SHORTHAND[word]
    word = re.sub(r"([a-z])\1\1+", r"\1", word)
    short = re.sub(r"([a-z])\1", r"\1", word)
    for right in ("stop", "cancel", "abort", "kill", "halt", "quit", "council", "meeting", "please"):
        if word == right or short == re.sub(r"([a-z])\1", r"\1", right):
            return right
        if word not in OTHER_WORDS and _one_slip(short, re.sub(r"([a-z])\1", r"\1", right)):
            return right
    return short if short in NOES else word


def _one_slip(word: str, right: str) -> bool:
    """Two letters swapped or one left out, and the first letter right unless it is one of the two."""
    if len(right) < 4 and right != "kil":
        return False
    if len(word) == len(right):
        wrong = [i for i, (a, b) in enumerate(zip(word, right, strict=True)) if a != b]
        return (
            len(wrong) == 2
            and wrong[1] == wrong[0] + 1
            and word[wrong[0]] == right[wrong[1]]
            and (word[wrong[1]] == right[wrong[0]])
        )
    return (
        len(word) >= 3
        and len(word) == len(right) - 1
        and any(word == right[:i] + right[i + 1 :] for i in range(1, len(right)))
    )


STOP_AND_MORE = re.compile(
    r"(?:(?:no|nope|wait|oh|hey|please|sorry|ok|manager|never mind)[\s,.!;:]+)*(?:stop|cancel|abort|halt|kill)"
    r"(?: (?:it|that|this|them|everything|all|now|right now|please))*\s*(?:[,.!;:]|\band\b|\binstead\b)\s*\w"
)


def stops_an_order(text: str) -> str | None:
    """For words typed while the manager still works on an order: "stop", "first" if more was typed, or None."""
    if means_stop(text, r"council|meeting|messages?|order|sending|send", noes=True) or angry_no(text):
        return "stop"
    return "first" if STOP_AND_MORE.match(steady(text)) else None
