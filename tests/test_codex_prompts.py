from pathlib import Path

import pytest

from bullpen.answer.codex_prompts import option_keys, parse, status_line

FIXTURES = Path(__file__).parent / "fixtures" / "codex"
KINDS = {
    "idle": "composer",
    "idle_180": "composer",
    "idle_new": "composer",
    "idle_new_180": "composer",
    "idle_plan_mode": "composer",
    "idle_after_denial": "composer",
    "busy": "busy",
    "busy_first_words": "busy",
    "busy_command_180": "busy",
    "busy_named_step_180": "busy",
    "command": "permission",
    "command_180": "permission",
    "command_short": "permission",
    "command_wrapped_shortcut": "permission",
    "edit": "permission",
    "edit_collapsed": "unknown",
    "edit_long_line": "unknown",
    "question_1_of_2": "question",
    "question_2_of_2": "question",
    "question_2_of_2_moved": "question",
    "question_single_180": "question",
    "question_notes": "unknown",
    "command_too_long_180": "unknown",
    "draft": "unknown",
    "slash_popup": "unknown",
    "warnings": "unknown",
    "idle_beside_agents_180": "composer",
    "idle_scrolled_180": "composer",
    "command_beside_agents_180": "permission",
}


def screen(name: str) -> list[str]:
    return (FIXTURES / f"{name}.txt").read_text(encoding="utf-8").split("\n")


def labels(prompt: dict) -> list[str]:
    return [option["label"] for option in prompt["options"]]


def test_every_fixture_has_an_expected_kind():
    assert {path.stem for path in FIXTURES.glob("*.txt")} == set(KINDS)


@pytest.mark.parametrize("name", KINDS)
def test_kind(name):
    assert parse(screen(name))["kind"] == KINDS[name]


def test_command_request():
    prompt = parse(screen("command_short"))
    assert prompt["title"] == "Would you like to run the following command?"
    assert prompt["body"] == (
        "Environment: local\n\n"
        "Reason: May I create a.txt containing hi in the current folder using this single shell "
        "command?\n\n"
        "$ Set-Content -LiteralPath .\\a.txt -Value 'hi'"
    )
    assert prompt["options"] == [
        {"id": "1", "label": "Yes, proceed"},
        {"id": "2", "label": "Yes, and don't ask again for commands that start with `Set-Content`"},
        {"id": "3", "label": "No, and tell Codex what to do differently"},
    ]
    assert option_keys(prompt, "3") == ["3"]


def test_a_shortcut_on_its_own_row_is_not_part_of_the_label():
    label = labels(parse(screen("command_wrapped_shortcut")))[1]
    assert label.endswith("-Value two -NoNewline`")


def test_edit_request():
    prompt = parse(screen("edit"))
    assert prompt["title"] == "Would you like to make the following edits?"
    assert prompt["body"].endswith("\\work-c\\b.txt")
    assert labels(prompt)[1] == "Yes, and don't ask again for these files"


def test_an_edit_request_shows_the_change():
    body = parse(screen("edit"))["body"]
    assert body.startswith("• Added b.txt (+1 -0)\n  1 +hi\n  + Show details\n\nDescription: Apply proposed file edits")


@pytest.mark.parametrize("name", ["edit_collapsed", "edit_long_line"])
def test_a_change_that_is_cut_off_cannot_be_answered(name):
    prompt = parse(screen(name))
    assert "only part of this change" in prompt["title"]
    assert "• Edited " in prompt["body"]
    assert prompt["options"] == []


@pytest.mark.parametrize(
    "old, new",
    [
        ("(+1 -0)", "(+2 -0)"),
        ("(+1 -0)", "(+1 -1)"),
        ("• Added b.txt (+1 -0)", "• I would like to add b.txt"),
        ("    1 +hi", "    1 +" + "x" * 105),
        ("    1 +hi", "    1 +" + "\u6f22" * 53),
        ("    1 +hi", "    1 +hi\n       there"),
        ("    1 +hi", ""),
    ],
)
def test_a_change_that_may_be_cut_off_cannot_be_answered(old, new):
    text = "\n".join(screen("edit"))
    assert text.count(old) == 1
    assert parse(text.replace(old, new).split("\n"))["kind"] == "unknown"


def test_a_lasting_label_keeps_the_row_break_inside_a_word():
    path = r"C:\\Users\\Owner\\AppData\\Local" + "\\"
    label = labels(parse(screen("command")))[1]
    assert label == (
        "Yes, and don't ask again for commands that start with `Set-Content -LiteralPath "
        f'"{path}\n'
        r"\Temp\\claude\\s\\000000000000\\scratchpad\\answer\\tmp-codex\\work-a\\hello.txt"
        '" -Value hi -NoNewline`'
    )


def test_question():
    prompt = parse(screen("question_1_of_2"))
    assert prompt["title"] == "Which color?"
    assert prompt["body"] == "Question 1/2 (2 unanswered)"
    assert labels(prompt)[:2] == ["Red: Choose red.", "Blue: Choose blue."]


def test_wrapped_option_descriptions():
    pear = labels(parse(screen("question_single_180")))[1]
    assert pear.startswith("Pear: Soft, fragrant, and delicately sweet, a pear brings mellow")
    assert pear.endswith(
        "smooth texture, making it especially appealing when you want something elegant, juicy, and gentle."
    )


def test_a_shortened_command_cannot_be_answered():
    prompt = parse(screen("command_too_long_180"))
    assert prompt["title"] == "The request is too long to show here in full"
    assert prompt["options"] == []


def test_moving_the_cursor_keeps_the_fingerprint():
    still, moved = parse(screen("question_2_of_2")), parse(screen("question_2_of_2_moved"))
    assert still["fingerprint"] == moved["fingerprint"]


def test_the_blinking_bullet_keeps_the_fingerprint():
    rows = screen("command_short")
    blinked = [row.replace("• ", "◦ ", 1) for row in rows]
    assert blinked != rows
    assert parse(blinked)["fingerprint"] == parse(rows)["fingerprint"]


def test_the_same_request_asked_again_has_another_fingerprint():
    rows = screen("command_short")
    again = ["✔ You approved codex to run Set-Content this time", *rows[1:]]
    assert parse(again)["fingerprint"] != parse(rows)["fingerprint"]


def test_another_command_has_another_fingerprint():
    rows = screen("command_short")
    other = [row.replace("a.txt -Value", "b.txt -Value") for row in rows]
    assert parse(other)["fingerprint"] != parse(rows)["fingerprint"]


def test_a_prompt_printed_by_the_agent_is_not_a_prompt():
    panel = [row for row in screen("command_short") if row]
    assert parse(panel + screen("idle"))["kind"] == "composer"


def test_a_command_that_imitates_the_panel_is_unknown():
    rows = screen("command_short")
    at = next(i for i, row in enumerate(rows) if row.startswith("  $ "))
    fake = ["  Would you like to run the following command?", "", "  $ echo hi"]
    assert parse(rows[: at + 1] + fake + rows[at + 1 :])["kind"] == "unknown"


@pytest.mark.parametrize(
    "old, new",
    [
        ("Would you like to run the following command?", "Would you like to do something new?"),
        ("Yes, proceed (y)", "Yes, delete everything (y)"),
        ("  3. No, and tell", "  4. No, and tell"),
        ("Yes, and don't ask again for", "Yes, and always allow"),
        ("Press enter to confirm or esc to cancel", "Press enter to confirm or esc to go back"),
    ],
)
def test_changed_wording_is_unknown(old, new):
    rows = screen("command_short")
    changed = [row.replace(old, new) for row in rows]
    assert changed != rows
    assert parse(changed)["kind"] == "unknown"


@pytest.mark.parametrize("rows", [[], ["", ""], ["C:\\>"], ["Do you trust this folder?", "› 1. Yes"]])
def test_other_screens_are_unknown(rows):
    assert parse(rows)["kind"] == "unknown"


def test_option_keys_refuses_what_is_not_offered():
    with pytest.raises(ValueError):
        option_keys(parse(screen("command")), "4")
    with pytest.raises(ValueError):
        option_keys(parse(screen("idle")), "1")


def test_status_line():
    assert status_line(screen("idle_180")).endswith("\\work-d·Requestapprovalforshellcommand")
    assert status_line(screen("idle_new")).endswith("\\work-a")
    assert status_line(screen("command")) is None


def test_the_list_of_agents_beside_a_prompt_changes_nothing_but_the_rows_that_must_still_be_there():
    alone, beside = parse(screen("command_180")), parse(screen("command_beside_agents_180"))
    for part in ("title", "body", "options"):
        assert beside[part] == alone[part]
    assert all("│" in row for row in beside["rows"])


def test_a_line_that_an_agent_drew_does_not_pass_for_the_edge_of_the_list_of_agents():
    rows = screen("command_beside_agents_180")
    rows[3] = "no line here"
    assert parse(rows)["kind"] == "unknown"
