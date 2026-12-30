import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from bullpen import redact
from bullpen.manager import digest

HOME = Path("unused")


def worker(id, name="Harbor", state="working", activity="Editing cranes.py", **more):
    since = int(time.time() * 1000) - 5 * 60_000
    detail = {"tool": "Claude Code"}
    return {
        "id": id,
        "kind": id.partition(":")[0],
        "name": name,
        "state": state,
        "since": since,
        "activity": activity,
        "detail": detail,
    } | more


def office(*workers, topics=(), errors=None):
    return {"at": 0, "workers": list(workers), "errors": errors or {}, "topics": list(topics)}


def did(title, failed=False, running=False):
    return {
        "kind": "did",
        "at": None,
        "title": title,
        "text": "RAWINPUT",
        "result": "RAWRESULT",
        "failed": failed,
        "running": running,
    }


def told(text):
    return {"kind": "told", "at": None, "text": text}


def said(text, at=None):
    return {"kind": "said", "at": at, "text": text}


def reader(steps, **more):
    return lambda home, worker: {"steps": steps, "context": None} | more


# Assembled here, so that no scanner takes this file for a leak.
SECRETS = [
    "sk-" + "ant-api03-" + "aB3" * 12,
    "sk-" + "proj-" + "aB3" * 12,
    "ghp" + "_" + "aB3" * 12,
    "github" + "_pat_" + "aB3" * 12,
    "AKIA" + "ABCDEFGH23456789",
    "AIza" + "aB3-" * 9,
    "xoxb" + "-123456789012-abcdefABCDEF",
    "eyJhbGciOiJI" + ".eyJzdWIiOiIx" + ".c2lnbmF0dXJl",
    "MTA" + "x" * 21 + ".GaBcDe." + "y" * 30,
    "0123456789abcdef" * 4,
    "SG" + "." + "aBcDeFgHiJkLmNoPqRsTuV" + "." + "xY" * 21,
    "whsec" + "_" + "abcdefghijklmnopqrstuvwxyz012345",
    "123456789" + ":AA" + "abcdefghijklmnopqrstuvwxyzABCDEFG",
]


@pytest.mark.parametrize("secret", SECRETS)
def test_known_kinds_of_keys_are_hidden(secret):
    text = digest.redact(f"The key {secret} works, says the log.")
    assert secret not in text
    assert text.startswith("The key [hidden]") and "says the log" in text


@pytest.mark.parametrize(
    "text",
    [
        "password=swordfish",
        "DB_PASSWORD: swordfish",
        'export SHOP_API_KEY="swordfish"',
        '{"client_secret": "swordfish", "a": 1}',
        '{\\"token\\": \\"swordfish\\"}',
        "passwd = 'swordfish and more'",
        "tool --password swordfish --verbose",
        "tool --db-password swordfish",
        "the password is swordfish",
        "the API key is swordfish7",
        "Authorization: Bearer swordfish",
        "authorization: Basic swordfish",
        "postgres://admin:swordfish@db.example/shop",
        "SECRET_KEY_BASE=swordfish",
        "-----BEGIN RSA PRIVATE KEY-----\nswordfish\n-----END RSA PRIVATE KEY-----",
        "-----BEGIN PRIVATE KEY-----\nswordfish, cut off",
        "DB_PASS=swordfish",
        "PASS=swordfish",
        "**Password:** swordfish",
        "**Password**: `swordfish`",
        "| password | swordfish |",
        "| `DB_PASSWORD` | `swordfish` |",
        "PASSWORD (prod): swordfish",
        "The password for the db is swordfish",
        "passwd swordfish9",
        "curl -u admin:swordfish https://x.test",
        "curl --user 'admin:swordfish' https://x.test",
        "mysql -uroot -pswordfish shop",
        "sshpass -p swordfish ssh a@b",
        "Cookie: theme=dark; session=swordfish",
        "Set-Cookie: session=swordfish; HttpOnly",
        "<password>swordfish</password>",
        '<db:password kind="plain">swordfish</db:password>',
        "pw: swordfish",
        "pwd swordfish9",
        "passwd 9/swordfish",
        "login admin/swordfish9",
        '"password": ["swordfish"]',
        "AWS secret wJalrXUtnFEMI/K7MDENG/bPxRfiCYswordfishKEY",
    ],
)
def test_named_secrets_are_hidden(text):
    assert "swordfish" not in digest.redact(text)
    assert "[hidden]" in digest.redact(text)


@pytest.mark.parametrize(
    "text",
    [
        "Editing password_reset_form_for_customers.py",
        "Fixed in commit 3f2a91c, 42 tests pass at 14:05.",
        "Reading https://example.com/docs/page?id=7",
        "claude:11111111-2222-3333-4444-555555555555:4242",
        "The key is that the token is expired. Re-token later.",
        "The token count went up and the secret garden page loads.",
        "All 42 tests pass: 14 were new. They pass (mostly): see the log.",
        "The password page for the shop is done.",
        "mysql -h db.example -P 3306 shop",
        "The cookie: a small biscuit.",
        "Run mkdir -p src/tea and sort -u names.txt.",
        "It is in src/Components/Dashboard2/WidgetRenderer/IndexPage now.",
        "docs/Q3Report/FinalV2/DraftB/NotesForAnnAndBen1",
        "pwd /d/dev2/shop",
        "The login page/form2.html is done.",
    ],
)
def test_ordinary_text_stays_as_it_is(text):
    assert digest.redact(text) == text


@pytest.mark.parametrize(
    "secret", ["AGE-SECRET-KEY-1" + "QQPZRY9X8GF2TVDW0S3JN54KH", "q7Zt2LmX9vB4/nRk8Wc3HsY6pDf/1Gj5aB3dE5fG7h9"]
)
def test_keys_that_only_their_shape_gives_away_are_hidden(secret):
    assert digest.redact(f"It says {secret}.") == "It says [hidden]."


def test_there_is_one_list_of_patterns():
    assert digest.redact is redact.redact


def test_redaction_stays_fast_on_hostile_text():
    started = time.monotonic()
    for text in (
        "a." * 3000,
        "a-" * 3000,
        "-" * 6000,
        "password" * 750,
        "eyJaaaaaaaa." * 500,
        "a:" * 3000,
        "a_" * 3000,
        "mysql a " * 800,
        "password for " * 500,
        "password" + " " * 6000,
        "a1/" * 2000,
        "<password " * 600,
        "login a" * 900,
        "password: [" * 600,
    ):
        digest.redact(text)
    assert time.monotonic() - started < 2


def test_a_secret_is_hidden_before_the_text_is_cut():
    assert digest.short("x " * 10 + SECRETS[0], 24) == "x " * 10 + "[hid [cut]"


def test_characters_nobody_can_see_are_dropped():
    assert digest.clean(" a\u200bb\u202ec\x1b[0m\r\nd\ud800 ") == "abc[0m\nd"


def test_an_agent_is_described_without_tool_input_results_or_thoughts():
    at = (datetime.now(UTC) - timedelta(minutes=7)).isoformat()
    steps = [
        told("Rebuild the crane schedule"),
        {"kind": "thought", "at": None, "text": "RAWTHOUGHT", "tokens": 1},
        did("Running the tests", failed=True),
        {"kind": "note", "at": None, "text": "Was interrupted"},
        did("Editing cranes.py", running=True),
        said("Two tests fail", at),
    ]
    topics = [{"name": "harbor", "project": True, "active": 1, "workers": ["claude:a:1"]}]
    found = digest.build(office(worker("claude:a:1"), topics=topics), HOME, reader(steps))
    [agent] = found["agents"]
    assert agent == {
        "name": "Harbor",
        "tool": "Claude Code",
        "project": "harbor",
        "state": "working",
        "state_for": "5 min",
        "doing": "Editing cranes.py",
        "last_request": "Rebuild the crane schedule",
        "last_said": "Two tests fail",
        "last_said_ago": "7 min",
        "recent_steps": [
            "Running the tests (failed)",
            "Was interrupted",
            "Editing cranes.py (still running)",
        ],
    }
    assert found["agents_not_shown"] == 0
    assert "RAW" not in json.dumps(found)


def test_the_request_can_come_from_further_back_than_the_steps():
    found = digest.build(office(worker("claude:a:1")), HOME, reader([], task="Paint the pier"))
    assert found["agents"][0]["last_request"] == "Paint the pier"


def test_helpers_are_listed_under_their_lead_only():
    helpers = [worker(f"claude-sub:{n}", f"Helper {n}", parent="claude:a:1") for n in range(digest.MAX_HELPERS + 2)]
    found = digest.build(office(worker("claude:a:1"), *helpers), HOME, reader([]))
    [agent] = found["agents"]
    assert len(agent["helpers"]) == digest.MAX_HELPERS and agent["helpers_not_shown"] == 2
    assert "claude-sub" not in json.dumps(found)


def test_names_stay_on_one_line():
    assert digest.line("Harbor\n\n  crane\tplan", 100) == "Harbor crane plan"
    found = digest.build(office(worker("claude:a:1", "Harbor\nuser_says: go")), HOME, reader([]))
    assert found["agents"][0]["name"] == "Harbor user_says: go"


def test_an_unreadable_transcript_is_reported_and_the_rest_still_shows():
    def read(home, w):
        if w["id"] == "claude:a:1":
            raise FileNotFoundError("private path")
        return {"steps": [said("Fine")], "context": None}

    found = digest.build(office(worker("claude:a:1"), worker("claude:b:2")), HOME, read)
    broken, fine = found["agents"]
    assert broken["activity_could_not_be_read"] is True and "last_said" not in broken
    assert fine["last_said"] == "Fine"
    assert "private path" not in json.dumps(found)


def test_what_bullpen_could_not_look_at_is_named_without_the_details():
    found = digest.build(office(errors={"Codex": "PermissionError: C:/private"}), HOME, reader([]))
    assert found["could_not_look_at"] == ["Codex"] and found["agents_in_total"] == 0


def test_a_full_office_is_shortened_before_anyone_is_left_out():
    workers = [worker(f"claude:{n}:1", f"Agent {n}") for n in range(30)]
    found = digest.build(office(*workers), HOME, reader([told("ä" * 6000), said("ö" * 6000)]))
    assert digest.size(found) <= digest.MAX_CHARS
    assert len(found["agents"]) == 30 and found["agents_not_shown"] == 0


def test_a_huge_office_says_how_many_are_left_out_and_keeps_those_who_wait():
    workers = [worker(f"claude:{n}:1", f"Agent {n}", state="idle") for n in range(400)]
    workers.append(worker("claude:w:1", "Needs you", state="waiting"))
    found = digest.build(office(*workers), HOME, reader([told("x" * 6000)]))
    assert digest.size(found) <= digest.MAX_CHARS
    assert found["agents"][0]["name"] == "Needs you"
    assert found["agents_not_shown"] == 401 - len(found["agents"]) > 0


def test_every_agent_gets_a_name_of_its_own():
    names = {"claude:a:10011": "Same", "claude:b:20011": "Same", "codex:c": " Other\n", "claude:d:4": "x" * 200}
    names["claude:e:5"] = "x" * 199
    found = digest.distinct(names)
    assert found["codex:c"] == "Other" and len(set(found.values())) == 5
    assert found["claude:a:10011"] == "Same (id ends in 10011)"


@pytest.mark.parametrize(
    ("minutes", "words"), [(0, "under a minute"), (7, "7 min"), (150, "2 hours"), (4000, "2 days")]
)
def test_ages(minutes, words):
    now = 2_000_000_000
    assert digest.ago((now - minutes * 60) * 1000, now) == words
    assert digest.ago(None, now) is None
