import json

import pytest
from test_memorizer import Writer, claude, finish, office, person, post  # noqa: F401

from bullpen.explain import CannotExplain, Explainer
from bullpen.history import memories, page
from bullpen.memorizer import CannotMemorize, Memorizer


@pytest.fixture
def root(tmp_path):
    m = Memorizer(tmp_path, Writer())
    finish(m, person(), claude(tmp_path), "shop")
    return m.root


def test_what_was_saved_can_be_read_again(root):
    (root / "Chudling reports.md").write_text("not a session")
    found = memories(root)
    [m] = found["memories"]
    assert (found["left_out"], found["broken"]) == (0, 0)
    assert (m["title"], m["project"], m["tool"], m["summary"]) == (
        "Fix the shop",
        "shop",
        "claude",
        "The shop is fixed.",
    )
    assert m["resume"] == "claude --resume s1"
    assert "Fix the shop." in page(root, m["key"], "handoff")["text"]
    assert "pytest" in page(root, m["key"], "transcript")["text"]


@pytest.mark.parametrize("key", ["", "..", "../..", "shop", "shop/../../secret", "C:/Windows", "shop\\..\\.."])
def test_no_key_leads_out_of_the_folder(root, key):
    (root.parent / "secret").mkdir()
    (root.parent / "secret/details.json").write_text("{}")
    (root.parent / "secret/handoff.md").write_text("secret")
    assert page(root, key, "handoff") is None


def test_only_the_two_texts_can_be_read(root):
    [m] = memories(root)["memories"]
    assert page(root, m["key"], "details.json") is None and page(root, m["key"], "../x") is None


def test_a_broken_one_is_counted_and_one_without_a_handoff_is_shown(root):
    (root / "shop/bad").mkdir()
    (root / "shop/bad/details.json").write_text("{")
    [good] = [f for f in (root / "shop").iterdir() if f.name != "bad"]
    (good / "handoff.md").unlink()
    found = memories(root)
    assert found["broken"] == 1 and found["memories"][0]["summary"] is None
    assert page(root, found["memories"][0]["key"], "handoff") == {"text": None, "cut": False}


def test_nothing_saved_yet(tmp_path):
    assert memories(tmp_path / "none") == {"memories": [], "left_out": 0, "broken": 0}


def test_a_saved_folder_is_opened_by_its_key_and_no_other(office, tmp_path):  # noqa: F811
    finish(office.memorizer, person(), claude(tmp_path), "shop")
    [m] = memories(office.memorizer.root)["memories"]
    assert post(office, "/api/memorize/open", {"key": m["key"]})[0] == 200
    assert post(office, "/api/memorize/open", {"key": "../.."})[0] == 409
    assert len(office.opened) == 1


SAID = {k: f"It  {k}\n here." for k in ("doing", "why", "next", "trouble", "needs_you")}
STEPS = [{"kind": "said", "text": "I look at the till with key sk-ant-api03-" + "aB3dE6gH9" * 8, "at": None}]


def test_it_is_explained_once_for_the_same_steps():
    read = []
    e = Explainer(lambda prompt: read.append(prompt) or SAID)
    first = e.explain("a", "Till", {"task": "Fix it", "steps": STEPS})
    assert first["doing"] == "It doing here." and first["at"]
    assert e.explain("a", "Till", {"task": "Fix it", "steps": STEPS}) == first and len(read) == 1
    e.explain("a", "Till", {"task": "Fix it", "steps": [*STEPS, {"kind": "said", "text": "Done", "at": None}]})
    assert len(read) == 2
    assert "aB3dE6gH9" not in read[0] and json.loads(read[0])["details"]["asked"] == "Fix it"


def test_problems_are_told():
    def fails(prompt):
        raise CannotMemorize("limit reached")

    with pytest.raises(CannotExplain, match="limit reached"):
        Explainer(fails).explain("a", "Till", {"steps": STEPS})
    for steps in (None, [], [{"kind": "note", "text": "x", "at": None}]):
        with pytest.raises(CannotExplain, match="nothing to explain"):
            Explainer(lambda p: pytest.fail("asked")).explain("a", "Till", {"steps": steps})


def test_only_the_page_can_ask_for_it(office):  # noqa: F811
    office.explainer = Explainer(lambda prompt: SAID)
    asked = "/api/explain", {"id": "claude:s1:7"}
    assert post(office, *asked, X_Bullpen=None)[0] == 403
    assert post(office, *asked, X_Bullpen_Token=None)[0] == 403
    assert post(office, *asked, X_Bullpen_Token="wrong")[0] == 403
    assert post(office, *asked, Origin="http://evil.example")[0] == 403
    assert post(office, *asked, office.look_host)[0] in (403, 404)
    assert post(office, *asked, office.look_host, X_Bullpen=None)[0] == 403
    assert post(office, "/api/explain", {"id": "claude:nobody:1"})[0] == 409
