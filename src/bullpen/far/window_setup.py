"""Lets Bullpen write into the Claude windows of another computer, or takes that away again.

uv run python -m bullpen.far.window_setup install --on evo          what it would change there
uv run python -m bullpen.far.window_setup install --on evo --yes    changes it
uv run python -m bullpen.far.window_setup uninstall --on evo --yes  puts it back as it was
"""

import argparse
import sys
from pathlib import Path

from bullpen.mail.setup import there

from .computers import CannotLook, computers

FOLDER = Path(__file__).parent


def order(act: str, really: bool) -> dict:
    return {"act": act, "really": really, "program": (FOLDER / "_window.py").read_text(encoding="ascii")}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Writing into the Claude windows of another computer")
    parser.add_argument("act", choices=("install", "uninstall"))
    parser.add_argument("--on", metavar="COMPUTER", required=True, help="a computer of ~/.bullpen/computers.json")
    parser.add_argument("--yes", action="store_true", help="change it. Without this it only says what it would do")
    parser.add_argument("--home", type=Path, default=Path.home(), help="another home folder on this PC, to try it out")
    args = parser.parse_args(argv)
    found = next((c for c in computers(args.home) if args.on.lower() in (c.slug, c.name.lower())), None)
    if found is None:
        print(f"~/.bullpen/computers.json has no computer called {args.on}.", file=sys.stderr)
        return 1
    try:
        return there(found, order(args.act, args.yes), FOLDER / "_window_setup.py")
    except CannotLook as e:
        print(e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
