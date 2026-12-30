import json
from pathlib import Path

import pytest

from bullpen.answer.claude_prompts import evidence, field, keys, parse, same, same_text, text_keys

FIXTURES = Path(__file__).parent / "fixtures" / "claude"
COMMAND = "\n echo hi > one.txt\n"
SESSION = {"sessionId": "s1", "statusUpdatedAt": 5}
PERMISSION = SESSION | {"status": "waiting", "waitingFor": "permission prompt"}
QUESTION = SESSION | {"status": "waiting", "waitingFor": "input needed"}


def screen(name):
    return (FIXTURES / f"{name}.txt").read_text(encoding="utf-8").split("\n")


def shown(name):
    return parse(screen(name))


def ids(prompt):
    return [o["id"] for o in prompt["options"]]


def replaced(name, old, new):
    text = "\n".join(screen(name))
    assert text.count(old) == 1
    return text.replace(old, new).split("\n")


@pytest.mark.parametrize(
    ("name", "kind", "title", "options"),
    [
        ("trust", "permission", "Trust this folder?", ["1", "2"]),
        ("trust-90", "permission", "Trust this folder?", ["1", "2"]),
        ("perm-bash", "permission", "Bash command", ["1", "2", "3", "4"]),
        ("perm-node", "permission", "Bash command", ["1", "2", "3", "4"]),
        ("inline-perm", "permission", "Bash command", ["1", "2", "3", "4"]),
        ("perm-write", "permission", "Create file", ["1", "2", "3"]),
        ("perm-write-small", "permission", "Create file", ["1", "2", "3"]),
        ("perm-named", "permission", "Create file", ["1", "2", "3"]),
        ("perm-edit", "permission", "Edit file", ["1", "2", "3"]),
        ("perm-fetch", "permission", "Fetch · from the web-fetch agent", ["1", "2", "3"]),
        (
            "perm-background",
            "permission",
            "Bash command · from the general-purpose agent",
            ["1", "2", "3", "4"],
        ),
        ("plan", "permission", "Ready to code?", ["1", "2"]),
        ("q-single", "question", "Color", ["1", "2", "3"]),
        ("q-other-done", "question", "Columns", ["1", "2"]),
        ("q-multi", "question", "Toppings   Size   Submit", ["1", "2", "3", "next"]),
        ("q-tab2", "question", "Toppings ✔   Size   Submit", ["1", "2"]),
        ("q-submit", "question", "Toppings ✔   Size ✔   Submit", ["1", "2"]),
        ("m1", "question", "Fruits", ["1", "2", "3", "next"]),
        ("m1-submit", "question", "Fruits", ["1", "2", "3", "4", "next"]),
        ("idle-new", "composer", "Claude is ready for a message", []),
        ("idle-90", "composer", "Claude is ready for a message", []),
        ("idle-accept", "composer", "Claude is ready for a message", []),
        ("inline-idle", "composer", "Claude is ready for a message", []),
        ("spoof-idle", "composer", "Claude is ready for a message", []),
        ("busy", "busy", "Claude is working", []),
        ("busy-queued", "busy", "Claude is working", []),
    ],
)
def test_real_screens(name, kind, title, options):
    prompt = shown(name)
    assert (prompt["kind"], prompt["title"], ids(prompt)) == (kind, title, options)


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("settings-dialog", "not one Bullpen knows"),
        ("model-dialog", "not one Bullpen knows"),
        ("ctrlo", "not one Bullpen knows"),
        ("draft", "unsent text"),
        ("draft-2line", "unsent text"),
        ("busy-draft", "unsent text"),
        ("slash", "unsent text"),
        ("plan-3", "being typed"),
        ("plan-3text", "being typed"),
        ("q-other", "being typed"),
        ("q-other-text", "being typed"),
        ("m1-other", "being typed"),
        ("m1-other-text", "being typed"),
        ("perm-long", "taller than"),
        ("plan-long", "taller than"),
    ],
)
def test_real_screens_that_must_not_be_answered(name, reason):
    prompt = shown(name)
    assert prompt["kind"] == "unknown"
    assert reason in prompt["title"]
    assert prompt["options"] == []
    with pytest.raises(ValueError):
        keys(prompt, "1")
    with pytest.raises(ValueError):
        text_keys(prompt)


def test_permission_shows_what_is_being_approved():
    prompt = shown("perm-bash")
    assert "echo hi > one.txt" in prompt["body"]
    assert prompt["body"].endswith("Do you want to proceed?")
    assert prompt["options"][1]["label"].startswith("Yes, and always allow access to\nC:\\")
    assert prompt["options"][1]["label"].endswith("fold-a from this\nproject")
    assert prompt["options"][3]["label"] == "No"
    assert "2 -beta" in shown("perm-edit")["body"]


def test_question_details_and_ticks():
    assert shown("q-single")["options"][0]["detail"] == "A warm red tone"
    assert [o.get("checked") for o in shown("q-multi-13")["options"]] == [True, False, True, None]
    assert "Size:      Large" in shown("q-submit")["body"]


def test_keys():
    assert keys(shown("perm-bash"), "4") == ["4"]
    assert keys(shown("plan"), "2") == ["2"]
    assert keys(shown("q-multi"), "3") == ["3"]
    assert keys(shown("q-multi"), "next") == ["down"] * 4 + ["enter"]
    assert keys(shown("m3-next"), "next") == ["enter"]
    assert keys(shown("m1-submit"), "next") == ["enter"]
    assert keys(shown("trust"), "1") == ["enter"]
    assert keys(shown("trust"), "2") == ["down", "enter"]
    assert keys(shown("trust-yes"), "1") == ["up", "enter"]
    for option in ("9", "4", "", "next"):
        with pytest.raises(ValueError):
            keys(shown("q-single"), option)


def test_free_text():
    assert text_keys(shown("idle-new")) == []
    assert text_keys(shown("q-single")) == ["4"]
    assert text_keys(shown("plan")) == ["3"]
    for name in ("perm-bash", "q-multi", "q-submit"):
        with pytest.raises(ValueError):
            text_keys(shown(name))


def holds(rows, text):
    found = field(rows)
    return found is not None and same_text(found["text"], text)


def test_a_field_holds_only_the_exact_text():
    text = "Run this exact command with the Bash tool: echo hi > one.txt"
    assert holds(screen("draft"), text)
    assert not holds(screen("draft"), text[:-1])
    assert holds(
        screen("draft-2line"),
        "Use Write to create p1.txt here in the current working directory (not the scratchpad)"
        " with content 1. Then Bash: node -e 'console.log(1)' > q.txt",
    )
    assert holds(screen("q-other"), "")
    assert holds(screen("q-other-text"), "neither, 2 columns é")
    assert holds(screen("plan-3text"), "write bye instead 1 2 é")
    assert holds(screen("m1-other-text"), "fig 2")
    assert not holds(screen("perm-bash"), "")
    assert not holds(screen("model-dialog"), "")


def test_fingerprint_follows_the_prompt_not_the_pointer_or_the_snow():
    assert shown("trust")["fingerprint"] == shown("trust-yes")["fingerprint"]
    assert shown("q-multi")["fingerprint"] != shown("q-multi-13")["fingerprint"]
    assert (
        parse(replaced("perm-bash", COMMAND, "\n echo ho > one.txt\n"))["fingerprint"]
        != (shown("perm-bash")["fingerprint"])
    )
    rows = screen("idle-new")
    calm = [r.translate(dict.fromkeys(map(ord, "⠁⠂⠄⡀⠈⠐⠠⢀"), " ")) for r in rows]
    assert calm != rows
    assert parse(calm)["fingerprint"] == parse(rows)["fingerprint"]


def test_a_wildcard_changes_the_fingerprint():
    one = parse(replaced("perm-bash", COMMAND, "\n rm x *\n"))
    two = parse(replaced("perm-bash", COMMAND, "\n rm x\n"))
    assert one["fingerprint"] != two["fingerprint"]


def test_a_printed_prompt_is_not_a_prompt():
    dialog = [r for r in screen("perm-bash") if r]
    assert parse([*dialog, "PS C:\\Users\\guest>"])["kind"] == "unknown"
    assert parse(screen("spoof-idle"))["kind"] == "composer"


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (" ❯ 1. Yes", "   1. Yes"),
        ("   4. No", " ❯ 4. No"),
        ("   4. No", "   5. No"),
        ("   4. No", "   4. Maybe"),
        ("Do you want to proceed?", "Proceed?"),
        ("tab to amend", "tab to save"),
        ("─" * 120, " " + "─" * 119),
    ],
)
def test_an_almost_right_dialog_is_unknown(old, new):
    assert parse(replaced("perm-bash", old, new))["kind"] == "unknown"


def test_options_inside_the_command_do_not_replace_the_real_ones():
    fake = "\n Do you want to proceed?\n ❯ 1. Yes\n   2. No, delete everything\n"
    prompt = parse(replaced("perm-bash", COMMAND, fake))
    assert ids(prompt) == ["1", "2", "3", "4"]
    assert "delete everything" in prompt["body"]


def test_empty_screen():
    assert parse([])["kind"] == "unknown"
    assert parse(["", ""])["kind"] == "unknown"


def transcript(tmp_path, *entries):
    path = tmp_path / "s1.jsonl"
    path.write_text("".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8")
    return path


def call(name, id="t1", **args):
    block = {"type": "tool_use", "id": id, "name": name, "input": args}
    return {"type": "assistant", "message": {"content": [block]}}


def result(id="t1"):
    block = {"type": "tool_result", "tool_use_id": id, "content": "ok"}
    return {"type": "user", "message": {"content": [block]}}


def test_the_session_file_must_agree():
    prompt = shown("perm-bash")
    assert evidence(prompt, PERMISSION, None)["confirmed"]
    for session in (
        None,
        QUESTION,
        SESSION | {"status": "busy"},
        SESSION | {"status": "idle"},
        SESSION | {"status": "waiting", "waitingFor": "dialog open"},
    ):
        verdict = evidence(prompt, session, None)
        assert not verdict["confirmed"] and verdict["reason"]
    assert evidence(shown("q-single"), QUESTION, None)["confirmed"]
    assert not evidence(shown("q-single"), PERMISSION, None)["confirmed"]
    assert evidence(shown("idle-new"), SESSION | {"status": "idle"}, None)["confirmed"]
    assert not evidence(shown("idle-new"), PERMISSION, None)["confirmed"]
    assert evidence(shown("busy"), SESSION | {"status": "busy"}, None)["confirmed"]
    assert not evidence(shown("model-dialog"), PERMISSION, None)["confirmed"]


def test_the_transcript_can_object(tmp_path):
    prompt = shown("perm-bash")
    same = transcript(tmp_path, call("Bash", command="echo hi > one.txt"))
    assert evidence(prompt, PERMISSION, same)["call"]
    for other in (call("Bash", command="echo ho"), call("Write", file_path="C:\\one.txt")):
        assert not evidence(prompt, PERMISSION, transcript(tmp_path, other))["confirmed"]


def test_a_call_not_written_yet_leaves_it_to_the_session_file(tmp_path):
    done = transcript(tmp_path, call("Bash", command="ls"), result())
    verdict = evidence(shown("perm-bash"), PERMISSION, done)
    assert verdict["confirmed"] and not verdict["call"]


def test_questions_and_files_match_their_call(tmp_path):
    options = [{"label": "Red (warm)"}, {"label": "Green (calm)"}, {"label": "Blue (cool)"}]
    right = {"question": "Which `color`?", "options": options}
    asked = transcript(tmp_path, call("AskUserQuestion", questions=[right]))
    assert evidence(shown("q-single"), QUESTION, asked)["call"]
    wrong = {"question": "Which car?", "options": options}
    asked = transcript(tmp_path, call("AskUserQuestion", questions=[wrong]))
    assert not evidence(shown("q-single"), QUESTION, asked)["confirmed"]
    edit = transcript(tmp_path, call("Edit", file_path="C:\\x\\greek.txt"))
    assert evidence(shown("perm-edit"), PERMISSION, edit)["call"]
    plan = transcript(tmp_path, call("ExitPlanMode", plan="p"))
    assert evidence(shown("plan"), PERMISSION, plan)["call"]


def test_a_question_of_several_rows_matches_its_call_without_the_bar_beside_it(tmp_path):
    question = (
        "Drawing pictures on the shop computer is built, but its graphics chip reset twice today (10:27 and 10:56, "
        "says its log) when pictures and a chat ran on it at the same time. One reset killed a chat reply. "
        "How should the shop take picture jobs?"
    )
    options = [{"label": "Take turns (Recommended)"}, {"label": "Switch on now"}, {"label": "Keep it off"}]
    seen = shown("q-long")
    assert "│" not in seen["body"] and seen["body"].startswith("Drawing pictures")
    right = transcript(tmp_path, call("AskUserQuestion", questions=[{"question": question, "options": options}]))
    assert evidence(seen, QUESTION, right)["call"]
    other = {"question": question.replace("twice", "once"), "options": options}
    assert not evidence(seen, QUESTION, transcript(tmp_path, call("AskUserQuestion", questions=[other])))["confirmed"]


def test_two_identical_prompts_in_a_row_have_different_tokens():
    prompt = shown("perm-bash")
    first = evidence(prompt, PERMISSION, None)["token"]
    assert first == evidence(prompt, PERMISSION, None)["token"]
    assert first != evidence(prompt, PERMISSION | {"statusUpdatedAt": 6}, None)["token"]


def test_broken_transcripts_are_loud_except_for_a_half_written_last_line(tmp_path):
    path = transcript(tmp_path, call("Bash", command="echo hi > one.txt"))
    whole = path.read_text(encoding="utf-8")
    path.write_text(whole + '{"type": "us', encoding="utf-8")
    assert evidence(shown("perm-bash"), PERMISSION, path)["call"]
    path.write_text('{"broken\n' + whole, encoding="utf-8")
    with pytest.raises(json.JSONDecodeError):
        evidence(shown("perm-bash"), PERMISSION, path)


def test_snow_drifting_past_an_idle_composer_changes_nothing():
    rows = screen("idle-new")
    flake = next(i for i, row in enumerate(rows) if "✻" in row)
    moved = rows.copy()
    moved[flake] = rows[flake].replace("✻", " ", 1)
    assert parse(moved)["body"] != parse(rows)["body"]
    assert parse(moved)["fingerprint"] == parse(rows)["fingerprint"]
    assert parse(rows)["fingerprint"] != shown("busy")["fingerprint"]


def framed(rows):
    """perm-bash with these rows as the command."""
    return parse(replaced("perm-bash", COMMAND, "\n" + "\n".join(rows) + "\n"))


def test_nothing_inside_the_frame_is_changed():
    rows = [
        " │ cat <<EOF",
        " │ \u2801X\u2802Y",
        " │",
        " │",
        " │",
        " " + "\u2500" * 119,
        " " + "\u2500" * 119,
        " " + "\u254c" * 30,
        "",
        "",
        "",
        " │ EOF",
        "",
        "",
    ]
    prompt = framed(rows)
    assert prompt["kind"] == "permission"
    assert "\n".join(row.removeprefix(" ") for row in rows) in prompt["body"]


def test_a_command_of_several_lines_matches_its_call(tmp_path):
    prompt = framed([" │ echo one", " │ echo two"])
    asked = transcript(tmp_path, call("Bash", command="echo one\necho two"))
    assert evidence(prompt, PERMISSION, asked)["call"] == "t1"


def test_an_unfamiliar_hint_row_is_unknown():
    hint = "twice to stop background agents"
    assert parse(replaced("perm-background", hint, hint + " now"))["kind"] == "unknown"


def test_the_open_field_names_its_question():
    asked = field(screen("q-other-text"))
    assert (asked["kind"], asked["title"]) == ("question", "Layout")
    assert asked["body"].startswith(" Pick a layout.")
    assert field(screen("plan-3text"))["title"] == "Ready to code?"
    assert same(field(screen("plan-3")), field(screen("plan-3text")))
    assert field(screen("draft"))["kind"] == "composer"
    assert not same(field(screen("draft")), asked)
    other = field(replaced("q-other-text", "\n  Pick a layout.", "\n  Pick a database."))
    assert not same(other, asked)


def test_a_new_width_shows_the_same_prompt():
    wide, narrow = framed([" echo hi > one.txt"]), framed([" echo hi", " > one.txt"])
    assert wide["body"] != narrow["body"]
    assert same(wide, narrow)
    assert not same(wide, framed([" echo hi > two.txt"]))
    assert not same(shown("q-multi"), shown("q-multi-13"))


def test_rows_are_the_end_of_the_screen():
    for name in ("perm-bash", "perm-named", "q-single", "trust", "idle-90"):
        rows, end = shown(name)["rows"], screen(name)
        while not end[-1]:
            end.pop()
        assert len(rows) >= 3 and [row.rstrip() for row in end[-len(rows) :]] == rows
