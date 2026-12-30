"""Markdown by a model or an agent, made so that opening the file loads nothing: a picture could carry the project
away in its address, and HTML could look like a part of the report."""

import re

FENCE = re.compile(r"(`{3,})[^`]*$")
# In a list or a quote a fence ends together with it, so there nobody can tell for certain what is code.
ODD_FENCE = re.compile(r"^(?!```)[ \t>*+\-\d.)]*```", re.M)


def inert(text: str) -> str:
    """For one line or a few: nothing in it loads, links or runs."""
    text = re.sub(r"[\\`<\[]", r"\\\g<0>", text)
    return re.sub(r"~~~|^#", r"\\\g<0>", text)


def tame(text: str) -> str:
    """For a whole document. Headings, lists, links and code stay, HTML and pictures become plain text.

    A fence keeps no language, since some viewers draw those, and one that was left open is closed."""
    out, part, fence = [], [], ""
    trusted = not ODD_FENCE.search(text)
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        mark = FENCE.match(line) if trusted else None
        if fence:
            ends = mark and len(mark[1]) >= len(fence) and not line.strip("` \t")
            out.append(line)
            fence = "" if ends else fence
        elif mark:
            out += [*_tame(part), mark[1]]
            part, fence = [], mark[1]
        elif line.strip():
            part.append(line)
        else:
            out += [*_tame(part), line]
            part = []
    return "\n".join([*out, *_tame(part), *([fence] if fence else [])])


def untamed(text: str) -> str:
    """As it was written, for a page that shows it as text anyway."""
    return re.sub(r"\\(<|~~~)|!\\\[", lambda m: m[1] or "![", text)


def _tame(paragraph: list[str]) -> list[str]:
    """Code inside a line stays as it is, if every line has whole pairs of single marks around it."""
    sure = all(
        line.count("`") % 2 == 0 and "``" not in line and "\\`" not in line and "|" not in line for line in paragraph
    )
    if not sure:
        return [_plain(line) for line in paragraph]
    return ["`".join(p if n % 2 else _plain(p) for n, p in enumerate(line.split("`"))) for line in paragraph]


def _plain(text: str) -> str:
    # An odd number of backslashes takes the meaning from the next sign already.
    text = re.sub(r"(?<!\\)((?:\\\\)*)<", r"\1\\<", text)
    text = re.sub(r"(?<!\\)((?:\\\\)*)!\[", r"\1!\\[", text)
    text = re.sub(r"^([ \t>*+\-\d.)]*`{3,})[^`]*$", r"\1", text)
    return re.sub(r"^(\s*(?:[>*+-]\s*)*)~~~", r"\1\\~~~", text)
