"""The manager with the programs of the computers. See control.py and hear.py.

ControlManager hears an order for them in the user's typed words. What is clear is done without a model call. Of the
rest DISPATCH may say what is meant, and hear.checked() holds that against the words. Whatever ends or interrupts
something comes back as one question. "yes" typed right after it carries it out, and so does the button under it.
A turn about this has "control": {ask, words} for a question, or {deed} for something that is being done.

  GET  /api/control                                             what runs, and what was done
  POST /api/control/press  {computer, act, what, tool, project, task, sure}   -> {ask: {id, words}} or {doing}
  POST /api/manager/sure   {ask, yes}                           the buttons under a question of the manager
"""

import json
import re
import time
from collections.abc import Callable
from dataclasses import replace

from bullpen.answer.http import Rejected, _check_fields
from bullpen.crew.say import NotSure, _plain
from bullpen.manager.council_manager import CouncilManager
from bullpen.manager.http import _ok, _unless_refused
from bullpen.manager.manager import READ, UNREADABLE, Job, ManagerError, Refused
from bullpen.manager.meeting import ACTIVE
from bullpen.manager.stop_words import means_stop

from . import hear
from .control import FIELDS, SURE_SECONDS, Control

FOLLOWED_SECONDS = 20
YES = re.compile(r"\W*(?:(?:yes|yep|yeah|yup|ok|okay|sure|do it|go|go ahead|please do|please|confirm(?:ed)?)[\s,.!]*)+")
SEEN_BY_READ = """
computers: what Bullpen itself saw a moment ago of the AI programs on each computer, who uses the graphics chip, which \
models are loaded and what waits. could_not_see is what is unknown. done_from_here is what the user had done to them \
from Bullpen, newest first, with the result that Bullpen found by looking. The user can type "stop comfyui on this \
pc" or "load the fast model on the evo" to change something. You cannot.
"""


class ControlManager(CouncilManager):
    def __init__(self, *args, control: Control, **more):
        super().__init__(*args, **more)
        self.control = control
        self._open_question: dict | None = None
        self._may_control, self._controls, self._view = False, None, None
        self._ask_earlier, self._ask = self._ask, self._ask_with_control

    def reset(self) -> dict:
        self._open_question = None
        return super().reset()

    def _handle(self, job: Job, prompt: str, text: str, known: set[str]) -> None:
        self._may_control, self._controls = False, None
        question, self._open_question = self._open_question, None
        self._put_down(question)
        if question and time.monotonic() < question["until"]:
            if YES.fullmatch(_plain(text)):
                self._settle(question)
                job.typed["already_acted_on"] = True
                return self._press(job, question["order"], question["id"])
            if means_stop(text, noes=True):
                self._settle(question)
                if not self._something_goes_on():
                    return self._tell(job, "All right. Nothing was done.", True)
        if not self.control.seen or not self._about_this(text, json.loads(prompt)["earlier"]):
            return super()._handle(job, prompt, text, known)
        self._view = self.control.now()
        try:
            order = hear.hear(text, self._view, json.loads(prompt)["earlier"])
        except NotSure as e:
            return self._tell(job, str(e), False)
        if order == hear.MAYBE:
            self._may_control = True
        elif order and not self._is_for_a_chat(order):
            return self._press(job, order)
        super()._handle(job, prompt, text, known)

    def _about_this(self, text: str, earlier: list[dict]) -> bool:
        names = "|".join(
            re.escape(s.machine.name.lower()) for s in self.control.seen.values() if s.machine.slug != "pc"
        )
        named = names and re.search(rf"\b(?:{names})\b", _plain(text))
        asked = any(hear.may(e["text"]) for e in earlier[-1:] if not e["already_acted_on"])
        return hear.may(text) or asked or bool(named)

    def _something_goes_on(self) -> bool:
        met = self.meeting.status()
        return bool(self._soon or self._runs() or (met and met["stage"] in ACTIVE) or self.broadcast.waiting())

    def _is_for_a_chat(self, order: dict) -> bool:
        """After "ask fast for a poem" the manager says that "load fast" would do that. Then it is about the poem."""
        if order["act"] != "load":
            return False
        with self._lock:
            last = next((t for t in reversed(self._turns) if t["who"] == "manager"), None)
        return bool(last) and any(
            m["result"] == "rejected" and m["message"].endswith(f'type "load {order["what"]}".')
            for m in last["messages"]
        )

    def _settle(self, question: dict) -> None:
        """The sentence that led to it is dealt with, and no longer an open wish."""
        self._put_down(question)
        with self._lock:
            for typed in self._typed:
                typed["already_acted_on"] = True

    def _put_down(self, question: dict | None) -> None:
        """Its buttons go away."""
        with self._lock:
            for turn in self._turns:
                if question and (turn.get("control") or {}).get("ask") == question["id"]:
                    turn["control"] = {"over": True}

    def _press(self, job: Job, order: dict, sure: str | None = None) -> None:
        if job.cancelled.is_set():
            return
        try:
            done = self.control.press(order, sure, by="typed", ask=True)
        except Refused as e:
            return self._tell(job, str(e), True)
        if "ask" in done:
            return self._question(job, order, done["ask"])
        self._tell(job, f"{self.control.title(order)}: under way.", True, control={"deed": done["doing"]})
        self._follow(done["doing"])

    def _question(self, job: Job, order: dict, ask: dict) -> None:
        self._open_question = {"id": ask["id"], "order": order, "until": time.monotonic() + SURE_SECONDS}
        said = f"{ask['words']} Type yes, or anything else to leave it."
        self._tell(job, said, False, control={"ask": ask["id"]})

    def _follow(self, deed: str) -> None:
        """Waits a little for what came of it. What takes longer shows in the turn once it is known."""
        until = time.monotonic() + FOLLOWED_SECONDS
        while self.control.result(deed)["state"] == "doing" and time.monotonic() < until:
            if self._job and self._job.cancelled.is_set():
                return
            time.sleep(0.1)

    def status(self) -> dict:
        status = super().status()
        for turn in status["turns"]:
            if deed := (turn.get("control") or {}).get("deed"):
                found = self.control.result(deed)
                turn["text"] = f"{found['words']}: {found['result'] or 'under way.'}" if found else turn["text"]
        return status

    def answer(self, ask: str, yes: bool) -> dict:
        """A press on the button under the question."""
        with self._lock:
            question = self._open_question
            if not question or question["id"] != ask or time.monotonic() > question["until"]:
                raise Refused("That question is too old. Type what you want again.")
            job = self._begin()
            self._open_question = None
        self._settle(question)
        job.typed = {"text": "", "already_acted_on": True}
        if yes:
            self._start(job, self._press, question["order"], question["id"])
        else:
            self._start(job, self._tell, "All right. Nothing was done.", True)
        return self.status()

    def _run(self, call, prompt: str, cancelled) -> dict:
        answer = super()._run(call, prompt, cancelled)
        if call is READ or not self._may_control:
            return answer
        if not isinstance(answer, dict) or "control" not in answer:
            raise ManagerError(UNREADABLE)
        answer = dict(answer)
        field = answer.pop("control")
        try:
            self._controls = hear.checked(field, self._words, self._view)
        except NotSure as e:
            return answer | {"say": str(e), "choices": [], "messages": [], "needs_reading": False}
        if self._controls:
            # Whatever else it wrote about this could only claim something that has not happened yet.
            answer |= {"say": f"{self.control.title(self._controls)}.", "choices": [], "messages": []}
            answer["needs_reading"] = False
        return answer

    def _ask_with_control(self, call, prompt: str, cancelled) -> dict:
        if call.name == READ.name:
            if self.control.seen:
                call = replace(call, system=f"{call.system}{SEEN_BY_READ}")
                prompt = json.dumps(json.loads(prompt) | self._brief(), ensure_ascii=False)
        elif call.name == "dispatch" and self._may_control:
            call = hear.extend(call)
            prompt = json.dumps(json.loads(prompt) | {"computers": hear.facts(self._view)}, ensure_ascii=False)
        return self._ask_earlier(call, prompt, cancelled)

    def _deliver(self, job: Job, messages: list[dict]) -> None:
        super()._deliver(job, messages)
        if self._controls and not job.cancelled.is_set():
            self._press(job, self._controls)

    def _brief(self) -> dict:
        view = self.control.now()
        seen = [
            {"computer": c["name"], "could_not_see": c["trouble"]}
            if not c["known"]
            else {
                "computer": c["name"],
                "programs": {p["name"]: p["state"] for p in c["programs"]},
                "loaded_models": [m["name"] for m in c["models"] or [] if m["loaded"]],
                "graphics_chip": c["chip"]["uses"],
                "waits": c["chip"]["waits"],
                "could_not_see": c["trouble"] or c["errors"],
            }
            for c in view["computers"]
        ]
        done = [{"what": e["words"], "result": e["result"], "state": e["state"]} for e in view["log"][:8]]
        return {"computers": seen, "done_from_here": done}


def routes(control: Control, manager: ControlManager) -> dict[str, Callable[[dict], dict]]:
    def press(body: dict) -> dict:
        _check_fields(body, FIELDS | {"sure"})
        sure = body.pop("sure", None)
        if sure is not None and not isinstance(sure, str):
            raise Rejected(400, "sure must be a string")
        return _ok(**_unless_refused(control.press, body, sure))

    def answer(body: dict) -> dict:
        _check_fields(body, {"ask", "yes"})
        if not isinstance(body.get("ask"), str) or type(body.get("yes")) is not bool:
            raise Rejected(400, "Say yes or no to a question.")
        return _ok(**_unless_refused(manager.answer, body["ask"], body["yes"]))

    return {"/api/control/press": press, "/api/manager/sure": answer}
