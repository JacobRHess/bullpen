import sys
from pathlib import Path

import pytest

from bullpen.answer import who


@pytest.fixture(autouse=True)
def tests_count_as_a_browser(monkeypatch):
    """The page trades its key in a browser, the tests do it in Python. The connection is still looked up."""
    monkeypatch.setattr(who, "BROWSERS", who.BROWSERS | {who._stem(Path(p).name) for p in (sys.executable, "python")})
