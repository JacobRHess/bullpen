"""What the picture maker and the models on another computer are doing, as steps like those of an agent.

ComfyUI keeps a list of its jobs. Ollama keeps nothing, so its steps are what Bullpen saw while it looked: how much a
model has read and written, and never the words. They are kept in a file each, which read_far() of brain.py shows.
"""

import hashlib
import json
import statistics
import time
from pathlib import Path

from bullpen.comfy import finished, words_of

MOST_RUNS = 30
MOST_JOBS = 12
MAX_TEXT = 6000
LAST = 5
LIVE = "live-"


def file_for(folder: Path, id: str) -> Path:
    """The id has a name from the other computer in it, so it never becomes part of a path."""
    return folder / "progress" / f"{hashlib.sha256(id.encode()).hexdigest()[:24]}.json"


def write(folder: Path, id: str, steps: list[dict]) -> None:
    if read(folder, id)["steps"] == steps:
        return
    file = file_for(folder, id)
    file.parent.mkdir(parents=True, exist_ok=True)
    new = file.with_suffix(".new")
    new.write_text(json.dumps(steps), encoding="utf-8")
    new.replace(file)


def read(folder: Path, id: str) -> dict:
    file = file_for(folder, id)
    return {"steps": json.loads(file.read_text(encoding="utf-8")) if file.exists() else [], "context": None}


def whole(value) -> int:
    if type(value) is not int or not 0 <= value < 1 << 53:
        raise ValueError("an odd number")
    return value


def lasted(seconds: float) -> str:
    seconds = max(1, round(seconds))
    return f"{seconds} seconds" if seconds < 100 else f"{round(seconds / 60)} minutes"


def how_far(bar) -> str:
    """bar is [step, of], or None if nothing is known."""
    if bar is None:
        return ""
    step, of = map(whole, bar)
    if not step <= of:
        raise ValueError("an odd number of steps")
    return f", step {step} of {of}"


def picture_steps(jobs: dict, bar=None, waiting: int = 0, held: bool = False) -> list[dict]:
    """held is whether the running job has yet to get the graphics chip."""
    steps = []
    for job in jobs["done"][:MOST_JOBS]:
        events = {str(name): {"timestamp": whole(at)} for name, at in job["events"]}
        if job["error"]:
            events["execution_error"] = events.get("execution_error", {}) | {
                "exception_message": str(job["error"])[:500]
            }
        steps.append(finished(str(job["id"])[:64], events, _words(job), whole(job["pictures"])))
    steps.sort(key=lambda s: s["at"] or 0)
    times = [(s["ended"] - s["at"]) / 1000 for s in steps if s["at"] and s["ended"] and "outcome" not in s]
    # A job whose parts were all there already takes no time and says nothing about the next one.
    times = [t for t in times if t >= 1][-LAST:]
    usual = f", usually takes about {lasted(statistics.median(times))}" if times else ""
    ended = max((s["ended"] for s in steps if s["ended"]), default=0)
    for job in jobs["running"][:1]:
        steps.append(
            {
                "id": str(job["id"])[:64],
                "kind": "made",
                "title": "Waiting for the graphics chip, a model has it"
                if held
                else f"Making a picture{how_far(bar)}{usual}",
                # It is only told when the job was queued, and one is made after the other.
                "at": job["at"] and max(whole(job["at"]), ended),
                "running": True,
                "text": _words(job),
                "pictures": [],
            }
        )
    if waiting:
        text = f"{waiting} more {'job waits' if waiting == 1 else 'jobs wait'} for a turn"
        steps.append({"id": "waiting", "kind": "note", "at": None, "text": text})
    return steps


def _words(job: dict) -> str:
    return words_of([str(w) for w in job["words"]])[:MAX_TEXT]


def at_speed(speed: float) -> str:
    return f", about {speed:.0f} a second" if speed >= 1 else ""


class Chat:
    """What an OpenCode chat does between two entries of its transcript, which gets a passage only once it is whole."""

    def __init__(self):
        self.stage, self.since = "", 0

    def look(self, writing: str | None, now: tuple | None, loading: bool, held: bool) -> tuple[str | None, list[dict]]:
        """What it is at, and that as a step. writing is the kind of passage that is begun and not yet whole, and now
        is what the model is at if it is surely for this chat."""
        stage, more = {"text": "Writing its answer", "reasoning": "Thinking"}.get(writing), ""
        if loading:
            stage = "Loading the model"
        elif now and now[1]:
            stage, more = stage or "Writing", f", {now[1]:,} tokens so far{at_speed(now[2])}"
        elif now:
            stage, more = "Reading what it was asked", f", {now[0]:,} tokens so far" if now[0] else ""
        elif held:
            stage = "Waiting for the graphics chip, ComfyUI has it"
        if stage != self.stage:
            self.stage, self.since = stage, int(time.time() * 1000)
        # That it thinks is shown anyway.
        if not stage or (stage == "Thinking" and not more):
            return stage, []
        step = {"id": f"{LIVE}{self.since}", "kind": "did", "tool": "Ollama", "at": self.since, "ended": None}
        step |= {"title": stage + more, "text": "", "result": None, "result_lines": 0}
        return stage, [step | {"running": True, "failed": False, "outcome": None}]


class Runs:
    """The answers that one model has written since Bullpen has been looking."""

    def __init__(self):
        self.steps: list[dict] = []
        self.task: int | None = None
        self.since = self.wrote = 0
        # What it is at right now: how much it has read and written, and how fast it writes.
        self.now: tuple[int, int, float] | None = None

    def look(self, slot: dict | None, whose: str) -> list[dict] | None:
        """The steps, if this look changed them. slot is None while it writes nothing."""
        now = int(time.time() * 1000)
        if slot is None or slot["task"] != self.task:
            ended = self._end(now)
            self.task = self.now = None
            if slot is None:
                return self.steps if ended else None
        read, kept, wrote = (whole(slot[k]) for k in ("prompt", "kept", "wrote"))
        if self.task is None:
            self.task, self.since, self.wrote = whole(slot["task"]), now, wrote
            self.steps.append(
                {"id": f"run{self.task}-{now}", "kind": "did", "tool": "Ollama", "at": now, "ended": None}
            )
            del self.steps[:-MOST_RUNS]
        gone = (now - self.since) / 1000
        speed = (wrote - self.wrote) / gone if gone >= 2 else 0
        self.now = (read, wrote, speed)
        parts = [f"Has written {wrote:,} tokens{at_speed(speed)}"]
        parts += [f"Read {read:,} tokens" + (f", {kept:,} of them known from before" if kept else "")] if read else []
        self.steps[-1] |= {
            "title": f"{'Writing' if wrote else 'Reading what it was asked'}{whose}",
            "text": "\n".join(parts),
            "result": None,
            "result_lines": 0,
            "running": True,
            "failed": False,
            "outcome": "still going",
        }
        return self.steps

    def _end(self, now: int) -> bool:
        if not self.steps or not self.steps[-1]["running"]:
            return False
        last = self.steps[-1]
        title = last["title"].replace("Writing", "Wrote", 1).replace("Reading", "Read", 1)
        last |= {"running": False, "ended": now, "outcome": None, "title": title}
        return True
