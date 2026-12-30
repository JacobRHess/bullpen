"""Runs on the other computer, sent over SSH into memory. It takes each line on its input to the go-between of one
Claude window there, see _window.py, and prints what that one answers. Needs Linux and Python 3.9.
"""

import json
import os
import re
import socket
import sys

ANSWER_SECONDS = 8
MOST = 1 << 20


def ask(door, request):
    sent = False
    if not re.fullmatch(r"\d{1,10}-\d{1,10}", door):
        raise ValueError("an odd name for a window")
    with socket.socket(socket.AF_UNIX) as link:
        link.settimeout(ANSWER_SECONDS)
        try:
            link.connect(os.path.join(os.path.expanduser("~"), ".bullpen", "windows", door))
            data = json.dumps(request).encode() + b"\n"
            sent = request["op"] == "send"
            heard = b""
            try:
                link.sendall(data)
            except BrokenPipeError:
                pass  # it said no before it heard the question
            while not heard.endswith(b"\n") and len(heard) < MOST:
                part = link.recv(65536)
                if not part:
                    return {"error": "gone", "may_have_sent": sent}
                heard += part
            return json.loads(heard)
        except (FileNotFoundError, ConnectionRefusedError):
            return {"error": "gone", "may_have_sent": False}
        except (OSError, ValueError):
            return {"error": "timeout", "may_have_sent": sent}


def main():
    for line in sys.stdin:
        wanted = json.loads(line)
        print(json.dumps(ask(wanted["door"], wanted["ask"])), flush=True)


if __name__ == "__main__":
    main()
