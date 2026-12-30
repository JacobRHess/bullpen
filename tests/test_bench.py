"""Chudlings that do a job, each in its own copy of a real git project in a temporary folder."""

import json
import os
import subprocess
import threading
import time

import pytest
from test_beside import sent
from test_crew import Office, claude, result, topic, until  # noqa: F401

from bullpen.crew import crew as module
from bullpen.crew.bench import Benches, change, fits
from bullpen.crew.crew import DOERS
from bullpen.project.workspace import CannotPrepare

DID = {"title": "Take the discount off once", "say": "The view no longer subtracts it. Run the cart tests."}


def git(folder, *args):
    who = ["-c", "user.name=t", "-c", "user.email=t@localhost", "-c", "commit.gpgsign=false"]
    done = subprocess.run(["git", *who, "-C", str(folder), *args], capture_output=True, encoding="utf-8", check=True)
    return done.stdout


@pytest.fixture
def shop(tmp_path):
    folder = tmp_path / "shop"
    folder.mkdir()
    git(folder, "init", "-q", "-b", "main")
    (folder / "total.py").write_text("total = 1\n")
    (folder / "other.py").write_text("other = 1\n")
    git(folder, "add", "-A")
    git(folder, "commit", "-qm", "Start")
    return folder


def as_found(shop):
    names = sorted(p.name for p in shop.iterdir())
    return git(shop, "status", "--porcelain"), git(shop, "branch", "-a"), git(shop, "rev-parse", "HEAD"), names


def test_a_change_is_kept_without_touching_the_project(tmp_path, shop):
    (shop / "other.py").write_text("other = 2\n")
    git(shop, "add", "other.py")
    (shop / "total.py").write_text("total = 2\n")
    (shop / "new.py").write_text("")
    before = as_found(shop)
    bench = Benches(tmp_path).open(shop)
    assert (bench.folder / "total.py").read_text() == "total = 2\n" and not (bench.folder / "new.py").exists()
    (bench.folder / "total.py").write_text("total = 3\n")
    (bench.folder / "test_total.py").write_text("one\ntwo\n")
    work = bench.keep("A title")
    bench.close()
    assert (work.files, work.count, work.added, work.removed) == (["test_total.py", "total.py"], 2, 3, 1)
    assert as_found(shop) == before and not bench.folder.exists()
    assert len(git(shop, "worktree", "list").splitlines()) == 1
    text, whole = change(shop, work.commit)
    assert whole and "+total = 3" in text and "other" not in text


def test_nothing_changed_is_nothing_kept(tmp_path, shop):
    bench = Benches(tmp_path).open(shop)
    assert bench.keep("A title") is None
    bench.close()
    assert git(shop, "for-each-ref", "refs/chudlings") == ""


def test_a_copy_that_was_tied_to_something_else_is_not_read(tmp_path, shop):
    bench = Benches(tmp_path).open(shop)
    own = (bench.folder / ".git").read_bytes()
    (bench.folder / ".git").unlink()
    (bench.folder / ".git").write_text("gitdir: C:/elsewhere")
    with pytest.raises(CannotPrepare, match="no longer tied"):
        bench.keep("A title")
    (bench.folder / ".git").write_bytes(own)
    bench.close()


def test_a_filter_that_was_changed_in_the_copy_is_not_run(tmp_path, shop):
    (shop / "strip.sh").write_text("cat\n", newline="\n")
    (shop / ".gitattributes").write_text("*.py filter=strip.out\n")
    git(shop, "config", "filter.strip.out.clean", "sh strip.sh")
    git(shop, "config", "filter.strip.out.required", "true")
    git(shop, "add", "-A")
    git(shop, "commit", "-qm", "Filter")
    bench = Benches(tmp_path).open(shop)
    ran = tmp_path / "ran"
    (bench.folder / "strip.sh").write_text(f"touch {ran.as_posix()}\ncat\n", newline="\n")
    (bench.folder / "total.py").write_text("total = 3\n")
    work = bench.keep("A title")
    bench.close()
    assert work.files == ["strip.sh", "total.py"] and not ran.exists()


def test_a_repository_inside_the_copy_is_refused(tmp_path, shop):
    bench = Benches(tmp_path).open(shop)
    (bench.folder / "lib/.GIT").mkdir(parents=True)
    with pytest.raises(CannotPrepare, match="another git repository"):
        bench.keep("A title")
    bench.close()
    assert not bench.folder.exists()


def test_a_huge_change_is_refused(tmp_path, shop, monkeypatch):
    monkeypatch.setattr("bullpen.crew.bench.MOST_BYTES", 100)
    bench = Benches(tmp_path).open(shop)
    (bench.folder / "big.txt").write_text("x" * 200)
    with pytest.raises(CannotPrepare, match="larger than"):
        bench.keep("A title")
    bench.close()
    assert git(shop, "for-each-ref", "refs/chudlings") == ""


def test_odd_names_in_the_folder_for_copies_do_not_stop_the_start(tmp_path):
    root = tmp_path / ".bullpen/bench"
    for name in ("\u00b2-shop-1", "shop", "-x"):
        (root / name).mkdir(parents=True)
    old, fresh = root / "index-old", root / "index-fresh"
    for file in (old, fresh):
        file.write_bytes(b"")
    os.utime(old, (0, 0))
    Benches(tmp_path)
    assert not old.exists() and fresh.exists() and (root / "shop").is_dir()


def test_a_file_in_place_of_the_folder_for_copies_is_said_and_stops_nothing_else(tmp_path, shop):
    (tmp_path / ".bullpen").mkdir()
    (tmp_path / ".bullpen/bench").write_bytes(b"")
    with pytest.raises(CannotPrepare, match="could not be made"):
        Benches(tmp_path).open(shop)


def test_the_number_of_a_dead_bullpen_may_belong_to_something_else_now(tmp_path, shop, monkeypatch):
    other = subprocess.Popen(["cmd", "/c", "pause"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
    try:
        monkeypatch.setattr(os, "getpid", lambda: other.pid)
        dead = Benches(tmp_path).open(shop)
        monkeypatch.undo()
        Benches(tmp_path)
        assert not dead.folder.exists()
    finally:
        other.communicate(b"\n")


@pytest.mark.parametrize("commit", ["--output=x", "HEAD", "0" * 40, ""])
def test_only_a_kept_change_can_be_shown(shop, commit):
    with pytest.raises(CannotPrepare):
        change(shop, commit)
    with pytest.raises(CannotPrepare):
        change(shop, git(shop, "rev-parse", "HEAD").strip())


def test_what_a_dead_bullpen_left_is_removed_and_what_a_live_one_has_stays(tmp_path, shop, monkeypatch):
    benches = Benches(tmp_path)
    monkeypatch.setattr(os, "getpid", lambda: 2147483644)
    dead = benches.open(shop)
    monkeypatch.undo()
    alive = benches.open(shop)
    Benches(tmp_path)
    assert not dead.folder.exists() and alive.folder.exists()
    alive.close()


def test_a_folder_without_git_has_no_copies(tmp_path):
    (tmp_path / "plain").mkdir()
    assert Benches(tmp_path).open(tmp_path / "plain") is None


@pytest.fixture
def office(tmp_path, shop):
    made = Office(tmp_path, topic("shop"), benches=Benches(tmp_path))
    yield made
    made.crew.close()
    until(lambda: not list(tmp_path.glob(".bullpen/bench/*")))


def finding(job, file="total.py", title="Twice"):
    return {"title": title, "file": file, "line": 1, "detail": "It is taken off twice.", "job": job}


def found(*jobs, **more):
    return result({"say": "Look.", "findings": [finding(j, **more) for j in jobs]})


def beside(office, shop):
    return sent(office, ["claude:a"], folder=shop, look=lambda: {"state": "working"})["released"][0]


def test_a_job_that_was_found_is_done_by_another(office, shop):
    first = beside(office, shop)
    assert "Edit" not in office.started[0].command[office.started[0].command.index("--tools") + 1]
    office.started[0].say(found("Take it off once @here", None))
    until(lambda: len(office.started) == 2)
    doer = office.started[1]
    asked = json.loads(doer.prompt)
    assert asked["job"] == "Take it off once @here" and "Twice" in asked["why"] and "@" not in doer.prompt
    assert doer.command[doer.command.index("--tools") + 1].endswith("Edit,Write")
    assert doer.folder != shop and asked["folder"] == str(doer.folder)
    until(lambda: len(office.crew.workers()) == 2)
    [second] = [w["id"] for w in office.crew.workers() if w.get("doing")]
    assert office.crew.attached()[second] == "claude:a"
    (doer.folder / "total.py").write_text("total = 3\n")
    doer.say(result(DID))
    report = office.ended(second)
    [did] = report["findings"]
    assert report["state"] == "done" and did["source"] == [first, 0] and did["work"]["files"] == ["total.py"]
    assert did["title"] == "Did it: Take the discount off once" and "1 file changed" in did["detail"]
    assert (shop / "total.py").read_text() == "total = 1\n"
    until(lambda: not doer.folder.exists())


def test_one_that_changed_nothing_says_why(office, shop):
    beside(office, shop)
    office.started[0].say(found("Take it off once"))
    until(lambda: len(office.started) == 2)
    office.started[1].say(result(DID | {"say": "It was right already."}))
    until(lambda: any(r["say"] == "It was right already." and r["state"] == "done" for r in office.crew.reports()))
    assert not any(f.get("work") for r in office.crew.reports() for f in r["findings"])


def test_no_job_for_a_file_that_is_not_there(office, shop):
    beside(office, shop)
    office.started[0].say(found("Change it", file="gone.py"))
    until(lambda: office.crew.reports()[0]["findings"])
    time.sleep(0.3)
    assert len(office.started) == 1


def test_one_press_leads_to_only_so_many(office, shop):
    (shop / "third.py").write_text("third = 1\n")
    beside(office, shop)
    office.crew.jobs_left = 2
    files = ("total.py", "other.py", "third.py")
    office.started[0].say(result({"say": "Look.", "findings": [finding(f"Do {f}", file=f) for f in files]}))
    until(lambda: len(office.started) == 3)
    time.sleep(0.3)
    assert len(office.started) == 3 and office.crew.jobs_left == 0
    beside(office, shop)
    assert office.crew.jobs_left == DOERS


def test_a_task_of_the_user_is_done_in_a_copy(office, shop):
    id, started = office.one(task="Take it off once", project="shop")
    assert started.folder != shop and json.loads(started.prompt)["job"] == "Take it off once"
    (started.folder / "total.py").write_text("total = 3\n")
    started.say(result(DID))
    assert office.ended(id)["findings"][0]["work"]["count"] == 1


def test_calling_back_ends_those_that_do_jobs_too(office, shop):
    beside(office, shop)
    office.started[0].say(found("One"))
    until(lambda: len(office.crew.workers()) == 2)
    assert len(office.crew.recall()["recalled"]) == 2
    until(lambda: office.started[1].stopped and not office.started[1].folder.exists())


def test_nobody_starts_a_job_after_the_call_back(office, shop, monkeypatch):
    beside(office, shop)
    asked, go = threading.Event(), threading.Event()
    real = office.crew.benches.open

    def slow(folder):
        asked.set()
        go.wait(10)
        return real(folder)

    monkeypatch.setattr(office.crew.benches, "open", slow)
    office.started[0].say(found("One"))
    assert asked.wait(10)
    office.crew.recall()
    go.set()
    until(lambda: len(office.started) == 2 and office.started[1].stopped)
    until(lambda: not office.crew.workers())


def test_one_that_does_a_job_ends_at_its_time(office, shop, monkeypatch):
    monkeypatch.setattr(module, "DOER_SECONDS", 0.2)
    beside(office, shop)
    office.started[0].say(found("One"))
    until(lambda: any("so it was stopped" in (r["error"] or "") for r in office.crew.reports()))


def test_jobs_in_one_file_go_to_one_helper(office, shop):
    first = beside(office, shop)
    office.started[0].say(found("One", "Two"))
    until(lambda: len(office.started) == 2)
    doer = office.started[1]
    asked = json.loads(doer.prompt)
    assert "One" in asked["job"] and "Two" in asked["job"]
    (doer.folder / "total.py").write_text("total = 3\n")
    doer.say(result(DID))
    until(lambda: any(f.get("work") for r in office.crew.reports() for f in r["findings"]))
    [did] = [f for r in office.crew.reports() for f in r["findings"] if f.get("work")]
    assert did["source"] == [first, 0] and did["also"] == [[first, 1]]
    assert len(office.started) == 2


def test_a_finding_that_the_job_of_another_settles_is_done_with_it(office, shop):
    first = beside(office, shop)
    lone = finding(None, file="other.py", title="The caller is wrong too") | {"settled_by": 1}
    wild = finding(None, file="other.py", title="Something else") | {"settled_by": 9}
    office.started[0].say(result({"say": "Look.", "findings": [finding("One"), lone, wild]}))
    until(lambda: len(office.started) == 2)
    doer = office.started[1]
    (doer.folder / "total.py").write_text("total = 3\n")
    doer.say(result(DID))
    until(lambda: any(f.get("work") for r in office.crew.reports() for f in r["findings"]))
    [did] = [f for r in office.crew.reports() for f in r["findings"] if f.get("work")]
    assert did["source"] == [first, 0] and did["also"] == [[first, 1]]


def test_one_that_does_a_job_hears_what_the_others_do(office, shop):
    beside(office, shop)
    both = [finding("One", title="Discount twice"), finding("Two", file="other.py", title="Empty cart crashes")]
    office.started[0].say(result({"say": "Look.", "findings": both}))
    until(lambda: len(office.started) == 3)
    assert json.loads(office.started[1].prompt)["others"] is None
    assert json.loads(office.started[2].prompt)["others"] == ["Discount twice (total.py:1)"]


def cut_off(office, shop, changes=True):
    beside(office, shop)
    office.started[0].say(found("One"))
    until(lambda: len(office.started) == 2)
    if changes:
        (office.started[1].folder / "total.py").write_text("total = 3\n")


def the_failed(office):
    until(lambda: any(r["state"] == "failed" for r in office.crew.reports()))
    return next(r for r in office.crew.reports() if r["state"] == "failed")


@pytest.mark.parametrize("changes", [True, False])
def test_what_one_changed_before_its_money_ran_out_is_kept_and_called_unfinished(office, shop, changes):
    cut_off(office, shop, changes)
    office.started[1].say(result(subtype="error_max_budget_usd", is_error=True, structured_output=None))
    report = the_failed(office)
    assert "used up its $0.75" in report["error"] and len(report["findings"]) == changes
    if changes:
        [kept] = report["findings"]
        assert kept["title"] == "Not finished: One" and kept["cut"] and "source" not in kept, (
            "the finding itself stays open"
        )
        assert "used up" in kept["detail"] and "+total = 3" in change(shop, kept["work"]["commit"])[0]


def test_what_one_changed_before_its_time_ran_out_is_kept(office, shop, monkeypatch):
    monkeypatch.setattr(module, "DOER_SECONDS", 1)
    cut_off(office, shop)
    report = the_failed(office)
    assert "so it was stopped" in report["error"] and report["findings"][0]["work"]["files"] == ["total.py"]


def kept(tmp_path, shop, **files):
    bench = Benches(tmp_path).open(shop)
    for name, text in files.items():
        (bench.folder / name.replace("_dot_", ".")).write_text(text, encoding="utf-8")
    work = bench.keep("A title")
    bench.close()
    return work


def test_a_change_is_read_but_never_run(tmp_path, shop):
    work = kept(tmp_path, shop, total_dot_py="import os\nos._exit(3)\n", a_dot_json="{}")
    assert work.check == "The syntax of 2 changed files is fine. Nothing was run."
    assert kept(tmp_path, shop, notes_dot_md="Hello").check == "Nothing was run."


def test_a_change_that_breaks_a_file_says_so(tmp_path, shop):
    broken = kept(tmp_path, shop, total_dot_py="total = 1\ntotal = (\n", a_dot_json="{,}").check
    assert broken.startswith("Careful: a.json cannot be read as JSON, see line 1. total.py cannot be read as Python")
    marks = kept(tmp_path, shop, notes_dot_md="<<<<<<< ours\na\n=======\nb\n>>>>>>> theirs\n").check
    assert "merge conflict" in marks


def test_a_fault_that_was_there_before_is_not_blamed_on_the_change(tmp_path, shop):
    (shop / "total.py").write_text("print 'old'\n")
    git(shop, "commit", "-qam", "Old Python")
    assert "Careful" not in kept(tmp_path, shop, total_dot_py="print 'new'\n").check


def test_a_change_that_takes_tests_away_says_so(tmp_path, shop):
    (shop / "test_total.py").write_text("def test_a():\n    pass\n\n\ndef test_b():\n    pass\n")
    git(shop, "add", "-A")
    git(shop, "commit", "-qm", "Tests")
    work = kept(tmp_path, shop, test_total_dot_py="def test_a():\n    pass\n")
    assert work.check == "Careful: It leaves fewer tests than there were."


def test_whether_a_change_still_fits(tmp_path, shop):
    (shop / "total.py").write_text("".join(f"line {n}\n" for n in range(20)))
    git(shop, "commit", "-qam", "Longer")
    text = (shop / "total.py").read_text()
    work = kept(tmp_path, shop, total_dot_py=text.replace("line 3\n", "LINE 3\n"))
    (shop / "total.py").write_text(text.replace("line 18", "elsewhere"))
    before = as_found(shop)
    assert "still fits" in fits(shop, work.commit)
    (shop / "total.py").write_text(text.replace("line 3\n", "LINE 3\n"))
    assert "have this already" in fits(shop, work.commit)
    (shop / "total.py").write_text(text.replace("line 3\n", "other 3\n"))
    assert "changed at these places" in fits(shop, work.commit)
    assert as_found(shop) == before
    with pytest.raises(CannotPrepare):
        fits(shop, git(shop, "rev-parse", "HEAD").strip())
