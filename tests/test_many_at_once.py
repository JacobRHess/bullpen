import socket
import threading

import pytest

from bullpen.answer.http import AnswerServer
from bullpen.collect import Collector
from bullpen.server import Office, SendingServer, Server, make_handler


@pytest.mark.parametrize("kind", [Server, AnswerServer, SendingServer])
def test_every_server_lets_a_whole_page_wait(kind):
    assert kind.request_queue_size >= 128


def test_a_busy_pc_refuses_no_file_of_the_page(tmp_path):
    server = Server(("127.0.0.1", 0), make_handler(Office(Collector(tmp_path))))
    port, waiting = server.server_address[1], []
    try:
        for _ in range(60):  # nobody accepts them yet
            waiting.append(socket.create_connection(("127.0.0.1", port), timeout=10))
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        for s in waiting:
            s.sendall(f"GET /dom.js HTTP/1.0\r\nHost: localhost:{port}\r\n\r\n".encode())
            assert s.recv(12) == b"HTTP/1.0 200"
        server.shutdown()
    finally:
        for s in waiting:
            s.close()
        server.server_close()
