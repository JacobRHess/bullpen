"""Which main agent each released helper joins."""

from collections import Counter

# An idle lead gets a helper only once every busy one of its project has this many.
BUSY_FIRST = 2


def lead_of(id: str, workers: dict[str, dict]) -> str | None:
    seen = set()
    while id in workers and id not in seen:
        seen.add(id)
        if "parent" not in workers[id]:
            return id
        id = workers[id]["parent"]
    return None


def helped(workers: list[dict], wanted: dict[str, str], projects: dict[str, str], before: dict[str, str]) -> dict:
    """{helper: lead}. wanted is the project of each helper, projects that of everyone on the blackboard.

    A helper stays with its lead. A new one goes to the lead of its project with the fewest helpers.
    A lead also counts for the projects that only its subagents work on.
    """
    here = {w["id"]: w for w in workers}
    helps = {id: lead for id, lead in before.items() if id in here and lead in here}
    leads: dict[str, list[str]] = {}
    for id, project in projects.items():
        lead = lead_of(id, here)
        if lead and lead not in leads.setdefault(project, []):
            leads[project].append(lead)
    taken = Counter(helps.values())

    def crowded(lead: str) -> tuple:
        busy = here[lead]["state"] in ("working", "waiting")
        return taken[lead] + (0 if busy else BUSY_FIRST), not busy

    for w in workers:
        near = leads.get(wanted.get(w["id"]))
        if w["id"].startswith("crew:") and w["id"] not in helps and near:
            helps[w["id"]] = min(near, key=crowded)
            taken[helps[w["id"]]] += 1
    return helps
