"""What Bullpen can do to the AI programs of a computer: a fixed list, each entry one step, and a look afterwards.

On another computer it runs behind the text of far/_helper.py, sent over SSH into memory, and answers each line on its
input with one line of JSON. For this PC the same functions are called with its own ports. No order carries a command:
units and acts are looked up here, and a model name only ever goes into the body of a request. Needs Python 3.9.
"""

import datetime
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

from bullpen.far import _helper as helper

OLLAMA, AGENTS, COMFY, WEB = 11434, 11436, 8188, 4096
UNITS = {"comfyui": "comfyui.service", "claude-remote": "claude-remote.service", "opencode": "opencode-web.service"}
WATCHED = {"ollama": "ollama.service", "gate": "gpu-turns.service", "agents": "ollama-agents.service"}
WATCHED.update({"docker": "docker.service", "ssh": "ssh.service", "tailscale": "tailscaled.service"})
DOORS = {"comfyui": (COMFY, "/system_stats"), "opencode": (WEB, "/")}
SHOWN = "Id,LoadState,ActiveState,SubState,Result,NRestarts,MemoryCurrent,ActiveEnterTimestamp"
UP_SECONDS, STEADY_SECONDS, DOWN_SECONDS, FREE_SECONDS = 90, 6, 3, 20
# The gate lets a request wait 600 seconds for its turn, and a large model needs time to be read after that.
MODEL_SECONDS = 900
PAUSE = 0.5
MODEL = re.compile(r"[\w.:/-]{1,120}", re.A)


def web(port, path, body=None, seconds=4):
    """The body of an answer. Never through a proxy: that would send the question elsewhere."""
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data, {"Content-Type": "application/json"})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=seconds) as answer:
        return answer.read()


def ask(port, path, body=None, seconds=4):
    return json.loads(web(port, path, body, seconds) or b"null")


def wait(true, seconds):
    end = time.monotonic() + seconds
    while not (found := true()) and time.monotonic() < end:
        time.sleep(PAUSE)
    return found


def said(error):
    """Why a program refused, in its own words."""
    try:
        return str(json.loads(error.read(2000))["error"])[:300]
    except (ValueError, KeyError, TypeError, OSError):
        return f"it answered {error.code}"


# Ollama --------------------------------------------------------------------------------------------------------


def loaded(port):
    now, found = time.time(), {}
    for m in ask(port, "/api/ps")["models"]:
        until = re.sub(r"(\.\d{6})\d+", r"\1", m.get("expires_at") or "").replace("Z", "+00:00")
        left = datetime.datetime.fromisoformat(until).timestamp() - now if until else None
        found[m["name"]] = {"left": left, "memory": m["size"], "chip": m["size_vram"], "room": m.get("context_length")}
    return found


def models(port):
    here = loaded(port)
    listed = [m for m in ask(port, "/api/tags")["models"] if not m.get("remote_host") and not m.get("remote_model")]
    listed = [m for m in listed if "completion" in m.get("capabilities", ["completion"])]
    return [{"name": m["name"], "size": m["size"], "loaded": here.get(m["name"])} for m in listed]


def model(port, act, name, reads=None):
    """Without a prompt Ollama only loads, and with keep_alive 0 only unloads, once it has finished its answers.
    reads is the most tokens it is loaded for. With its own setting it can take many times its size."""
    if not MODEL.fullmatch(name):
        return {"state": "failed", "why": "That is no name of a model."}
    began = time.monotonic()
    body = {"model": name, "stream": False}
    if act == "unload":
        body["keep_alive"] = 0
    try:
        if act == "load" and reads:
            shown = ask(port, "/api/show", {"model": name}, 20)
            own = re.search(r"^num_ctx\s+(\d+)", str(shown.get("parameters") or ""), re.M)
            body["options"] = {"num_ctx": min(int(own[1]), reads) if own else reads}
        ask(port, "/api/generate", body, MODEL_SECONDS)
    except urllib.error.HTTPError as e:
        return {"state": "failed", "why": f"Ollama refused: {said(e)}"}
    except TimeoutError:
        return {"state": "unsure", "why": "Ollama did not answer in time. It may still do it."}
    want = act == "load"
    if not wait(lambda: (name in loaded(port)) == want, FREE_SECONDS):
        why = "Ollama said yes, but the model is not in its list." if want else "Ollama still has it. It may be in use."
        return {"state": "failed" if want else "unsure", "why": why}
    return {"state": "done", "seconds": time.monotonic() - began, "model": loaded(port).get(name)}


# ComfyUI -------------------------------------------------------------------------------------------------------


def comfy(port):
    queue, stats = ask(port, "/queue"), ask(port, "/system_stats")
    running, waiting = queue["queue_running"], queue["queue_pending"]
    cards = stats.get("devices") or []
    return {
        "running": [str(e[1]) for e in running][:20],
        "since": min((e[3]["create_time"] / 1000 for e in running if e[3].get("create_time")), default=None),
        "waiting": [str(e[1]) for e in waiting][:500],
        "holds": sum(c["torch_vram_total"] for c in cards) if cards else None,
    }


def comfyui(port, act, job=None):
    began = time.monotonic()
    before = comfy(port)
    if act == "free":
        web(port, "/free", {"unload_models": True, "free_memory": True})
        if before["running"]:
            return {"state": "unsure", "why": "ComfyUI does it when the picture that it is making is done."}
        least = [before["holds"] or 0]

        def smaller():
            least[0] = min(least[0], comfy(port)["holds"] or 0)
            return least[0] < (before["holds"] or 0)

        if before["holds"] is None:
            return {"state": "unsure", "why": "ComfyUI does not say how much memory it holds."}
        if not wait(smaller, FREE_SECONDS):
            return {"state": "unsure", "why": "ComfyUI holds as much as before.", "holds": before["holds"]}
        time.sleep(PAUSE)
        now = comfy(port)["holds"]
        return {"state": "done", "seconds": time.monotonic() - began, "before": before["holds"], "holds": now}
    if act == "job":
        if job not in before["running"]:
            return {"state": "failed", "why": "That job had ended already, so nothing was stopped."}
        # With its id, a picture that has begun in the meantime goes on.
        web(port, "/interrupt", {"prompt_id": job})
        if not wait(lambda: job not in comfy(port)["running"], FREE_SECONDS):
            return {"state": "unsure", "why": "ComfyUI was told, but the job still runs."}
        return {"state": "done", "seconds": time.monotonic() - began}
    if act == "queue":
        web(port, "/queue", {"clear": True})
        left = [id for id in before["waiting"] if id in comfy(port)["waiting"]]
        if left:
            return {"state": "failed", "why": f"{len(left)} of {len(before['waiting'])} still wait."}
        return {"state": "done", "seconds": time.monotonic() - began, "count": len(before["waiting"])}
    raise ValueError("not on the list")


# The services of a Linux computer -------------------------------------------------------------------------------


def control(*args, seconds=20):
    done = subprocess.run(["systemctl", *args], capture_output=True, text=True, timeout=seconds, env=surroundings())
    return done.returncode, done.stdout, done.stderr


def surroundings():
    # Without it systemctl does not find the services of the user when nobody sits at the computer.
    return {"XDG_RUNTIME_DIR": f"/run/user/{os.getuid()}", "LC_ALL": "C", **os.environ}


def units(names, *mine):
    """What systemd says of each of them, by the key that Bullpen has for it."""
    code, out, err = control(*mine, "show", *names.values(), "-p", SHOWN, "--timestamp=unix")
    if code:
        raise OSError(err.strip()[-200:] or "systemctl gave no answer")
    found, now = {}, time.time()
    for key, block in zip(names, out.strip().split("\n\n")):  # noqa: B905 (Python 3.9)
        said = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        at = said.get("ActiveEnterTimestamp", "").lstrip("@")
        memory = said.get("MemoryCurrent", "")
        found[key] = {
            "there": said.get("LoadState") == "loaded",
            "state": said.get("ActiveState"),
            "sub": said.get("SubState"),
            "result": said.get("Result"),
            "restarts": int(said.get("NRestarts") or 0),
            "memory": int(memory) if memory.isdecimal() and int(memory) < 1 << 50 else None,
            "for": now - int(at) if at.isdecimal() and int(at) and said.get("ActiveState") == "active" else None,
        }
    return found


def answers(key):
    port, path = DOORS[key]
    try:
        web(port, path, seconds=3)
        return True
    except urllib.error.HTTPError:
        return True
    except (OSError, ValueError):
        return False


def last_words(unit):
    done = subprocess.run(
        ["journalctl", "--user", "-u", unit, "-n", "3", "-o", "cat", "--no-pager"],
        capture_output=True,
        text=True,
        timeout=10,
        env=surroundings(),
    )
    return " ".join(done.stdout.split())[-300:]


def unit(key, act):
    name, began = UNITS[key], time.monotonic()
    if act not in ("start", "stop", "restart"):
        raise ValueError("not on the list")
    code, _, err = control("--user", act, name, seconds=120)
    if code:
        why = " ".join(err.split())[-200:]
        return {"state": "failed", "why": f"systemd refused: {why}", "log": last_words(name)}

    def now():
        return units({key: name}, "--user")[key]

    if act == "stop":
        time.sleep(DOWN_SECONDS)
        if now()["state"] not in ("inactive", "failed"):
            return {"state": "failed", "why": f"It is {now()['state']} again."}
        return {"state": "done", "seconds": time.monotonic() - began}
    first = now()["restarts"]
    if key in DOORS:
        wait(lambda: answers(key) or now()["state"] == "failed" or now()["restarts"] > first, UP_SECONDS)
        up, seconds = answers(key), time.monotonic() - began
    else:
        time.sleep(STEADY_SECONDS)
        up, seconds = True, time.monotonic() - began
    seen = now()
    if seen["state"] == "active" and seen["restarts"] == first and up:
        return {"state": "done", "seconds": seconds, "answers": key in DOORS}
    if seen["state"] in ("active", "activating") and seen["restarts"] == first:
        return {"state": "unsure", "why": f"It runs, but did not answer within {UP_SECONDS} seconds."}
    return {"state": "failed", "why": "It ended again right away.", "log": last_words(name)}


# What there is --------------------------------------------------------------------------------------------------


def tried(look, *args):
    try:
        return look(*args), None
    except Exception as e:  # said on the page, and the rest still counts
        return None, f"{type(e).__name__}: {e}"[:200]


def ollama_settings():
    """How many models it keeps at once. Only this one setting is taken out of what systemd shows."""
    _, out, _ = control("show", WATCHED["ollama"], "-p", "Environment")
    found = re.search(r"\bOLLAMA_MAX_LOADED_MODELS=(\d+)", out)
    return int(found[1]) if found else None


def guests():
    """The virtual machines that run. Asking VirtualBox itself could start its service."""
    found = []
    for p in helper.processes().values():
        if p["name"] in ("VBoxHeadless", "VirtualBoxVM", "VirtualBox") and "--comment" in p["args"]:
            found.append(p["args"][p["args"].index("--comment") + 1][:60])
    return sorted(set(found))


def containers():
    form = ["docker", "ps", "--format", "{{.Names}}|{{.Status}}"]
    done = subprocess.run(form, capture_output=True, text=True, timeout=5, check=True)
    return [line[:120].split("|", 1) for line in done.stdout.splitlines()][:20]


def folders():
    work = f"{helper.HOME}/work"
    if not os.path.isdir(work):
        return []
    return ["", *sorted(d.name for d in os.scandir(work) if d.is_dir() and not d.name.startswith("."))][:60]


def tools():
    """Which agents can be asked something there. Whether one is logged in shows in a file that is not read."""
    logins = {"claude": ".claude/.credentials.json", "codex": ".codex/auth.json"}
    return {
        name: "no" if not helper.find(name) else "out" if not os.path.exists(f"{helper.HOME}/{file}") else "yes"
        for name, file in {**logins, "opencode": ""}.items()
    }


def everything():
    looks = {
        "units": (units, UNITS, "--user"),
        "system": (units, WATCHED),
        "models": (models, OLLAMA),
        "most": (ollama_settings,),
        "agents": (loaded, AGENTS),
        "guests": (guests,),
        "containers": (containers,),
        "folders": (folders,),
        "tools": (tools,),
        "chip": (helper.machine, None, None),
        "memory": (helper.system, None, None),
        "turns": (helper.turns, None, None),
    }
    found, errors = {}, {}
    for name, (look, *args) in looks.items():
        found[name], error = tried(look, *args)
        if error:
            errors[name] = error
    # A service that is off is no error, and then nobody listens there.
    if ((found["units"] or {}).get("comfyui") or {}).get("state") == "active":
        found["comfy"], error = tried(comfy, COMFY)
        errors.update({"comfy": error} if error else {})
    procs = helper.processes()
    seen, error = tried(helper.ollama, procs, None)
    found["busy"] = {m["name"]: m["busy"] for m in seen or [] if m["loaded"]}
    return {**found, "errors": errors}


ACTS = {
    "look": everything,
    "unit": lambda order: unit(order["what"], order["act"]),
    "model": lambda order: model(OLLAMA, order["act"], order["what"], order.get("reads")),
    "comfyui": lambda order: comfyui(COMFY, order["act"], order.get("job")),
}


def main():
    for line in sys.stdin:
        order = json.loads(line)
        act = ACTS[order["do"]]
        try:
            answer = act() if order["do"] == "look" else act(order)
        except Exception as e:  # the other side has to hear of it
            answer = {"state": "unsure", "why": f"{type(e).__name__}: {e}"[:300]}
        print(json.dumps(answer), flush=True)


if __name__ == "__main__":
    main()
