"""Read the end of append-only JSONL transcripts without loading whole files."""

import json
import os
from collections.abc import Iterator
from pathlib import Path

from .files import open_shared

# Most looks need only the last few lines, so the first read is small and each one after it twice as long.
FIRST, CHUNK = 32 * 1024, 256 * 1024


# What a slash command or a "!" command leaves behind. Nobody spoke to the agent.
ASIDES = ("<command-name>", "<local-command", "<bash-")


def lines_backwards(path: Path) -> Iterator[dict]:
    with open_shared(path) as f:
        f.seek(0, os.SEEK_END)
        pos = f.tell()
        pieces = []  # of the line that began before this chunk, last piece first
        last = True
        step = FIRST
        while pos > 0:
            size = min(step, pos)
            step = min(step * 2, CHUNK)
            pos -= size
            f.seek(pos)
            parts = f.read(size).split(b"\n")
            if len(parts) == 1:
                pieces.append(parts[0])
                continue
            parts[-1] += b"".join(reversed(pieces))
            pieces = [parts[0]]
            for line in reversed(parts[1:]):
                if line.strip():
                    try:
                        yield json.loads(line)
                    except ValueError:
                        # The writer may be mid-append, even inside a character. Only the final line can be partial.
                        if not last:
                            raise
                    last = False
        rest = b"".join(reversed(pieces))
        if rest.strip():
            try:
                yield json.loads(rest)
            except ValueError:
                if not last:
                    raise


def whole_lines(path: Path) -> Iterator[dict]:
    """Oldest first, leaving out a last line that is still being written."""
    with open_shared(path) as f:
        for line in f:
            if line.endswith(b"\n") and line.strip():
                yield json.loads(line)


def first_timestamp(path: Path, skip_user: bool = True) -> str | None:
    """When a subagent started.

    A workflow opens its agents' transcripts with the user's own request, which keeps its older time. The first
    entry that is not from the user is stamped at the launch.
    """
    for d in whole_lines(path):
        if d.get("timestamp") and not (skip_user and d.get("type") == "user"):
            return d["timestamp"]
    return None


def is_aside(d: dict) -> bool:
    content = (d.get("message") or {}).get("content")
    if isinstance(content, list):
        content = next((b.get("text") for b in content if b.get("type") == "text"), None)
    return isinstance(content, str) and content.lstrip().startswith(ASIDES)


CODEX_TOOLS = {
    "exec": "Running a script",
    "wait": "Waiting for a script",
    "send_message": "Messaging another agent",
    "followup_task": "Giving another agent more work",
    "spawn_agent": "Delegating",
}


def codex_tool(name: str) -> str:
    return CODEX_TOOLS.get(name, f"Using {name.replace('_', ' ')}")


OPENCODE_TOOLS = {
    "bash": "Bash",
    "shell": "Bash",
    "read": "Read",
    "edit": "Edit",
    "write": "Write",
    "grep": "Grep",
    "glob": "Glob",
    "webfetch": "WebFetch",
    "websearch": "WebSearch",
    "question": "AskUserQuestion",
}
OPENCODE_ARGS = {
    "filePath": "file_path",
    "oldString": "old_string",
    "newString": "new_string",
    "replaceAll": "replace_all",
}


def describe_opencode(name: str, args) -> tuple[str, str, dict]:
    """OpenCode's own names for a tool and its input, turned into the ones Claude Code uses. Name, title, input."""
    tool = OPENCODE_TOOLS.get(name, name)
    if isinstance(args, dict):
        args = {OPENCODE_ARGS.get(k, k): v for k, v in args.items()}
        if tool in ("Read", "Edit", "Write") and "path" in args:
            args["file_path"] = args.pop("path")
    return tool, describe_tool(tool, args), args


def describe_tool(name: str, args) -> str:
    # A model wrote the arguments, so any of them can be missing or of the wrong type.
    args = {k: v for k, v in args.items() if isinstance(v, str)} if isinstance(args, dict) else {}
    if name in ("Bash", "PowerShell"):
        return args.get("description") or "Running a command"
    if name in ("Edit", "Write", "NotebookEdit", "Read"):
        path = args.get("file_path") or args.get("notebook_path") or ""
        verb = "Reading" if name == "Read" else "Editing"
        return f"{verb} {path.replace('\\', '/').rsplit('/', 1)[-1]}".strip()
    if name in ("Grep", "Glob"):
        return "Searching files"
    if name in ("WebSearch", "WebFetch"):
        return "Browsing the web"
    if name in ("Agent", "Task"):
        return f"Delegating: {args.get('description') or 'a task'}"
    if name == "AskUserQuestion":
        return "Asking you a question"
    if name.startswith("mcp__"):
        return f"Using {name.split('__')[1].replace('_', ' ').replace('-', ' ')}"
    return f"Using {name}"


def tokens_held(usage: dict) -> int:
    """How much of the conversation the model had in mind for one message."""
    return sum(usage.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))


def claude_tail(path: Path, max_lines: int = 400) -> dict:
    """Latest model and the tool call still in flight, if any. A session moved to another one says where it went.

    `turn_over` is whether the newest turn has ended, and `at` when anyone last said or did something.
    """
    model = activity = continued_in = at = turn_over = context = None
    answered: set[str] = set()
    seen_tool = settled = conversed = False
    for n, d in enumerate(lines_backwards(path)):
        if n > max_lines or (model and settled):
            break
        if d.get("type") == "continued-in" and not conversed:
            continued_in = continued_in or d["continuedInSessionId"]
        if turn_over is None and d.get("type") == "system" and d.get("subtype") == "turn_duration":
            turn_over = True
        if d.get("type") not in ("user", "assistant"):
            continue
        conversed = True
        message = d.get("message") or {}
        if d["type"] == "assistant" or not is_aside(d):
            at = at or d.get("timestamp")
            if turn_over is None:
                turn_over = message.get("stop_reason") in ("end_turn", "stop_sequence")
        content = message.get("content")
        blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
        if d["type"] == "user":
            results = {b["tool_use_id"] for b in blocks if b.get("type") == "tool_result"}
            answered |= results
            # Parallel calls sit together, so a result older than a call belongs to an earlier round.
            settled = settled or seen_tool or not results
            continue
        if not d.get("isApiErrorMessage"):
            model = model or message.get("model")
            context = context or tokens_held(message.get("usage") or {}) or None
        if settled:
            continue
        for b in reversed(blocks):
            if b.get("type") == "tool_use" and b["id"] not in answered:
                activity = describe_tool(b["name"], b.get("input") or {})
                settled = True
                break
            seen_tool = seen_tool or b.get("type") == "tool_use"
    return {
        "model": model,
        "context": context,
        "activity": activity,
        "continued_in": continued_in,
        "turn_over": bool(turn_over),
        "at": at,
    }


def codex_tail(path: Path) -> dict:
    """Whether the newest Codex turn is still open, when that changed, and its unanswered tool call.

    `asking` is when a blocking question to the user was put, if it is unanswered. Codex writes nothing to disk
    when it asks for approval, so that cannot be told apart from a tool that is still running.
    """
    tool = asking = None
    answered: set[str] = set()
    for d in lines_backwards(path):
        payload = d.get("payload") or {}
        kind = payload.get("type")
        if d["type"] == "response_item" and kind in ("function_call_output", "custom_tool_call_output"):
            answered.add(payload["call_id"])
        if d["type"] == "response_item" and kind in ("function_call", "custom_tool_call"):
            if payload["call_id"] not in answered:
                tool = tool or payload["name"]
                if payload["name"] == "request_user_input":
                    asking = asking or d["timestamp"]
        if d["type"] == "event_msg" and kind in ("task_started", "task_complete", "turn_aborted"):
            busy = kind == "task_started"
            return {
                "busy": busy,
                "at": d["timestamp"],
                "tool": tool if busy else None,
                "asking": asking if busy else None,
            }
    return {"busy": False, "at": None, "tool": None, "asking": None}
