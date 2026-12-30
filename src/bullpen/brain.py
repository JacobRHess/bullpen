"""What one agent has been asked, thought, said and done, from its own transcript. Read-only."""

import json
import re
from collections.abc import Iterator
from contextlib import closing
from itertools import islice
from pathlib import Path

from .comfy import comfy_steps
from .crew.pictures import NoPicture, Pictures
from .far import progress
from .far.ids import copies, inner, is_far
from .files import opencode_messages, query
from .transcripts import (
    codex_tool,
    describe_opencode,
    describe_tool,
    is_aside,
    lines_backwards,
    tokens_held,
    whole_lines,
)

MAX_STEPS = 300
MAX_LINES = 6000
MAX_TEXT = 6000
REASON_LINES = 8
REASON_TEXT = 1500
REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
COMMAND = re.compile(r"<command-name>(.*?)</command-name>", re.S)
COMMAND_ARGS = re.compile(r"<command-args>(.*?)</command-args>", re.S)
SHELL_INPUT = re.compile(r"<bash-input>(.*?)</bash-input>", re.S)
WRAPPED = re.compile(r"^\s*<([\w-]+)[^>]*>(.*)</\1>\s*$", re.S)
# Commands that only change the session. Others count as a request once work follows them.
SETTINGS = set(
    "/clear /compact /config /context /cost /doctor /effort /exit /export /fast /help /hooks /login /logout /mcp "
    "/memory /model /permissions /plugin /quit /rename /resume /status /statusline /theme /usage /vim".split()
)
STOPPED = "stopped"
# Claude Code marks a call that the user refused or broke off as an error, like one that went wrong.
CALLED_OFF = re.compile(
    r"The user doesn't want to |\[Tool call (?:not completed|skipped|interrupted): |<tool_use_error>Cancelled: "
)
NEVER_RAN = "aborted before dispatch"
QUESTION_REPLY = "<send_user_message_question_reply>"
MAIN_ARG = {
    "Bash": "command",
    "PowerShell": "command",
    "Edit": "file_path",
    "Write": "file_path",
    "Read": "file_path",
    "Grep": "pattern",
    "Agent": "prompt",
    "Task": "prompt",
    "WebSearch": "query",
    "WebFetch": "url",
}


def clip(value) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=1)
    text = text.strip()
    if len(text) <= MAX_TEXT:
        return text
    return f"{text[:MAX_TEXT]}\n[{len(text) - MAX_TEXT:,} more characters not shown]"


def plain(content) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    return "\n".join(block_text(b) for b in content)


def block_text(block: dict) -> str:
    if isinstance(block.get("text"), str):
        return block["text"]
    return "[picture]" if block.get("type") in ("image", "input_image") else f"[{block.get('type', 'item')}]"


def tool_input(name: str, args: dict) -> str:
    """A model wrote `args`, so anything of an unexpected type falls through to plain "name: value" lines."""
    words = {k: v for k, v in args.items() if isinstance(v, str)}
    main = MAIN_ARG.get(name)
    if main in words:
        shown = words[main]
        if name == "Write" and "content" in words:
            return f"{shown}\n\n{words['content']}"
        if name == "Grep" and words.get("path"):
            return f"{shown}\nin {words['path']}"
        if name != "Read":
            return shown
        first, count = args.get("offset") or 1, args.get("limit") or 0
        if type(first) is int and type(count) is int:
            where = f", lines {first} to {first + count - 1}" if count else f", from line {first}" if first > 1 else ""
            return shown + where
    return "\n".join(f"{k}: {v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}" for k, v in args.items())


def action(id, at, name, title, args, result, failed=False, outcome=None, ended=None, live=True) -> dict:
    """A result of None means none was recorded: the tool is still going only if its turn is, which `live` says.

    `args` is the parsed input, or raw text.
    """
    done = result is not None
    known = isinstance(args, dict)
    step = {
        "id": id,
        "kind": "did",
        "at": at,
        "ended": ended,
        "tool": name,
        "title": title,
        "text": clip(tool_input(name, args) if known else args or ""),
        "result": clip(result) if done else None,
        "result_lines": len(result.strip().splitlines()) if done else 0,
        "running": not done and live,
        "failed": failed,
        "outcome": outcome or ("failed" if failed else None if done else "still going" if live else "never finished"),
    }
    if done and failed:
        step["reason"] = "\n".join(result.strip().splitlines()[-REASON_LINES:])[-REASON_TEXT:]
    if known and name == "Edit":
        step["before"], step["after"] = clip(args.get("old_string") or ""), clip(args.get("new_string") or "")
        step["every"] = bool(args.get("replace_all"))
    return step


def note(at, text: str, id=None) -> dict:
    return {"id": id, "kind": "note", "at": at, "text": clip(text)}


def told(text: str, at, id=None) -> dict | None:
    text = REMINDER.sub("", text).strip()
    if not text or text.startswith(("<local-command-stdout>", "<bash-stdout>", "<bash-stderr>")):
        return None
    if text.startswith("<task-notification>"):
        return note(at, "Told that a background task had news", id)
    if text.startswith("[Request interrupted"):
        return note(at, "Was interrupted", id)
    if text.startswith(("<command-name>", "<command-message>")) and (command := COMMAND.search(text)):
        args = COMMAND_ARGS.search(text)
        name = command[1].strip()
        words = f"{name} {args[1].strip() if args else ''}".strip()
        return note(at, f"You ran {words}", id) | ({} if name in SETTINGS else {"request": clip(words)})
    if text.startswith("<bash-input>") and (command := SHELL_INPUT.search(text)):
        return note(at, f"You ran {command[1].strip()}", id)
    return {"id": id, "kind": "told", "at": at, "text": clip(text)}


def capped_lines(path: Path, info: dict) -> Iterator[dict]:
    for n, d in enumerate(lines_backwards(path)):
        if n >= info.get("limit", MAX_LINES):
            info["more"] = True
            return
        yield d


def gather(stream: Iterator[dict], info: dict) -> dict:
    """`stream` yields steps newest first. Reads past the limit only to find the latest request."""
    steps, count, task, full, worked = [], 0, None, False, False
    with closing(stream):
        for step in stream:
            worked = worked or step["kind"] not in ("told", "note")
            if task is None:
                task = step["text"] if step["kind"] == "told" else step.get("request") if worked else None
            blank = step["kind"] == "thought" and not step["text"]
            full = full or (count == MAX_STEPS and not blank)
            if not full:
                steps.append(step)
                count += not blank
                continue
            info["more"] = True
            if task is not None:
                break
    return {"steps": steps[::-1], "context": info.get("context"), "more": info.get("more", False), "task": task}


def claude_steps(path: Path, active: bool = True) -> dict:
    """`active` is whether its owner is working or waiting. If not, nothing in here is still going."""
    info = {}
    return gather(claude_backwards(path, info, active), info)


def claude_heard(d: dict) -> str:
    """What a user row told the agent, without tool results and the harness's own additions."""
    origin = (d.get("origin") or {}).get("kind")
    if d.get("isMeta") and origin not in ("coordinator", "peer"):
        return ""
    content = (d.get("message") or {}).get("content")
    if not isinstance(content, str):
        content = plain([b for b in content or [] if b["type"] != "tool_result"])
    return unwrap(content, origin)


def unwrap(text: str, origin: str | None) -> str:
    return match[2] if origin == "peer" and (match := WRAPPED.match(text)) else text


def claude_backwards(path: Path, info: dict, live: bool) -> Iterator[dict]:
    results, counted = {}, set()
    later = None  # the told step yielded last, and whether it came from the queue
    printed = False
    for d in capped_lines(path, info):
        kind, at, uuid, queued = d.get("type"), d.get("timestamp"), d.get("uuid"), d.get("attachment") or {}
        from_queue = kind == "attachment" and queued.get("type") == "queued_command"
        if from_queue or kind == "user":
            if from_queue:
                text = unwrap(plain(queued.get("prompt")), (queued.get("origin") or {}).get("kind"))
                step = told(text, at, uuid)
            elif d.get("isCompactSummary"):
                step = note(at, "Its memory filled up, so it carried on from a summary", uuid)
            else:
                content = (d.get("message") or {}).get("content")
                answers = [b for b in content if b["type"] == "tool_result"] if isinstance(content, list) else []
                live = live and (bool(answers) or bool(d.get("isMeta")) or is_aside(d))
                for b in answers:
                    results[b["tool_use_id"]] = (plain(b.get("content")), bool(b.get("is_error")), at)
                heard = claude_heard(d)
                step = told(heard, at, uuid)
                if heard.lstrip().startswith("<local-command-stdout>"):
                    printed = True  # so the command just before it was answered on the spot, without the agent
            if not step:
                continue
            if printed:
                step.pop("request", None)
                printed = False
            # A queued message is now and then also stored as a normal one right beside it.
            repeated = later and later[0] == step["text"] and later[1] != from_queue
            if step["kind"] == "told":
                later = (step["text"], from_queue)
            if not repeated:
                yield step
            continue
        if kind != "assistant":
            continue
        later = None
        message = d.get("message") or {}
        live = live and message.get("stop_reason") not in ("end_turn", "stop_sequence")
        content = message.get("content")
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content or []
        if d.get("isApiErrorMessage"):
            yield note(at, f"Stopped: {plain(blocks)}", uuid)
            continue
        usage = message.get("usage") or {}
        if info.get("context") is None and usage:
            info["context"] = tokens_held(usage)
        for i, b in reversed(list(enumerate(blocks))):
            id = f"{uuid}:{i}" if uuid else None
            if b["type"] == "text" and b["text"].strip():
                yield {"id": id, "kind": "said", "at": at, "text": clip(b["text"])}
            elif b["type"] == "thinking":
                # Every line of a message repeats the whole message's usage, so count it once.
                mid = message.get("id")
                tokens = (usage.get("output_tokens_details") or {}).get("thinking_tokens")
                if mid is not None and mid in counted:
                    tokens = None
                counted.add(mid)
                yield {"id": id, "kind": "thought", "at": at, "text": clip(b.get("thinking") or ""), "tokens": tokens}
            elif b["type"] == "tool_use":
                args = b.get("input") or {}
                result, failed, ended = results.get(b["id"], (None, False, None))
                title = describe_tool(b["name"], args)
                off = STOPPED if failed and CALLED_OFF.match(result) else None
                yield action(b["id"], at, b["name"], title, args, result, failed and not off, off, ended, live)


def claude_assignment(path: Path) -> str:
    """A subagent's opening messages are its orders."""
    texts = []
    for d in islice(whole_lines(path), 40):
        if d.get("type") == "assistant":
            break
        if d.get("type") == "user":
            texts.append(REMINDER.sub("", claude_heard(d)).strip())
    return clip("\n\n".join(t for t in texts if t))


def codex_steps(path: Path, active: bool = True) -> dict:
    info = {}
    return gather(codex_backwards(path, info, active), info)


def codex_heard(p: dict) -> str:
    kinds = (p.get("internal_chat_message_metadata_passthrough") or {}).get("content_item_kinds")
    blocks = [b for b in p["content"] if not re.match(r"</?image\b", b.get("text") or "")]
    text = plain(blocks)
    if kinds:
        if not any(k.startswith("user.") for k in kinds):
            return ""
    elif text.lstrip().startswith("<") and not text.lstrip().startswith(QUESTION_REPLY):
        return ""
    if text.lstrip().startswith(QUESTION_REPLY) and (match := WRAPPED.match(text)):
        try:
            return "\n\n".join(f"{r['question']}\n{r['answer']}" for r in json.loads(match[2]))
        except (ValueError, TypeError, KeyError):
            return match[2]
    return text


def codex_action(p: dict, at, result: str | None, ended, live: bool) -> dict:
    name, title = p["name"], codex_tool(p["name"])
    args = p.get("arguments") if p["type"] == "function_call" else p.get("input")
    if p["type"] == "function_call":
        try:
            parsed = json.loads(args or "{}")
        except json.JSONDecodeError:
            parsed = None
        args = parsed if isinstance(parsed, dict) else args
    if result is None and not live:
        return action(p["call_id"], at, name, title, args, None, True, "never finished", live=False)
    off = result is not None and result.startswith(NEVER_RAN)
    failed = result is not None and not off and result.startswith(("Script failed", "aborted"))
    background = result is not None and result.startswith("Script running with cell")
    outcome = STOPPED if off else "moved to the background" if background else None
    return action(p["call_id"], at, name, title, args, result, failed, outcome, ended)


def codex_backwards(path: Path, info: dict, live: bool) -> Iterator[dict]:
    results = {}
    for d in capped_lines(path, info):
        at, p = d.get("timestamp"), d.get("payload") or {}
        kind, id = p.get("type"), p.get("id")
        if d["type"] == "event_msg" and kind in ("task_started", "task_complete", "turn_aborted"):
            live = False  # everything older belongs to a turn that is over
        if d["type"] != "response_item":
            continue
        if kind in ("function_call_output", "custom_tool_call_output"):
            results[p["call_id"]] = (plain(p.get("output")), at)
        elif kind in ("function_call", "custom_tool_call"):
            yield codex_action(p, at, *results.get(p["call_id"], (None, None)), live)
        elif kind == "reasoning":
            yield {"id": id, "kind": "thought", "at": at, "text": clip(plain(p.get("summary"))), "tokens": None}
        elif kind == "agent_message":
            blocks = p.get("content") or []
            sender = f"Got a message from {p.get('author') or 'another agent'}"
            private = any(b.get("type") == "encrypted_content" for b in blocks)
            yield note(at, f"{sender}, contents private" if private else f"{sender}:\n{plain(blocks)}", id)
        elif kind == "message" and p.get("role") == "assistant":
            yield {"id": id, "kind": "said", "at": at, "text": clip(plain(p["content"]))}
        elif kind == "message" and p.get("role") == "user" and (step := told(codex_heard(p), at, id)):
            yield step


def opencode_steps(db: Path, session: str | None, active: bool = True) -> dict:
    info = {}
    return gather(opencode_backwards(db, session, info, active), info)


def opencode_action(b: dict, at, live: bool) -> dict:
    state = b.get("state") or {}
    tool, title, args = describe_opencode(b["name"], state.get("input") or {})
    result, failed = None, False
    if state.get("status") in ("completed", "error"):
        result = state.get("error") or state.get("content") or ""
        if isinstance(result, dict):
            result = result.get("message") or json.dumps(result, ensure_ascii=False)
        result = plain(result)
        failed = state["status"] == "error" or bool((state.get("metadata") or {}).get("exit"))
    times = b.get("time") or {}
    began, ended = times.get("created") or at, times.get("completed")
    return action(b.get("id"), began, tool, title, args, result, failed, ended=ended, live=live)


def newest_opencode(db: Path) -> str | None:
    newest = query(
        db,
        "select id from session_v2 where time_busy is not null and parent_id is null "
        "order by max(time_busy, coalesce(time_idle, 0)) desc limit 1",
    )
    return newest[0]["id"] if newest else None


def opencode_backwards(db: Path, session: str | None, info: dict, live: bool) -> Iterator[dict]:
    if session is None:
        session = newest_opencode(db)
        if session is None:
            return
    most = info.get("limit", MAX_STEPS)
    for n, (row, data) in enumerate(opencode_messages(db, session, most + 1)):
        if n == most:
            info["more"] = True
            return
        message, kind, at = row["id"], row["type"], row["time_created"]
        if kind == "user" and (step := told(data.get("text") or "", at, message)):
            yield step
        if kind != "assistant":
            continue
        if err := data.get("error"):
            yield note(at, f"Stopped: {err.get('message') or err.get('type') or 'unknown error'}", f"{message}:error")
        for i, b in reversed(list(enumerate(data.get("content") or []))):
            id, began = f"{message}:{i}", (b.get("time") or {}).get("created") or at
            if b["type"] == "reasoning":
                yield {"id": id, "kind": "thought", "at": began, "text": clip(b.get("text") or ""), "tokens": None}
            elif b["type"] == "text" and b["text"].strip():
                yield {"id": id, "kind": "said", "at": began, "text": clip(b["text"])}
            elif b["type"] == "tool":
                yield opencode_action(b, at, live)
        live = False  # only the newest reply can still be going


def only(paths, what: str) -> Path:
    found = list(paths)
    if not found:
        raise FileNotFoundError(f"there is no transcript for {what} yet")
    if len(found) > 1:
        raise FileNotFoundError(f"expected one transcript for {what}, found {len(found)}")
    return found[0]


def chosen_workflow(home: Path) -> dict:
    try:
        kept = Pictures(home).chosen()
    except NoPicture as e:
        return {"workflow": {"job": None, "name": "", "wrong": str(e)}}
    return {"workflow": {"job": kept["job"], "name": kept["name"]} if kept else None}


def read_brain(home: Path, worker: dict, transcript: Path | None = None) -> dict:
    """`worker` and `transcript` must come from the collector, never from the browser: they pick the file.

    Without `transcript` the file is searched for, which a session needs until its first message is saved.
    """
    if is_far(worker["id"]):
        return read_far(home, worker, transcript)
    source, _, rest = worker["id"].partition(":")
    if source == "codex-pid" or (worker.get("transcript") is False and not transcript):
        return {"steps": [], "context": None}
    active = worker.get("state", "working") in ("working", "waiting") and not worker.get("stale")
    if source == "claude":
        sid = rest.split(":")[0]
        path = transcript or only((home / ".claude/projects").glob(f"*/{sid}.jsonl"), "this session")
        return claude_steps(path, active)
    if source == "claude-sub":
        # Forking a session copies its subagents' files, so look only under the one it reports to.
        where = f"*/{worker['parent'].split(':')[1]}/subagents/**/agent-{rest}.jsonl"
        transcript = transcript or only((home / ".claude/projects").glob(where), "this subagent")
        brain, orders = claude_steps(transcript, active), claude_assignment(transcript)
        brain["task"] = orders or brain["task"]
        return brain | {"assignment": orders} if brain["more"] else brain
    if source == "codex":
        if not transcript:
            raise FileNotFoundError("the transcript of this session is not known")
        return codex_steps(transcript, active)
    if source == "opencode":
        return opencode_steps(home / ".local/share/opencode/opencode.db", rest or None, active)
    if source == "comfyui":
        return comfy_steps(int(rest)) | chosen_workflow(home)
    return {"steps": None}


def read_far(home: Path, worker: dict, transcript: Path | None) -> dict:
    """From the copies that Bullpen keeps of what runs on another computer. If that is out of reach, nobody knows
    whether what was still going there still is."""
    if not worker.get("stale"):
        return read_copies(home, worker, transcript)
    brain = read_copies(home, {k: v for k, v in worker.items() if k != "stale"}, transcript)
    if worker["kind"] == "opencode" and brain["steps"] and str(brain["steps"][-1]["id"]).startswith(progress.LIVE):
        live = brain["steps"].pop()
        brain["steps"].append(note(live["at"], f"When last seen: {live['title']}", live["id"]))
    for step in brain["steps"] or []:
        if step.get("running"):
            step |= {"running": False, "outcome": "was still going when last seen"}
    return brain


def read_copies(home: Path, worker: dict, transcript: Path | None) -> dict:
    here = copies(home, worker["id"])
    worker = worker | {"id": inner(worker["id"])} | ({"parent": inner(worker["parent"])} if "parent" in worker else {})
    source, _, rest = worker["id"].partition(":")
    if source == "claude-desk":
        return read_brain(here, worker | {"id": f"claude:{worker['session']}"}, transcript)
    if source == "opencode-desk":
        source, rest = "opencode", worker["session"]
    if source == "opencode" and worker.get("transcript") is not False:
        active = worker.get("state") in ("working", "waiting")
        brain = opencode_steps(transcript or here / "opencode" / f"{rest}.json", rest, active)
        if active:
            brain["steps"] += progress.read(here, worker["id"])["steps"]
        return brain
    if source in ("ollama", "comfyui"):
        return progress.read(here, worker["id"])
    return read_brain(here, worker, transcript) if source in ("claude", "claude-sub", "opencode") else {"steps": None}
