"""Puts the mail tools on a computer or takes them off, and says exactly what it changes.

It runs on the computer that is changed: here as a module, on another one sent over SSH into memory. So it is plain
ASCII and needs nothing but Python 3.11. run() gets an order: act (install or uninstall), computer (its name in
addresses), files (path in the server's folder: text), allow (whether the three tools may run without asking each time)
and really. Without really it only says what it would do.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

NAME = "bullpen-mail"
MARK = "# Written by Bullpen: the mail tools for AI agents."
TOOLS = ("mail_who", "mail_send", "mail_read")
RULES = [f"mcp__{NAME}__{tool}" for tool in TOOLS]
SPACE = re.compile(r"[ \t\r\n]*")


class Stop(Exception):
    """Nothing more is changed, and the text says why."""


def run(order, home, say=print):
    if sys.version_info < (3, 11):  # noqa: UP036, the Python of another computer runs this
        raise Stop("The mail tools need Python 3.11 or newer on that computer.")
    installs, folder = order["act"] == "install", home / ".bullpen" / "mail-server"
    python = getattr(sys, "_base_executable", None) or sys.executable
    command = [python, "-I", str(folder), "--computer", order["computer"]] if installs else None
    main = folder / "__main__.py"
    if folder.exists() and not (main.exists() and main.read_text(encoding="utf-8").startswith(MARK)):
        raise Stop(f"{folder} is there already and is not from Bullpen, so nothing was changed.")
    steps = [*_register(home, command, order.get("allow", False))]
    files = _files(folder, order["files"]) if installs else _no_files(folder)
    # The tools never name a server that is not there.
    steps = [*_older_off(home), *files, *steps] if installs else [*steps, *files]
    if not steps:
        say("Nothing has to change.")
    for text, do in steps:
        say(text)
        if order["really"]:
            do()
    if steps:
        say("Done." if order["really"] else "This was only a look. Nothing was changed.")
    if installs:
        say("Sessions that are open already get the mail tools once they are started again.")
    else:
        say(f"The mail itself and its log stay in {home / '.bullpen' / 'mail'}.")


def _files(folder, files):
    for name, text in files.items():
        path = folder / name
        old = path.read_bytes() if path.exists() else None
        if old != text.encode("utf-8"):
            yield f"{'Writes' if old is None else 'Changes'} {path}", _writer(path, text)


def _no_files(folder):
    if folder.exists():
        yield f"Deletes the folder {folder}", lambda: shutil.rmtree(folder)


def _writer(path, text):
    def write():
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")
        part.write_bytes(text.encode("utf-8"))
        os.replace(part, path)

    return write


def _older_off(home):
    """Mail tools from before the hour was counted go on in sessions that are open. This file is all they ask."""
    path = home / ".bullpen" / "mail" / "switch.json"
    if (path.parent.parent / "mail.key").exists() or not path.parent.exists():
        return
    try:
        was = json.loads(path.read_text(encoding="utf-8"))
        was = was.get("was", was.get("state"))
    except FileNotFoundError:
        was = "mail"
    except (ValueError, AttributeError):
        was = "off"
    text = json.dumps({"state": "off", "was": was})
    if not path.exists() or path.read_text(encoding="utf-8") != text:
        yield (
            "Switches off the older mail tools, which open sessions still run. They cannot send or read mail until "
            f"they are started again. The switch of the new ones stays as it was: {was}. In {path}",
            _writer(path, text),
        )


def _register(home, command, allow):
    real = home == Path.home()
    claude = Path(os.environ.get("CLAUDE_CONFIG_DIR", home)) if real else home
    codex = Path(os.environ.get("CODEX_HOME", home / ".codex")) if real else home / ".codex"
    settings = (claude if real and "CLAUDE_CONFIG_DIR" in os.environ else home / ".claude") / "settings.json"
    yield from _with_cli("Claude Code", "claude", ["--scope", "user"], claude / ".claude.json", home, command)
    if _find("claude", home):
        yield from _claude_rules(settings, bool(command) and allow, not command)
    yield from _with_cli("Codex", "codex", [], codex / "config.toml", home, command)
    # Codex asks for nothing here: the tools say of themselves that they delete nothing and reach nothing outside.
    yield from _opencode(home, command)


def _claude_rules(path, wanted, gone):
    """Only these three tools, by their whole names, so nothing else of Claude Code is let through."""
    text = _text(path)
    try:
        found = json.loads(text) if text.strip() else {}
        have = found.get("permissions", {}).get("allow", [])
        missing, there = [x for x in RULES if x not in have], [x for x in RULES if x in have]
    except (ValueError, AttributeError, TypeError):
        yield f"Claude Code: {path} has another shape than expected, so its permissions are left alone.", _nothing
        return
    if wanted and missing:
        new, expected = text if text.strip() else "{}\n", json.loads(json.dumps(found))
        expected.setdefault("permissions", {}).setdefault("allow", []).extend(missing)
        for rule in missing:
            new = put_in(new, ("permissions", "allow"), None, rule)
        if json.loads(new) != expected:
            raise Stop(f"{path} could not be changed without touching something else, so it was not.")
        yield (
            f"Claude Code: lets these three mail tools run without asking each time, and nothing else. In {path}, adds "
            f"under permissions.allow: {', '.join(missing)}",
            _writer(path, new),
        )
    if gone and there:
        new = text
        for rule in there:
            new = take_out(new, ("permissions", "allow"), rule)
        for name in (("permissions",), ()):
            keys = [*name, "allow" if name else "permissions"]
            if _at(new, keys) in ([], {}):
                new = take_out(new, name, keys[-1])
        what = f"Claude Code: takes {', '.join(there)} out of permissions.allow in {path}"
        yield what, _writer(path, new) if json.loads(new) else path.unlink


def _with_cli(title, tool, scope, config, home, command):
    exe = _find(tool, home)
    if not exe:
        yield f"{title} is not on this computer, so it is left out.", _nothing
        return
    old = _entry(config)
    if command and old and [old.get("command"), *old.get("args", [])] == command:
        return
    if old:
        words = ["mcp", "remove", *scope, NAME]
        yield (
            f"{title}: takes {NAME} out of {config}, with: {tool} {' '.join(words)}",
            _runner(exe, words, home, config),
        )
    if command:
        words = ["mcp", "add", *scope, NAME, "--", *command]
        yield f"{title}: adds {NAME} to {config}, with: {tool} {' '.join(words)}", _runner(exe, words, home, config)


def _entry(config):
    """Only the entry of this server. Nothing else of the file is kept or shown."""
    if not config.exists():
        return None
    text = config.read_text(encoding="utf-8")
    if config.suffix == ".toml":
        import tomllib

        return tomllib.loads(text).get("mcp_servers", {}).get(NAME)
    return json.loads(text).get("mcpServers", {}).get(NAME)


def _runner(exe, words, home, config):
    def go():
        env = dict(os.environ)
        if home != Path.home():
            # Codex on Windows takes no notice of USERPROFILE, so each tool is told where its settings are.
            env |= {"HOME": str(home), "USERPROFILE": str(home)}
            env |= {"CLAUDE_CONFIG_DIR": str(home), "CODEX_HOME": str(home / ".codex")}
            (home / ".codex").mkdir(parents=True, exist_ok=True)
        done = subprocess.run([exe, *words], env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
        if done.returncode:
            said = (done.stderr or done.stdout).decode("utf-8", "replace").strip()[-400:]
            raise Stop(f"That failed, and what comes after it was not done: {said}")
        if (_entry(config) is not None) != ("add" in words):
            raise Stop(f"{config} is not as expected after that, so nothing more was done. Look at your settings.")

    return go


def _opencode(home, command):
    folder = home / ".config" / "opencode"
    config = folder / "opencode.json"
    if not _find("opencode", home) and not folder.exists():
        yield "OpenCode is not on this computer, so it is left out.", _nothing
        return
    wanted = {"type": "local", "command": command, "enabled": True} if command else None
    text = _text(config)
    try:
        found = json.loads(text) if text.strip() else {}
        entries = found.get("mcp", {})
        old = entries.get(NAME)
    except (ValueError, AttributeError):
        found = None
    if found is None or (folder / "opencode.jsonc").exists():
        by_hand = json.dumps({"mcp": {NAME: wanted}}) if wanted else f"the entry {NAME} under mcp"
        yield (
            f"OpenCode: its settings in {folder} have comments or another shape, so Bullpen leaves them alone. "
            f"{'Add' if wanted else 'Take out'} by hand: {by_hand}",
            _nothing,
        )
        return
    if old == wanted:
        return
    entries = {k: v for k, v in entries.items() if k != NAME} | ({NAME: wanted} if wanted else {})
    expected = {k: v for k, v in found.items() if k != "mcp"} | ({"mcp": entries} if entries else {})
    new = text if text.strip() else "{}\n"
    if old is not None:
        new = take_out(new, ("mcp",), NAME)
    if wanted:
        new = put_in(new, ("mcp",), NAME, wanted)
    elif not entries:
        new = take_out(new, (), "mcp")
    if json.loads(new) != expected:
        raise Stop(f"{config} could not be changed without touching something else, so it was not.")
    what = f"adds under mcp: {json.dumps({NAME: wanted})}" if wanted else f"takes {NAME} out from under mcp"
    yield (
        f"OpenCode: in {config}, {what}. The rest stays as it is.",
        _writer(config, new) if expected else config.unlink,
    )


# Changing one place of a JSON file, and no other byte ----------------------------------------------------


def _text(path):
    """With the line ends that it has."""
    return path.read_bytes().decode("utf-8") if path.exists() else ""


def _parts(text, at):
    """The entries of the object or list that begins there: name, begin, begin of the value, end. Then its close."""
    found, listed, read = [], text[at] == "[", json.JSONDecoder().raw_decode
    at = SPACE.match(text, at + 1).end()
    while text[at] not in "]}":
        begin, name = at, None
        if not listed:
            name, at = read(text, at)
            at = SPACE.match(text, SPACE.match(text, at).end() + 1).end()
        value, end = read(text, at)
        found.append((value if listed else name, begin, at, end))
        at = SPACE.match(text, end).end()
        if text[at] == ",":
            at = SPACE.match(text, at + 1).end()
    return found, at


def _find_in(text, keys):
    """Where the value under these names begins, or None."""
    at = SPACE.match(text).end()
    for key in keys:
        at = next((value for name, _, value, _ in _parts(text, at)[0] if name == key), None)
        if at is None:
            return None
    return at


def _at(text, keys):
    at = _find_in(text, keys)
    return None if at is None else json.JSONDecoder().raw_decode(text, at)[0]


def put_in(text, keys, name, value):
    """Adds one entry at the end of the object under these names, or of the list if name is None."""
    at = _find_in(text, keys)
    if at is None:
        return put_in(text, keys[:-1], keys[-1], [value] if name is None else {name: value})
    parts, close = _parts(text, at)
    new = json.dumps(value) if name is None else f"{json.dumps(name)}: {json.dumps(value)}"
    if parts:
        before = parts[-2][3] if len(parts) > 1 else at
        gap = text[SPACE.match(text, before).end() + 1 if len(parts) > 1 else at + 1 : parts[-1][1]]
        return f"{text[: parts[-1][3]]},{gap or ' '}{new}{text[parts[-1][3] :]}"
    end = "\r\n" if "\r\n" in text else "\n"
    line = text[text.rfind("\n", 0, at) + 1 : at]
    indent = line[: len(line) - len(line.lstrip())]
    return f"{text[: at + 1]}{end}{indent}  {new}{end}{indent}{text[close:]}"


def take_out(text, keys, name):
    """Removes one entry of the object or list under these names, with what separates it from the others."""
    parts, close = _parts(text, _find_in(text, keys))
    n = next(i for i, p in enumerate(parts) if p[0] == name)
    if n + 1 < len(parts):
        return text[: parts[n][1]] + text[parts[n + 1][1] :]
    if n:
        return text[: parts[n - 1][3]] + text[parts[n][3] :]
    return text[: _find_in(text, keys) + 1] + text[close:]


def _nothing():
    pass


def _find(tool, home):
    places = [home / ".local/bin", home / ".npm-global/bin", home / ".opencode/bin"]
    return shutil.which(tool, path=os.pathsep.join([*map(str, places), os.environ.get("PATH", "")]))


def _from_far():
    order = json.loads(sys.stdin.readline())
    try:
        run(order, Path.home())
    except Stop as e:
        sys.exit(str(e))


if __name__ == "__main__":
    _from_far()
