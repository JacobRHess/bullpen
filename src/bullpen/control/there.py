"""The AI programs of another computer, seen and changed over SSH. See _hands.py for what runs at its other end."""

import json
import subprocess
import threading
from pathlib import Path

from bullpen.far import _helper
from bullpen.far.computers import Computer
from bullpen.far.desks import MOST_LINE, CannotStart
from bullpen.manager.manager import stop

from . import _hands as hands

TAIL = '\n\nif __name__ == "__main__":\n    main()\n'
HEAD = "\nfrom bullpen.far import _helper as helper\n"
LOOK_SECONDS, ACT_SECONDS = 25, hands.MODEL_SECONDS + 60


def program() -> str:
    """The text of both files as one. It fails loudly if one of them no longer has the shape that this needs."""
    look, act = (Path(m.__file__).read_text(encoding="ascii") for m in (_helper, hands))
    if not look.endswith(TAIL) or act.count(HEAD) != 1:
        raise ValueError("_helper.py or _hands.py no longer ends and begins as expected")
    known = "import types\n\nhelper = types.SimpleNamespace(**globals())\n"
    return look.removesuffix(TAIL) + "\n\n" + known + act.replace(HEAD, "\n")


class There:
    """One line stays open for looking. Each act has one of its own, because loading a model can take minutes."""

    ram_too = True

    def __init__(self, computer: Computer):
        self.computer, self.slug, self.name = computer, computer.slug, computer.name
        self._line: subprocess.Popen | None = None
        self._guard = threading.Lock()

    def _open(self) -> subprocess.Popen:
        code = program()
        line = self.computer.start(f"exec python3 -I -u -c 'import sys;exec(sys.stdin.read({len(code)}))'")
        line.stdin.write(code.encode())
        return line

    @staticmethod
    def _ask(line: subprocess.Popen, order: dict, seconds: float) -> dict:
        late = threading.Timer(seconds, stop, [line])
        late.start()
        try:
            line.stdin.write(json.dumps(order).encode() + b"\n")
            line.stdin.flush()
            answer = line.stdout.readline(MOST_LINE)
        finally:
            late.cancel()
        if not answer.endswith(b"\n"):
            raise OSError("The connection ended before an answer came.")
        return json.loads(answer)

    def look(self) -> dict:
        with self._guard:
            try:
                self._line = self._line or self._open()
                return self._ask(self._line, {"do": "look"}, LOOK_SECONDS)
            except (OSError, ValueError, CannotStart) as e:
                self._hang_up()
                raise CannotStart(f"{self.name} does not answer. {'' if isinstance(e, ValueError) else e}") from e

    def act(self, order: dict) -> dict:
        try:
            line = self._open()
        except (OSError, CannotStart) as e:
            return {"state": "failed", "why": f"{self.name} could not be reached, so nothing was done. {e}"}
        try:
            return self._ask(line, order, ACT_SECONDS)
        except (OSError, ValueError):
            return {"state": "unsure", "why": "The connection ended before the result was known."}
        finally:
            stop(line)

    def _hang_up(self) -> None:
        line, self._line = self._line, None
        if line:
            stop(line)

    def rest(self) -> None:
        """Nobody looks any more."""
        with self._guard:
            self._hang_up()

    def close(self) -> None:
        self._hang_up()
