"""Who is on another computer: far:<computer>:<the id they would have on this one>.

Everything that acts on programs of this PC goes by the first word of an id, so none of it takes one of these."""


def is_far(id: str) -> bool:
    return id.startswith("far:")


def inner(id: str) -> str:
    """The id without its computer. Only for what reads or words something, never to act on this PC."""
    return id.split(":", 2)[2] if is_far(id) else id


def copies(home, id: str):
    """The folder that stands for the home folder of whoever this is: the copies, for one on another computer."""
    return home / ".bullpen" / "far" / computer(id) if is_far(id) else home


def is_window(worker: dict) -> bool:
    """Whether it is a Claude window on another computer that Bullpen can type into, as into one here."""
    return is_far(worker["id"]) and inner(worker["id"]).startswith("claude:") and bool(worker.get("door"))


def computer(id: str) -> str:
    return id.split(":", 2)[1]
