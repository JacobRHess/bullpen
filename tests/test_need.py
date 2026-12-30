import json
from pathlib import Path

from test_crew import claude, office, topic  # noqa: F401

from bullpen.crew.need import MAX_FAILURE, Need, needs


def step(n, failed=False, title="Run the tests", result="1 failed"):
    return {"kind": "did", "at": f"2026-01-01T00:00:{n:02}Z", "failed": failed, "title": title, "result": result}


def judged(brains, states=None):
    states = states or dict.fromkeys(brains, "working")
    topics = [{"name": id, "project": True, "active": 1, "workers": [id]} for id in brains]
    workers = {id: ({"id": id, "state": states[id]}, None) for id in brains}

    def read(home, worker, path):
        if isinstance(brains[worker["id"]], Exception):
            raise brains[worker["id"]]
        return {"steps": brains[worker["id"]]}

    return needs(topics, workers, Path("."), read)


def test_failures_weigh_more_than_people():
    found = judged({"calm": [step(1)], "trouble": [step(1, True), step(2, True)]})
    assert found["trouble"].weight > found["calm"].weight
    assert (found["calm"].failed, found["trouble"].failed) == (0, 2)


def test_old_failures_and_resting_agents_do_not_count():
    old = [step(1, True), *(step(n) for n in range(2, 30))]
    assert judged({"old": old})["old"].failed == 0
    assert judged({"rests": [step(1, True)]}, {"rests": "idle"})["rests"] == Need()


def test_an_unreadable_agent_or_one_without_steps_stops_nobody():
    found = judged({"broken": OSError("locked"), "silent": None})
    assert found["broken"] == found["silent"] == Need(1)


def test_secrets_in_a_failure_are_hidden_and_long_ones_cut():
    secret = "sk-ant-api03-" + "aB3dE6gH9" * 8
    (told,) = judged({"shop": [step(1, True, "curl", f"{'x' * 5000} {secret}")]})["shop"].failures
    assert "aB3dE6gH9" not in told and len(told) <= 2 * MAX_FAILURE + 1


def test_helpers_go_where_it_fails_and_get_the_failure(office):  # noqa: F811
    office.crew.need = lambda: {"harbor": Need(2, 4, ("Run the tests\nboom",)), "shop": Need(1)}
    said = office.crew.release(4)
    assert [f.folder.name for f in office.started].count("harbor") == 3
    assert "Steps failed lately in harbor, so more went there." in said["say"]
    prompts = [json.loads(f.prompt) for f in office.started if f.folder.name == "harbor"]
    assert all(p["trouble"] == ["Run the tests\nboom"] for p in prompts)
    assert len({p["look_for"] for p in prompts}) == 3, "only one of them looks into the failure itself"
    shop = next(json.loads(f.prompt) for f in office.started if f.folder.name == "shop")
    assert shop["trouble"] is None


def test_a_calm_office_still_gets_helpers(office):  # noqa: F811
    office.crew.need = dict
    assert len(office.crew.release()["released"]) == 3
