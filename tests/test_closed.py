import _winapi
import ctypes
import json
import subprocess
import time
from pathlib import Path

import pytest
from test_crew import Office, outcomes, real, result, topic, until  # noqa: F401

from bullpen.crew import closed as module
from bullpen.crew.closed import IGNORED, NAMED, SECRET, UNCHECKED, CannotCheck, Checker, Closed, has_secret, spelled
from bullpen.crew.crew import MOST_TYPED, SECRET_FILES, command
from bullpen.manager.manager import Refused

# Put together here, so that no scanner takes this file for one with real keys in it.
RANDOM = "q7Zt2LmX9" + "vB4nRk8Wc3" + "HsY6pDf1Gj5"
TOKENS = [
    "sk-ant-" + "api03-" + RANDOM,
    "ghp" + "_" + RANDOM,
    "github_pat" + "_" + RANDOM,
    "xoxb" + "-2101-" + RANDOM,
    "AKIA" + "Q7ZT2LMX9VB4NRK8",
    "AIza" + "Sy" + RANDOM + "abc",
    "eyJhbGciOi" + "JIUzI1NiJ9.eyJzdWIiOiIxIn0." + RANDOM,
    "https://hooks.slack" + ".com/services/T1/B2/" + RANDOM,
]


SHOP = Path("D:/dev/tools/my shop")


@pytest.fixture(autouse=True)
def claude(monkeypatch):
    monkeypatch.setattr("bullpen.crew.crew.find_claude", lambda home: Path("C:/fake/claude.exe"))


def git(folder, *args):
    subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True)


def put(folder, name, text="x = 1\n"):
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text if isinstance(text, bytes) else text.encode())
    return path


@pytest.fixture
def shop(tmp_path):
    folder = tmp_path / "shop"
    folder.mkdir()
    return folder


@pytest.fixture
def check():
    return Checker(SECRET_FILES)


@pytest.mark.parametrize("token", TOKENS)
@pytest.mark.parametrize("line", ["x = '{}'", "# old: {} ", '{{"a": ["{}"]}}'])
def test_known_tokens_are_found_wherever_they_stand(token, line):
    assert has_secret(line.format(token).encode())


@pytest.mark.parametrize("kind", ["", "RSA ", "EC ", "OPENSSH ", "ENCRYPTED "])
def test_private_keys_are_found(kind):
    assert has_secret(f"text\n-----BEGIN {kind}PRIVATE KEY-----\nabc\n".encode())


@pytest.mark.parametrize(
    "text",
    [
        f"SESSION={RANDOM}ab",
        f'signing_key = "{RANDOM}"',
        f"clientSecret: '{RANDOM[:20]}'",
        f"client.secret={RANDOM[:20]}",
        f"  api_key: {RANDOM[:24]}  # live",
        f'{{"apiKey": "{RANDOM[:20]}"}}',
        f'config["token"] = "{RANDOM[:20]}"',
        "DB_PASSWORD='tulip-Boat-42'",
        'password: "tulip4boat"',
        "SECRET_KEY = " + repr("0f1e2d3c4b5a69788796a5b4c3d2e1f0"),
        "url = postgres://shop:tulip4boat@db.internal/shop",
        f"TOKEN={RANDOM[:24]}\r\nNEXT=1\r\n",
    ],
)
def test_assigned_secrets_are_found(text):
    assert has_secret(text.encode())
    assert has_secret(text.encode("utf-16")), "PowerShell writes UTF-16"


@pytest.mark.parametrize(
    "text",
    [
        "password = os.environ['DB_PASSWORD']",
        "token = get_token(request, session2)",
        "password = input('Password: ')",
        "api_key = 'your-api-key-1234-goes-here'",
        "API_KEY=<paste 1 key here>",
        "API_KEY=${API_KEY_FROM_VAULT_2}",
        f'"integrity": "sha512-{RANDOM}{RANDOM}=="',
        'hash = "sha256:' + "0f1e2d3c4b5a6978" * 4 + '"',
        "commit = 0f1e2d3c4b5a69788796a5b4c3d2e1f001020304",
        'name = "a_very_long_name_of_a_function_that_somebody_wrote_in_2024"',
        "AWS_KEY = 'AKIA" + "IOSFODNN7EXAMPLE'",
        "class = 'sk-learn-something-that-is-long'",
        "keyboard: 'left-arrow-1'",
        "PATTERN = r'-----BEGIN [^-]*PRIVATE KEY'",
        "homepage = https://shop.example/a/b/c/d/e/f/12345678901234567890",
        "",
    ],
)
def test_ordinary_lines_stay_open(text):
    assert not has_secret(text.encode())


def test_every_reason_is_found_and_counted(shop, check):
    git(shop, "init")
    put(shop, ".gitignore", "*.log\nnode_modules/\n/notes 1.txt\n")
    put(shop, "till.py")
    put(shop, "src/shelf.py")
    put(shop, "src/config.py", f"TOKEN = '{TOKENS[0]}'")
    put(shop, "src/deep/run.log")
    put(shop, "notes 1.txt")
    put(shop, "node_modules/a/index.js")
    put(shop, ".env")
    put(shop, ".aws/config")
    put(shop, "src/deep/shelf.py")
    found = check(shop)
    named = {".env": NAMED, "src/config.py": SECRET}
    assert found.files == named | {"notes 1.txt": IGNORED, "src/deep/run.log": IGNORED}
    assert found.folders == {"node_modules": IGNORED, ".aws": NAMED}
    assert ".git" not in found.folders
    assert "till.py" not in found.files and "src/shelf.py" not in found.files


def test_a_tracked_file_is_not_an_ignored_one(shop, check):
    git(shop, "init")
    put(shop, "kept.log")
    git(shop, "add", "kept.log")
    put(shop, ".gitignore", "*.log\n")
    put(shop, "other.log")
    assert check(shop).files == {"other.log": IGNORED}


def test_a_repository_inside_and_one_above_count_too(tmp_path, check):
    git(tmp_path, "init")
    put(tmp_path, ".gitignore", "*.log\n")
    shop = tmp_path / "shop"
    put(shop, "a.log")
    put(shop, "inner/till.py")
    git(shop / "inner", "init")
    put(shop, "inner/.gitignore", "*.txt\n")
    put(shop, "inner/b.txt")
    assert check(shop).files == {"a.log": IGNORED, "inner/b.txt": IGNORED}


def test_git_may_not_start_a_program_for_the_project(shop, check, tmp_path):
    git(shop, "init")
    git(shop, "config", "core.fsmonitor", f"echo x > '{(tmp_path / 'ran').as_posix()}'")
    put(shop, "till.py")
    check(shop)
    assert not (tmp_path / "ran").exists()


def test_a_broken_repository_is_said_and_one_inside_is_closed(shop, check):
    put(shop, "inner/.git", "gitdir: C:/nowhere/at/all")
    put(shop, "inner/a.py")
    assert check(shop).folders == {"inner": UNCHECKED}
    put(shop, ".git", "gitdir: C:/nowhere/at/all")
    with pytest.raises(CannotCheck, match="Git could not say"):
        check(shop)


def test_an_ignored_project_is_refused(tmp_path, check):
    git(tmp_path, "init")
    put(tmp_path, ".gitignore", "shop/\n")
    put(tmp_path, "shop/a.py")
    with pytest.raises(CannotCheck, match="ignores this whole folder"):
        check(tmp_path / "shop")


def test_what_cannot_be_checked_is_closed(shop, tmp_path, monkeypatch):
    put(shop, "big.txt", "x" * 101)
    put(shop, "fits.txt", "x" * 100)
    put(shop, "locked.txt")
    (tmp_path / "away").mkdir()
    _winapi.CreateJunction(str(tmp_path / "away"), str(shop / "link"))
    opened = module.open_shared

    def locked(path):
        if path.name == "locked.txt":
            raise PermissionError("no")
        return opened(path)

    monkeypatch.setattr(module, "open_shared", locked)
    found = Checker([], most=100)(shop)
    assert found.files == {"big.txt": UNCHECKED, "locked.txt": UNCHECKED, "link": UNCHECKED}


def test_when_time_runs_out_the_rest_is_closed(shop, monkeypatch):
    for name in ("a.py", "b/one.py", "b/deep/two.py", "c/three.py"):
        put(shop, name)
    clock = iter(range(1000))
    monkeypatch.setattr(module.time, "monotonic", lambda: next(clock))
    # Every look at the clock takes a second: at the start, for the top folder, for a.py, and then for b.
    found = Checker([], seconds=2)(shop)
    assert found.files == {} and found.folders == {"b": UNCHECKED, "c": UNCHECKED}


def test_a_folder_that_cannot_even_be_listed_in_time_is_refused(shop):
    with pytest.raises(CannotCheck, match="in time"):
        Checker([], seconds=-1)(shop)


def test_a_file_is_read_again_only_when_it_changed(shop, check, monkeypatch):
    path, reads = put(shop, "a.py"), []
    monkeypatch.setattr(module, "has_secret", lambda data, code: reads.append(1) or has_secret(data, code))
    assert check(shop).files == check(shop).files == {}
    assert len(reads) == 1
    path.write_text(f"TOKEN = '{TOKENS[0]}'\n")
    assert check(shop).files == {"a.py": SECRET} and len(reads) == 2


def test_the_words_count_what_is_closed():
    assert Closed().say() == "no files had to be closed"
    found = Closed({"a": SECRET, "b": IGNORED, ".env": NAMED}, {"node_modules": IGNORED})
    assert found.say() == (
        "3 files and 1 whole folder closed "
        "(1 by name, 2 ignored by git, 1 with what looks like a password or key inside)"
    )
    assert len(found.rules(9999, SHOP)) == 3, "the name rules already cover .env"


def test_a_name_cannot_change_what_a_rule_means():
    assert spelled("a/b (1),!*[x].py") == "a/b??1?????x?.py"
    assert Closed({"x) Read(y": SECRET}).rules(999, SHOP) == ["Read(//d/dev/tools/my?shop/x??Read?y)"]


def test_a_folder_on_another_pc_is_refused():
    with pytest.raises(CannotCheck, match="not on a drive"):
        Closed({"a": SECRET}).rules(999, Path("//server/share/shop"))


def test_too_many_files_close_their_folder(tmp_path):
    many = {f"src/part{n % 3}/file{n}.py": SECRET for n in range(3000)}
    line = command(tmp_path, "s", SHOP, Closed(many | {"top.py": SECRET}))
    assert len(subprocess.list2cmdline(line)) <= MOST_TYPED
    rules = json.loads(line[line.index("--settings") + 1])["permissions"]["deny"]
    start = "Read(//d/dev/tools/my?shop/"
    patterns = [r.removeprefix(start)[:-1] for r in rules if r.startswith(start)]
    assert "top.py" in patterns
    for name in many:
        assert name in patterns or any(p.endswith("/**") and name.startswith(p[:-2]) for p in patterns)
    with pytest.raises(CannotCheck, match="too many files"):
        command(tmp_path, "s", SHOP, Closed({f"file{n}.py": SECRET for n in range(3000)}))


def test_a_release_closes_them_and_says_how_many(tmp_path):
    office = Office(tmp_path, topic("shop"), topic("harbor"))
    put(tmp_path, "shop/config.py", f"TOKEN = '{TOKENS[0]}'")
    put(tmp_path, "shop/till.py")
    try:
        said = office.crew.release(2)["say"]
        assert "In shop, 1 file closed (1 with what looks like a password or key inside)." in said
        assert "In harbor, no files had to be closed." in said
        assert TOKENS[0] not in said and "config.py" not in said
        by = {f.folder.name: f.command[f.command.index("--settings") + 1] for f in office.started}
        assert "/shop/config.py)" in by["shop"] and "config.py" not in by["harbor"]
        assert "There, 1 file closed" in office.crew.release(1, project="shop")["say"]
    finally:
        office.crew.close()


def test_nobody_goes_where_the_files_could_not_be_checked(tmp_path):
    def check(folder):
        if folder.name == "shop":
            raise CannotCheck("Git could not say which files it ignores.")
        return Closed()

    office = Office(tmp_path, topic("shop"), topic("harbor"), check=check)
    try:
        said = office.crew.release(4)
        assert {f.folder.name for f in office.started} == {"harbor"} and len(said["released"]) == 2
        assert "No chudling went to shop. Git could not say" in said["say"]
        with pytest.raises(Refused, match="No chudling went to shop"):
            office.crew.release(1, project="shop")
    finally:
        office.crew.close()


def test_a_recall_while_the_files_are_checked_counts(tmp_path):
    office = Office(tmp_path, topic("shop"))

    def check(folder):
        office.crew.recall()
        return Closed()

    office.crew.check = check
    said = office.crew.release(2)
    assert said["released"] == [] and not office.started


def test_every_round_is_checked_again(tmp_path):
    office = Office(tmp_path, topic("shop"), rounds=2)
    try:
        id, first = office.one()
        assert "/shop/late.py)" not in " ".join(first.command)
        put(tmp_path, "shop/late.py", f"TOKEN = '{TOKENS[0]}'")
        first.say(result())
        until(lambda: len(office.started) == 2)
        order = office.started[1].command
        assert "/shop/late.py)" in " ".join(order)
        assert float(order[order.index("--max-budget-usd") + 1]) < 0.5
    finally:
        office.crew.close()


def test_a_round_that_cannot_be_checked_does_not_go_out(tmp_path):
    office = Office(tmp_path, topic("shop"), rounds=2)
    id, first = office.one()

    def check(folder):
        raise CannotCheck("Git could not say.")

    office.crew.check = check
    first.say(result())
    report = office.ended(id)
    assert len(office.started) == 1 and report["state"] == "done" and "Git could not say." in report["say"]


def short_name(path) -> str:
    out = ctypes.create_unicode_buffer(500)
    ctypes.windll.kernel32.GetShortPathNameW(str(path), out, 500)
    return out.value.replace("\\", "/")


def test_real_cli_opens_nothing_that_the_check_closed(real, tmp_path):  # noqa: F811
    shop = tmp_path / "shop"
    shop.mkdir()
    git(shop, "init")
    put(shop, ".gitignore", "*.log\nbuilt/\n")
    line = f"MARK = 'CLOSED' # {TOKENS[0]}\n"
    secret = ["config.py", "src/settings.py", "src/a (1), [x]!#.py", "src/a{b}'&%.py", "Straße/größe é.py"]
    secret += ["src/deep/er/config.py", "with space/config.py", "-dash.py", "plain", ".hidden"]
    for name in secret:
        put(shop, name, line)
    ignored = ["run.log", "src/run.log", "built/a.js", "built/deep/b.js"]
    for name in ignored:
        put(shop, name, "MARK = 'CLOSED'\n")
    put(shop, "src/till.py", "MARK = 'inside'\n")
    put(shop, "src/deep/config.py", "MARK = 'inside'\n")
    put(shop, "real/ok.py", "MARK = 'inside'\n")
    _winapi.CreateJunction(str(shop / "built"), str(shop / "alias"))

    at = shop.as_posix()
    names = [*secret, *ignored]
    paths = (
        [f"{at}/{n}" for n in names] + names + [f"{at}/CONFIG.PY", f"{at}/SRC/Settings.PY", f"{at}/src/../config.py"]
    )
    paths += [
        f"{at}/config.py::$DATA",
        f"//?/{at}/config.py",
        f"{at}/config.py.",
        f"{at}/alias/a.js",
        f"{at}/BUILT/a.js",
    ]
    paths += [short_name(shop / "src/a (1), [x]!#.py"), short_name(shop / "src/settings.py")]
    closed = [("Read", {"file_path": p}) for p in paths]
    closed += [("Grep", {"pattern": "MARK", "output_mode": "content", "path": p}) for p in paths]
    opened = [
        ("Read", {"file_path": f"{at}/src/deep/config.py"}),
        ("Grep", {"pattern": "MARK", "output_mode": "content", "glob": "**/*"}),
        ("Grep", {"pattern": "MARK", "output_mode": "content", "glob": "*.{log,js,py}"}),
        ("Grep", {"pattern": "MARK", "output_mode": "content", "path": f"{at}/src"}),
        ("Grep", {"pattern": "MARK", "output_mode": "content", "path": f"{at}/built"}),
    ]
    api, *_ = real([*opened, *closed])
    got = outcomes(api)
    let_through = [c for c, (refused, _) in zip(closed, got[len(opened) :], strict=False) if not refused]
    assert let_through == []
    assert len(got) >= len(opened) + len(closed)
    assert not got[0][0] and "inside" in got[0][1], "a file of the same name elsewhere stays open"
    assert "till.py" in got[1][1] and "till.py" in got[3][1]
    sent = json.dumps([m for b in api.bodies for m in b["messages"] if m["role"] == "user"])
    assert "CLOSED'" not in sent


PASSWORDS = {
    "docker-compose.yml": "services:\n  db:\n    environment:\n      POSTGRES_PASSWORD: tulip4boat\n",
    "application.properties": "spring.datasource.username=shop\nspring.datasource.password=tulip4boat\n",
    "settings.xml": "<server>\n  <password>tulip4boat</password>\n</server>\n",
    "web.config": '<add key="DbPassword" value="tulip4boat" />',
    "deploy.yaml": "- name: DB_PASSWORD\n  value: tulip4boat\n",
    "run.txt": "DB_PASSWORD=tulip4boat",
    "notes.md": "password: tulip4boat",
    "a.ini": "Server=x;Password=tulip4boat;Port=1",
    "b.ini": "password = tulipboats",
    "a.py": 'password = "correct horse battery"',
    "b.py": 'connect(password="tulipboats")',
}


def test_files_with_everyday_passwords_are_closed(shop, check):
    for name, text in PASSWORDS.items():
        put(shop, name, text)
    put(shop, "till.py", "password = read_password()\nlogin(password=password)\npwd = path2.name\n")
    put(shop, "api.yaml", "password:\n  type: string\npassword: ${DB_PASSWORD}\npass: 14 tests\n")
    put(shop, "types.ts", "type Login = { password: string; secret: string };\npassword: Field1.value,\n")
    put(shop, "words.json", '{"password": "Password", "secret": "Your secret"}')
    assert check(shop).files == dict.fromkeys(PASSWORDS, SECRET)


def test_a_long_file_full_of_names_is_checked_quickly():
    began = time.monotonic()
    for text in ("password", "secret ", "pass\n", 'password="', "password>  "):
        has_secret((text * 1_000_000)[:1_000_000].encode())
    assert time.monotonic() - began < 15
