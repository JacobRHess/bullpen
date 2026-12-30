"""What needs to be done, in the order of urgency, found out by code. No model is asked, and nothing is sent.

needed(agents, standings, names, reports, letters, now) returns one item for each thing that is open:
  key     stays the same for as long as it is the same thing
  kind    waiting (for the user), talk (agents that write to each other want more time), error (ended its turn),
          tests (stopped after a failed run), stuck (the same step fails again and again), handover (findings of
          chudlings it has not got), clash (two change one file), question (its last message ends in one), list (idle
          with open items on its own list), mail (not read)
  id, name, words, since (ms or None), old: it is more than OLD_MS ago, and only a detail by now
  press   {"act": "pick" | "finds" | "mail"}, a place to go to, or {"act": "fill", "text"}, a message for the user to
          read and send, about this agent
What is no longer so is not in the next answer. The words quote agents, so they are redacted, and data to everyone.
in_words(items, now, unread) says the same list in the chat, so that both always agree.
"""

import re

from . import digest

KINDS = ("waiting", "talk", "error", "tests", "stuck", "handover", "clash", "question", "list", "mail")
OLD_MS = 24 * 3600_000
CLASH_MS = 3 * 3600_000
MAX_QUOTE = 160
MAX_SAID, MAX_LISTED = 6, 3
ROOTED = re.compile(r"[a-z]:/|/|~", re.I)
# A file name goes into a message that the user may send, so it must not be able to say anything.
PLAIN_FILE = re.compile(r"[\w-]{1,40}(?:\.[\w-]{1,12}){1,2}", re.A)
GO_ON = "Tell it to go on where it stopped."
FIX_TESTS = "Tell it that its last test run failed, and to fix that."
GO_THROUGH = "Tell it to go on with what is still open on its own list."


def needed(
    agents: list[dict], standings: dict[str, dict], reports: list[dict], letters: list[dict], now: int
) -> list[dict]:
    """agents are the main ones, each {id, name, state, since, activity, stale, folder, place}, with the names that
    the page shows. standings has standing() for those that could be read. reports is Shelf.list(). letters is
    unread()."""
    seen = [a for a in agents if a["stale"] is None]
    items = [i for a in seen if (i := of_one(a, standings.get(a["id"])))]
    items += handovers(seen, reports) + clashes(seen, standings, now) + post(seen, letters)
    for i in items:
        i["key"] = f"{i['kind']}|{i['id']}"
        i["old"] = i["kind"] not in ("waiting", "talk") and i["since"] is not None and now - i["since"] > OLD_MS
    # The newest first: what has waited for days is seldom what matters now.
    return sorted(items, key=lambda i: (i["old"], KINDS.index(i["kind"]), -(i["since"] or 0)))


def item(kind: str, agent: dict, words: str, since: int | None, press: dict) -> dict:
    # The manager can only write to those that this computer runs. The chat of the others knows what goes there.
    if press["act"] == "fill" and agent["id"].startswith("far:"):
        press = {"act": "pick"}
    return {"kind": kind, "id": agent["id"], "name": agent["name"], "words": words, "since": since, "press": press}


def quote(text: str) -> str:
    return digest.line(text, MAX_QUOTE)


def of_one(a: dict, s: dict | None) -> dict | None:
    """The most urgent of what one agent needs by itself."""
    go = {"act": "pick"}
    if a["state"] == "waiting":
        return item(
            "waiting", a, f"Waits for your answer: {quote(a['activity'] or 'it did not say to what')}", a["since"], go
        )
    if s is None:
        return None
    if same := s["repeats"]:
        words = f"The same step failed {same['times']} times: {quote(same['why'] or same['title'])}"
        if a["state"] == "working":
            return item("stuck", a, words, same["at"], go)
    if a["state"] != "idle":
        return None
    if error := s["error"]:
        words = f"Stopped with an error: {quote(error['text'])}"
        return item("error", a, words, error["at"] or a["since"], {"act": "fill", "text": GO_ON})
    if (tests := s["tests"]) and tests["went"] == "failed":
        words = f"Stopped, and its last test run failed{': ' + tests['words'] if tests['words'] else ''}"
        return item("tests", a, words, tests["at"], {"act": "fill", "text": FIX_TESTS})
    if s["question"]:
        return item("question", a, f"Asks: {quote(s['question'])}", s["said"]["at"], go)
    if (own := s["todo"]) and own["open"]:
        left, all_ = len(own["open"]), len(own["open"]) + own["done"]
        words = f"Idle with {left} of {all_} open on its own list: {quote('; '.join(own['open'][:MAX_LISTED]))}"
        return item("list", a, words, a["since"], {"act": "fill", "text": GO_THROUGH})
    return None


def not_given(reports: list[dict]) -> dict[str, list[dict]]:
    """The findings that each agent has not got yet, as the page counts them too."""
    found: dict[str, list[dict]] = {}
    for r in reports:
        for f in r["findings"]:
            if (lead := f.get("helped") or r.get("helped")) and not f.get("given"):
                found.setdefault(lead, []).append(f | {"at": r["ended"] or r["started"], "by": r["name"]})
    return found


def handovers(agents: list[dict], reports: list[dict]) -> list[dict]:
    waiting, out = not_given(reports), []
    for a in agents:
        if found := waiting.get(a["id"]):
            n = len(found)
            words = (
                f"{n} finding{'' if n == 1 else 's'} of its chudlings not given to it yet: {quote(found[0]['title'])}"
            )
            out.append(item("handover", a, words, max(f["at"] for f in found), {"act": "finds"}))
    return out


def shared(agents: list[dict], standings: dict[str, dict]) -> dict[tuple, dict[str, int]]:
    """{(computer, file): {agent: when it last changed it}} for files that more than one of them changed."""
    files: dict[tuple, dict[str, int]] = {}
    for a in agents:
        for file, at in (standings.get(a["id"]) or {"changed": {}})["changed"].items():
            path = re.sub(r"^/([a-z])/", r"\1:/", file, flags=re.I) if a["place"] is None else file
            if not ROOTED.match(path):
                if not a["folder"]:
                    continue  # nobody knows which file that is
                path = f"{a['folder'].replace('\\', '/').rstrip('/')}/{path}"
            if at is not None:
                files.setdefault((a["place"], path if a["place"] else path.lower()), {})[a["id"]] = at
    return {file: who for file, who in files.items() if len(who) > 1}


def clashes(agents: list[dict], standings: dict[str, dict], now: int) -> list[dict]:
    """Two who changed one file within the last hours, at least one of them still at work."""
    by_id, pairs = {a["id"]: a for a in agents}, {}
    for (_, file), who in shared(agents, standings).items():
        late, other = sorted(who, key=who.get, reverse=True)[:2]
        busy = any(by_id[id]["state"] in ("working", "waiting") for id in (late, other))
        if busy and now - who[other] < CLASH_MS:
            pairs.setdefault((late, other), []).append((file.rsplit("/", 1)[-1], who[late]))
    out = []
    for (late, other), files in pairs.items():
        names = ", ".join(name for name, _ in files[:MAX_LISTED])
        more = f" and {len(files) - MAX_LISTED} more" if len(files) > MAX_LISTED else ""
        words = f"Changes {quote(names + more)}, and so did {by_id[other]['name']}"
        which = files[0][0] if PLAIN_FILE.fullmatch(files[0][0]) else "the same file"
        text = f"Tell it that another agent also changes {which}, and to look at the file again before it goes on."
        found = item("clash", by_id[late], words, max(at for _, at in files), {"act": "fill", "text": text})
        out.append(found | {"other": other})
    return out


def post(agents: list[dict], letters: list[dict]) -> list[dict]:
    out = []
    for a in agents:
        for ask in (m for m in letters if m["to"] == a["id"] and m.get("asks")):
            words = f"{quote(' and '.join(ask['asks']))} want to go on writing to each other. Allow it or stop them"
            out.append(item("talk", a, words, ask["at"], {"act": "mail"}))
        if mine := [m for m in letters if m["to"] == a["id"] and not m.get("asks")]:
            who = ", ".join(dict.fromkeys(quote(m["from"]) for m in mine))
            words = f"Has not read {len(mine)} message{'' if len(mine) == 1 else 's'} from {quote(who)}"
            out.append(item("mail", a, words, max(m["at"] for m in mine), {"act": "mail"}))
    return out


def unread(view: dict, addresses: dict[str, str]) -> list[dict]:
    """The mail between agents that nobody has read, from Postman.view(). addresses is {address: worker id}.
    Then the conversations that the user has to allow or stop, each with "asks": who takes part."""
    asks = [
        {"to": a["workers"][0], "from": "", "at": a["since"], "text": "", "asks": a["names"]}
        for a in view["asks"]
        if a["workers"]
    ]
    return asks + [
        {"to": addresses[m["to"]["address"]], "from": m["from"]["name"], "at": m["at"], "text": m["text"]}
        for m in view["messages"]
        if m["from"]["kind"] != "bullpen"
        and m["to"]["address"] in addresses
        and not any(s["what"] in ("read", "failed") for s in m["steps"])
    ]


def in_words(items: list[dict], now: int, cannot_see: list[str]) -> str:
    fresh, old = [i for i in items if not i["old"]], [i for i in items if i["old"]]
    lines = []
    for n, i in enumerate(fresh[:MAX_SAID], 1):
        age = digest.ago(i["since"], now / 1000)
        lines.append(f"{n}. {i['name']}: {i['words']}{f' ({age} ago)' if age else ''}")
    if not fresh:
        lines.append("Nothing needs you right now, as far as Bullpen can see.")
        lines.append("A Codex or OpenCode agent that waits for an approval still looks busy from here.")
    if len(fresh) > MAX_SAID:
        lines.append(f"And {len(fresh) - MAX_SAID} more, in the list at the top.")
    if len(old) == 1:
        lines.append("One thing is more than a day old, so I left it out.")
    elif old:
        lines.append(f"{len(old)} things are more than a day old, so I left them out.")
    if cannot_see:
        lines.append(f"Bullpen could not read {' and '.join(cannot_see)}, so something may be missing here.")
    return "\n".join(lines)
