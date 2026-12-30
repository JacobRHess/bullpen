"""TEAM.md: what every agent of a team reads first, and the short fixed texts that Bullpen gives them.

All commands in it are built from checked keys and branch names. What the user or the plan wrote stands in it as text.
"""

from bullpen.hire import NAMES

FIRST_PORT, PORTS = 4310, 10
PORTS_OF_A_TEAM = 100


def part_done(key: str) -> str:
    return f"Part done: {key}"


TEAM_DONE = "Team done"


def first_message(role: str, key: str, others: int, brief: str) -> str:
    return (
        f"You are {role}, one of {others + 1} agents that the user hired together. First read {brief} in this folder: "
        f"it has the user's words, your part, which is called {key}, and the rules. Then do your part now. Use your "
        "own subagents for the pieces that can go side by side, and let them use theirs."
    )


def takeover_message(role: str, key: str, brief: str) -> str:
    return (
        f"You are {role} and take over from an agent that has left. First read {brief} in this folder: it has the "
        f"user's words, the parts and the rules. Look at how far the part called {key} got and finish it, then do what "
        "stands under Joining. Use your own subagents for the pieces that can go side by side, and let them use theirs."
    )


def join_message(brief: str, branches: list[str]) -> str:
    what = f"the branches {', '.join(branches)}" if branches else "all parts"
    return f"Join {what} now, as {brief} says under Joining, even if a part has not said that it is done. Then try it."


def new_part_message(brief: str, parts: list[dict]) -> str:
    named = ", ".join(f"{p['key']}" + (f" on the branch {p['branch']}" if p["branch"] else "") for p in parts)
    return (
        f"{brief} has more parts now: {named}. Wait for that too, and join it with the rest. "
        f'Then make "{TEAM_DONE}" the last commit once more.'
    )


def port(project: dict, index: int) -> int:
    return FIRST_PORT + project["mark"] * PORTS_OF_A_TEAM + index * PORTS


def text(project: dict) -> str:
    parts, shared = project["parts"], project["mode"] == "shared"
    joiner = next(p for p in parts if p["joins"])
    quoted = "\n".join(f"> {line}" for line in project["words"].split("\n"))
    rows = [
        f"| {p['key']} | {_cell(p['role'])}, {NAMES[p['tool']]} | {p['folder']} | {p['branch'] or '-'} "
        f"| {_cell(', '.join(p['owns'])) or '-'} |"
        for p in parts
    ]
    blocks = [
        f"# {project['name']}: what this team makes",
        f"The user's own words:\n{quoted}",
        f"Goal: {project['goal']}",
        f"## What everybody keeps to\n{project['shared']}",
        "\n".join(["## Parts", "| Part | Who | Folder | Branch | Owns |", "|---|---|---|---|---|", *rows]),
        *(f"### {p['key']}\n{p['task']}" for p in parts),
        "\n".join(["## Rules", *(f"- {rule}" for rule in _rules(project, joiner, shared))]),
        "\n".join([f"## Joining ({joiner['key']} does this)", *_joining(parts, joiner, shared)]),
    ]
    return "\n\n".join(blocks) + "\n"


def _cell(words: str) -> str:
    return words.replace("|", "/").replace("\n", " ")


def _rules(project: dict, joiner: dict, shared: bool) -> list[str]:
    ports = ", ".join(f"{p['key']}: {port(project, n)}" for n, p in enumerate(project["parts"]))
    rules = ["You do one part. Its name is in your first message. Leave the other parts alone."]
    if shared:
        rules += [
            "All of you work in this one folder at the same time. Change only what your part owns or makes itself, "
            "and read a file again before you change it.",
        ]
    else:
        rules += [
            "Stay in your own folder. What another part makes reaches you only through the joiner. Until then use a "
            "small stand-in that follows the notes above, and remove it again.",
        ]
    rules += [
        "Split your part and give the pieces to your own subagents wherever that saves time. They may do the same.",
        "The user answers your questions in your window. If something is refused, do not look for a way around it.",
        "Do not push, publish, deploy, buy or send anything unless the user's own words above ask for it. Never put "
        "passwords or keys into files. If one is needed, say which.",
    ]
    if not shared:
        rules += [
            "This folder is a fresh checkout. Install what you need in it. If a file such as .env is missing, ask the "
            "user.",
        ]
    rules += [f"If you need a port, use the ten from yours on. {ports}."]
    if not shared:
        rules += [
            "Commit often on your own branch. When your part works and you have tried it, make this your last commit, "
            f'with the name of your part: git commit --allow-empty -m "{part_done("<part>")}"',
        ]
    return [*rules, "Then say in a few lines what you made, how to run it, and what is missing."]


def _joining(parts: list[dict], joiner: dict, shared: bool) -> list[str]:
    others = [p for p in parts if p is not joiner]
    if shared:
        return [
            "1. Finish your own part first, say so, and stop there. The user tells you when to go on.",
            "2. Then read what the others made, fit the parts together, and run and try the whole thing.",
            "3. Tell the user how to start it and what does not work yet.",
        ]
    done = " && ".join(f'[ "$(git log -1 --format=%s {p["branch"]})" = "{part_done(p["key"])}" ]' for p in others)
    if joiner["tool"] == "claude":
        wait = f"2. Run this in the background and go on when it ends:\n  until {done}; do sleep 20; done"
    else:
        wait = "2. Say that your own part is done, and stop there. The user tells you when to go on."
    return [
        "1. Finish your own part first, with its last commit.",
        wait,
        "3. Merge the branches one by one with git merge --no-ff. Solve conflicts by the notes above. Then run and "
        "try the whole thing.",
        f'4. When it works: git commit --allow-empty -m "{TEAM_DONE}"',
        "5. Tell the user how to start it and what does not work yet.",
    ]
