import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from bullpen.brain import read_brain
from bullpen.crew import pictures as module
from bullpen.crew.crew import Crew
from bullpen.crew.everyone import Post
from bullpen.crew.manager import CrewManager
from bullpen.crew.pictures import CHOOSE, MAKING, NoPicture, PictureLost, Pictures, filled, words_node
from bullpen.crew.reach import ALONE, Reach
from bullpen.server import Rejected, choose_workflow


def node(kind, **inputs):
    return {"class_type": kind, "inputs": inputs}


def simple():
    return {
        "ckpt": node("CheckpointLoaderSimple", ckpt_name="dir\\paint.safetensors"),
        "yes": node("CLIPTextEncode", clip=["ckpt", 1], text="an old barn"),
        "no": node("CLIPTextEncode", clip=["ckpt", 1], text="blurry"),
        "size": node("EmptyLatentImage", width=832, height=1216, batch_size=4),
        "sample": node("KSampler", positive=["yes", 0], negative=["no", 0], latent_image=["size", 0], seed=7, steps=20),
        "decode": node("VAEDecode", samples=["sample", 0]),
        "out": node("PreviewImage", images=["decode", 0]),
    }


def refined():
    more = simple()
    more["face"] = node("CLIPTextEncode", clip=["ckpt", 1], text="a clear face")
    more["both"] = node("ConditioningCombine", conditioning_1=["yes", 0], conditioning_2=["face", 0])
    more["again"] = node("KSampler", positive=["both", 0], negative=["no", 0], latent_image=["sample", 0], seed=207)
    more["decode"] = node("VAEDecode", samples=["again", 0])
    return more


def test_the_words_of_the_first_sampler_describe_the_picture():
    assert words_node(simple()) == words_node(refined()) == "yes"


def two_people():
    flow = simple()
    flow["other"] = node("CLIPTextEncode", clip=["ckpt", 1], text="a second person")
    flow["join"] = node("ConditioningCombine", conditioning_1=["yes", 0], conditioning_2=["other", 0])
    flow["sample"]["inputs"]["positive"] = ["join", 0]
    return flow


@pytest.mark.parametrize(
    "flow",
    [
        two_people(),
        {k: v for k, v in simple().items() if k != "sample"},
        {k: v for k, v in simple().items() if k != "out"},
        {},
        None,
        [],
        {"a": {}},
        {"a": 3},
    ],
)
def test_a_workflow_that_is_not_certain_is_not_used(flow):
    assert words_node(flow) is None


def test_a_new_picture_changes_the_words_the_seeds_and_where_it_is_saved():
    flow = refined()
    new = filled(flow, "yes", "a red fox")
    assert new["yes"]["inputs"]["text"] == "a red fox"
    assert new["no"]["inputs"]["text"] == "blurry" and new["face"]["inputs"]["text"] == "a clear face"
    assert new["sample"]["inputs"]["seed"] != 7 and new["again"]["inputs"]["seed"] != 207
    assert new["size"]["inputs"] == {"width": 832, "height": 1216, "batch_size": 1}
    assert new["out"] == node("SaveImage", images=["decode", 0], filename_prefix="bullpen/picture")
    assert flow == refined()


class Comfy:
    def __init__(self):
        self.jobs = {"old": self.job(simple()), "two": self.job(two_people())}
        self.running, self.pending, self.got, self.refusal, self.forgets = [], [], [], None, False
        comfy = self

        class Handler(BaseHTTPRequestHandler):
            def answer(self, body, code=200):
                self.send_response(code)
                self.end_headers()
                self.wfile.write(json.dumps(body).encode())

            def do_GET(self):
                if self.path == "/queue":
                    return self.answer({"queue_running": comfy.running, "queue_pending": comfy.pending})
                name = self.path.rpartition("/")[2]
                known = comfy.jobs if self.path.startswith("/history?") else {name: comfy.jobs.get(name)}
                return self.answer({k: v for k, v in known.items() if v})

            def do_POST(self):
                assert self.path == "/prompt"
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if comfy.refusal:
                    return self.answer(comfy.refusal, 400)
                comfy.got.append(body["prompt"])
                if not comfy.forgets:
                    comfy.running.append([1, "new", body["prompt"], {"create_time": 1}, []])
                return self.answer({"prompt_id": "new"})

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_port
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()

    @staticmethod
    def job(flow, *events, images=({"filename": "a.png"},)):
        said = [["execution_start", {"timestamp": 1}], *events]
        outputs = {"out": {"images": list(images)}} if images else {}
        return {"prompt": [1, "x", flow, {}, []], "outputs": outputs, "status": {"messages": said}}

    def finish(self, *events, **more):
        self.jobs["new"] = self.job(simple(), *events, **more)
        self.running.clear()


@pytest.fixture
def comfy(monkeypatch):
    monkeypatch.setattr(module, "POLL_SECONDS", 0.01)
    made = Comfy()
    yield made
    made.server.shutdown()
    made.server.server_close()


@pytest.fixture
def pictures(tmp_path):
    return Pictures(tmp_path)


def test_the_chosen_workflow_is_kept_without_its_words(comfy, pictures):
    assert pictures.choose(comfy.port, "old") == {"job": "old", "name": "paint, 832 x 1216"}
    kept = pictures.file.read_text("utf-8")
    assert "old barn" not in kept and "blurry" in kept
    del comfy.jobs["old"]  # ComfyUI forgets its list when it is started again
    assert Pictures(pictures.file.parent.parent).start(comfy.port, "a red fox") == "new"
    assert comfy.got[0]["yes"]["inputs"]["text"] == "a red fox"


@pytest.mark.parametrize("job", ["missing", "two", "../queue", "a?b", ""])
def test_what_cannot_be_chosen_leaves_the_choice_alone(comfy, pictures, job):
    pictures.choose(comfy.port, "old")
    with pytest.raises(NoPicture):
        pictures.choose(comfy.port, job)
    assert pictures.chosen()["job"] == "old"


def test_nothing_is_queued_without_a_choice_or_while_others_wait(comfy, pictures):
    with pytest.raises(NoPicture) as why:
        pictures.start(comfy.port, "a fox")
    assert str(why.value) == CHOOSE
    pictures.choose(comfy.port, "old")
    for queue in (comfy.running, comfy.pending):
        queue.append([1, "theirs", {}, {}, []])
        with pytest.raises(NoPicture) as why:
            pictures.start(comfy.port, "a fox")
        assert str(why.value) == MAKING
        queue.clear()
    assert comfy.got == []


def test_a_broken_file_is_said_and_never_used(comfy, pictures):
    pictures.file.parent.mkdir()
    for text in ("{", "[]", '{"workflow": {}}'):
        pictures.file.write_text(text)
        with pytest.raises(NoPicture, match="cannot be read"):
            pictures.start(comfy.port, "a fox")
    assert comfy.got == []


def test_a_refusal_says_why(comfy, pictures):
    pictures.choose(comfy.port, "old")
    problem = {"message": "Value not in list", "details": "ckpt_name: gone"}
    comfy.refusal = {"error": {"message": "bad"}, "node_errors": {"ckpt": {"errors": [problem]}}}
    with pytest.raises(NoPicture, match="ckpt_name: gone"):
        pictures.start(comfy.port, "a fox")


@pytest.mark.parametrize(
    ("events", "images", "said"),
    [
        ([["execution_interrupted", {}]], (), "stopped"),
        ([["execution_error", {"exception_message": "no memory"}]], (), "no memory"),
        ([], (), "without a picture"),
    ],
)
def test_a_picture_that_does_not_come_is_not_called_done(comfy, pictures, events, images, said):
    comfy.finish(*events, images=images)
    with pytest.raises(PictureLost, match=said):
        pictures.wait(comfy.port, "new")


def test_a_picture_that_was_cancelled_in_comfyui_ends_the_wait(comfy, pictures, monkeypatch):
    monkeypatch.setattr(module, "LOST_SECONDS", 0.05)
    with pytest.raises(PictureLost, match="no longer has"):
        pictures.wait(comfy.port, "new")


class Broadcast:
    def audience(self):
        return []


@pytest.fixture
def post(comfy, pictures):
    worker = {"id": f"comfyui:{comfy.port}", "kind": "comfyui", "name": "ComfyUI", "state": "idle", "detail": {}}
    reach = Reach(Broadcast(), lambda: {"workers": [worker]}, pictures=pictures)
    made = Post(Broadcast(), reach)
    made.worker = worker
    yield made
    made.close()


def ends(post, sent, check, seconds=10):
    until = time.monotonic() + seconds
    while not check(item := post.status(sent)["items"][0]):
        assert time.monotonic() < until, item
        time.sleep(0.02)
    return item


def test_a_picture_waits_for_the_others_and_its_end_is_told(comfy, pictures, post):
    pictures.choose(comfy.port, "old")
    comfy.running.append([1, "theirs", {}, {}, []])
    post.worker["state"] = "working"
    sent = post.send([post.worker["id"]], "a red fox")
    item = ends(post, sent, lambda i: i["result"] == "waiting")
    assert "Yours starts when they are done" in item["message"] and item["cancel"] and comfy.got == []
    comfy.running.clear()
    post.worker["state"] = "idle"
    ends(post, sent, lambda i: i["result"] == "sent")
    assert len(comfy.got) == 1
    comfy.finish()
    assert "The picture is done" in ends(post, sent, lambda i: i["replyDone"])["reply"]


def test_what_goes_to_everyone_makes_no_picture(comfy, pictures, post):
    pictures.choose(comfy.port, "old")
    [heard] = post.audience()
    assert not heard["can"] and heard["why"] == ALONE
    item = ends(post, post.send(None, "Save your work"), lambda i: i["replyDone"])
    assert (item["result"], item["message"]) == ("skipped", ALONE) and comfy.got == []


def test_the_brain_offers_what_can_be_used(comfy, pictures, tmp_path):
    worker = {"id": f"comfyui:{comfy.port}"}
    comfy.running.clear()
    brain = read_brain(tmp_path, worker)
    assert {s["id"]: s["usable"] for s in brain["steps"]} == {"old": True, "two": False}
    assert brain["workflow"] is None
    pictures.choose(comfy.port, "old")
    assert read_brain(tmp_path, worker)["workflow"] == {"job": "old", "name": "paint, 832 x 1216"}


def test_the_page_can_only_choose_for_a_comfyui_that_is_here(comfy, pictures):
    id = f"comfyui:{comfy.port}"
    office = SimpleNamespace(workers={id: {}, "far:evo:comfyui": {}, "claude:x": {}})
    assert choose_workflow(office, pictures, {"id": id, "job": "old"})["job"] == "old"
    for body in (
        {"id": "comfyui:22", "job": "old"},
        {"id": "far:evo:comfyui", "job": "old"},
        {"id": "claude:x"},
        {"id": 5},
        {},
    ):
        with pytest.raises(Rejected, match="has left"):
            choose_workflow(office, pictures, body)
    for body in ({"id": id, "job": "../queue"}, {"id": id, "job": ["old"]}, {"id": id}):
        with pytest.raises(Rejected):
            choose_workflow(office, pictures, body)
    with pytest.raises(Rejected, match="Unknown field"):
        choose_workflow(office, pictures, {"id": id, "job": "old", "port": 80})
    assert pictures.chosen()["job"] == "old"


def test_the_manager_has_a_picture_made_of_what_was_asked_for(comfy, pictures, post, tmp_path):
    pictures.choose(comfy.port, "old")
    asked = {"say": "On it.", "messages": [{"to": [post.worker["id"]], "text": "a red fox"}], "choices": []}
    crew, reach = Crew(lambda: [], tmp_path), post.reach
    manager = CrewManager(reach.snapshot, tmp_path, post, crew, reach, run=lambda *_: asked | {"needs_reading": False})
    manager.say("make a picture of a red fox")
    until = time.monotonic() + 10
    while not comfy.got:
        assert time.monotonic() < until, manager.status()
        time.sleep(0.02)
    assert comfy.got[0]["yes"]["inputs"]["text"] == "a red fox"
    comfy.finish()
    while "The picture is done" not in str(manager.status()["turns"]):
        assert time.monotonic() < until, manager.status()
        time.sleep(0.02)
    assert len(comfy.got) == 1
