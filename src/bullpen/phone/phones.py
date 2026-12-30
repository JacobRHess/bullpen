"""Which phones may use the office.

~/.bullpen/phone.json turns it on: {"port": 8772, "hosts": ["pc:8771"]}. port is where Bullpen listens on this PC, for
`tailscale serve` to pass on what reaches port 8771 of the first host. Paired phones are kept in the same file, as the
hash of a secret that only the phone has, together with its address in the Tailscale network.
"""

import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

CODE_SECONDS, TRIES, MOST = 300, 5, 5
HOST = re.compile(r"[a-z0-9][a-z0-9.-]*:\d{1,5}")


class NoPhone(Exception):
    pass


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8", "replace")).hexdigest()


def _all(found, fits) -> bool:
    return isinstance(found, list) and bool(found) and all(fits(f) for f in found)


def _is_port(port) -> bool:
    return type(port) is int and 0 <= port < 65536


def _is_host(host) -> bool:
    return isinstance(host, str) and bool(HOST.fullmatch(host))


def _is_phone(phone) -> bool:
    return isinstance(phone, dict) and all(isinstance(phone.get(k), str) for k in ("hash", "address"))


class Phones:
    def __init__(self, home: Path):
        self.file = home / ".bullpen" / "phone.json"
        kept = json.loads(self.file.read_text("utf-8"))
        if not isinstance(kept, dict) or not _is_port(kept.get("port")) or not _all(kept.get("hosts"), _is_host):
            raise ValueError(f'{self.file} needs a "port" and "hosts" such as "pc:8771"')
        self.port, self.hosts, self._paired = kept["port"], kept["hosts"], kept.get("phones") or []
        if self._paired and not _all(self._paired, _is_phone):
            raise ValueError(f'{self.file} has "phones" that Bullpen did not write')
        self._guard = threading.Lock()
        self._code, self._until, self._tries = "", 0.0, 0

    @staticmethod
    def wanted(home: Path) -> bool:
        return (home / ".bullpen" / "phone.json").exists()

    def _keep(self, paired: list[dict]) -> None:
        text = json.dumps({"port": self.port, "hosts": self.hosts, "phones": paired}, indent=1)
        new = self.file.with_suffix(".new")
        new.write_text(text, "utf-8")
        os.replace(new, self.file)
        self._paired = paired

    def code(self) -> dict:
        with self._guard:
            self._code = f"{secrets.randbelow(10**8):08d}"
            self._until, self._tries = time.monotonic() + CODE_SECONDS, TRIES
            return {"code": self._code, "seconds": CODE_SECONDS, **self._about()}

    def _about(self) -> dict:
        return {"address": f"http://{self.hosts[0]}", "phones": len(self._paired)}

    def about(self) -> dict:
        with self._guard:
            return self._about()

    def pair(self, code: str, address: str) -> str:
        """Returns the secret that the phone has to keep."""
        with self._guard:
            if not self._code or time.monotonic() > self._until:
                self._code = ""
                raise NoPhone('No code is open. On your PC, open "On your phone" in Bullpen and press "Show a code".')
            if not hmac.compare_digest(code.encode("utf-8", "replace"), self._code.encode()):
                self._tries -= 1
                if not self._tries:
                    self._code = ""
                    raise NoPhone("That was wrong too often. Get a new code on your PC.")
                raise NoPhone("That is not the code.")
            self._code, secret = "", secrets.token_urlsafe(32)
            fresh = {"hash": _hash(secret), "address": address, "since": int(time.time() * 1000)}
            self._keep([*self._paired, fresh][-MOST:])
            return secret

    def knows(self, secret: str, address: str) -> bool:
        found = _hash(secret)
        with self._guard:
            return any(hmac.compare_digest(p["hash"], found) and p["address"] == address for p in self._paired)

    def forget(self) -> dict:
        with self._guard:
            self._keep([])
            self._code = ""
            return self._about()
