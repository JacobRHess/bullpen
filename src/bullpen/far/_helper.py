"""Runs on the other computer. Bullpen sends it over SSH into memory, so nothing is installed there.

It answers each line on its input with one line of JSON about the AIs there. With "wait" it holds the answer back for
up to that many seconds, until one of the files it read last time has changed. It only reads, and ends with the
connection. Only for mail between the agents it starts a program, the one that the user installed there for it. Needs
Linux and Python 3.9.
"""

import base64
import glob
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request

HOME = os.path.expanduser("~")
MOST = 4 << 20
STALE_SECONDS = 6 * 3600
SHELLS = {"bash", "sh", "zsh", "dash", "fish"}
START_SECONDS = 60
SESSION = (
    "pid",
    "sessionId",
    "cwd",
    "startedAt",
    "name",
    "status",
    "statusUpdatedAt",
    "waitingFor",
    "kind",
    "bridgeSessionId",
    "promptedAt",
)
MESSAGES = 60
TEXT = 6000
JOBS = 12
BUSY_SECONDS = 1800
MOST_BUSY = 8
TURNS = "/run/gpu-turns"
BAR = re.compile(r"\s*\d+%\|[^|]*\| *(\d+)/(\d+) \[")
TICKS = {}
SEEN = {}


def stamp(path):
    try:
        st = os.stat(path)
        return st.st_size, st.st_mtime_ns
    except OSError:
        return None


def watch(path):
    """To be called before the file is read, so that no change is missed."""
    SEEN[path] = stamp(path)
    return path


def wait(seconds):
    end = time.monotonic() + min(seconds, 5)
    while time.monotonic() < end and all(stamp(path) == was for path, was in SEEN.items()):
        time.sleep(0.1)


def read(path):
    with open(path, "rb") as f:
        return f.read()


def processes():
    boot = next(int(x.split()[1]) for x in read("/proc/stat").decode().splitlines() if x.startswith("btime"))
    found = {}
    for pid in filter(str.isdecimal, os.listdir("/proc")):
        try:
            stat, args = read(f"/proc/{pid}/stat").decode("utf-8", "replace"), read(f"/proc/{pid}/cmdline")
        except OSError:
            continue
        rest = stat.rpartition(")")[2].split()
        found[int(pid)] = {
            "name": stat[stat.index("(") + 1 : stat.rindex(")")],
            "parent": int(rest[1]),
            "terminal": int(rest[4]),
            "ticks": rest[19],
            "started": boot + int(rest[19]) / os.sysconf("SC_CLK_TCK"),
            "args": args.decode("utf-8", "replace").split("\0")[:-1],
        }
    return found


def local(port, path, body=None):
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", body and json.dumps(body).encode())
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=3) as answer:
        return json.load(answer)


def claude(procs, ask):
    sessions, doors = [], {}
    for path in glob.glob(f"{watch(f'{HOME}/.bullpen/windows')}/*-*"):
        name = os.path.basename(path)
        terminal, _, main = name.partition("-")
        if terminal.isdecimal() and main.isdecimal() and int(main) in procs:
            doors[int(terminal)] = name
    for path in glob.glob(f"{watch(f'{HOME}/.claude/sessions')}/*.json"):
        try:
            found = json.loads(read(watch(path)))
        except (OSError, ValueError):
            continue  # being rewritten right now, and read again with the next look
        p = procs.get(found.get("pid"))
        if not p or found.get("procStart", p["ticks"]) != p["ticks"]:
            continue
        busy = any(
            c["parent"] == found["pid"] and c["name"] in SHELLS and c["started"] - p["started"] > START_SECONDS
            for c in procs.values()
        )
        terminal = p["terminal"]
        more = {
            "shell": busy,
            "window": terminal != 0,
            "door": [doors[terminal], p["ticks"]] if terminal in doors else None,
        }
        sessions.append({k: found[k] for k in SESSION if k in found} | more)
    wanted = {s["sessionId"] for s in sessions} | set(ask["keep"])
    between = os.path.exists(f"{HOME}/.bullpen/claude-window.py")
    return {"sessions": sessions, "installed": bool(find("claude")), "between": between} | files(wanted, ask["have"])


def find(name):
    return shutil.which(
        name, path=f"{HOME}/.local/bin:{HOME}/.npm-global/bin:{HOME}/.opencode/bin:{os.environ.get('PATH', '')}"
    )


def files(sessions, have):
    """What is new in the transcripts of these sessions and of their subagents."""
    out, present, room = [], [], MOST
    for session in sorted(sessions):
        for main in glob.glob(f"{HOME}/.claude/projects/*/{glob.escape(session)}.jsonl")[:1]:
            folder = main[: -len(".jsonl")]
            paths = [("", main)]
            watch(f"{folder}/subagents")
            for path in glob.glob(f"{glob.escape(folder)}/subagents/**/*.json*", recursive=True):
                paths.append((os.path.relpath(path, folder), path))
            for path in glob.glob(f"{glob.escape(folder)}/workflows/*.json"):
                paths.append((os.path.relpath(path, folder), path))
            for name, path in paths:
                try:
                    st = os.stat(watch(path))
                except OSError:
                    continue
                if name and time.time() - st.st_mtime > STALE_SECONDS:
                    del SEEN[path]
                    continue
                key = f"{session}/{name}"
                present.append(key)
                at, stamp = have.get(key, (0, 0))
                if at == st.st_size and stamp == st.st_mtime_ns:
                    continue
                if st.st_size < at or path.endswith(".json"):
                    at = 0
                if room <= 0:
                    return {"files": out, "present": None, "more": True}
                with open(path, "rb") as f:
                    f.seek(at)
                    data = f.read(min(room, st.st_size - at))
                room -= len(data)
                out.append([key, at, st.st_mtime_ns, base64.b64encode(data).decode()])
                if at + len(data) < st.st_size:
                    return {"files": out, "present": None, "more": True}
    return {"files": out, "present": present, "more": False}


def ollama(procs, ask):
    if not any(p["name"] == "ollama" for p in procs.values()):
        return None
    loaded = {m["name"]: m for m in local(11434, "/api/ps")["models"]}
    runners = {}
    for p in procs.values():
        args = p["args"]
        if p["name"].startswith("llama-server") and "--model" in args and "--port" in args:
            runners[os.path.basename(args[args.index("--model") + 1])] = int(args[args.index("--port") + 1])
    out = []
    for m in local(11434, "/api/tags")["models"]:
        if m.get("remote_host") or m.get("remote_model") or "completion" not in m.get("capabilities", ["completion"]):
            continue
        now, busy, slot, loading = loaded.get(m["name"]), None, None, False
        if now or len(runners) > len(loaded):
            port = runners.get(blob(m["name"], m["digest"]))
            try:
                slots = [s for s in local(port, "/slots") if s["is_processing"]] if port else None
                busy = None if slots is None else bool(slots)
                slot = figures(slots[0]) if slots else None
            except urllib.error.HTTPError as e:
                loading = e.code == 503
            except (OSError, ValueError):
                pass  # it says nothing about this one, and the page shows that
        out.append(
            {
                "name": m["name"],
                "size": m["size"],
                "loaded": bool(now),
                "loading": loading,
                "busy": busy,
                "slot": slot,
                "memory": now and now["size_vram"],
                "room": now and now.get("context_length"),
            }
        )
    return out


def figures(slot):
    """How far it is. Older versions say less, and then only that it is busy is known."""
    if not {"id_task", "next_token", "n_prompt_tokens_processed", "n_prompt_tokens_cache"} <= slot.keys():
        return None
    next_token = slot["next_token"]
    return {
        "task": slot["id_task"],
        # Its n_prompt_tokens also counts what it has written since.
        "prompt": slot["n_prompt_tokens_cache"] + slot["n_prompt_tokens_processed"],
        "kept": slot["n_prompt_tokens_cache"],
        "wrote": (next_token[0] if isinstance(next_token, list) else next_token)["n_decoded"],
    }


BLOBS = {}


def blob(name, digest):
    """The file that a model runs from, which its runner is started with."""
    if digest not in BLOBS:
        found = re.search(r"^FROM (.*)$", local(11434, "/api/show", {"model": name})["modelfile"], re.M)
        BLOBS[digest] = found and os.path.basename(found[1].strip())
    return BLOBS[digest]


def opencode(procs, ask):
    running = {
        pid: p for pid, p in procs.items() if p["args"] and os.path.basename(p["args"][0]).startswith("opencode")
    }
    alone = [p for p in running.values() if p["parent"] not in running]
    windows = [p for p in alone if p["args"][1:2] not in (["run"], ["serve"])]
    installed = bool(find("opencode"))
    if not windows and not installed:
        return None
    started = int(min((p["started"] for p in windows), default=0) * 1000)
    found = {"windows": len(windows), "started": started, "sessions": [], "installed": installed}
    path = f"{HOME}/.local/share/opencode/opencode.db"
    if not os.path.exists(path):
        return found
    watch(path)
    watch(f"{path}-wal")
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=2)
    try:
        db.row_factory = sqlite3.Row
        doors = [(option(p["args"], "--session", "-s"), option(p["args"], "--port")) for p in windows]
        mine = ask["opencode_desk"]
        recent = time.time() * 1000 - BUSY_SECONDS * 1000
        mains = "parent_id is null and time_updated >= ? and id is not ? order by time_updated desc limit ?"
        # A window shows one conversation, but `opencode web` and scripts can have several at work.
        lately = some(db, mains, max(started, recent), mine, 5 * MOST_BUSY) if windows else []
        rows = [r for r in lately if at_work(newest(db, r["id"]))][:MOST_BUSY]
        spare = some(db, mains, started, mine, len(windows) + len(rows)) if windows else []
        rows += [r for r in spare if r not in rows][: max(0, len(windows) - len(rows))]
        for session in [s for s, _ in doors if s and s != mine]:
            if len(rows) < len(windows) and session not in [r["id"] for r in rows]:
                rows += some(db, "id = ?", session)
        for one in dict.fromkeys([mine, *ask.get("opencode_more", [])]):
            rows = [r for r in rows if r["id"] != one] + some(db, "id = ?", one)
        bosses, below = {}, [r["id"] for r in rows]
        while below:
            known = [*(r["id"] for r in rows), *bosses]
            holes = ",".join("?" * len(below))
            subs = some(db, f"parent_id in ({holes}) and time_updated >= ? limit 50", *below, recent)
            subs = [r for r in subs if r["id"] not in known and at_work(newest(db, r["id"]))][:MOST_BUSY]
            bosses.update((r["id"], r["parent_id"]) for r in subs)
            rows += subs
            below = [r["id"] for r in subs] if len(bosses) < MOST_BUSY else []
        for r in rows:
            messages = db.execute(
                "select id, time_created, data from message where session_id = ? order by time_created desc limit ?",
                (r["id"], MESSAGES),
            ).fetchall()
            said, busy = json.loads(messages[0]["data"]) if messages else {}, at_work(messages[0] if messages else None)
            model = said.get("modelID") or (said.get("model") or {}).get("modelID")
            # With several windows, only the command line tells which one has this conversation.
            ports = [port for s, port in doors if len(doors) == 1 or s == r["id"]]
            port = int(ports[0]) if ports and (ports[0] or "").isdecimal() else None
            session = dict(r) | {"busy": busy, "model": model, "messages": None}
            session |= {"port": port, "agent": said.get("agent")}
            session["asked"] = next(
                (m["time_created"] for m in messages if json.loads(m["data"])["role"] == "user"), None
            )
            stamp = db.execute("select max(time_updated) from part where session_id = ?", (r["id"],)).fetchone()[0]
            session["stamp"] = [stamp, len(messages), busy]
            if ask["opencode"].get(r["id"]) != session["stamp"]:
                session["messages"] = [message(db, m) for m in messages]
            found["sessions"].append(session)
        return found
    finally:
        db.close()


def some(db, which, *values):
    columns = "id, parent_id, title, directory, time_created, time_updated"
    return db.execute(f"select {columns} from session where {which}", values).fetchall()


def newest(db, session):
    return db.execute(
        "select time_created, data from message where session_id = ? order by time_created desc limit 1", (session,)
    ).fetchone()


def at_work(message):
    """Whether its newest message is a reply that has not ended, or a question asked just now."""
    data = json.loads(message["data"]) if message else {}
    if data.get("role") == "user":
        return time.time() * 1000 - message["time_created"] < 600_000
    return data.get("role") == "assistant" and not (data.get("time") or {}).get("completed")


def option(args, *names):
    for n, arg in enumerate(args):
        name, equals, value = arg.partition("=")
        if name in names:
            return value if equals else "".join(args[n + 1 : n + 2])
    return None


def message(db, m):
    """In the shape of a newer OpenCode, which is the one that Bullpen reads."""
    data = json.loads(m["data"])
    parts = [
        json.loads(p["data"])
        for p in db.execute("select data from part where message_id = ? order by time_created, id", (m["id"],))
    ]
    out = {"id": m["id"], "type": data["role"], "time_created": m["time_created"], "data": {}}
    if data["role"] == "user":
        texts = [p["text"] for p in parts if p["type"] == "text" and not p.get("synthetic")]
        out["data"]["text"] = "\n".join(texts)[:TEXT]
        return out
    content = out["data"]["content"] = []
    for p in parts:
        time = (p.get("state") or p).get("time") or {}
        times = {"created": time.get("start"), "completed": time.get("end")}
        if p["type"] in ("text", "reasoning"):
            content.append({"type": p["type"], "text": p["text"][:TEXT], "time": times})
        elif p["type"] == "tool":
            state = p["state"]
            args = state.get("input")
            args = {k: v[:TEXT] if isinstance(v, str) else v for k, v in args.items()} if isinstance(args, dict) else {}
            said = {"status": state["status"], "input": args}
            for of, to in (("output", "content"), ("error", "error")):
                if isinstance(state.get(of), str):
                    said[to] = state[of][:TEXT]
            content.append({"type": "tool", "id": p.get("callID"), "name": p["tool"], "state": said, "time": times})
    if error := data.get("error"):
        out["data"]["error"] = {"message": str((error.get("data") or {}).get("message") or error.get("name"))[:500]}
    return out


def comfyui(procs, ask):
    for pid, p in procs.items():
        script = next((a for a in p["args"][1:] if a.endswith("main.py")), None)
        if not script or not p["name"].startswith("python"):
            continue
        try:
            folder = os.path.dirname(os.path.join(os.readlink(f"/proc/{pid}/cwd"), script))
        except OSError:
            continue
        if not os.path.basename(folder).lower().startswith("comfyui"):
            continue
        given = re.search(r"--port[=\0](\d+)", "\0".join(p["args"]))
        port = int(given[1]) if given else 8188
        queue = local(port, "/queue")
        running, waiting = queue["queue_running"], queue["queue_pending"]
        found = {"started": p["started"], "running": len(running), "waiting": len(waiting), "jobs": None}
        found["bar"] = bar(port) if running else None
        state = [pid, *(e[1] for e in running), "then", *sorted(e[1] for e in waiting)]
        if ask["comfyui"] != state:
            found.update(jobs=jobs(port, running), stamp=state)
        return found
    return None


def bar(port):
    """How far the running job is: [step, of]. ComfyUI tells it only to whoever queued the job, and to its log."""
    try:
        said = [e["m"] for e in local(port, "/internal/logs/raw")["entries"]]
    except urllib.error.HTTPError:
        return None  # an older one
    for line in reversed(said):
        if "Prompt executed in" in line:
            return None
        if found := BAR.match(line):
            return [int(found[1]), int(found[2])]
    return None


def turns(procs, ask):
    """Who has the graphics chip, where a gate has chats and ComfyUI take turns with locks. ComfyUI tries again and
    again for its lock and never shows as waiting."""
    inodes = {os.stat(path).st_ino: os.path.basename(path) for path in glob.glob(f"{TURNS}/*.lock")}
    if not inodes:
        return None
    found = {"pictures_run": False, "chats_wait": False}
    for line in read("/proc/locks").decode().splitlines():
        lock = re.match(r"\d+: (-> )?FLOCK +ADVISORY +(READ|WRITE) \d+ \w+:\w+:(\d+) ", line)
        name = lock and inodes.get(int(lock[3]))
        if name == "gpu.lock" and lock[2] == "WRITE" and not lock[1]:
            found["pictures_run"] = True
        elif name in ("gpu.lock", "due.lock") and lock[1] and lock[2] == "READ":
            found["chats_wait"] = True
    return found


def jobs(port, running):
    done = []
    for id, job in local(port, f"/history?max_items={JOBS}").items():
        messages = job["status"]["messages"]
        files = [f for out in job["outputs"].values() for f in out.get("images", [])]
        error = next((m[1].get("exception_message") for m in messages if m[0] == "execution_error"), None)
        events = [[name, said["timestamp"]] for name, said in messages if "timestamp" in said]
        done.append({"id": id, "events": events, "words": words(job["prompt"][2]), "error": error and str(error)[:500]})
        done[-1]["pictures"] = len(files)
    now = [{"id": e[1], "at": e[3].get("create_time"), "words": words(e[2])} for e in running]
    return {"done": done, "running": now}


def words(workflow):
    inputs = [i for node in workflow.values() for i in node.get("inputs", {}).items()]
    return [v[:TEXT] for k, v in inputs if k in ("text", "prompt", "text_g", "text_l") and isinstance(v, str)][:20]


def machine(procs, ask):
    for card in glob.glob("/sys/class/drm/card*/device/gpu_busy_percent"):
        folder = os.path.dirname(card)
        # A chip that shares the computer's memory has most of it here and not in vram.
        used, total = (
            sum(int(read(f"{folder}/mem_info_{kind}_{what}")) for kind in ("vram", "gtt")) for what in ("used", "total")
        )
        return {"busy": int(read(card)), "used": used, "total": total}
    return None


def system(procs, ask):
    fields = [int(x) for x in read("/proc/stat").splitlines()[0].split()[1:9]]
    now, before = (sum(fields), fields[3] + fields[4]), TICKS.get("cpu")
    TICKS["cpu"] = now
    memory = {
        k: int(v.split()[0]) * 1024 for k, v in (x.split(":", 1) for x in read("/proc/meminfo").decode().splitlines())
    }
    # The first look has nothing to compare with.
    cpu = 100 * (1 - (now[1] - before[1]) / (now[0] - before[0])) if before and now[0] > before[0] else None
    if cpu is not None:
        cpu = min(100, max(0, cpu))  # the kernel may count waiting time backwards
    return {"cpu": cpu, "used": memory["MemTotal"] - memory["MemAvailable"], "total": memory["MemTotal"]}


def mail(procs, ask):
    folder = f"{HOME}/.bullpen/mail-server"
    if not os.path.isdir(folder):
        return {"installed": False}
    # An older one knows nothing of the hour that agents may talk, so nothing is carried to it or from it.
    if not os.path.exists(f"{folder}/bullpen/mail/talks.py"):
        return {"installed": True, "outdated": True}
    command = [sys.executable, "-I", folder, "--computer", ask["computer"], "exchange"]
    done = subprocess.run(command, input=json.dumps(ask["mail"]).encode(), capture_output=True, timeout=15)
    if done.returncode:
        raise RuntimeError(done.stderr.decode("utf-8", "replace").strip()[-200:])
    return json.loads(done.stdout) | {"installed": True}


def main():
    only = {"load": (machine, system), "mail": (mail,)}
    for line in sys.stdin:
        ask, answer, errors = json.loads(line), {}, {}
        looks = only.get(ask.get("only"))
        wait(ask.get("wait") or 0)
        if not looks:
            SEEN.clear()
        procs = {} if looks else processes()
        for look in looks or (claude, ollama, opencode, comfyui, turns, machine, system):
            try:
                answer[look.__name__] = look(procs, ask)
            except Exception as e:  # said on the page, and the others still count
                errors[look.__name__] = f"{type(e).__name__}: {e}"[:300]
        print(json.dumps(answer | {"errors": errors}), flush=True)


if __name__ == "__main__":
    main()
