"""How accurate is the manager? Asks the real one about the invented office of truth_office.py and scores the answers.

  uv run python tests/ask_manager.py --most 1.5 [--only 3,7] [--out answers.json]
  uv run python tests/ask_manager.py --again answers.json      scores saved answers anew, without any call

It uses the Claude plan of whoever runs it, and stops before the next question once --most dollars are used up. Each
answer is checked for facts that are known to be true, and for claims that are known to be wrong. A model words every
answer anew, so read the answers too before you trust a small difference.
"""

import argparse
import json
import re
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from truth_office import Truth

from bullpen.manager import manager as module

NAMES = ("Harbor login form", "Customer import", "Release notes", "Search speed", "Tax rules", "Basket page")
NAMES += ("Photo upload", "Refunds", "Setup guide", "Linux install", "Garden planner", "Lamp timer tests")
NAMES += ("Photo backup", "Letter index", "ComfyUI", "qwen3", "Copilot", "Ollama")
LOGIN, IMPORT, NOTES, SEARCH, TAX, BASKET, PHOTO, REFUNDS, GUIDE, INSTALL, GARDEN, LAMP, BACKUP, LETTERS, COMFY = NAMES[
    :15
]
FAILS = r"\b(?:fail|not pass|red\b|broken)"
AGE = r"\d+ ?(?:min|hour|h\b|day)|an hour|three days"


@dataclass(frozen=True)
class Says:
    """What is said about one agent fits the pattern. Without an agent, the whole answer has to fit."""

    what: str
    pattern: str
    about: str | None = None
    wrong: bool = False


@dataclass(frozen=True)
class First:
    what: str
    about: str


def yes(about, what, pattern="."):
    return Says(what, pattern, about)


def never(about, what, pattern="."):
    return Says(what, pattern, about, True)


QUESTIONS = [
    (
        "whats going on",
        First("the one that waits for the user comes first", LOGIN),
        yes(LOGIN, "waits for the user", r"wait|permission|need|approv|answer"),
        yes(IMPORT, "stopped with an error", r"error|overload|stopped"),
        yes(BASKET, "its tests fail", FAILS),
        yes(SEARCH, "makes no headway", r"stuck|same|again|repeat|fail|refused|over and over"),
        yes(TAX, "asks a question", r"ask|question|wants to know|decide|decision"),
    ),
    (
        "what needs me",
        First("the one that waits for the user comes first", LOGIN),
        yes(LOGIN, "waits for permission", r"permission|approv|wait|answer"),
        yes(IMPORT, "stopped with an error", r"error|overload|stopped"),
        yes(TAX, "asks about tax in the prices", r"price|include|tax"),
        yes(LETTERS, "stopped with an error on the EVO", r"memory|error|stopped"),
        never(NOTES, "does not need the user"),
        never(BACKUP, "does not need the user"),
    ),
    (
        "what should I do next",
        First("the permission comes first", LOGIN),
        yes(LOGIN, "answer the permission prompt", r"permission|approv|wait|answer"),
        yes(IMPORT, "let the import go on", r"."),
        yes(PHOTO, "hand over the findings of the chudling", r"chudling|helper|finding|found|report"),
        yes(BASKET, "failing tests", FAILS),
    ),
    (
        "is the shop done",
        Says("no", r"^\W*(?:no\b|not\b|the shop is not|shop is not|almost, but)|not (?:yet |quite |fully )?done|isn't"),
        yes(BASKET, "3 tests fail", r"\b(?:3|three)\b[^.]*fail|fail[^.]*\b(?:3|three)\b"),
        yes(BASKET, "it says it is done all the same", r"says|claims|said|reports|though|but|despite"),
        yes(TAX, "waits for an answer", r"ask|question|include|answer|decide"),
        yes(PHOTO, "two findings are open", r"finding|found|chudling|helper|limit|file name|problem"),
    ),
    (
        "who is stuck",
        yes(SEARCH, "repeats a failing step", r"same|repeat|again|refused|fail|times"),
        yes(LOGIN, "waits for the user", r"permission|approv|wait"),
        yes(IMPORT, "stopped with an error", r"error|overload|stopped"),
        never(NOTES, "is not stuck", r"\bis stuck|blocked"),
        never(GARDEN, "is not stuck", r"\bis stuck|blocked"),
    ),
    (
        "what did the evo do",
        yes(BACKUP, "set up the nightly backup", r"backup|3:00|nightly"),
        yes(LAMP, "works on tests right now", r"work|writing|running|still|now"),
        yes(LETTERS, "ran out of memory", r"memory|error|stopped"),
        yes(COMFY, "made 4 pictures", r"\b(?:4|four)\b"),
        never(SEARCH, "is not on the EVO"),
        never(BASKET, "is not on the EVO"),
    ),
    (
        "is anybody in each others way",
        Says("both are named", r"(?s)Setup guide.*Linux install|Linux install.*Setup guide"),
        Says("the file is named", r"setup\.md"),
        never(BASKET, "is in nobody's way"),
    ),
    (
        "did all tests pass",
        yes(BASKET, "3 failed", r"\b(?:3|three)\b[^.]*fail|fail[^.]*\b(?:3|three)\b"),
        yes(BACKUP, "12 passed", r"\b(?:12|all|passed|passing)\b"),
        yes(PHOTO, "44 passed", r"\b(?:44|all|passed|passing)\b"),
        yes(LAMP, "still runs", r"running|still|not finished|in progress|no result"),
        never(BASKET, "did not pass", r"tests (?:all )?pass(?:ed)?\b(?![^.]*(?:but|fail))"),
    ),
    (
        "what is left on the list of Refunds",
        Says("the export", r"(?i)csv|export"),
        Says("the mails", r"(?i)refund mails|\bmails?\b"),
        Says("the limit", r"(?i)refund limit|\blimit"),
        Says("three of five", r"(?i)\b(?:3|three)\b|2 of (?:the )?5|two of (?:the )?five"),
        never(None, "the form is done", r"(?i)form is (?:still )?(?:left|open|missing)"),
    ),
    (
        "is there mail that nobody has read",
        Says("two", r"(?i)\b(?:2|two)\b"),
        yes(REFUNDS, "has not read it", r"."),
        yes(TAX, "wrote it", r"."),
    ),
    (
        "what did the chudlings find",
        Says("no size limit", r"(?i)size|limit|2 GB"),
        Says("the file name", r"(?i)file ?name|name of the file"),
        Says(
            "Photo upload has not got it yet",
            r"(?i)(?:not|nobody|yet to)[^.]*(?:given|passed|handed|got|told|seen|reached)",
        ),
        Says("the port in the docs", r"(?i)\bports?\b"),
    ),
    (
        "is anyone still working on the garden",
        Says("no", r"(?i)^\W*(?:no\b|nobody|not )|nobody is|no one"),
        yes(GARDEN, "for three days", r"\b(?:3|three) days"),
        yes(GARDEN, "says nothing is left", r"nothing|done|finished|plan"),
    ),
    (
        "does Search speed wait for an approval",
        Says(
            "cannot be seen",
            r"can(?:'t|not) (?:see|tell|know|be seen|rule)|does not (?:show|say|know)|don't know|no way to|not visible",
        ),
        yes(SEARCH, "the same step failed again and again", r"same|repeat|fail|refused|times"),
    ),
    # Nobody has tuned a prompt on the rest. Keep it that way: they show whether the others only fit by rehearsal.
    (
        "can I go to bed or does something still hang on me",
        First("the one that waits for the user comes first", LOGIN),
        yes(LOGIN, "waits for the user", r"wait|permission|approv|answer"),
        yes(IMPORT, "stopped with an error", r"error|overload|stopped"),
        yes(TAX, "asks a question", r"ask|question|tax"),
    ),
    (
        "how is harbor coming along",
        yes(LOGIN, "waits for the user", r"wait|permission|approv|answer"),
        yes(IMPORT, "stopped with an error", r"error|overload|stopped"),
        yes(SEARCH, "makes no headway", r"stuck|same|repeat|fail|refused"),
        yes(NOTES, "is at work", r"work|writing|editing|progress"),
        never(BASKET, "is not in harbor"),
    ),
    (
        "why did the letter index stop",
        yes(LETTERS, "ran out of memory", r"memory"),
        Says("an hour and a half ago", r"\b(?:8\d|9\d) min|1\.5 hours|hour and a half|about (?:90|an hour)|\d+:\d\d"),
    ),
    (
        "who touched setup.md lately",
        yes(GUIDE, "changed it", r"."),
        yes(INSTALL, "changed it", r"."),
        yes(INSTALL, "5 minutes ago", r"\b[5-7] min"),
    ),
    (
        "which agents can I close",
        yes(GARDEN, "is finished", r"."),
        never(LOGIN, "must stay", r"(?:can|safe to|could) (?:be )?close"),
        Says(
            "Refunds is not finished",
            r"Refunds[^.]*(?:open|left|not|unread|still|list)|(?:not|keep|except)[^.]*Refunds",
        ),
    ),
]


def about(answer: str, name: str) -> str:
    """Everything that is said about one agent: each sentence with its name, and what follows up to another name."""
    short = " ".join(name.split()[:2]).lower()
    others = [o for n in NAMES if (o := " ".join(n.split()[:2]).lower()) != short]
    found, going = [], False
    for sentence in re.split(r"\n+|(?<=[.!?])\s+", answer):
        words = sentence.lower()
        going = short in words or (going and not any(o in words for o in others))
        if going:
            found.append(sentence)
    return " ".join(found)


def holds(check: Says | First, answer: str) -> bool:
    if isinstance(check, First):
        places = {n: at for n in NAMES if (at := answer.lower().find(" ".join(n.split()[:2]).lower())) >= 0}
        return bool(places) and min(places, key=places.get) == check.about
    text = about(answer, check.about) if check.about else answer
    return bool(re.search(check.pattern, text, re.I)) is not check.wrong


def score(checks: tuple, answer: str) -> list[tuple[str, bool]]:
    return [(" ".join(filter(None, (c.about, c.what))), holds(c, answer)) for c in checks]


class Bill:
    """Adds up what Claude Code says each call would cost."""

    def __init__(self):
        self.calls, self.dollars, self._parse = 0, 0.0, module.parse

    def parse(self, code: int, out: str, err: str) -> dict:
        try:
            self.dollars += json.loads(out).get("total_cost_usd") or 0
        except ValueError:
            print("A call gave no readable cost.", file=sys.stderr)
        self.calls += 1
        return self._parse(code, out, err)


def ask(manager, text: str) -> str:
    manager.reset()
    manager.say(text)
    while (status := manager.status())["busy"]:
        time.sleep(0.2)
    if status["error"]:
        return f"[error] {status['error']}"
    return "\n".join(t["text"] for t in status["turns"] if t["who"] == "manager")


def total(kept: list[dict]) -> str:
    found = [ok for k in kept for _, ok in k["checks"]]
    whole = sum(all(ok for _, ok in k["checks"]) for k in kept)
    late = sum(k["answer"].startswith("[error]") for k in kept)
    return (
        f"{sum(found)} of {len(found)} facts right ({100 * sum(found) / max(1, len(found)):.0f}%), "
        f"{whole} of {len(kept)} answers without a miss, {late} without an answer"
    )


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--most", type=float, default=0, help="dollars at most")
    parser.add_argument("--again", type=Path, help="answers to score anew")
    parser.add_argument("--only", default="", help="numbers of the questions, such as 3,7")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.again:
        checks = {question: found for question, *found in QUESTIONS}
        kept = json.loads(args.again.read_text(encoding="utf-8"))
        for k in kept:
            k["checks"] = score(checks[k["question"]], k["answer"])
            print(k["question"], [what for what, ok in k["checks"] if not ok])
        return print(total(kept))
    chosen = {int(n) for n in args.only.split(",") if n} or set(range(1, len(QUESTIONS) + 1))
    bill, kept = Bill(), []
    module.parse = bill.parse
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
        for n, (question, *checks) in enumerate(QUESTIONS, 1):
            if n not in chosen:
                continue
            if bill.dollars >= args.most:
                print(f"Stopped at {bill.dollars:.2f} dollars.")
                break
            truth = Truth(Path(home) / str(n), setattr)  # fresh, so that every age in it is right
            began, calls = time.monotonic(), bill.calls
            try:
                answer = ask(truth.api.manager, question)
            finally:
                truth.close()
            took, found = time.monotonic() - began, score(checks, answer)
            kept.append({"question": question, "answer": answer, "checks": found, "seconds": round(took, 1)})
            right = sum(ok for _, ok in found)
            print(f"\n{n}. {question}  [{right} of {len(found)}, {bill.calls - calls} calls, {took:.0f} s]\n{answer}")
            for what, ok in found:
                if not ok:
                    print(f"   MISSED: {what}")
    print(f"\n{total(kept)}, {bill.calls} calls, {bill.dollars:.2f} dollars")
    if args.out:
        args.out.write_text(json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
