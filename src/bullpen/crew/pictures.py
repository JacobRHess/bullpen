"""Pictures by ComfyUI from a description, with a workflow that the user chose from its finished pictures.

Bullpen keeps the chosen workflow in .bullpen/picture-workflow.json, without the words it was made with. For a new
picture it puts in the user's description and a new seed, and changes nothing else but where the picture is saved.
"""

import copy
import json
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

from bullpen.collect import ask_local

WORDS = ("text", "prompt", "text_g", "text_l", "clip_l", "t5xxl")
# The inputs through which a description reaches a sampler.
TO_WORDS = {"positive", "guider", "conditioning", "conditioning_1", "conditioning_2", "conditioning_to"}
TO_WORDS |= {"conditioning_from", *WORDS}
SEEDS = ("seed", "noise_seed")
MOST_SEED = 2**32
SAVED_AS = "bullpen/picture"
ASK_SECONDS = 10
POLL_SECONDS = 1.0
LOST_SECONDS = 30
PICTURE_SECONDS = 20 * 60
MAKING = "ComfyUI is making other pictures first."
CHOOSE = 'No workflow is chosen yet. Click ComfyUI and press "Use this workflow" under a picture you like.'
SILENT = "ComfyUI does not answer. Is it running?"


class NoPicture(Exception):
    """Nothing was queued, and the text says why."""


class PictureLost(Exception):
    """It was queued, or may have been, and the text says what is known."""


def _links(node: dict, names: set[str] | None = None) -> list[str]:
    return [
        value[0]
        for name, value in node["inputs"].items()
        if (names is None or name in names) and isinstance(value, list) and value and isinstance(value[0], str)
    ]


def _above(workflow: dict, start: list[str], names: set[str] | None = None) -> set[str]:
    seen, left = set(), list(start)
    while left:
        id = left.pop()
        if id in seen or id not in workflow:
            continue
        seen.add(id)
        left += _links(workflow[id], names)
    return seen


def words_node(workflow: dict) -> str | None:
    """The one node whose words describe the picture, or None if that is not certain.

    It feeds the first sampler: later ones only refine, often with extra words of their own.
    """
    try:
        samplers = {id for id, node in workflow.items() if _links(node, {"latent_image"})}
        first = [s for s in samplers if not (_above(workflow, _links(workflow[s], {"latent_image"})) & samplers)]
        if len(first) != 1 or not any(n["class_type"] in ("PreviewImage", "SaveImage") for n in workflow.values()):
            return None
        near = _above(workflow, _links(workflow[first[0]], TO_WORDS), TO_WORDS)
        described = [id for id in near if any(isinstance(workflow[id]["inputs"].get(w), str) for w in WORDS)]
    except (KeyError, TypeError, AttributeError):
        return None
    return described[0] if len(described) == 1 else None


def _with_words(workflow: dict, id: str, text: str) -> dict:
    new = copy.deepcopy(workflow)
    inputs = new[id]["inputs"]
    inputs.update({w: text for w in WORDS if isinstance(inputs.get(w), str)})
    return new


def filled(workflow: dict, id: str, text: str) -> dict:
    new, seeds = _with_words(workflow, id, text), {}
    for node in new.values():
        inputs = node["inputs"]
        for name in SEEDS:
            if type(inputs.get(name)) is int:
                inputs[name] = seeds.setdefault(inputs[name], secrets.randbelow(MOST_SEED))
        if type(inputs.get("batch_size")) is int:
            inputs["batch_size"] = 1
        if node["class_type"] == "PreviewImage":
            node["class_type"] = "SaveImage"
        if node["class_type"] == "SaveImage":
            inputs["filename_prefix"] = SAVED_AS
    return new


def described(workflow: dict) -> str:
    """The model and size, to tell the workflow by."""
    names = [v for n in workflow.values() for k, v in n["inputs"].items() if k in ("ckpt_name", "unet_name")]
    model = next((re.split(r"[\\/]", n)[-1].rsplit(".", 1)[0] for n in names if isinstance(n, str)), "")
    sizes = [(n["inputs"].get("width"), n["inputs"].get("height")) for n in workflow.values()]
    size = next((f"{w} x {h}" for w, h in sizes if type(w) is int and type(h) is int), "")
    given = "with a given picture" if any(n["class_type"] == "LoadImage" for n in workflow.values()) else ""
    return ", ".join(part for part in (model, size, given) if part) or "a workflow without a name"


class Pictures:
    def __init__(self, home: Path):
        self.file = home / ".bullpen" / "picture-workflow.json"
        self._guard = threading.Lock()

    def chosen(self) -> dict | None:
        try:
            kept = json.loads(self.file.read_text("utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            raise NoPicture("The chosen workflow cannot be read. Choose one again.") from None
        if not isinstance(kept, dict) or words_node(kept.get("workflow")) is None:
            raise NoPicture("The chosen workflow cannot be read. Choose one again.")
        return kept

    def choose(self, port: int, job: str) -> dict:
        """Only a workflow from ComfyUI's own list of finished jobs."""
        if not re.fullmatch(r"[\w-]{1,64}", job):
            raise NoPicture("ComfyUI does not know this picture.")
        found = self._get(port, f"/history/{quote(job)}").get(job)
        if found is None:
            raise NoPicture("ComfyUI has forgotten this picture. Pick a newer one.")
        workflow = found["prompt"][2]
        if (id := words_node(workflow)) is None:
            raise NoPicture("Bullpen cannot tell which words in this workflow describe the picture. Pick another one.")
        kept = {"job": job, "name": described(workflow), "workflow": _with_words(workflow, id, "")}
        self.file.parent.mkdir(parents=True, exist_ok=True)
        fresh = self.file.with_suffix(".new")
        fresh.write_text(json.dumps(kept), "utf-8")
        os.replace(fresh, self.file)
        return {"job": job, "name": kept["name"]}

    def look(self, port: int) -> None:
        if self.chosen() is None:
            raise NoPicture(CHOOSE)
        self.busy(port)

    def busy(self, port: int) -> bool:
        queue = self._get(port, "/queue")
        return bool(queue["queue_running"] or queue["queue_pending"])

    def start(self, port: int, text: str) -> str:
        """Queues one picture and returns its id. ComfyUI gets it only when it has nothing else to do."""
        with self._guard:
            if (kept := self.chosen()) is None:
                raise NoPicture(CHOOSE)
            if self.busy(port):
                raise NoPicture(MAKING)
            workflow = kept["workflow"]
            body = json.dumps({"prompt": filled(workflow, words_node(workflow), text)}).encode()
            request = urllib.request.Request(
                f"http://127.0.0.1:{port}/prompt", body, {"Content-Type": "application/json"}
            )
            opened = urllib.request.build_opener(urllib.request.ProxyHandler({})).open
            try:
                with opened(request, timeout=ASK_SECONDS) as answer:
                    return json.load(answer)["prompt_id"]
            except urllib.error.HTTPError as e:
                with e:
                    raise NoPicture(f"ComfyUI refused the picture: {_refusal(e)}") from None
            except (OSError, ValueError, KeyError):
                raise PictureLost("ComfyUI did not confirm the picture. Look there before you ask again.") from None

    def halt(self, port: int) -> None:
        """Stops the picture that is being made now. Those that wait are made after it."""
        running = self._get(port, "/queue")["queue_running"]
        if not running:
            raise NoPicture("ComfyUI is making no picture now, so there was nothing to stop.")
        # With its id, a picture that has begun in the meantime goes on.
        body = json.dumps({"prompt_id": running[0][1]}).encode()
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/interrupt", body, {"Content-Type": "application/json"}
        )
        try:
            urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=ASK_SECONDS).close()
        except OSError:
            raise NoPicture(SILENT) from None

    def wait(self, port: int, job: str) -> str:
        began = heard = time.monotonic()
        while time.monotonic() - began < PICTURE_SECONDS:
            try:
                found = self._get(port, f"/history/{quote(job)}").get(job)
                if found:
                    return _outcome(found)
                queue = self._get(port, "/queue")
                waiting = [*queue["queue_running"], *queue["queue_pending"]]
                if any(entry[1] == job for entry in waiting):
                    heard = time.monotonic()
            except NoPicture:
                pass
            if time.monotonic() - heard > LOST_SECONDS:
                raise PictureLost("ComfyUI no longer has this picture. It was cancelled there, or ComfyUI closed.")
            time.sleep(POLL_SECONDS)
        raise PictureLost("The picture takes very long. Click ComfyUI to see how far it is.")

    @staticmethod
    def _get(port: int, path: str) -> dict:
        try:
            return json.loads(ask_local(f"http://127.0.0.1:{port}{path}", timeout=5))
        except (OSError, ValueError):
            raise NoPicture(SILENT) from None


def _outcome(job: dict) -> str:
    events = dict(job["status"]["messages"])
    if "execution_interrupted" in events:
        raise PictureLost("The picture was stopped in ComfyUI.")
    if broke := events.get("execution_error"):
        said = " ".join(str(broke.get("exception_message", "")).split())[:300]
        raise PictureLost(f"ComfyUI could not finish the picture. It said: {said}")
    if not any(out.get("images") for out in job["outputs"].values()):
        raise PictureLost("ComfyUI finished without a picture.")
    return "The picture is done. Click ComfyUI to see it. It is saved in ComfyUI's output folder, under bullpen."


def _refusal(error: urllib.error.HTTPError) -> str:
    try:
        said = json.load(error)
        details = [e["details"] or e["message"] for n in (said.get("node_errors") or {}).values() for e in n["errors"]]
        return " ".join("; ".join(details or [said["error"]["message"]]).split())[:300]
    except (ValueError, KeyError, TypeError, AttributeError):
        return f"error {error.code}"
