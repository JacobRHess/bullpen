"""Ending what an agent does right now, as its own program lets the user do it. The conversation stays.

Stopper(broadcast, reach, crew)
  offer(worker, lead)   what a press does, in words, or empty if there is nothing to stop or no safe way
  stop(id)              does it and says what was seen. Raises CannotReach, with a message for the user
Only a press of the user on the button of the open chat may call stop. It answers no permission prompt.
"""

from bullpen.answer.console import ConsoleError
from bullpen.answer.service import NotConfirmed, Unavailable, _explain
from bullpen.manager.broadcast import Broadcast
from bullpen.one_desk import door

from .pictures import NoPicture
from .reach import GONE, CannotReach, Reach, _model, _port, _session, _source

NOTHING = "It is not at work now, so there was nothing to stop."
OFFERS = {
    "claude": "Presses Esc in its window. The conversation stays.",
    "codex": "Presses Esc in its window. The conversation stays.",
    "opencode": "Tells OpenCode to stop this turn. The conversation stays.",
    "ollama": "Ends its answer to you. What it has written so far stays.",
    "comfyui": "Stops the picture that it is making now, whoever asked for it.",
    "crew": "Calls it back. What it found so far stays.",
    "far": "Ends its answer to you. The conversation stays.",
}


class Stopper:
    def __init__(self, broadcast: Broadcast, reach: Reach, crew):
        self.broadcast, self.reach, self.crew = broadcast, reach, crew

    def offer(self, worker: dict) -> str:
        source, at_work = _source(worker), door(worker).get("state") == "working"
        if source == "crew":
            return OFFERS["crew"]
        if "parent" in worker:
            return ""
        if (there := self.reach.elsewhere(worker["id"])) and source == "claude":
            return OFFERS["claude"] if at_work and not there.no_way(worker) else ""
        if there:
            return OFFERS["far"] if not there.no_way(worker) and there.busy(worker["id"]) else ""
        if source == "ollama":
            return OFFERS["ollama"] if self.reach.ollama.busy(_model(worker["id"])) else ""
        return OFFERS.get(source, "") if at_work else ""

    def stop(self, id: str) -> str:
        source = _source(id)
        if source == "crew":
            return self.crew.recall(id)["say"]
        worker = {w["id"]: w for w in self.reach.snapshot()["workers"]}.get(id)
        if worker is None:
            raise CannotReach(GONE)
        if "parent" in worker:
            raise CannotReach("A subagent cannot be stopped from here. Stop its lead, or tell the lead to end it.")
        there = self.reach.elsewhere(id)
        if there and source == "claude" and (why := there.no_way(worker)):
            raise CannotReach(why)
        if there and source != "claude":
            return there.halt(id)
        if source in ("claude", "codex"):
            try:
                said = self.broadcast.service.interrupt(id, worker["detail"]["pid"] if worker.get("windows") else None)
                self.broadcast.halted(id)
                return said
            except (Unavailable, NotConfirmed, ConsoleError) as e:
                raise CannotReach(_explain(e)) from e
        if source == "opencode":
            self.reach.opencode.halt(_session(id))
            return "OpenCode was told to stop this turn."
        if source == "ollama":
            if not self.reach.ollama.halt(_model(id)):
                raise CannotReach(NOTHING)
            return "Its answer ends here."
        if source == "comfyui":
            try:
                self.reach.halt_picture(_port(id))
            except NoPicture as e:
                raise CannotReach(str(e)) from e
            return "ComfyUI was told to stop this picture."
        raise CannotReach("Bullpen has no safe way to stop this one. Stop it there.")
