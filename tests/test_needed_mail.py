"""A conversation of agents that wants more time stands high on the list of what the user has to do."""

from bullpen.manager.needed import needed, unread

NOW = 1_800_000_000_000


def agent(id, name, state="idle"):
    return {"id": id, "name": name, "state": state, "since": NOW, "activity": "Run it?", "stale": None} | {
        "folder": None,
        "place": None,
    }


def test_agents_that_want_to_go_on_come_right_after_a_question_to_the_user():
    letter = {"from": {"kind": "claude", "name": "Ann"}, "to": {"address": "b@pc"}, "at": NOW, "text": "x", "steps": []}
    ask = {"workers": ["claude:a", "claude:b"], "names": ["Ann", "Ben"], "since": NOW - 40 * 3600_000}
    changed = {"workers": [], "names": [], "id": "pc"}
    letters = unread({"messages": [letter], "asks": [ask, changed]}, {"b@pc": "claude:b"})
    agents = [agent("claude:a", "Ann"), agent("claude:b", "Ben"), agent("claude:c", "Cody", "waiting")]
    found = needed(agents, {}, [], letters, NOW)
    assert [(i["kind"], i["id"]) for i in found] == [
        ("waiting", "claude:c"),
        ("talk", "claude:a"),
        ("mail", "claude:b"),
    ]
    assert found[1]["words"].startswith("Ann and Ben want to go on") and found[1]["press"] == {"act": "mail"}
    assert not found[1]["old"]
