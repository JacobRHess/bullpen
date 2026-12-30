"""What the user typed to somebody and did not send yet, so that it is still there after Bullpen starts again.

Drafts(file)
  all()                  {conversation: {text, note}}. note says why it is there, if Bullpen put it there
  write(id, text)        what stands in the box of this one now. Empty takes it away
  going(id, key, text, sure)  a message that is on its way or waits. It becomes a draft if Bullpen ends before it went.
                         sure is whether it certainly has not arrived yet
  gone(id, key)          it went, or the user knows what came of it
Nothing in here is ever sent by itself. The file is only readable text of the user's own, in ~/.bullpen.
"""

import json
import logging
import os
import threading
import time
from pathlib import Path

from bullpen.one_desk import conversation

log = logging.getLogger("bullpen")

MOST, MOST_TEXT = 60, 20_000
KEPT_MS = 14 * 24 * 3600 * 1000
NOT_SENT = "Bullpen was closed before this was sent. Nothing of it went out. Send it again if you still want it."
UNSURE = "Bullpen was closed while this was being sent, so it may have arrived. Look above before you send it again."


class Drafts:
    def __init__(self, file: Path):
        self.file = file
        self._guard = threading.Lock()
        self._kept: dict[str, dict] = {}
        self._going: dict[str, dict[str, list]] = {}
        try:
            found = json.loads(file.read_text(encoding="utf-8"))
            oldest = time.time() * 1000 - KEPT_MS
            self._kept = {
                str(k): {"text": str(d["text"]), "note": str(d["note"]), "at": int(d["at"])}
                for k, d in found["drafts"].items()
                if int(d["at"]) > oldest
            }
            for id, messages in found["going"].items():
                for text, sure in messages.values():
                    self._put_back(id, str(text), bool(sure))
        except FileNotFoundError:
            return
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            log.warning("%s cannot be read (%s), so the drafts begin anew", file, type(e).__name__)
            return
        if found["going"]:
            self._save()

    def all(self) -> dict[str, dict]:
        with self._guard:
            return {id: {"text": d["text"], "note": d["note"]} for id, d in self._kept.items()}

    def write(self, id: str, text: str) -> None:
        id = conversation(id)
        with self._guard:
            if not text.strip():
                if self._kept.pop(id, None) is None:
                    return
            else:
                note = self._kept.pop(id, {}).get("note", "")
                self._kept[id] = {"text": text[:MOST_TEXT], "note": note, "at": int(time.time() * 1000)}
                for old in list(self._kept)[:-MOST]:
                    del self._kept[old]
            self._save()

    def going(self, id: str, key: str, text: str, sure: bool) -> None:
        id = conversation(id)
        with self._guard:
            if self._going.get(id, {}).get(key) == [text, sure]:
                return
            self._going.setdefault(id, {})[key] = [text, sure]
            self._save()

    def gone(self, id: str, key: str) -> None:
        id = conversation(id)
        with self._guard:
            if self._going.get(id, {}).pop(key, None) is None:
                return
            if not self._going[id]:
                del self._going[id]
            self._save()

    def _put_back(self, id: str, text: str, sure: bool) -> None:
        had = self._kept.get(id, {}).get("text", "")
        both = "\n".join(filter(None, [text, had if had.strip() != text.strip() else ""]))
        self._kept[id] = {"text": both, "note": NOT_SENT if sure else UNSURE, "at": int(time.time() * 1000)}

    def _save(self) -> None:
        part = self.file.with_suffix(".part")
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            part.write_text(json.dumps({"drafts": self._kept, "going": self._going}), encoding="utf-8")
            os.replace(part, self.file)
        except OSError:
            log.exception("The drafts could not be saved")
