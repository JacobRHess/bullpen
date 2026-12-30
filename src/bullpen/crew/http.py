"""The POST endpoints of the chudlings, next to those of the manager and with the same checks.

  POST /api/crew/release  {count, project, task}  -> what Crew.release returns; project and task may be null
  POST /api/crew/recall   {id}                    -> what Crew.recall returns; null is all
  POST /api/crew/status   {}                      -> {most, budget_usd, minutes, helpers, places}
  POST /api/waiting/list    {}                    -> {messages: Post.waiting()}
  POST /api/waiting/cancel  {id}                  -> {cancelled: n}; id is the cancel of a waiting message
  POST /api/project/list    {}                    -> {projects: Teams.all()}
  POST /api/project/stop    {id}                  -> {say, ended, left}
  POST /api/project/rest, /join  {id}             -> {say}
  POST /api/loudspeaker/send     {ids, text, plain}  -> {id}, or {manager: true} if the manager took it as an order
                                 for a new team and nobody else heard it. plain true tells everybody after all.
                                 ids [] is from a page on which nobody can hear: only such an order gets through.
There is no route that starts a team from given fields: that takes the user's words, through /api/manager/say.
helpers are Crew.reports(). places are [{name, project, folder, active}]: where helpers can go now.
Only a press of a button by the user may lead to release: task is what they typed there.
"""

from functools import partial

from bullpen.answer.http import Rejected, _check_fields, _name
from bullpen.manager.broadcast import UnknownBroadcast
from bullpen.manager.http import OfficeApi, _ok, _text, _unless_refused
from bullpen.project.team import CannotDo, UnknownTeam
from bullpen.project.workspace import CannotPrepare

from .crew import BUDGET_USD, DOER_USD, MOST, Crew
from .manager import CrewManager

NOBODY = (
    'Nobody can hear it now. The manager still takes a new project, such as "I want this project: a page for my club".'
)


class CrewApi(OfficeApi):
    def __init__(self, service, host: str, manager: CrewManager, crew: Crew):
        super().__init__(service, host, manager.broadcast, manager)
        self.crew = crew
        self.routes |= {
            "/api/crew/release": self._release,
            "/api/crew/recall": self._recall,
            "/api/crew/status": self._crew_status,
            "/api/waiting/list": self._waiting,
            "/api/waiting/cancel": self._cancel,
        }
        if manager.teams:
            self.routes |= {"/api/project/list": self._projects}
            self.routes |= {f"/api/project/{act}": partial(self._project, act) for act in ("stop", "rest", "join")}

    def _send(self, body: dict) -> dict:
        _check_fields(body, {"ids", "text", "plain"})
        plain = body.pop("plain", False)
        if type(plain) is not bool:
            raise Rejected(400, "plain must be true or false")
        nobody = body.get("ids") == []
        if (
            "ids" in body
            and (nobody or body["ids"] is None)
            and not plain
            and self.manager.takes_as_project(_text(body))
        ):
            _unless_refused(self.manager.say, _text(body))
            return _ok(manager=True)
        if nobody:
            raise Rejected(409, NOBODY)
        return super()._send(body)

    def _projects(self, body: dict) -> dict:
        _check_fields(body, set())
        return _ok(projects=self.manager.teams.all())

    def _project(self, act: str, body: dict) -> dict:
        _check_fields(body, {"id"})
        try:
            return _ok(**getattr(self.manager.teams, act)(_name(body, "id")))
        except UnknownTeam:
            raise Rejected(404, "Bullpen does not know this team.") from None
        except (CannotDo, CannotPrepare) as e:
            raise Rejected(409, str(e)) from e

    def _release(self, body: dict) -> dict:
        _check_fields(body, {"count", "project", "task"})
        if "count" not in body:
            raise Rejected(400, "Say how many chudlings to release.")
        return _ok(**_unless_refused(self.crew.release, body["count"], body.get("task"), body.get("project")))

    def _recall(self, body: dict) -> dict:
        _check_fields(body, {"id"})
        if "id" not in body:
            raise Rejected(400, "Say which chudling to call back.")
        return _ok(**_unless_refused(self.crew.recall, None if body["id"] is None else _name(body, "id")))

    def _waiting(self, body: dict) -> dict:
        _check_fields(body, set())
        return _ok(messages=self.broadcast.waiting())

    def _cancel(self, body: dict) -> dict:
        _check_fields(body, {"id"})
        try:
            return _ok(cancelled=self.broadcast.stop(_name(body, "id")))
        except UnknownBroadcast:
            raise Rejected(404, "Bullpen no longer has this message.") from None

    def _crew_status(self, body: dict) -> dict:
        _check_fields(body, set())
        places, _ = self.crew.places()
        shown = [{"name": p.name, "project": p.project, "folder": str(p.folder), "active": p.active} for p in places]
        limits = {
            "most": MOST,
            "budget_usd": DOER_USD if self.crew.benches else BUDGET_USD,
            "minutes": self.crew.time_limit / 60,
        }
        return _ok(**limits, helpers=self.crew.reports(), places=shown)
