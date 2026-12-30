"""What ComfyUI is making and has made lately, read from its own local web address."""

import json
import re
from pathlib import PurePath
from urllib.parse import quote, urlencode

from .collect import ask_local
from .crew.pictures import words_node

SHOWN = 12
TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif"}


def _get(port: int, path: str) -> bytes:
    return ask_local(f"http://127.0.0.1:{port}{path}", timeout=5)


def words_of(texts: list[str]) -> str:
    return "\n\n".join(dict.fromkeys(t.strip() for t in texts if t.strip()))


def _words(workflow: dict) -> str:
    inputs = (i for node in workflow.values() for i in node.get("inputs", {}).items())
    return words_of([v for k, v in inputs if k in ("text", "prompt", "text_g", "text_l") and isinstance(v, str)])


def _pictures(job: dict) -> list[dict]:
    files = [f for out in job["outputs"].values() for f in out.get("images", [])]
    return [f for f in files if PurePath(f["filename"]).suffix.lower() in TYPES]


def finished(id: str, events: dict[str, dict], words: str, count: int) -> dict:
    """The step for a job that has ended, however it did."""
    stopped, broke = "execution_interrupted" in events, events.get("execution_error")
    last = list(events.values())[-1] if events else {}
    return (
        {
            "id": id,
            "kind": "made",
            "title": "Made a picture" if count == 1 else f"Made {count} pictures" if count else "Ran a job",
            "at": events.get("execution_start", {}).get("timestamp"),
            "ended": last.get("timestamp"),
            "text": words,
            "pictures": [],
        }
        | ({"outcome": "stopped"} if stopped else {})
        | ({"failed": True, "outcome": "failed", "result": broke.get("exception_message", "")} if broke else {})
    )


def comfy_steps(port: int) -> dict:
    steps = []
    for id, job in json.loads(_get(port, f"/history?max_items={SHOWN}")).items():
        count, workflow = len(_pictures(job)), job["prompt"][2]
        steps.append(
            finished(id, dict(job["status"]["messages"]), _words(workflow), count)
            | {
                "usable": bool(count) and words_node(workflow) is not None,
                "pictures": [
                    f"api/picture?{urlencode({'id': f'comfyui:{port}', 'job': id, 'n': n})}" for n in range(count)
                ],
            }
        )
    steps.sort(key=lambda s: s["at"] or 0)
    for entry in json.loads(_get(port, "/queue"))["queue_running"]:
        steps.append(
            {
                "id": entry[1],
                "kind": "made",
                "title": "Making a picture",
                "at": entry[3].get("create_time"),
                "running": True,
                "text": _words(entry[2]),
                "pictures": [],
            }
        )
    return {"steps": steps, "context": None, "link": {"name": "Open ComfyUI", "url": f"http://127.0.0.1:{port}/"}}


def comfy_picture(port: int, job: str, n: int, small: bool) -> tuple[str, bytes] | None:
    """Only pictures from ComfyUI's own list of finished jobs. The browser never names a file."""
    if not re.fullmatch(r"[\w-]{1,64}", job):
        return None
    found = json.loads(_get(port, f"/history/{quote(job)}")).get(job)
    pictures = _pictures(found) if found else []
    if not 0 <= n < len(pictures):
        return None
    f = pictures[n]
    where = {"filename": f["filename"], "subfolder": f.get("subfolder", ""), "type": f.get("type", "output")}
    body = _get(port, f"/view?{urlencode(where | ({'preview': 'webp;80'} if small else {}))}")
    return "image/webp" if small else TYPES[PurePath(f["filename"]).suffix.lower()], body
