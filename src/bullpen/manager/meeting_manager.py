"""The manager and the POST endpoints with meetings. See meeting.py and meeting_words.py.

MeetingManager also hears a meeting in the user's typed words. It then says whom that interrupts and what it
uses, and starts LEAD_SECONDS later, so that the user can still call it off. The turn has "meeting": id.
Until then a "no" is enough for that, and "stop" ends a meeting at any time, without a model call. Pressing
Stop or Start over while it still looks at the terminals calls it off too.
Only the typed words themselves count here: DISPATCH cannot start a meeting.

  POST /api/meeting/plan    {ids, rounds, topic}        -> {here, left, can, line}
  POST /api/meeting/start   {ids, seen, topic, rounds}  -> {meeting}; ids are those the user picked, seen
                                                           those that the page named as interrupted
  POST /api/meeting/status, /stop, /again  {}           -> {meeting}
  POST /api/manager/calloff {what}                      -> what Manager.status returns. what is "council" or "meeting"
  POST /api/manager/hush    {text}                      -> the same with heard, see CrewManager.hush
"""

import json
from collections.abc import Callable
from dataclasses import replace

from bullpen.answer.http import Rejected, _check_fields
from bullpen.crew.http import CrewApi
from bullpen.crew.manager import CrewManager

from .http import _ids, _ok, _text, _unless_refused
from .manager import MAX_TEXT, READ, Job, Refused, main_sessions
from .meeting import ACTIVE, SEEN_BY_READ, Meeting
from .meeting_words import STOP, STOP_FIRST, NotSure, hear

LEAD_SECONDS = 8


class MeetingManager(CrewManager):
    def __init__(self, *args, meeting: Meeting, **more):
        super().__init__(*args, **more)
        self.meeting = meeting
        self._ask_before, self._ask = self._ask, self._ask_with_meeting

    def _handle(self, job: Job, prompt: str, text: str, known: set[str]) -> None:
        now = self.meeting.status()
        stage = now["stage"] if now and now["stage"] in ACTIVE else None
        try:
            wish = hear(text, self._could_meet(), json.loads(prompt)["about"], stage)
        except NotSure as e:
            return self._tell(job, str(e), False)
        if wish is None:
            return super()._handle(job, prompt, text, known)
        try:
            if wish in (STOP, STOP_FIRST):
                say = over(self.meeting.stop())
                if wish == STOP_FIRST:
                    say += " That is all I did. If you wanted something else too, type it again."
                return self._tell(job, say, True)
            held = self.meeting.start(wish.ids, wish.topic, wish.rounds, lead=LEAD_SECONDS, cancelled=job.cancelled)
        except Refused as e:
            return self._tell(job, str(e), False)
        job.meeting = held["id"]
        say = f'{held["line"]} It starts in {LEAD_SECONDS} seconds. Type "stop" to call it off.'
        self._tell(job, say, True, meeting=held["id"])

    def _carry_out(self, job: Job, work: Callable, *args) -> None:
        super()._carry_out(job, work, *args)
        # Stop and Start over could be pressed until here. The seconds before the start leave time for this.
        if job.meeting and job.cancelled.is_set():
            try:
                self.meeting.stop(job.meeting)
            except Refused:
                pass  # it is over already

    def _could_meet(self) -> list[dict]:
        snapshot = self.snapshot()
        projects = {id: t["name"] for t in snapshot.get("topics", []) if t["project"] for id in t["workers"]}
        mains = [*main_sessions(snapshot)]
        mains += [w for w in snapshot["workers"] if w["id"].startswith("opencode") and "parent" not in w]
        return [{k: w[k] for k in ("id", "name", "kind", "state")} | {"project": projects.get(w["id"])} for w in mains]

    def _ask_with_meeting(self, call, prompt: str, cancelled) -> dict:
        if call.name == READ.name and (held := self.meeting.digest()):
            call = replace(call, system=f"{call.system}{SEEN_BY_READ}")
            prompt = json.dumps(json.loads(prompt) | {"meeting": held}, ensure_ascii=False)
        return self._ask_before(call, prompt, cancelled)


class MeetingApi(CrewApi):
    def __init__(self, service, host: str, manager: MeetingManager, crew):
        super().__init__(service, host, manager, crew)
        self.meeting = manager.meeting
        self.routes |= {
            "/api/meeting/plan": self._plan_meeting,
            "/api/meeting/start": self._start_meeting,
            "/api/meeting/status": self._meeting_status,
            "/api/meeting/stop": self._stop_meeting,
            "/api/meeting/again": self._sum_up_again,
            "/api/manager/calloff": self._call_off,
            "/api/manager/hush": self._hush,
        }

    def _call_off(self, body: dict) -> dict:
        _check_fields(body, {"what"})
        if body.get("what") not in ("council", "meeting"):
            raise Rejected(400, "Say what to stop.")
        return _ok(**_unless_refused(self.manager.call_off, body["what"]))

    def _hush(self, body: dict) -> dict:
        _check_fields(body, {"text"})
        return _ok(**_unless_refused(self.manager.hush, _text(body)))

    def _plan_meeting(self, body: dict) -> dict:
        _check_fields(body, {"ids", "rounds", "topic"})
        topic = body.get("topic", "")
        if not isinstance(topic, str) or len(topic) > MAX_TEXT:
            raise Rejected(400, "The topic is not a text that fits.")
        return _ok(**_unless_refused(self.meeting.plan, _some(body, "ids"), body.get("rounds", 1), topic))

    def _start_meeting(self, body: dict) -> dict:
        _check_fields(body, {"ids", "seen", "topic", "rounds"})
        ids, seen, topic = _some(body, "ids"), _some(body, "seen"), _text({"text": body.get("topic")})
        return self._now(self.meeting.start, ids, topic, body.get("rounds", 1), seen)

    def _meeting_status(self, body: dict) -> dict:
        _check_fields(body, set())
        return self._now(self.meeting.status)

    def _stop_meeting(self, body: dict) -> dict:
        _check_fields(body, set())
        return self._now(self.meeting.stop)

    def _sum_up_again(self, body: dict) -> dict:
        _check_fields(body, set())
        return self._now(self.meeting.again)

    def _now(self, act, *args) -> dict:
        return _ok(**_unless_refused(lambda: {"meeting": act(*args)}))


def over(meeting: dict) -> str:
    if meeting["stage"] == "done":
        return "The summary is stopped. What they said is still in the meeting panel."
    if any(p["asked"] or p["said"] for p in meeting["people"]):
        return "The meeting is over. Nothing more is sent. What was typed into a terminal already stays there."
    return "The meeting is called off. Nobody got a message."


def _some(body: dict, field: str) -> list[str]:
    ids = _ids({"ids": body[field]} if field in body else {})
    if ids is None:
        raise Rejected(400, "Say who should meet.")
    return ids
