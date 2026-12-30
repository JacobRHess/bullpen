import json

from bullpen import board
from bullpen.board import Board, projects_in


def write(path, inputs):
    path.parent.mkdir(parents=True, exist_ok=True)
    blocks = [{"type": "tool_use", "id": "1", "name": "Bash", "input": {"command": c}} for c in inputs]
    path.write_text("".join(json.dumps({"type": "assistant", "message": {"content": [b]}}) + "\n" for b in blocks))
    return path


def everything(*_):
    return True


def test_finds_projects_in_both_path_styles_and_folds_worktrees(tmp_path):
    f = write(
        tmp_path / "a.jsonl",
        ["cat D:\\dev\\projects\\Shop\\a.py", "ls /d/dev/projects/shop-wt-login/src", "ls /d/dev/"],
    )
    assert projects_in(f, everything) == {"shop": 2}
    assert projects_in(f, lambda *_: False) == {}


def staff(tmp_path):
    files = {
        "claude:a:1": write(tmp_path / "a.jsonl", ["ls /d/dev/tools/shop/x"]),
        "claude-sub:k": write(tmp_path / "k.jsonl", ["echo hi"]),
        "claude:b:2": write(tmp_path / "b.jsonl", ["echo hi"]),
    }
    workers = [
        {"id": "claude-sub:k", "name": "Kid", "state": "working", "parent": "claude:a:1"},
        {"id": "claude:a:1", "name": "A", "state": "idle"},
        {"id": "claude:b:2", "name": "Plan a trip", "state": "idle"},
        {"id": "ollama", "name": "Ollama", "state": "idle"},
    ]
    return workers, files


def test_topics_group_agents_and_never_guess_a_project(tmp_path):
    (shop, trip), fault = Board(everything).topics(*staff(tmp_path))
    assert (shop["name"], shop["project"], shop["active"], len(shop["workers"])) == ("shop", True, 1, 2)
    assert (trip["name"], trip["project"], trip["active"]) == ("Plan a trip", False, 0)
    assert fault is None


def test_bookkeeping_lines_do_not_hide_the_work(tmp_path):
    f = write(tmp_path / "a.jsonl", ["ls /d/dev/tools/shop/x"])
    with f.open("a") as out:
        out.write('{"type": "mode"}\n' * 1000)
    assert projects_in(f, everything) == {"shop": 1}


def test_corrupt_transcript_is_reported_and_leaves_the_rest_of_the_board(tmp_path):
    workers, files = staff(tmp_path)
    files["claude:b:2"].write_bytes(b"{}\nnot json\n{}\n")
    (shop, trip), fault = Board(everything).topics(workers, files)
    assert (shop["name"], trip["name"]) == ("shop", "Plan a trip")
    assert "b.jsonl" in fault


def test_someone_last_seen_a_while_ago_is_not_counted_as_active(tmp_path):
    workers, files = staff(tmp_path)
    workers[0]["stale"] = 5
    shop = Board(everything).topics(workers, files)[0][0]
    assert (shop["active"], len(shop["workers"])) == (0, 2)


def test_a_changing_transcript_is_counted_again_only_after_a_while(tmp_path, monkeypatch):
    now, (workers, files), b = [100.0], staff(tmp_path), Board(everything)
    monkeypatch.setattr(board.time, "monotonic", lambda: now[0])

    def names():
        return {t["name"] for t in b.topics(workers, files)[0]}

    assert names() == {"shop", "Plan a trip"}
    write(files["claude:b:2"], ["ls /d/dev/projects/garden/x"])
    assert names() == {"shop", "Plan a trip"}
    now[0] += board.RECOUNT_SECONDS + 1
    assert names() == {"shop", "garden"}


def test_the_folder_itself_counts_without_a_slash_behind_it(tmp_path):
    f = write(
        tmp_path / "a.jsonl",
        [
            "cd D:\\dev\\tools\\shop",
            'cd "/d/dev/tools/shop" && ls',
            "cd /d/dev/tools/shop; ls\necho",
            "Look into D:/dev/tools/shop.",
            "cd /d/dev/tools/shop\nls",
        ],
    )
    assert projects_in(f, everything) == {"shop": 5}
    f = write(tmp_path / "b.jsonl", ["cat /d/dev/tools/shop.py", "ls /d/dev/tools/shop*"])
    assert projects_in(f, lambda drive, kind, name: name == "shop") == {}


def test_a_subagent_listed_before_its_boss_still_joins_the_project(tmp_path):
    workers, files = staff(tmp_path)
    grandchild = {"id": "claude-sub:g", "name": "Grandkid", "state": "working", "parent": "claude-sub:k"}
    files["claude-sub:g"] = write(tmp_path / "g.jsonl", ["echo hi"])
    topics, _ = Board(everything).topics([grandchild, *workers], files)
    assert [(t["name"], len(t["workers"])) for t in topics] == [("shop", 3), ("Plan a trip", 1)]


def test_two_that_name_each_other_as_boss_do_not_hang_the_board(tmp_path):
    a, b = ({"id": f"claude-sub:{x}", "name": x, "state": "idle", "parent": f"claude-sub:{y}"} for x, y in ("ab", "ba"))
    assert len(Board(everything).topics([a, b], {})[0]) == 1
