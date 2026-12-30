import json
import threading

import pytest

from bullpen import files


def test_a_file_that_is_replaced_all_the_time_is_read_whole(tmp_path):
    file, over = tmp_path / "7.json", threading.Event()
    file.write_text('{"n": 0}')

    def owner():
        n = 0
        while not over.is_set():
            n += 1
            (tmp_path / "new").write_text(json.dumps({"n": n}))
            try:
                (tmp_path / "new").replace(file)
            except PermissionError:  # it was being read
                continue

    thread = threading.Thread(target=owner)
    thread.start()
    try:
        seen = [files.read_changing_json(file)["n"] for _ in range(1500)]
    finally:
        over.set()
        thread.join()
    assert seen == sorted(seen) and seen[-1] > 0


def test_a_file_that_stays_locked_is_told(tmp_path, monkeypatch):
    tried = []
    monkeypatch.setattr(files, "read_json", lambda p: tried.append(p) or (_ for _ in ()).throw(PermissionError("held")))
    with pytest.raises(PermissionError):
        files.read_changing_json(tmp_path / "x", tries=3)
    assert len(tried) == 3
