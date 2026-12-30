import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from bullpen.comfy import comfy_picture, comfy_steps

IMAGE = {"filename": "a.png", "subfolder": "", "type": "output"}


def job(messages, images=()):
    workflow = {"6": {"inputs": {"text": "a red barn"}}, "7": {"inputs": {"text": ["6", 0], "seed": 4}}}
    outputs = {"9": {"images": list(images)}} if images else {}
    return {"prompt": [1, "x", workflow, {}, []], "outputs": outputs, "status": {"messages": messages}}


@pytest.fixture
def comfy():
    start = ["execution_start", {"timestamp": 1000}]
    history = {
        "good": job([start, ["execution_success", {"timestamp": 3000}]], [IMAGE, IMAGE | {"filename": "x.html"}]),
        "bad": job([["execution_start", {"timestamp": 500}], ["execution_error", {"exception_message": "no memory"}]]),
    }
    queue = {"queue_running": [[2, "now", {"6": {"inputs": {"text": "a boat"}}}, {"create_time": 9000}, []]]}
    asked = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            name = self.path.rsplit("/", 1)[1]
            body = b"picture"
            if self.path.startswith("/history?"):
                body = json.dumps(history).encode()
            elif self.path.startswith("/history/"):
                body = json.dumps({k: v for k, v in history.items() if k == name}).encode()
            elif self.path == "/queue":
                body = json.dumps(queue).encode()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_port, asked
    server.shutdown()
    server.server_close()


def test_steps_show_finished_failed_and_running_jobs(comfy):
    port, _ = comfy
    bad, good, now = comfy_steps(port)["steps"]
    assert (bad["failed"], bad["result"], bad["pictures"]) == (True, "no memory", [])
    assert (good["title"], good["text"], len(good["pictures"])) == ("Made a picture", "a red barn", 1)
    assert (now["running"], now["text"], now["at"]) == (True, "a boat", 9000)


def test_pictures_come_only_from_finished_jobs(comfy):
    port, asked = comfy
    assert comfy_picture(port, "good", 0, False) == ("image/png", b"picture")
    assert "filename=a.png" in asked[-1]
    assert comfy_picture(port, "good", 0, True)[0] == "image/webp"
    asked.clear()
    assert comfy_picture(port, "../view?filename=secret", 0, False) is None
    assert asked == []
    for wrong in (("good", 1), ("good", -1), ("missing", 0)):
        assert comfy_picture(port, *wrong, False) is None
    assert not any(a.startswith("/view") for a in asked)
