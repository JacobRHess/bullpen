"""Further conversations on another computer, each in a project folder that the user chose there.

They work like the two desks that every computer has (desks.py): a message starts the program once, and the next one
goes on with the same conversation. ~/.bullpen/far-<computer>.more.json remembers them.
"""

import json
import logging
import re
from collections.abc import Callable
from pathlib import Path

from .desks import ClaudeDesk, Desk, OpenCodeDesk

log = logging.getLogger("bullpen")

MOST = 8
FOLDER = re.compile(r"[A-Za-z0-9_][\w.+-]{0,60}", re.A)


class NoDesk(Exception):
    """No desk was opened or put away, and the text says why."""


class CodexDesk(Desk):
    kind, tool = "codex", "Codex"
    form = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
    gone = "no rollout found"
    how = (
        "Bullpen hands it to Codex on {name}, in a conversation of its own. It can read there, but it can change "
        "nothing, because nobody could answer its questions for permission."
    )

    def command(self) -> str:
        resume = f"resume {self.session} " if self.used else ""
        return f"codex exec --json --sandbox read-only {resume}-"

    def hear(self, event: dict, note, parts: list[str]) -> str | None:
        kind, item = event.get("type"), event.get("item") or {}
        if kind == "thread.started":
            note.result = "sent"
            self._remember(event["thread_id"])
        elif kind == "item.completed" and item.get("type") == "agent_message":
            parts.append(str(item.get("text") or "").strip())
        elif kind == "turn.completed":
            return ""
        elif kind == "turn.failed":
            return str((event.get("error") or {}).get("message") or "It gave no reason.")
        return None


class InFolder:
    """Mixed into a desk. env -C fails if the folder has gone, instead of working somewhere else."""

    where = ""

    def command(self) -> str:
        return f'env -C "$HOME/work/{self.where}" {super().command()}'


class ClaudeInFolder(InFolder, ClaudeDesk):
    pass


class CodexInFolder(InFolder, CodexDesk):
    pass


class OpenCodeInFolder(InFolder, OpenCodeDesk):
    """Its order names no folder, and then OpenCode works in the one that env went to."""


KINDS = {"claude": ClaudeInFolder, "codex": CodexInFolder, "opencode": OpenCodeInFolder}


class MoreDesks:
    def __init__(self, place: str, slug: str, start: Callable, kept: Path):
        self.place, self.slug, self.start, self.kept = place, slug, start, kept
        self.file = kept / f"far-{slug}.more.json"
        self.desks: dict[str, Desk] = {}
        try:
            listed = json.loads(self.file.read_text(encoding="utf-8")) if self.file.exists() else []
            for d in listed:
                self._add(d["kind"], d["folder"], int(d["n"]))
        except (ValueError, KeyError, TypeError) as e:
            raise ValueError(f"{self.file} cannot be read ({type(e).__name__}). Repair it or take it away.") from e

    def _add(self, kind: str, folder: str, n: int) -> Desk:
        if folder and not FOLDER.fullmatch(folder):
            raise ValueError("an odd folder")
        desk = KINDS[kind](self.place, self.start, self.kept / f"far-{self.slug}.{kind}-{n}.json")
        desk.id, desk.n, desk.where = f"{kind}-desk:{n}", n, folder
        same = sum(d.kind == kind and d.where == folder for d in self.desks.values())
        desk.name = f"{desk.tool.removesuffix(' Code')} in {folder or 'work'}{f' ({same + 1})' if same else ''}"
        self.desks[desk.id] = desk
        return desk

    def open(self, kind: str, folder: str) -> Desk:
        if kind not in KINDS:
            raise NoDesk("Bullpen opens Claude Code, Codex and OpenCode there, nothing else.")
        if folder and not FOLDER.fullmatch(folder):
            raise NoDesk("That folder has a name that Bullpen does not hand over.")
        if len(self.desks) >= MOST:
            raise NoDesk(f"Bullpen keeps {MOST} of these on {self.place}. Put one away first.")
        used = [int(f.name.split("-")[-1].split(".")[0]) for f in self.kept.glob(f"far-{self.slug}.*-*.json")]
        desk = self._add(kind, folder, max([0, *used, *(d.n for d in self.desks.values())]) + 1)
        self._keep()
        return desk

    def put_away(self, id: str) -> Desk:
        desk = self.desks.get(id)
        if desk is None:
            raise NoDesk("That one is not here any more.")
        if desk.busy:
            raise NoDesk(f"{desk.name} is answering you. Stop that first, or wait.")
        del self.desks[id]
        self._keep()
        desk.kept.unlink(missing_ok=True)
        return desk

    def _keep(self) -> None:
        listed = [{"kind": d.kind, "folder": d.where, "n": d.n} for d in self.desks.values()]
        self.file.write_text(json.dumps(listed), encoding="utf-8")
