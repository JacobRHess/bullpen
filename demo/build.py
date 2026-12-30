"""Build demo/site: the real office page, run by made-up staff instead of the local server."""

import shutil
import sys
from pathlib import Path

HERE = Path(__file__).parent
STATIC = HERE.parent / "src/bullpen/static"
SITE = HERE / "site"
COPIED = {".html", ".css", ".js", ".ttf", ".txt"}

ABOUT = (
    "A pixel-art office seen from above, where every AI agent is a character at its own desk. "
    "Each tool has a department, a blackboard lists the projects, and subagents are a swarm of small creatures "
    "that burst out of a nest. Agents type when working, raise a hand when they need you and sleep at the desk "
    "after a long idle. Click one to read what it was told, thought and ran, or pick it up and throw it. "
    "This demo has made-up staff."
)
EDITS = {
    "index.html": [
        ("<title>Bullpen</title>\n", f'<title>Bullpen</title>\n<meta name="claude:search" content="{ABOUT}">\n'),
        (
            '  <div id="foot"',
            '  <p id="demo">Demo with made-up staff. The real one runs on your PC.</p>\n  <div id="foot"',
        ),
        (
            '<script type="module"',
            '<script src="./staff.js"></script>\n<script src="./desk.js"></script>\n<script type="module"',
        ),
    ],
    "answer.js": [("if (!key) return sessionStorage.getItem(KEPT);", "if (!key) return 'demo';")],
    "memorizer.js": [
        (
            "const OLDER = 'Everything is in the Bullpen Memories folder in your user folder. "
            "This list starts afresh with Bullpen.';",
            "const OLDER = 'The real one saves a transcript, the original session and a handoff in a folder.';",
        ),
    ],
    "post.js": [("let token = null;", "let token = 'demo';")],
    "finds.js": [
        (
            "const KEPT = 'The last 50. All are kept in your user folder, in Bullpen Memories, Chudling reports.';",
            "const KEPT = 'These are made up. The real ones are kept in a folder on your PC.';",
        ),
    ],
    "style.css": [
        ("#problem {", "#demo { padding: 8px 12px 9px; background: #1f2d4a; color: #b4d6e8; }\n#problem {"),
    ],
}


def build(site: Path = SITE) -> None:
    if site.exists():
        shutil.rmtree(site)
    site.mkdir(parents=True)
    for source in [*STATIC.iterdir(), HERE / "staff.js", HERE / "desk.js"]:
        if source.suffix not in COPIED:
            raise SystemExit(f"{source.name}: do not know whether this belongs in the demo")
        shutil.copyfile(source, site / source.name)
    for name, edits in EDITS.items():
        text = (site / name).read_text(encoding="utf-8")
        for old, new in edits:
            if text.count(old) != 1:
                raise SystemExit(f"{name}: expected exactly one {old!r}, found {text.count(old)}")
            text = text.replace(old, new)
        (site / name).write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    build()
    print(f"Built {SITE}", file=sys.stderr)
