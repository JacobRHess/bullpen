"""Gives the AI tools on this computer or another one the mail tools, or takes them away again.

uv run python -m bullpen.mail.setup install              what it would change on this PC
uv run python -m bullpen.mail.setup install --yes        changes it
uv run python -m bullpen.mail.setup install --on evo     the same on another computer of ~/.bullpen/computers.json
uv run python -m bullpen.mail.setup install --allow      also lets Claude Code use the three tools unasked
uv run python -m bullpen.mail.setup uninstall --yes      takes it all out again. The mail stays
"""

import argparse
import json
import sys
import threading
from pathlib import Path

from bullpen.far.computers import CannotLook, Computer, computers
from bullpen.manager.manager import stop

from . import _setup
from .office import HERE

SOURCE = Path(__file__).parent.parent
PARTS = ("__init__.py", "redact.py", "mail/__init__.py", "mail/talks.py", "mail/store.py", "mail/agents.py")
MAIN = f"""{_setup.MARK}
from bullpen.mail.server import main

main()
"""
FAR_SECONDS = 300


def order(act: str, computer: str, really: bool, allow: bool = False) -> dict:
    files = {
        f"bullpen/{p}": (SOURCE / p).read_text(encoding="utf-8") for p in (*PARTS, "mail/server.py", "mail/carry.py")
    }
    what = {"act": act, "computer": computer, "really": really, "allow": allow}
    return what | {"files": files | {"__main__.py": MAIN}}


def there(computer: Computer, wanted: dict, script: str | Path = _setup.__file__) -> int:
    """Runs a script such as _setup.py at the other end. What it says is printed here."""
    code = Path(script).read_text(encoding="ascii")
    begin = f"__name__='__main__';exec(sys.stdin.read({len(code)}))"
    link = computer.start(f'python3 -I -u -c "import sys;{begin}"')
    late = threading.Timer(FAR_SECONDS, stop, [link])
    late.start()
    try:
        out, wrong = link.communicate((code + json.dumps(wanted) + "\n").encode())
    finally:
        late.cancel()
    print((out + wrong).decode("utf-8", "replace").strip())
    return link.returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="The mail tools for Claude Code, Codex and OpenCode")
    parser.add_argument("act", choices=("install", "uninstall"))
    parser.add_argument("--on", metavar="COMPUTER", help="another computer of ~/.bullpen/computers.json")
    parser.add_argument("--yes", action="store_true", help="change it. Without this it only says what it would do")
    parser.add_argument(
        "--allow", action="store_true", help="also let Claude Code use the three mail tools without asking you"
    )
    parser.add_argument("--home", type=Path, default=Path.home(), help="another home folder, to try it out")
    args = parser.parse_args(argv)
    try:
        if not args.on:
            _setup.run(order(args.act, HERE, args.yes, args.allow), args.home)
            return 0
        found = next((c for c in computers(args.home) if args.on.lower() in (c.slug, c.name.lower())), None)
        if found is None:
            print(f"~/.bullpen/computers.json has no computer called {args.on}.", file=sys.stderr)
            return 1
        return there(found, order(args.act, found.slug, args.yes, args.allow))
    except (_setup.Stop, CannotLook) as e:
        print(e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
