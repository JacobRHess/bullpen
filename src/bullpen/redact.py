"""Hides passwords, keys and tokens in text before it is shown to a model.

Patterns are a second net, not a promise: a secret of an unusual shape gets through.
"""

import re
import unicodedata

HIDDEN = "[hidden]"
UNSEEN = ("Cc", "Cf", "Cs", "Co")
# Looks like a space or like nothing, but a shell does not split words there.
BLANK = re.compile(r"[^\S \n\t]|[\u034f\u115f\u1160\u17b4\u17b5\u2800\u3164\uffa0]")

SECRET_NAME = (
    r"(?:pass(?:word|wd|phrase|code)|pwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key|"
    r"account[_-]?key|auth[_-]?key|credentials?)(?:[_-]\w{1,20})?"
)
# "The tests pass: 14" is no password, "DB_PASS: 14" may be one.
PASS_NAME = r"(?:(?<![A-Za-z0-9])(?:[A-Za-z0-9]{1,30}[_-]){1,5}pass\b|(?<!\w)pass(?==)|(?<![A-Za-z0-9])pw\b)"
VALUE = r"""(?:\[[^\]\n]{1,300}\]|\\?"[^"\n]*"?|\\?'[^'\n]*'?|[^\s,;&"']+)"""
# What may stand between a name and its value: quotes, Markdown marks, a table bar, "(prod)".
MARKS = r"""[\\"'`*_)\]]{0,6}"""
BETWEEN = rf"{MARKS}(?:\s?\([^()\n]{{1,30}}\))?{MARKS}\s*(?:=>|:=|=|:|\|)[ \t]*[`*_]{{0,3}}[ \t]*"
# In YAML, JSON and Terraform the value may stand on a line of its own, some lines below the name.
BELOW = (
    rf"""{MARKS}[ \t]*[:=,]?\s{{0,30}}(?:\{{\s{{0,30}})?"""
    r"""(?:["']?[\w.-]{1,40}["']?[ \t]*[:=][^\n]{0,200}\n\s{0,30}){0,3}"""
    r"""["']?(?:value|default)["']?[ \t]*[:=][ \t]*"""
)
BLOCK = rf"{MARKS}[ \t]*:[ \t]*[|>][+-]?\d?[ \t]*\n"
# After "login admin/": a word with letters and digits, and no file name.
PICKED = r"(?=\S*\d)(?=\S*[a-z])(?!\S*\.\w{1,5}\b)[^\s/]{6,}"
# Keys that can be told by their shape alone.
TOKENS = (
    r"\b(?:sk|pk|rk)[-_](?:ant|proj|live|test|or)?[-_]?[\w-]{16,}",
    r"\b(?:gh[pousr]_|github_pat_|glpat-|hf_|npm_|pypi-|dop_v1_)[\w-]{16,}",
    r"\bxox[a-z]-[\w-]{8,}",
    r"\bxapp-[\w-]{8,}",
    r"https://hooks\.slack\.com/\S+",
    r"https://(?:\w+\.)?discord(?:app)?\.com/api/webhooks/\S+",
    r"\bSG\.[\w-]{16,}\.[\w-]{16,}",
    r"\bwhsec_[\w+/=-]{16,}",
    r"\b\d{8,10}:AA[\w-]{30,}",
    r"\bFlyV1\s+\S+",
    r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b",
    r"\bAIza[\w-]{30,}",
    r"\beyJ[\w-]{8,}\.[\w-]+(?:\.[\w-]*)?",
    r"\b[\w-]{23,30}\.[\w-]{6}\.[\w-]{27,}",
    r"\bAGE-SECRET-KEY-1[0-9A-Z]{20,}",
)
# An AWS secret key has slashes in it, so it looks a little like a path. But paths are made of words.
SLASHED = re.compile(r"(?<![\w+/=.:-])[A-Za-z0-9+]+(?:/[A-Za-z0-9+]+)+(?![\w+/=-])")
SHORT_WORDS = 2.3


def _slashed(found: re.Match) -> str:
    text, before = found[0], found.string[max(0, found.start() - 40) : found.start()]
    if not 36 <= len(text) <= 88 or not re.search(r"\d", text):
        return text
    words = re.findall(r"\d+|[A-Z]?[a-z]+|[A-Z]+", text)
    random = sum(map(len, words)) / len(words) < SHORT_WORDS
    return HIDDEN if random or re.search(r"\b(?:aws|secret|access)\b", before, re.I) else text


SECRETS = [
    (re.compile(p, flags), to)
    for p, flags, to in (
        (r"-----BEGIN [^-\n]*PRIVATE KEY.*?(?:-----END [^-\n]*-----|\Z)", re.S, HIDDEN),
        (r"\b(authorization[\"']?\s*[:=]\s*[\"']?)(?:\w+\s+)?[^\s\"',]+", re.I, rf"\1{HIDDEN}"),
        (r"\b(bearer|basic)\s+[\w.~+/=-]{12,}", re.I, rf"\1 {HIDDEN}"),
        (r"\b([a-z][a-z0-9+.-]{0,20}://)[^\s/@]{0,200}:[^\s/]{1,200}@", re.I, rf"\1{HIDDEN}@"),
        (r"\b((?:set-)?cookie[\"']?\s*[:=]\s*)(?=[^\n]*=)[^\n]+", re.I, rf"\1{HIDDEN}"),
        (rf"((?:{SECRET_NAME}|{PASS_NAME}){BLOCK})([ \t]+)\S[^\n]*(?:\n\2[^\n]*)*", re.I, rf"\1\2{HIDDEN}"),
        (rf"((?:{SECRET_NAME}|{PASS_NAME}){BELOW})(?!{re.escape(HIDDEN)}){VALUE}", re.I, rf"\1{HIDDEN}"),
        (
            rf"((?:{SECRET_NAME}|{PASS_NAME}){BETWEEN}\s*)"
            rf"""(?![|>][+-]?\d?\s*{re.escape(HIDDEN)}|["']?(?:value|default)["']?\s*[:=]\s*{re.escape(HIDDEN)}){VALUE}""",
            re.I,
            rf"\1{HIDDEN}",
        ),
        (rf"(?<!\w)(--?[\w-]{{0,30}}{SECRET_NAME}\s+){VALUE}", re.I, rf"\1{HIDDEN}"),
        (r"(?<!\w)((?:-u|--user|--proxy-user)[\s=]+[\"']?[^\s:\"']{1,100}:)[^\s\"']+", 0, rf"\1{HIDDEN}"),
        (rf"\b(sshpass\s+-p\s*){VALUE}", 0, rf"\1{HIDDEN}"),
        (rf"\b((?:mysql|mariadb)\w*\s[^\n|;]{{0,200}}?(?<=\s)-p){VALUE}", 0, rf"\1{HIDDEN}"),
        (
            r"\b(pass(?:word|phrase|code)(?:\s+(?:for|of|to|on|in|at)(?:\s+[\w.'-]{1,30}){1,5}?)?\s+is\s+)\S+",
            re.I,
            rf"\1{HIDDEN}",
        ),
        (r"\b(pass(?:word|wd)\s+)(?=\S*\d)\S{6,}", re.I, rf"\1{HIDDEN}"),
        # "pwd /d/shop2" is the command.
        (r"\b((?:pwd|pw)\s+)(?=\S*\d)(?![\w.]*[/\\(])\S{6,}", re.I, rf"\1{HIDDEN}"),
        (
            r"\b((?:log[- ]?in|credentials?|creds)(?:\s+(?:is|with|as))?[:\s]\s*(?:[\w.@-]{1,60}|\[hidden\])\s?/\s?)"
            + PICKED,
            re.I,
            rf"\1{HIDDEN}",
        ),
        (
            rf"(<(?:\w{{1,30}}:)?[\w.-]{{0,40}}(?:{SECRET_NAME}|pwd?)(?:\s[^<>\n]{{0,200}})?>)[^<]{{1,500}}(?=<)",
            re.I,
            rf"\1{HIDDEN}",
        ),
        (r"\b((?:secret|token|key)\s+is\s+)(?=\S*\d)\S+", re.I, rf"\1{HIDDEN}"),
        *((shape, 0, HIDDEN) for shape in TOKENS),
        (r"\b[0-9a-f]{32,}\b", re.I, HIDDEN),
        (r"(?<![\w+=-])(?=[\w+=-]*[a-z])(?=[\w+=-]*[A-Z])(?=[\w+=-]*\d)[\w+=-]{32,}", 0, HIDDEN),
    )
]


def redact(text: str) -> str:
    for pattern, to in SECRETS:
        text = pattern.sub(to, text)
    return hide_slashed(text)


def hide_slashed(text: str) -> str:
    return SLASHED.sub(_slashed, text)


def mark_unseen(text: str) -> str:
    """Show that there is something that cannot be seen, where dropping it would change what the user agrees to."""
    text = BLANK.sub("\ufffd", text)
    return "".join("\ufffd" if c not in "\n\t" and unicodedata.category(c) in UNSEEN else c for c in text)


def clean(text: str) -> str:
    """Drop what cannot be seen, so that no text hides something from the user."""
    text = text.replace("\r\n", "\n")
    seen = (c for c in text if c in "\n\t" or unicodedata.category(c) not in UNSEEN)
    return "".join(seen).strip()


def plain_label(text: str) -> str:
    """A name that an agent wrote, as a short label on one line."""
    letters = "".join(c for c in " ".join(text.split()) if c.isalnum() or c in " -_.,:/()#")
    return " ".join(letters.split())[:60].strip() or "unnamed"
