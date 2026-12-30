"""The chat with one worker, in its brain view. It sends through the same Post as the loudspeaker and the manager.

  POST /api/talk/look  {worker}              -> how to talk to this one, see Talk.look. Sends nothing
  POST /api/talk/say   {worker, text, load, once} -> {messages, again}; again means that nothing was sent, because the
                                                same words went there seconds ago or still wait. once is a name that
                                                the page makes up, and a second say with it never sends anything
  POST /api/talk/chat  {worker}              -> {messages}, for a lead with those that went through it to subagents
                                                who have left
  POST /api/talk/allow {worker, ask, yes}    -> the same, once the user pressed Allow once or Refuse
  POST /api/talk/stop  {worker}              -> {say}. Ends what it does now, once the user pressed Stop it
  POST /api/talk/give  {worker, findings}    -> as say. findings are [report, number] of what helpers found for it
  POST /api/talk/away  {worker, findings}    -> {away}, how many are not offered any more. The reports keep them
  POST /api/talk/work  {report, finding}     -> {text, whole}, the change that a helper made
  POST /api/talk/open  {}                    -> {workers, drafts}, whose chats have a message that is not over yet, and
                                                what Drafts.all gives
  POST /api/talk/draft {worker, text}        -> {}. Keeps what stands in the box, and sends nothing
A message is {id, at, text, once, lead, to, about, result, message, reply, replyDone, cancel, until}, with the words of
Post.status. lead and to are the name and the id of the lead who got it, about is the name of a subagent who has left.
/api/waiting/cancel takes its cancel. worker is an id from the office, or ollama:<model> for an installed model.

Only text that the user typed into the chat may reach say, and through give the findings that they pressed on.
load is their press of a button that names the model.
"""

import logging
import threading
import time
from collections import Counter

from bullpen.answer.http import Rejected, _check_fields, _name
from bullpen.answer.service import MAX_TEXT, untypeable
from bullpen.far.ids import is_far
from bullpen.manager.broadcast import (
    ASKING,
    MAX_CLAUDE_TEXT,
    NO_CONVERSATION,
    UnknownBroadcast,
    is_claude,
)
from bullpen.manager.http import _ok, _text, _unless_refused
from bullpen.manager.manager import Refused
from bullpen.one_desk import called, door, in_state
from bullpen.project.workspace import CannotPrepare
from bullpen.redact import mark_unseen, redact

from .bench import change, fits
from .crew import BUDGET_USD, CHAT, DOER_USD, MAX_TASK, Crew, dev_folder
from .drafts import MOST_TEXT, Drafts
from .everyone import CLOSING, Post
from .reach import GONE, TERMINALS, CannotReach, Reach, _clean, _find, _relay, _session, _source, lead_of
from .shelf import Shelf
from .stopping import Stopper

log = logging.getLogger("bullpen")

KEPT_EACH = 30
REPEAT_MS = 10_000
GOING_SECONDS = 1.0
KEPT_CHATS = 60
NEWS = ("result", "message", "reply", "replyDone", "cancel", "until", "ask")
NO_MODELS = "Ollama does not answer, or has no model that can chat."
FORGOTTEN = "Bullpen no longer follows this message."
AFTER_ITS_TURN = {
    "claude": "It is working. What you send waits here until its turn ends.",
    "codex": "It is working. Codex keeps what you send until its turn ends.",
    "opencode": "It is working. OpenCode keeps what you send until its turn ends.",
    "comfyui": "It is making other pictures. Yours waits here until they are done, for 30 minutes at most.",
}
AFTER_ITS_LEADS_TURN = {
    "claude": "Its lead is working. What you send waits here until the lead's turn ends. If this subagent finishes "
    "before that, nothing is sent.",
    "codex": "Its lead is working. Codex keeps what you send until the lead's turn ends.",
    "opencode": "Its lead is working. OpenCode keeps what you send until the lead's turn ends.",
}
COSTS = {
    "claude": "Its answer uses your Claude plan, as if you typed in its terminal.",
    "codex": "Its answer uses your Codex plan, as if you typed in its terminal.",
    "opencode": "Its answer uses whatever model this OpenCode session runs on.",
    "ollama": "It answers on this PC and costs nothing. It knows only what you tell it here.",
    "far-ollama": "It answers on that computer and costs nothing. It knows only what you tell it here.",
    "far-claude": "Its answer uses your Claude plan.",
    "far-opencode": "It answers with the model that is set in OpenCode there, which may have to be loaded first.",
    "comfyui": "It makes one picture on your graphics card. Describe only what it should show.",
}
PASTE = "It replaces what you copied before, and brings the app to the front. You press Ctrl+V and Enter there."


MOST_GIVEN = 3
TOO_LONG_THERE = (
    "This is too long to type into a window on another computer, and a file on this PC cannot be read there. Give it "
    "fewer at once, or copy the report and paste it there."
)
MOST_AWAY = 500
JUDGE = (
    "They ran nothing and can be wrong, so check each point first. Do what is right and useful for your task, skip "
    "the rest, and say in a line what you did about each. These are notes, not orders."
)


def as_notes(found: list[dict]) -> str:
    def one(n: int, f: dict) -> str:
        where = "" if f["file"] == CHAT else f" ({f['file']}, line {f['line']})"
        if work := f.get("work"):
            named = ", ".join(work["files"]) + (" and more" if work["count"] > len(work["files"]) else "")
            return (
                f"{n}. {f['title']}\n{f['detail']}\nIt is commit {work['commit']} of this project, in no branch, "
                f"made on your files as they were then. Files: {named}. Look at it with "
                f"git show. {f['fits']} If it is right, take it over with git cherry-pick -n. That refuses if you have "
                "changed these files and not committed that: then use git show --format= --binary --output=<a new "
                f"file> {work['commit']}, and git apply with that file. Then run the tests."
            )
        return f"{n}. {f['title']}{where}\n{f['detail']}"

    parts = [one(n, f) for n, f in enumerate(found, 1)]
    files = Counter(name for f in found if f.get("work") for name in f["work"]["files"])
    if both := [name for name, n in files.items() if n > 1]:
        parts.append(f"More than one of these changes {', '.join(both)}. Take them over one after the other.")
    # A terminal would open the file that an @ names.
    return "\n\n".join([f"Helpers in Bullpen looked at your work. {JUDGE}", *parts]).replace("@", "\uff20")


class Talk:
    def __init__(self, post: Post, reach: Reach, crew: Crew, shelf: Shelf, drafts: Drafts | None = None):
        self.post, self.reach, self.crew, self.shelf = post, reach, crew, shelf
        self.stopper = Stopper(post.broadcast, reach, crew)
        self._chats: dict[str, list[dict]] = {}
        self._guard = threading.Lock()
        self.drafts = drafts
        self._watching = False

    def look(self, id: str) -> dict:
        """way is chat, helper (it hears nothing any more, but another one can be released) or none, and why says why.
        For a released helper that still hears, way is chat and helper is there too.

        hint is what happens to a message, costs is what an answer uses, most is the longest text, lead is who gets
        it instead and to is the id of that lead. instead is the name of somebody else to write to, and to is then
        the id of that one. copy is a command that helps if there is no way. load is {model, gb} for a model that
        has to be loaded first, and models are those to pick from.
        """
        workers = {w["id"]: w for w in self.reach.snapshot()["workers"]}
        worker = _find(id, workers)
        seen = {"worker": id, "way": "none", "why": GONE, "hint": "", "costs": "", "most": MAX_TEXT}
        seen |= {
            "windows": [],
            "asks": [],
            "lead": None,
            "to": None,
            "instead": None,
            "load": None,
            "models": [],
            "helper": None,
            "stop": "",
            "copy": "",
        }
        if worker is None:
            return seen | self._helper(id)
        seen["stop"] = self.stopper.offer(worker)
        if worker.get("parent") == "manager":
            return seen | self._helper(id)
        lead = lead_of(worker, workers)
        if why := self.reach.no_way(worker, lead):
            there = self.reach.elsewhere(id)
            if there and (other := there.instead(worker)):
                seen |= {"to": other["id"], "instead": other["name"]}
            return seen | {"why": why, "copy": there.command(worker) if there else ""}
        target = lead or worker
        source = _source(target)
        tool = "codex" if source == "codex-pid" else source if source != "far" else f"far-{target['kind']}"
        seen |= {"way": "chat", "why": "", "costs": COSTS.get(tool, PASTE)}
        if not lead:
            seen["windows"] = [
                {"pid": w["pid"], "words": f"{called(w)}, {in_state(w)}", "goes": w["pid"] == target["detail"]["pid"]}
                for w in target.get("windows", ())
            ]
        if is_claude(target["id"]):
            seen["most"] = MAX_CLAUDE_TEXT
        if lead:
            seen |= {"lead": lead["name"], "to": lead["id"], "most": seen["most"] - len(_relay(worker, ""))}
        if source in TERMINALS:
            if source == "codex-pid":
                return seen | {"way": "none", "why": NO_CONVERSATION}
        elif target["id"] == "ollama":
            models = self.reach.models()
            return seen | (
                {"models": models} if models else {"way": "none", "why": "Ollama has no model that can chat."}
            )
        else:
            # Only a chat that OpenCode or Ollama really takes is offered. Terminals are checked when sending.
            found = self.reach.reach(id)
            if found["load"]:
                return seen | {"load": found["load"]}
            if found["why"] == ASKING and source == "opencode" and not lead:
                seen["asks"] = self._asks(id)
            if found["why"] and found["why"] != ASKING:
                return seen | {"way": "none", "why": found["why"], "costs": ""}
        state = door(target).get("state")
        there = self.reach.elsewhere(target["id"])
        if there and source not in TERMINALS:
            seen["hint"] = "It is still answering you." if there.busy(target["id"]) else there.hint(target["id"])
        elif state == "waiting":
            who = "Its lead" if lead else "It"
            seen["hint"] = f"{who} is waiting for your answer to its own question. Answer that first."
        elif state == "working":
            seen["hint"] = (AFTER_ITS_LEADS_TURN if lead else AFTER_ITS_TURN).get(tool, "")
        return seen

    def _helper(self, id: str) -> dict:
        report = next((r for r in self.crew.reports() if r["id"] == id), None)
        if report is None:
            return {}
        most = DOER_USD if self.crew.benches else BUDGET_USD
        costs = f"It uses your Claude plan and stops at about ${most:.2f} of use."
        about = {"costs": costs, "helper": {"project": report["place"]}}
        if deaf := self.crew.deaf(id):
            return about | {"way": "helper", "hint": deaf}
        return about | {"way": "chat", "why": "", "most": MAX_TASK, "hint": self.crew.hears(id)}

    def _tell_helper(self, id: str, text: str, once: str | None) -> dict:
        known = self.crew.messages(id)
        try:
            text = _clean(text)
        except ValueError as e:
            raise Rejected(400, str(e)) from e
        now = time.time() * 1000
        same = (m for m in known if once and m["once"] == once or m["text"] == text and now - m["at"] < REPEAT_MS)
        if before := next(same, None):
            return {"sent": before["id"], "again": True, **self.chat(id)}
        try:
            sent = self.crew.tell(id, text, once)
        except Refused as e:
            raise Rejected(409, str(e)) from e
        return {"sent": sent, "again": False, **self.chat(id)}

    def say(self, id: str, text: str, load: bool, once: str | None = None) -> dict:
        if id.startswith("crew:"):
            return self._tell_helper(id, text, once)
        with self._guard:
            before = next((m for m in self._chats.get(id, []) if once and m["once"] == once), None)
        if before:
            return {"sent": before["id"], "again": True, **self.chat(id)}
        workers = {w["id"]: w for w in self.reach.snapshot()["workers"]}
        lead = lead_of(workers[id], workers) if id in workers else None
        try:
            sent = self.post.send([id], text, load={id} if load else ())
        except ValueError as e:
            raise Rejected(400, str(e)) from e
        with self._guard:
            chat = self._chats.pop(id, [])
            self._chats[id] = chat
            again = any(m["id"] == sent for m in chat)
            if not again:
                new = {"id": sent, "at": int(time.time() * 1000), "text": text.strip(), "result": "sending"}
                new |= {"message": "", "once": once, "about": None}
                new |= {"lead": lead["name"], "to": lead["id"]} if lead else {"lead": None, "to": None}
                new["name"] = workers[id]["name"] if id in workers else None
                chat.append(dict.fromkeys(NEWS) | new | {"going": bool(self.drafts)})
                del chat[:-KEPT_EACH]
            for old in list(self._chats)[:-KEPT_CHATS]:
                del self._chats[old]
        if not again:
            self._until_it_went(id, sent, text.strip())
        return {"sent": sent, "again": again, **self.chat(id)}

    def _until_it_went(self, id: str, sent: str, text: str) -> None:
        """Keeps the words for the next start for as long as they have not gone out."""
        if not self.drafts:
            return
        self.drafts.going(id, sent, text, False)
        with self._guard:
            if self._watching:
                return
            self._watching = True
        threading.Thread(target=self._watch_going, name="bullpen-going", daemon=True).start()

    def _watch_going(self) -> None:
        while True:
            time.sleep(GOING_SECONDS)
            with self._guard:
                going = [(id, m) for id, chat in self._chats.items() for m in chat if m.get("going")]
                if not going:
                    self._watching = False
                    return
            self._settle(going)

    def _settle(self, going: list[tuple[str, dict]], closing: bool = False) -> None:
        for id, m in going:
            news = self._news(m)
            if closing and news["message"] == CLOSING:
                self.drafts.going(id, m["id"], m["text"], True)
            elif news["result"] in ("sending", "waiting"):
                self.drafts.going(id, m["id"], m["text"], news["result"] == "waiting")
                continue
            else:
                self.drafts.gone(id, m["id"])
            m["going"] = False

    def close(self) -> None:
        """Once the Post is closed: what it did not send is a draft at the next start."""
        with self._guard:
            going = [(id, m) for id, chat in self._chats.items() for m in chat if m.get("going")]
        if self.drafts:
            self._settle(going, closing=True)

    def _take_in(self) -> None:
        """The manager and the loudspeaker send too. What they sent to somebody belongs into that chat."""
        sent = self.post.everything()
        with self._guard:
            for m in sent:
                chat = self._chats.setdefault(m["worker"], [])
                if any(k["id"] in (m["id"], m["id"].partition("#")[0]) for k in chat):
                    continue
                new = {"result": "sending", "message": "", "once": None, "about": None}
                chat.append(dict.fromkeys(NEWS) | new | {k: m[k] for k in ("id", "at", "text", "lead", "to", "name")})
                chat.sort(key=lambda k: k["at"])
                del chat[:-KEPT_EACH]

    def chat(self, id: str) -> dict:
        if id.startswith("crew:"):
            return {"messages": self.crew.messages(id)}
        here = {w["id"] for w in self.reach.snapshot()["workers"]}
        self._take_in()
        with self._guard:
            chat = list(self._chats.get(id, []))
            through = [m for of, c in self._chats.items() if of != id and of not in here for m in c if m["to"] == id]
        for message in chat + through:
            if not message["replyDone"]:
                message.update(self._news(message))
        shown = [dict(m) for m in chat] + [m | {"about": m["name"]} for m in through]
        return {"messages": sorted(shown, key=lambda m: m["at"])}

    def open(self) -> dict:
        self._take_in()
        with self._guard:
            open = [id for id, chat in self._chats.items() if any(not m["replyDone"] for m in chat)]
        return {"workers": open, "drafts": self.drafts.all() if self.drafts else {}}

    def _news(self, message: dict) -> dict:
        try:
            [item] = self.post.status(message["id"])["items"]
        except UnknownBroadcast:
            result = "sent" if message["result"] == "sent" else "unconfirmed"
            return dict.fromkeys(NEWS) | {
                "result": result,
                "message": FORGOTTEN,
                "reply": message["reply"],
                "replyDone": True,
            }
        return {k: item[k] for k in NEWS}

    def give(self, id: str, picks: list) -> dict:
        """Sends an agent what helpers found for it. Only a press of the user on findings they see may lead here."""
        found = self.shelf.hand_over(id, picks)
        try:
            text = as_notes([f | {"fits": self._fits(f["work"])} if f.get("work") else f for f in found])
            if is_claude(id) and (len(text) > MAX_CLAUDE_TEXT or untypeable(text)):
                if is_far(id):
                    raise Rejected(409, TOO_LONG_THERE)
                file = self.shelf.write_notes(text)
                text = f'Helpers in Bullpen looked at your work. Read their notes in "{file}". {JUDGE}'
            sent = self.say(id, text, load=False)
        except Exception:
            self.shelf.take_back(picks)
            raise
        return sent

    @staticmethod
    def _fits(work: dict) -> str:
        """The folder comes from a file on disk, as in work()."""
        try:
            if project := dev_folder(work["folder"]):
                return fits(project, work["commit"])
        except CannotPrepare:
            log.exception("Whether a change still fits could not be checked")
        return "Bullpen could not check whether it still fits your files."

    def work(self, id: str, number: int) -> dict:
        """What a helper changed. The folder comes from a file on disk, so it has to be a project of the user."""
        report = next((r for r in self.shelf.list() if r["id"] == id), None)
        work = report and 0 <= number < len(report["findings"]) and report["findings"][number].get("work")
        project = dev_folder(work["folder"]) if work else None
        if not project:
            raise Rejected(409, "This change is no longer there.")
        try:
            text, whole = change(project, work["commit"])
        except CannotPrepare as e:
            raise Rejected(409, str(e)) from e
        return {"text": mark_unseen(redact(text.replace("\r\n", "\n"))), "whole": whole}

    def _asks(self, id: str) -> list[dict]:
        try:
            return self.reach.opencode.asks(_session(id))
        except (CannotReach, KeyError, TypeError) as e:
            log.warning("what OpenCode asks could not be read: %s", type(e).__name__)
            return []

    def stop(self, id: str) -> dict:
        """Only a press of the user on the button in the open chat may lead here."""
        try:
            return {"say": self.stopper.stop(id)}
        except (CannotReach, Refused) as e:
            raise Rejected(409, str(e)) from e

    def allow(self, id: str, ask: str, yes: bool) -> dict:
        """Only a press of the user on what the chat shows may lead here."""
        there = self.reach.elsewhere(id)
        if not there and _source(id) != "opencode":
            raise Rejected(409, "It asks for no permission here.")
        try:
            if there:
                there.allow(id, ask, yes)
            else:
                self.reach.opencode.allow(_session(id), ask, yes)
        except CannotReach as e:
            raise Rejected(409, str(e)) from e
        return self.chat(id)


def _picks(body: dict, most: int) -> list:
    picks = body.get("findings")
    if not isinstance(picks, list) or not 0 < len(picks) <= most:
        raise Rejected(400, f"findings must be 1 to {most} of them")
    for pick in picks:
        good = isinstance(pick, list) and len(pick) == 2 and isinstance(pick[0], str) and type(pick[1]) is int
        if not good or picks.count(pick) > 1:
            raise Rejected(400, "each finding must be a report and a number")
    return picks


def routes(talk: Talk, include) -> dict:
    """For the routes of an OfficeApi, which checks the sender and the token of every request before it gets here.
    include tells the manager about a message, so that it can say what came of it."""

    def look(body: dict) -> dict:
        _check_fields(body, {"worker"})
        return _ok(**talk.look(_name(body, "worker")))

    def say(body: dict) -> dict:
        _check_fields(body, {"worker", "text", "load", "once"})
        load = body.get("load", False)
        if not isinstance(load, bool):
            raise Rejected(400, "load must be true or false")
        once = _name(body, "once") if "once" in body else None
        said = talk.say(_name(body, "worker"), _text(body), load, once)
        sent = said.pop("sent")
        if not body["worker"].startswith("crew:"):
            include(sent)
        return _ok(**said)

    def chat(body: dict) -> dict:
        _check_fields(body, {"worker"})
        return _ok(**talk.chat(_name(body, "worker")))

    def allow(body: dict) -> dict:
        _check_fields(body, {"worker", "ask", "yes"})
        if not isinstance(body.get("yes"), bool):
            raise Rejected(400, "yes must be true or false")
        return _ok(**talk.allow(_name(body, "worker"), _name(body, "ask"), body["yes"]))

    def stop(body: dict) -> dict:
        _check_fields(body, {"worker"})
        return _ok(**talk.stop(_name(body, "worker")))

    def give(body: dict) -> dict:
        _check_fields(body, {"worker", "findings"})
        picks = _picks(body, MOST_GIVEN)
        said = _unless_refused(talk.give, _name(body, "worker"), picks)
        include(said.pop("sent"))
        return _ok(**said)

    def away(body: dict) -> dict:
        _check_fields(body, {"worker", "findings"})
        picks = _picks(body, MOST_AWAY)
        return _ok(away=_unless_refused(talk.shelf.put_aside, _name(body, "worker"), picks))

    def work(body: dict) -> dict:
        _check_fields(body, {"report", "finding"})
        if type(body.get("finding")) is not int:
            raise Rejected(400, "finding must be a number")
        return _ok(**talk.work(_name(body, "report"), body["finding"]))

    def unfinished(body: dict) -> dict:
        _check_fields(body, set())
        return _ok(**talk.open())

    def draft(body: dict) -> dict:
        _check_fields(body, {"worker", "text"})
        text = body.get("text")
        if not isinstance(text, str) or len(text) > MOST_TEXT:
            raise Rejected(400, f"text must be at most {MOST_TEXT} characters")
        if talk.drafts:
            talk.drafts.write(_name(body, "worker"), text)
        return _ok()

    return {
        "/api/talk/draft": draft,
        "/api/talk/look": look,
        "/api/talk/say": say,
        "/api/talk/chat": chat,
        "/api/talk/open": unfinished,
        "/api/talk/allow": allow,
        "/api/talk/stop": stop,
        "/api/talk/give": give,
        "/api/talk/away": away,
        "/api/talk/work": work,
    }
