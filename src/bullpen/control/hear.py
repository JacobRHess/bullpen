"""Whether the user's own typed words ask for something that control.py can do, and exactly what.

Like say.py and starts.py: nothing here does anything, and text by an agent must never come in as `text` or `earlier`.

  may(text)                  whether the words touch any of this. Only then is it worth a look at the computers
  hear(text, view, earlier)  an order for Control.press, MAYBE if DISPATCH should say what is meant, or None.
                             Raises NotSure, with a question for the user
  extend(call), checked()    DISPATCH with a control field, and that field as an order. Every part of it has to be in
                             the typed words: a name that another program wrote cannot choose anything
view is what Control.view() returns.
"""

import copy
import re
from dataclasses import replace

from bullpen.crew.say import NotSure, _core, _open_request, _plain
from bullpen.crew.starts import LATER, _tools_in
from bullpen.crew.starts import hear as asks_for_agents
from bullpen.hire import NAMES

MAYBE = "maybe"
POLITE = (
    r"(?:(?:please|pls|ok|okay|hey|now|can you|could you|would you|will you|i want you to|you can|go and|just)\s+)*"
)
VERBS = {
    "restart": r"(?:re-?start|re-?boot|relaunch|reload|start again|bring back)",
    "stop": r"(?:stop|shut down|shut off|turn off|switch off|kill|end|quit|close|power off)",
    "start": r"(?:start(?: up)?|turn on|switch on|bring up|boot(?: up)?|launch|run|fire up|spin up)",
}
LOAD = r"(?:load(?: up)?|warm up|preload)"
UNLOAD = r"(?:unload|take out|drop|eject|kick out|throw out)"
EMPTY = r"(?:empty|free(?: up)?|clear(?: out)?|flush|release|clean(?: up)?)"
DROP = r"(?:clear|empty|flush|cancel|drop|delete|clean(?: up)?)"
THINGS = {
    "comfyui": r"(?:comfy ?ui|comfy|the (?:picture|image) (?:program|maker|generator))",
    "claude-remote": r"(?:claude(?:'s)?[ -]remote(?:[ -]control)?|remote[ -]control|claude code remote)",
    "opencode": r"(?:open ?code(?:'s)? (?:web(?: ?(?:ui|page|server))?|service|server))",
    "ollama": r"(?:ollama)",
}
WORK = r"(?:job|picture|image|drawing|generation|render(?:ing)?)"
NEVER = re.compile(r"\b(?:don't|do not|dont|never|not|without|won't|shouldn't)\b")
QUESTION = re.compile(
    r"^\W*(?:is|are|was|were|did|does|do|has|have|why|what|when|which|who|how|should|would it|where)\b"
)
TELLING = re.compile(r"^\W*(?:tell|ask|let|remind|say to|message)\b")
ACTS = ["start", "stop", "restart", "load", "unload", "free", "job", "queue"]
ANY_ACT = re.compile(
    rf"\b(?:{'|'.join(VERBS.values())}|{LOAD}|{UNLOAD}|{EMPTY}|{DROP}|interrupt|cancel|abort|make (?:some )?room)\b"
)
ANY_THING = re.compile(
    rf"\b(?:{'|'.join(THINGS.values())}|models?|memory|vram|queue|graphics (?:card|chip)|gpu|loaded)\b"
)
# What DISPATCH says has to be in the words too.
SAID = {
    "start": VERBS["start"],
    "stop": VERBS["stop"],
    "restart": VERBS["restart"] + r"|back\b|again",
    "load": LOAD,
    "unload": rf"{UNLOAD}|make (?:some )?room|{EMPTY}|get rid of|remove",
    "free": rf"{EMPTY}|make (?:some )?room|unload",
    "job": r"stop|cancel|abort|interrupt|kill|end",
    "queue": rf"{DROP}|stop|remove",
}
HERE = r"(?:this|my|the)? ?(?:pc|computer|machine|windows(?: pc)?|desktop)|here"

SCHEMA = {
    "anyOf": [
        {"type": "null"},
        {
            "type": "object",
            "properties": {
                "act": {"type": "string", "enum": ACTS},
                "what": {"type": "string"},
                "computer": {"type": ["string", "null"]},
            },
            "required": ["act", "what", "computer"],
            "additionalProperties": False,
        },
    ]
}
PROMPT = """
control:
- The user can also ask for something to be done to the AI programs of a computer. computers lists them: for each \
computer its programs and its models, with their state. Bullpen itself checks and does it, or asks the user first. \
Otherwise control is null.
- Set it only if user_says asks for that itself, now. A question, a remark, or something that an agent should do is no \
such request.
- act: start, stop, restart for a program. load, unload for a model. For comfyui also free (empty its memory), job \
(stop the picture that it makes now) and queue (take out what waits).
- what is copied exactly from programs or models. computer is copied exactly from computers, or null if the user \
named none.
- One thing at a time. If the user wants several, set the first and say that the others have to be typed after it.
- If it is not clear what is meant, set control to null and ask in say.
- Do not also write a message about it to anyone. Never write in say that it was done.
"""


def may(text: str) -> bool:
    plain = _plain(text)
    return bool(ANY_ACT.search(plain) and (ANY_THING.search(plain) or re.search(rf"\b(?:{LOAD}|{UNLOAD})\b", plain)))


def _parts(name: str) -> list[str]:
    """The words by which a model can be called: "fast:qwen4-35b" is "fast", "qwen4" or "qwen4-35b"."""
    whole = name.lower().removesuffix(":latest")
    wholes = re.split(r"[:/]", whole)
    parts = [p for w in wholes for p in re.split(r"-(?=[a-z])|-(?=\d+b\b)", w) if len(p) > 1]
    families = [f[0] for p in parts if (f := re.match(r"[a-z]{3,}(?=\d)", p))]
    return [whole, *wholes, *parts, *families]


def models_in(words: str, names: list[str]) -> list[str]:
    """The models that the words fit best. "qwen4" may be several, "fast" only one."""

    def score(name: str) -> int:
        return sum(len(p) for p in set(_parts(name)) if re.search(rf"(?<![\w.-]){re.escape(p)}(?![\w-])", words))

    scores = {name: score(name) for name in names}
    best = max(scores.values(), default=0)
    return [name for name, n in scores.items() if n == best and best]


def computers_in(words: str, view: dict) -> list[dict]:
    named = [
        c for c in view["computers"] if c["slug"] != "pc" and re.search(rf"\b{re.escape(c['name'].lower())}\b", words)
    ]
    if not named and re.search(rf"\b(?:{HERE})\b", words):
        named = [c for c in view["computers"] if c["slug"] == "pc"]
    return named


def where(c: dict) -> str:
    return "this PC" if c["slug"] == "pc" else f"the {c['name']}"


def _which(found: list[dict], view: dict) -> dict:
    if len(found) == 1:
        return found[0]
    names = " or ".join(where(c) for c in found or view["computers"])
    raise NotSure(f"On which computer: {names}? Type it all in one sentence.")


def _program(act: str, what: str, words: str, view: dict) -> dict:
    """The computer is the one that was named, or the only one where it can be done."""
    named = computers_in(words, view)
    if named:
        return {"computer": _which(named, view)["slug"], "act": act, "what": what}
    have = [(c, p) for c in view["computers"] for p in c.get("programs", []) if p["key"] == what]
    wants = act if act in ("start", "stop", "restart") else "stop"
    fits = [c for c, p in have if wants in p["acts"]] or [c for c, _ in have]
    return {"computer": _which(fits, view)["slug"], "act": act, "what": what}


def _model(act: str, called: str, words: str, view: dict) -> dict:
    named = computers_in(words, view)
    all = [(c, m) for c in named or view["computers"] for m in c.get("models") or []]
    names = list(dict.fromkeys(m["name"] for _, m in all))
    found = models_in(called, names)
    if (
        not found
        and act == "unload"
        and re.search(r"\b(?:the|that|this|loaded|running) (?:loaded |running )?model\b", called)
    ):
        found = list(dict.fromkeys(m["name"] for _, m in all if m["loaded"]))
    # "Unload qwen" is about the one of them that is loaded.
    wanted = [n for n in found if any(m["name"] == n and bool(m["loaded"]) == (act == "unload") for _, m in all)]
    found = wanted or found
    if len(found) != 1:
        choice = found or names
        if not choice:
            raise NotSure("Bullpen sees no model right now. Open Computers to see why.")
        raise NotSure(f"Which model: {', '.join(choice[:8])}? Type it like this: {act} {choice[0]}.")
    here = [c for c, m in all if m["name"] == found[0]]
    return {"computer": _which(here, view)["slug"], "act": act, "what": found[0]}


def hear(text: str, view: dict, earlier: list[dict] | tuple = ()):
    plain = " ".join(_plain(_core(text)).split()).strip(" .!")
    if order := _open_there(text, view):
        return order
    if order := _alone(plain, view):
        return order
    # The answer to "On which computer?" or "Which model?" may be only a name.
    if request := _open_request(earlier, lambda typed: _is_plain(typed, view)):
        joined = " ".join(_plain(_core(t)) for t in [*request, text])
        if len(plain.split()) <= 6 and (computers_in(plain, view) or _names_a_model(plain, view)):
            return _alone(f"{joined}", view, loose=True)
    clear = not NEVER.search(plain) and not QUESTION.match(plain) and not TELLING.match(plain)
    return MAYBE if clear and may(text) and not LATER.search(plain) else None


def _names_a_model(plain: str, view: dict) -> bool:
    return bool(models_in(plain, [m["name"] for c in view["computers"] for m in c.get("models") or []]))


def _is_plain(typed: str, view: dict) -> bool:
    try:
        return bool(_alone(" ".join(_plain(_core(typed)).split()).strip(" .!"), view))
    except NotSure:
        return True


def _alone(plain: str, view: dict, loose: bool = False) -> dict | None:
    """Only a sentence that is nothing but the order. loose is for one that was typed in two parts."""
    far = "|".join(re.escape(c["name"].lower()) for c in view["computers"] if c["slug"] != "pc") or r"(?!)"
    place = rf"(?:\s+(?:(?:on|at|in|from) )?(?:the |my |this )?(?:{far}|{HERE})(?: please| now)?)?"
    end = r"(?:\s.*)?" if loose else place

    def fits(pattern: str) -> re.Match | None:
        return re.fullmatch(rf"{POLITE}(?:{pattern}){end}\??", plain)

    comfy, its = THINGS["comfyui"], rf"(?:{THINGS['comfyui']}(?:'s)? )"
    of = rf"(?: (?:(?:of|in|from|for|on) )?(?:the )?{comfy})?"
    job = rf"(?:the |that |this )?{its}?(?:present |current |running )?{WORK}"
    queue = rf"(?:the |all of the )?{its}?(?:(?:picture|image) )?(?:queue|waiting (?:jobs|pictures|images))"
    memory = rf"(?:the )?(?:{its}(?:graphics )?(?:memory|vram|models?)|(?:memory|vram) (?:of|in|from) (?:the )?{comfy})"
    for act, pattern in (
        ("job", rf"(?:stop|cancel|abort|interrupt|kill|end) {job}{of}"),
        ("queue", rf"{DROP} {queue}{of}"),
        ("free", rf"{EMPTY} {memory}"),
    ):
        if fits(pattern):
            return _program(act, "comfyui", plain, view)
    for act, verb in VERBS.items():
        for key, thing in THINGS.items():
            if fits(rf"{verb} (?:the |my )?{thing}(?: (?:service|server|program))?"):
                return _program(act, key, plain, view)
    for act, verb in (("unload", UNLOAD), ("load", LOAD)):
        if found := fits(rf"{verb} (?P<model>(?:(?!\b(?:and|then|but|with|to|if)\b).){{2,80}}?)"):
            called = plain if loose else found["model"]
            known = _names_a_model(called, view) or re.search(r"\bmodel\b", called)
            return _model(act, called, plain, view) if known else None
    return None


def _open_there(text: str, view: dict) -> dict | None:
    """A new agent on another computer. Without this it would open here."""
    head, _, task = text.partition(":")
    words = _plain(head)
    named = [c for c in computers_in(words, view) if c["slug"] != "pc"]
    named = [c for c in named if re.search(rf"\b(?:on|at|in) (?:the |my )?{re.escape(c['name'].lower())}\b", words)]
    if not named or TELLING.match(words) or QUESTION.match(words) or NEVER.search(words) or not asks_for_agents(head):
        return None
    if any(re.search(rf"\b{thing}\b", words) for key, thing in THINGS.items() if key != "comfyui"):
        return None
    c = _which(named, view)
    example = (
        f"Type it like this: open a claude on the {c['name']} in {(c.get('projects') or ['work'])[-1]}: fix the tests"
    )
    if LATER.search(words):
        raise NotSure(f"A new agent starts right away. {example}")
    tools = _tools_in(words)
    if len(tools) != 1:
        raise NotSure(f"Which one: {', '.join(NAMES.values())}? One at a time. {example}")
    if re.search(r"\b(?:[2-9]|\d\d+|two|three|four|five|six|seven|eight|some|several|a few)\b", words):
        raise NotSure(f"Bullpen opens one at a time there. {example}")
    if not c.get("known"):
        raise NotSure(c["trouble"] or f"{c['name']} has not answered yet.")
    projects = c["projects"]
    found = [p for p in projects if re.search(rf"(?<![\w.-]){re.escape(p.lower())}(?![\w-])", words)]
    found = [p for p in found if p != "work"] or found
    if len(found) != 1:
        raise NotSure(f"In which folder there: {', '.join(projects)}? {example}")
    rest = re.sub(r"\s+", " ", words)
    if not task.strip() and re.search(r"\b(?:to|and|that|which|for) \w+", rest.split(tools[0], 1)[-1]):
        raise NotSure(f"What should it do? Put the task after a colon. {example}")
    order = {"computer": c["slug"], "act": "open", "tool": tools[0], "project": found[0]}
    return order | ({"task": task.strip()} if task.strip() else {})


# Through DISPATCH -----------------------------------------------------------------------------------------------


def extend(call):
    schema = copy.deepcopy(call.schema)
    schema["properties"]["control"] = SCHEMA
    schema["required"] = [*schema["required"], "control"]
    return replace(call, system=f"{call.system}{PROMPT}", schema=schema)


def facts(view: dict) -> list[dict]:
    """What DISPATCH sees of the computers: names and states, no more."""
    return [
        {
            "computer": c["name"],
            "programs": [{"what": p["key"], "name": p["name"], "state": p["state"]} for p in c.get("programs", [])],
            "models": [{"what": m["name"], "loaded": bool(m["loaded"])} for m in (c.get("models") or [])[:40]],
        }
        for c in view["computers"]
    ]


def checked(field, text: str, view: dict) -> dict | None:
    if field is None:
        return None
    if not isinstance(field, dict) or set(field) != {"act", "what", "computer"} or field["act"] not in ACTS:
        raise NotSure("Claude answered in a form that Bullpen cannot read.")
    act, what, words = field["act"], field["what"], " ".join(_plain(text).split())
    again = "Type it as one short sentence, such as: stop comfyui on this pc."
    if NEVER.search(words) or QUESTION.match(words) or TELLING.match(words) or LATER.search(words):
        raise NotSure(f"Bullpen is not sure that you want that done now. {again}")
    if not re.search(rf"\b(?:{SAID[act]})", words):
        raise NotSure(f"Bullpen is not sure what you want done. {again}")
    if act in ("load", "unload"):
        order = _model(act, words, words, view)
    else:
        pictures = act in ("job", "queue") and re.search(rf"\b(?:{WORK}|queue)s?\b", words)
        if what not in THINGS or (
            not re.search(rf"\b{THINGS[what]}\b", words) and not (what == "comfyui" and pictures)
        ):
            raise NotSure(f"Bullpen is not sure which program you mean. {again}")
        order = _program(act, what, words, view)
    if order["what"] != what:
        raise NotSure(f"Bullpen is not sure which one you mean. {again}")
    named = {c["name"]: c["slug"] for c in view["computers"]}.get(field["computer"])
    if named and named != order["computer"]:
        raise NotSure(f"Bullpen is not sure which computer you mean. {again}")
    return order
