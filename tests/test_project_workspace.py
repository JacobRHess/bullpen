"""The folders of a team, with real git in temporary folders."""

import hashlib
import subprocess

import pytest

from bullpen.project import workspace as w


def git(folder, *args):
    who = ["-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
    done = subprocess.run(["git", *who, "-C", str(folder), *args], capture_output=True, text=True, check=True)
    return done.stdout.strip()


def repo(folder, commit=True):
    folder.mkdir(parents=True)
    git(folder, "init", "-q", "-b", "main")
    if commit:
        (folder / "a.txt").write_text("a")
        git(folder, "add", ".")
        git(folder, "commit", "-qm", "First")
    return folder


def picture(folder):
    return {
        str(f.relative_to(folder)): hashlib.sha256(f.read_bytes()).hexdigest()
        for f in folder.rglob("*")
        if f.is_file() and not (".git" in f.parts and {"worktrees", "refs", "logs", "info"} & set(f.parts))
    }


def test_a_new_project_can_be_split_at_once(tmp_path):
    space = w.open_new(tmp_path, "harbor")
    assert space.mode == "new" and git(space.folder, "log", "--format=%s") == "Start"
    page, tests = w.tree(space, "page", False), w.tree(space, "tests", True)
    assert page == w.Tree(tmp_path / "harbor-wt-page", "team/page") and tests == w.Tree(space.folder, "main")
    assert git(page.folder, "branch", "--show-current") == "team/page"


def test_a_name_that_exists_is_never_written_into(tmp_path):
    (tmp_path / "harbor").mkdir()
    (tmp_path / "harbor-2").write_text("mine")
    assert w.open_new(tmp_path, "harbor").folder.name == "harbor-3"
    with pytest.raises(w.CannotPrepare, match="already there"):
        w.open_new(tmp_path, "harbor", typed=True)
    assert list((tmp_path / "harbor").iterdir()) == [] and (tmp_path / "harbor-2").read_text() == "mine"


def test_a_dirty_checkout_stays_byte_for_byte_the_same(tmp_path):
    folder = repo(tmp_path / "shop")
    (folder / "a.txt").write_text("changed")
    (folder / "new.txt").write_text("new")
    git(folder, "mv", "a.txt", "b.txt")
    before = picture(folder)
    space = w.open_existing(folder)
    tree = w.tree(space, "page", True)
    assert space.mode == "branches" and space.dirty == 2
    assert picture(folder) == before and git(folder, "branch", "--show-current") == "main"
    assert (tree.folder / "a.txt").read_text() == "a" and not (tree.folder / "new.txt").exists()


def test_a_repo_without_a_commit_a_plain_folder_and_a_folder_inside_a_repo_are_shared(tmp_path):
    empty, outer = repo(tmp_path / "empty", commit=False), repo(tmp_path / "outer")
    (outer / "inner").mkdir()
    (tmp_path / "plain").mkdir()
    for folder in (empty, outer / "inner", tmp_path / "plain"):
        space = w.open_existing(folder)
        assert space.mode == "shared" and w.tree(space, "page", False) == w.Tree(folder, None)
    assert not (tmp_path / "plain/.git").exists()


def test_taken_folders_and_branches_get_another_number(tmp_path):
    folder = repo(tmp_path / "shop")
    (tmp_path / "shop-wt-page").mkdir()
    git(folder, "branch", "team/page-2")
    space = w.open_existing(folder)
    assert w.tree(space, "page", False) == w.Tree(tmp_path / "shop-wt-page-3", "team/page-3")


def test_a_branch_called_team_is_in_the_way(tmp_path):
    folder = repo(tmp_path / "shop")
    git(folder, "branch", "team")
    assert w.tree(w.open_existing(folder), "page", False).branch == "team-page"


def test_hooks_of_the_repo_do_not_run(tmp_path):
    folder = repo(tmp_path / "shop")
    ran = tmp_path / "ran"
    hook = folder / ".git/hooks/post-checkout"
    hook.write_text(f"#!/bin/sh\ntouch '{ran.as_posix()}'\n")
    w.tree(w.open_existing(folder), "page", False)
    assert not ran.exists()
    git(folder, "worktree", "add", "-q", str(tmp_path / "check"))
    assert ran.exists(), "or this test proves nothing"


def test_the_brief_never_replaces_a_file_of_somebody_else(tmp_path):
    folder = repo(tmp_path / "shop")
    assert w.brief_name(w.open_existing(folder), "ab") == "TEAM.md"
    (folder / "TEAM.md").write_text("mine")
    git(folder, "add", "TEAM.md")
    git(folder, "commit", "-qm", "Team")
    (folder / "TEAM.md").unlink()
    assert w.brief_name(w.open_existing(folder), "ab") == "TEAM-ab.md", "it comes back in every worktree"
    (folder / "TEAM.md").write_text("mine")
    with pytest.raises(w.CannotPrepare):
        w.write_brief(folder, "TEAM.md", "ours")
    assert (folder / "TEAM.md").read_text() == "mine"


def test_the_brief_is_rewritten_only_while_nobody_changed_it(tmp_path):
    name, sha = w.write_brief(tmp_path, "TEAM.md", "one")
    name, sha = w.write_brief(tmp_path, name, "two", sha, "TEAM-x.md")
    assert name == "TEAM.md" and (tmp_path / name).read_text() == "two"
    (tmp_path / name).write_text("an agent was here")
    assert w.write_brief(tmp_path, name, "three", sha, "TEAM-x.md")[0] == "TEAM-x.md"
    assert (tmp_path / name).read_text() == "an agent was here" and (tmp_path / "TEAM-x.md").read_text() == "three"


def test_the_brief_stays_out_of_commits_also_in_the_worktrees(tmp_path):
    folder = repo(tmp_path / "shop")
    exclude = folder / ".git/info/exclude"
    exclude.write_bytes(b"secret.txt")
    tree = w.tree(w.open_existing(folder), "page", False)
    for _ in range(2):
        w.keep_out_of_commits(folder, "TEAM.md")
    assert exclude.read_bytes() == b"secret.txt\n/TEAM.md\n"
    w.write_brief(tree.folder, "TEAM.md", "x")
    assert git(tree.folder, "status", "--porcelain") == ""


def test_the_last_commit_of_each_branch(tmp_path):
    space = w.open_new(tmp_path, "harbor")
    page = w.tree(space, "page", False)
    git(page.folder, "commit", "--allow-empty", "-qm", "Part done: page")
    assert w.tips(space.folder, ["main", "team/page", "team/gone"]) == {
        "main": (space.base, "Start"),
        "team/page": (git(page.folder, "rev-parse", "HEAD").strip(), "Part done: page"),
    }


def test_git_variables_of_bullpen_do_not_leak(tmp_path, monkeypatch):
    other = repo(tmp_path / "other")
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))
    space = w.open_new(tmp_path, "harbor")
    monkeypatch.delenv("GIT_DIR")
    assert git(other, "log", "--format=%s") == "First" and (space.folder / ".git").is_dir()


def test_without_git_a_team_cannot_start(tmp_path, monkeypatch):
    monkeypatch.setattr(w.shutil, "which", lambda name: None)
    with pytest.raises(w.CannotPrepare, match="not installed.*still there"):
        w.open_new(tmp_path, "harbor")
