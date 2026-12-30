import hashlib
import json
import os
import shutil
import sqlite3
import sys
import threading
import time
from contextlib import closing
from pathlib import Path

import auth
import core
import pytest
import updater
import updates
import web
from conftest import scan, tree, write  # noqa: F401

ELF = b"\x7fELF\x02\x01" + b"\0" * 12 + b"\x3e\0"
NEW = ELF + b"new" * 1000


class Answer:
    def __init__(self, data, url="https://files.example"):
        self.answer, self.data = self, data
        self.geturl = lambda: url

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def read(self, n):
        part, self.data = self.data[:n], self.data[n:]
        return part


def release(data=NEW, **more):
    file = {"name": "nas-tidy-linux", "size": len(data), "digest": "sha256:" + hashlib.sha256(data).hexdigest()}
    return {"tag_name": "v9.0.0", "body": "Notes", "assets": [file | more]}


@pytest.fixture()
def net(tree, monkeypatch, tmp_path):
    net = {"release": release(), "file": NEW, "asked": []}

    def get_json(url, **_):
        net["asked"].append(url)
        if isinstance(net["release"], Exception):
            raise net["release"]
        return net["release"]

    def stream(url):
        net["asked"].append(url)
        return net["file"] if isinstance(net["file"], Answer) else Answer(net["file"])

    monkeypatch.setattr(web, "get_json", get_json)
    monkeypatch.setattr(web, "stream", stream)
    for module in (updater, updates):
        monkeypatch.setattr(module, "tr", lambda name, **_: name)
    monkeypatch.setattr(updater, "asset", lambda: "nas-tidy-linux")
    monkeypatch.setattr(updater, "check", lambda program, version, user=None: None)
    monkeypatch.setattr(updater, "first_answer", lambda folder: None)
    monkeypatch.setattr(sys, "platform", "linux")
    program = tmp_path / "bin" / "nas-tidy-linux"
    program.parent.mkdir()
    program.write_bytes(b"old")
    program.chmod(0o755)
    monkeypatch.setattr(updates, "PROGRAM", program)
    monkeypatch.setattr(updates, "method", lambda: "program")
    monkeypatch.setattr(updates, "ready", False)
    monkeypatch.setattr(auth, "_login", {})
    monkeypatch.setattr(auth, "PASSWORD", "pässword")
    shutil.rmtree(updates.FOLDER, ignore_errors=True)
    core.set_setting("update_found", "{}")
    net["program"] = program
    yield net
    core.JOB.update(running=False)


def wait(until=lambda: not core.JOB["running"]):
    end = time.monotonic() + 10
    while not until():
        assert time.monotonic() < end, core.JOB
        time.sleep(0.01)
    return core.JOB["error"]


@pytest.mark.parametrize(
    "version, higher",
    [("1.0.1", True), ("1.10.0", True), ("0.99.9", False), ("1.0.0-beta", False), ("2", False), ("../9.9.9", False)],
)
def test_only_higher_stable_versions(net, monkeypatch, version, higher):
    monkeypatch.setattr(updates, "VERSION", "1.0.0")
    core.set_setting("update_found", json.dumps({"version": version, "checked": time.time()}))
    assert bool(updates.newer()) == higher


@pytest.mark.parametrize(
    "answer, problem",
    [
        (None, "updates.no_release"),
        ([], "updates.no_release"),
        ({"tag_name": "v9.0.0", "prerelease": True}, "updates.no_release"),
        ({"tag_name": "nightly"}, "updates.no_release"),
        ({"tag_name": "v9.0.0", "assets": []}, "updates.no_file"),
        ({"tag_name": "v9.0.0", "assets": "x"}, "updates.no_file"),
        (release(name="nas-tidy.exe"), "updates.no_file"),
        (release(digest=None), "updates.no_file"),
        (release(digest="sha512:" + "0" * 128), "updates.no_file"),
        (release(size=10**12), "updates.no_file"),
        (release(size=len(NEW) - 1), "updates.damaged"),
        (release(digest="sha256:" + "0" * 64), "updates.damaged"),
        (web._error("limit", 403), "web.limiting_requests_try_again"),
        (web._error("No connection"), "No connection"),
    ],
)
def test_bad_answers_change_nothing(net, answer, problem):
    net["release"] = answer
    updates.install()
    assert problem == wait()
    assert net["program"].read_bytes() == b"old" and os.listdir(net["program"].parent) == ["nas-tidy-linux"]


def test_interrupted_and_redirected_downloads_change_nothing(net):
    for file, problem in ((NEW[:-5], "updates.interrupted"), (Answer(NEW, "http://files.example"), "updates.damaged")):
        net["file"] = file
        updates.install()
        assert problem == wait()
        assert os.listdir(net["program"].parent) == ["nas-tidy-linux"]


def test_only_the_address_of_the_project_is_used(net):
    net["release"]["assets"][0]["browser_download_url"] = "https://evil.example/x"
    updater.fetch(updater.latest(), net["program"].parent)
    assert net["asked"] == [updater.API, f"{updater.RELEASES}/download/v9.0.0/nas-tidy-linux"]


def test_full_disk(net, monkeypatch):
    monkeypatch.setattr(shutil, "disk_usage", lambda _: shutil._ntuple_diskusage(100, 99, 1))
    updates.install()
    assert wait() == "updates.disk_full"


def test_no_update_during_a_job_and_no_job_during_an_update(net, monkeypatch):
    go = threading.Event()
    core.start_job("scan", lambda job: go.wait(5))
    with pytest.raises(RuntimeError):
        updates.install()
    go.set()
    wait()
    stopped = threading.Event()
    monkeypatch.setattr(updates, "restart", stopped.set)
    updates.install()
    assert stopped.wait(5) and updates.ready
    for again in (updates.install, lambda: core.start_job("scan", print)):
        with pytest.raises(RuntimeError):
            again()
    state = updater.load(updates.FOLDER)
    assert state["to"] == "9.0.0" and Path(state["new"]).read_bytes() == NEW and net["program"].read_bytes() == b"old"


def test_copies_before_an_update_have_everything(net, monkeypatch):
    core.set_setting("tmdb_key", "k" * 32)
    Path(core.CONFIG, "login.json").write_text("{}")
    stopped = threading.Event()
    monkeypatch.setattr(updates, "restart", stopped.set)
    updates.install()
    assert stopped.wait(5)
    with closing(sqlite3.connect(updates.FOLDER / "tidy.db")) as con:
        assert con.execute("SELECT value FROM settings WHERE key='tmdb_key'").fetchone()[0] == "k" * 32
    assert (updates.FOLDER / "login.json").exists() and updates.FOLDER.stat().st_mode & 0o77 == 0
    os.remove(os.path.join(core.CONFIG, "login.json"))


def test_who_may_update(net, monkeypatch):
    monkeypatch.setattr(auth, "PASSWORD", "")
    for refused in (updates.install, updates.rollback):
        with pytest.raises(ValueError, match="needs_login"):
            refused()
    monkeypatch.setattr(auth, "PASSWORD", "pässword")
    for how in ("docker", "source", "package"):
        monkeypatch.setattr(updates, "method", lambda how=how: how)
        assert updates.info()["problem"]
        with pytest.raises(ValueError):
            updates.install()
    assert not core.JOB["running"]


def test_docker_and_source_are_recognized(monkeypatch):
    monkeypatch.setattr(os.path, "exists", lambda p: p == "/.dockerenv")
    assert updates.method() == "docker"
    monkeypatch.setattr(os.path, "exists", lambda p: False)
    assert updates.method() == "source"


@pytest.fixture()
def home(net, tmp_path):
    folder = tmp_path / "home"
    folder.mkdir()
    return folder


def change(home, program, works, old="1.0.0", version="9.0.0", new=NEW, back=False):
    box = program.parent / ".nas-tidy-x"
    box.mkdir()
    (box / "nas-tidy-linux").write_bytes(new)
    did = []
    problem = updater.switch(
        home,
        program,
        box / "nas-tidy-linux",
        old,
        version,
        lambda: did.append(program.read_bytes()),
        lambda: did.append("stop"),
        lambda v: works if v == version else True,
        back,
    )
    return problem, did


def test_a_version_that_works_stays_and_one_can_go_back(net, home):
    program = net["program"]
    problem, did = change(home, program, True)
    state = updater.load(home)
    assert (
        not problem and did == ["stop", NEW] and program.read_bytes() == NEW and program.stat().st_mode & 0o777 == 0o755
    )
    assert (state["step"], state["previous"], (home / "previous").read_bytes()) == ("done", "1.0.0", b"old")
    new, version = updater.previous(home, program.parent)
    assert version == "1.0.0" and new.read_bytes() == b"old"
    (home / "previous").write_bytes(b"changed")
    with pytest.raises(ValueError):
        updater.previous(home, program.parent)


def test_a_version_that_fails_is_taken_back(net, home):
    program = net["program"]
    problem, did = change(home, program, False)
    state = updater.load(home)
    assert problem and did == ["stop", NEW, "stop", b"old"] and program.read_bytes() == b"old"
    assert (state["step"], state["skip"], state["previous"]) == ("returned", "9.0.0", "")
    assert os.listdir(program.parent) == ["nas-tidy-linux"]


def test_a_full_disk_before_the_change_starts_the_old_version_again(net, home, monkeypatch):
    monkeypatch.setattr(updater, "_keep", lambda *_: (_ for _ in ()).throw(OSError(28, "full")))
    problem, did = change(home, net["program"], True)
    assert problem and did == ["stop", b"old"] and updater.load(home)["step"] == "returned"


def test_a_failed_download_is_shown_and_keeps_the_previous_version(net):
    updates._save_copies()
    (updates.FOLDER / "previous").write_bytes(b"older")
    updater.save(updates.FOLDER, step="done", previous="0.9.0", sha256="x", **{"from": "0.9.0", "to": core.VERSION})
    net["file"] = NEW[:-5]
    updates.install()
    wait()
    now = updates.info()
    assert (now["result"]["step"], now["result"]["to"], now["previous"]) == ("failed", "9.0.0", "0.9.0")


@pytest.mark.parametrize(
    "days, age, asks", [("1", 2, True), ("7", 2, False), ("7", 8, True), ("30", 8, False), ("0", 99, False)]
)
def test_check_period(net, monkeypatch, days, age, asks):
    asked = threading.Event()
    monkeypatch.setattr(updates, "_check_quietly", asked.set)
    monkeypatch.setattr(updates, "_tried", 0)
    core.set_setting("updates", days)
    core.set_setting("update_found", json.dumps({"checked": time.time() - age * 86400}))
    updates.newer()
    assert asked.wait(0.3) == asks


def test_check_now_works_without_the_daily_check(net):
    core.set_setting("updates", "0")
    updates.check()
    assert updates.info()["newer"] == "9.0.0" and not updates.newer()


def test_going_back_isnt_undone_by_the_next_automatic_update(net, home):
    change(home, net["program"], True)
    change(home, net["program"], True, old="9.0.0", version="1.0.0", new=b"old", back=True)
    assert updater.load(home)["skip"] == "9.0.0" and updater.load(home)["previous"] == "9.0.0"


@pytest.mark.parametrize("step, comes_back", [("returned", True), ("failed", False), ("done", False)])
def test_database_comes_back_only_after_a_failed_update(net, monkeypatch, step, comes_back):
    core.set_setting("rules", "before")
    updates._save_copies()
    core.set_setting("rules", "after")
    with closing(core.db()) as con:
        con.execute("PRAGMA user_version=99")
    updater.save(updates.FOLDER, step=step, **{"from": core.VERSION})
    if comes_back:
        core.init_db()
        assert core.get_setting("rules") == "before"
        kept = [f for f in os.listdir(core.CONFIG) if f.startswith("newer-") and f.endswith(".db")]
        assert kept
        for f in kept:
            os.remove(os.path.join(core.CONFIG, f))
    else:
        with pytest.raises(SystemExit):
            core.init_db()


def test_root_takes_only_two_words_from_the_inbox(monkeypatch, tmp_path):
    monkeypatch.setattr(updater, "HOME", tmp_path)
    monkeypatch.setattr(updater, "INBOX", tmp_path / "inbox")
    monkeypatch.setattr(updater, "CONF", tmp_path / "none")
    (tmp_path / "inbox").mkdir()
    request, secret = tmp_path / "inbox/request", tmp_path / "secret"
    for text in ("update; rm -rf /", "../update", "https://evil.example", ""):
        request.write_text(text)
        updater.serve_request()
        assert not request.exists() and not updater.load(tmp_path)
    secret.write_text("update")
    request.symlink_to(secret)
    updater.serve_request()
    assert secret.exists() and not request.is_symlink() and not updater.load(tmp_path)
    os.mkfifo(request)
    updater.serve_request()
    assert not request.exists() and not updater.load(tmp_path)


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() != 0, reason="needs root")
def test_root_replaces_only_a_program_of_root(tmp_path):
    program = tmp_path / "nas-tidy-linux"
    program.write_bytes(b"x")
    link = tmp_path / "link"
    link.symlink_to(program)
    with pytest.raises(ValueError):
        updater._trusted(link)
    program.chmod(0o777)
    with pytest.raises(ValueError):
        updater._trusted(program)
