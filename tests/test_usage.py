import json
import sqlite3
import subprocess
import time

import pytest

from bullpen import usage as usage_module
from bullpen.usage import CostsMoney, Usage, ask_claude, claude_usage, codex_usage, opencode_usage

REPORT = """You are currently using your subscription

Current session: 12% used · resets 3pm (America/Chicago)
Current week (all models): 46% used · day 4 of 7 · resets Dec 27
Current week (Fable): 23% used · resets Dec 27

Last 24h · 200 requests · 3 sessions
  64%  Run fewer sessions at once
"""


def answer(result=REPORT, turns=0, cost=0):
    return {"num_turns": turns, "total_cost_usd": cost, "result": result}


def codex(home, resets, used=25.0, name="a", at="2026-01-05T01:00:00Z"):
    f = home / f".codex/sessions/2026/{name}.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    limits = {"primary": {"used_percent": used, "window_minutes": 10080, "resets_at": resets}, "secondary": None}
    line = {"timestamp": at, "payload": {"type": "token_count", "rate_limits": limits}}
    f.write_text(json.dumps(line) + "\n", encoding="utf-8")


def opencode(home, *costs):
    path = home / ".local/share/opencode/opencode.db"
    path.parent.mkdir(parents=True)
    with sqlite3.connect(path) as db:
        db.execute("create table session_v2 (cost real, time_updated integer)")
        db.executemany("insert into session_v2 values (?, ?)", [(c, 1000 + i) for i, c in enumerate(costs)])
    db.close()


def test_the_newest_codex_report_counts(tmp_path):
    codex(tmp_path, time.time() + 1000, 25.0, "a", "2026-01-05T02:00:00Z")
    codex(tmp_path, time.time() + 1000, 11.0, "b", "2026-01-05T01:00:00Z")
    [item] = codex_usage(tmp_path)
    assert (item["name"], item["percent"]) == ("Codex, week", 25.0)


def test_a_codex_limit_that_has_reset_shows_no_old_percentage(tmp_path):
    codex(tmp_path, time.time() - 1000)
    [item] = codex_usage(tmp_path)
    assert "percent" not in item and "reset" in item["note"]


def test_opencode_spending_is_its_own_sum(tmp_path):
    opencode(tmp_path, 1.25, 0.5)
    [item] = opencode_usage(tmp_path)
    assert (item["amount"], item["used"]) == ("$1.75", 1001)


def test_tools_that_are_not_installed_are_left_out(tmp_path):
    usage = Usage(tmp_path)
    usage.refresh()
    assert usage.items() == []


def test_one_unreadable_tool_is_named_and_hides_no_other(tmp_path):
    codex(tmp_path, time.time() + 1000)
    path = tmp_path / ".local/share/opencode/opencode.db"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"not a database, only some text")
    usage = Usage(tmp_path)
    usage.refresh()
    first, second = usage.items()
    assert first["percent"] == 25.0
    assert second["name"] == "OpenCode" and "DatabaseError" in second["problem"] and "amount" not in second


def test_nothing_is_claimed_before_the_first_figures(tmp_path):
    usage = Usage(tmp_path)
    usage.busy.acquire()
    assert usage.items() is None


def test_claude_limits_are_read_and_advice_is_not():
    assert [(i["name"], i["percent"]) for i in claude_usage(answer())] == [
        ("Claude, session", 12),
        ("Claude, week", 46),
        ("Claude Fable, week", 23),
    ]


def test_a_changed_report_is_an_error_not_zero():
    with pytest.raises(ValueError):
        claude_usage(answer("Something new"))


def test_a_report_that_cost_money_is_never_asked_for_again(tmp_path):
    asked = []
    usage = Usage(tmp_path, lambda: asked.append(1) or answer(turns=1, cost=0.05))
    for _ in range(2):
        usage.refresh()
    assert len(asked) == 1
    assert "not asked again" in usage.found["Claude"][0]["problem"]
    with pytest.raises(CostsMoney):
        claude_usage(answer(turns=1))


def test_a_limit_without_a_note_gets_no_stray_full_stop():
    [item] = claude_usage(answer("Current session: 12% used\n\nLast 24h · 2 requests"))
    assert item["note"] == "Last 24 hours on this PC: 2 requests"


def claude_says(monkeypatch, code, out):
    monkeypatch.setattr(usage_module.shutil, "which", lambda name: "claude.exe")
    ran = []

    def run(command, **options):
        ran.append(command)
        return subprocess.CompletedProcess(command, code, out, "")

    monkeypatch.setattr(usage_module.subprocess, "run", run)
    return ran


def test_a_failed_call_that_cost_money_is_not_repeated(tmp_path, monkeypatch):
    ran = claude_says(monkeypatch, 1, json.dumps(answer("Error", turns=1, cost=0.05)))
    usage = Usage(tmp_path, ask_claude)
    for _ in range(2):
        usage.refresh()
    assert len(ran) == 1 and "not asked again" in usage.found["Claude"][0]["problem"]


@pytest.mark.parametrize("out", ["", "no JSON", "[]", json.dumps(answer("Not signed in", turns=1))])
def test_a_failed_call_that_was_free_is_named_and_tried_again(tmp_path, monkeypatch, out):
    ran = claude_says(monkeypatch, 1, out)
    usage = Usage(tmp_path, ask_claude)
    for _ in range(2):
        usage.refresh()
    assert len(ran) == 2 and usage.found["Claude"][0]["problem"] == "RuntimeError: claude stopped with code 1"


def test_a_pc_without_claude_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(usage_module.shutil, "which", lambda name: None)
    usage = Usage(tmp_path, ask_claude)
    usage.refresh()
    assert "the claude command was not found" in usage.found["Claude"][0]["problem"]


def test_codex_sessions_without_limits_are_an_error_not_zero(tmp_path):
    f = tmp_path / ".codex/sessions/2026/a.jsonl"
    f.parent.mkdir(parents=True)
    f.write_text('{"payload": {"type": "message"}}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="no usage"):
        codex_usage(tmp_path)
