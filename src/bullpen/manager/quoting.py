"""What an agent wrote, made fit to be typed into the terminal of another agent."""

import re
import unicodedata

from . import digest

# What a terminal or an agent could take for more than text: mentions, skills, box lines of a prompt.
DRAWN = re.compile(r"[\u2500-\u259f\u2190-\u21ff❯›⏵●⎿]+")
MAGIC = re.compile(r"\bultra(?=think|code|plan|review)", re.I)


def harmless(text: str, at: str = "@ ") -> str:
    """No @ that attaches a file, no $ that calls a skill, no keyword that changes how the agent works, nothing
    Bullpen cannot type, and no password. Lines stay lines."""
    text = digest.redact(digest.clean(text)).replace("\t", "    ")
    text = "".join(c for c in text if ord(c) <= 0xFFFF and (c == "\n" or unicodedata.category(c) != "Cn"))
    text = re.sub(r"[@\uff20\ufe6b] ?", at, DRAWN.sub(" ", text))
    text = re.sub(r"[$\uff04\ufe69]+(?=[^\W\d])", "", text)
    # Last, because taking characters out can join what stood apart: a keyword, or a password and its name.
    return digest.redact(MAGIC.sub("ultra ", text))
