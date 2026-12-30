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
import storage
import updater
from i18n import tr
from storage import paths
from version import VERSION

DAY = 24 * 3600
PERIODS = ("0", "1", "7", "30")
COPIED = ("login.json", "folders.json", "rclone.conf")
FOLDER = Path(core.CONFIG) / "update"
PROGRAM = Path(os.path.realpath(sys.executable))

ready = False
restart = None
_asking = threading.Lock()
_tried = 0


def period():
    days = core.get_setting("updates", "1")
    return days if days in PERIODS else "1"


def automatic():
    return core.get_setting("auto_update") == "1"


def method():
    if not paths.STANDALONE:
        return "docker" if any(map(os.path.exists, ("/.dockerenv", "/run/.containerenv"))) else "source"
    if not getattr(sys, "frozen", False):
        return "source"
    if sys.platform == "linux" and str(PROGRAM).startswith("/usr/") and not str(PROGRAM).startswith("/usr/local/"):
        return "package"
    return "service" if updater.connected() else "program"


def problem():
    how = method()
    if how in ("docker", "source", "package"):
        return tr(f"updates.with_{how}")
    if not updater.asset():
        return tr("updates.not_here")
    if how == "program" and not os.access(PROGRAM.parent, os.W_OK):
        if "INVOCATION_ID" in os.environ:
            return tr("updates.read_only_service", folder=PROGRAM.parent, program=PROGRAM)
        return tr("updates.read_only", folder=PROGRAM.parent)
    return "" if auth.on() else tr("updates.needs_login")


def _allowed():
    if why := problem():
        raise ValueError(why)


def _home():
    return updater.HOME if method() == "service" else FOLDER


def _found():
    try:
        return json.loads(core.get_setting("update_found", "{}"))
    except ValueError:
        return {}


def check():
    with _asking:
        if 0 <= time.time() - _found().get("checked", 0) < 60:
            return
        found = updater.latest()
        core.set_setting("update_found", json.dumps(found | {"checked": time.time()}))


def _check_quietly():
    try:
        check()
    except (OSError, ValueError) as e:
        core.log.warning("Can't check for updates: %s", e)


def newer():
    global _tried
    days = int(period())
    if not days:
        return ""
    now = time.time()
    if not 0 <= now - _found().get("checked", 0) < days * DAY and not 0 <= now - _tried < DAY:
        _tried = now
        threading.Thread(target=_check_quietly, daemon=True).start()
    return _higher()


def _higher():
    version = _found().get("version", "")
    return version if updater.number(version) > updater.number(VERSION) else ""


def info():
    found, state = _found(), updater.last(_home())
    before = state.get("previous") or ""
    return {
        "installed": VERSION,
        "latest": found.get("version", ""),
        "notes": found.get("notes", ""),
        "page": f"{updater.RELEASES}/tag/v{found['version']}" if found else updater.RELEASES,
        "checked": found.get("checked"),
        "newer": _higher(),
        "method": method(),
        "problem": problem(),
        "previous": before if not problem() and not _too_new() else "",
        "result": {k: state.get(k) for k in ("step", "from", "to", "error", "time")},
    }


def _too_new():
    try:
        with closing(sqlite3.connect(f"{(FOLDER / 'tidy.db').as_uri()}?mode=ro", uri=True)) as con:
            return con.execute("PRAGMA user_version").fetchone()[0] != core.SCHEMA
    except sqlite3.Error:
        return True


def _save_copies():
    FOLDER.mkdir(mode=0o700, exist_ok=True)
    updater.room(FOLDER, 2 * os.path.getsize(core.DBPATH) + (1 << 20))
    tmp = FOLDER / "tidy.tmp"
    tmp.unlink(missing_ok=True)
    os.close(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    with closing(core.db()) as con, closing(sqlite3.connect(tmp)) as copy:
        con.backup(copy)
        copy.execute("PRAGMA journal_mode=DELETE")
    os.replace(tmp, FOLDER / "tidy.db")
    for name in COPIED:
        if os.path.isfile(os.path.join(core.CONFIG, name)):
            shutil.copy2(os.path.join(core.CONFIG, name), FOLDER / name)
        else:
            (FOLDER / name).unlink(missing_ok=True)


def install():
    _allowed()
    core.start_job("update", _noted, _install)


def rollback():
    _allowed()
    if not info()["previous"]:
        raise ValueError(tr("updates.no_previous"))
    core.start_job("update", _noted, _rollback)


def _noted(job, run):
    try:
        run(job)
    except (OSError, ValueError, RuntimeError) as e:
        if method() == "program" and not job["cancel"]:
            FOLDER.mkdir(mode=0o700, exist_ok=True)
            to = "" if run is _rollback else _higher()
            updater.save(FOLDER, step="failed", to=to, error=storage.plain_error(e), **{"from": VERSION})
        raise


def _install(job):
    release = updater.latest()
    core.set_setting("update_found", json.dumps(release | {"checked": time.time()}))
    version = release["version"]
    if updater.number(version) <= updater.number(VERSION):
        job["message"] = tr("updates.up_to_date")
        return None
    core.log.info("Update from %s to %s", VERSION, version)
    if method() == "service":
        _save_copies()
        return _ask("update", job, version)
    job.update(message=tr("updates.downloading", version=version), total=release["size"], cancellable=True)

    def progress(done):
        job["done"] = done
        if job["cancel"]:
            raise updater.UpdateError(tr("updates.stopped"))

    new = updater.fetch(release, PROGRAM.parent, progress)
    job.update(cancellable=False, message=tr("updates.installing", version=version))
    _save_copies()
    _hand_over(new, version, False)


def _rollback(job):
    version = updater.last(_home()).get("previous")
    core.log.info("Back from %s to %s", VERSION, version)
    job["message"] = tr("updates.installing", version=version)
    if method() == "service":
        _save_copies()
        return _ask("rollback", job, version)
    new, version = updater.previous(FOLDER, PROGRAM.parent)
    _save_copies()
    _hand_over(new, version, True)


def _hand_over(new, version, back):
    global ready
    if not restart:
        shutil.rmtree(new.parent, ignore_errors=True)
        raise RuntimeError(tr("updates.not_here"))
    try:
        updater.first_answer(Path(core.CONFIG))
        updater.save(FOLDER, new=str(new), to=version, back=back)
    except (OSError, ValueError):
        shutil.rmtree(new.parent, ignore_errors=True)
        raise
    ready = True
    restart()
    threading.Event().wait()


def _ask(wanted, job, version):
    request, before = updater.INBOX / "request", updater.load(updater.HOME).get("time")
    job["message"] = tr("updates.installing", version=version)
    updater.write(updater.INBOX / "url.txt", updater.read(Path(core.CONFIG) / "url.txt"))
    updater.write(request, wanted)
    end = time.monotonic() + 120
    while (state := updater.load(updater.HOME)).get("time") == before:
        if time.monotonic() > end:
            request.unlink(missing_ok=True)
            raise RuntimeError(tr("updates.no_answer"))
        time.sleep(0.5)
    end = time.monotonic() + 2 * updater.SLOWEST
    while time.monotonic() < end:
        state = updater.load(updater.HOME)
        if state.get("step") in ("failed", "returned"):
            raise RuntimeError(state.get("error"))
        if state.get("step") == "current":
            job["message"] = tr("updates.up_to_date")
            return
        time.sleep(0.5)
    raise RuntimeError(tr("updates.no_answer"))


def begin(stop):
    global restart
    restart = stop
    state = updater.last(_home())
    if state.get("step") == "returned" and state.get("from") == VERSION:
        core.log.warning("Update to %s failed: %s", state.get("to"), state.get("error"))
        (FOLDER / "tidy.db").unlink(missing_ok=True)
    elif state.get("step") == "done" and time.time() - state.get("time", 0) < 600:
        core.log.info("Update from %s to %s done", state.get("from"), state.get("to"))
    if method() == "program":
        updater.clean_up(PROGRAM.parent)
    if method() in ("program", "service"):
        threading.Thread(target=_watch, daemon=True).start()


def _watch():
    while True:
        time.sleep(3600)
        try:
            version = newer()
            if version and automatic() and not problem() and version != updater.load(_home()).get("skip"):
                install()
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as e:
            core.log.info("No automatic update now: %s", e)
