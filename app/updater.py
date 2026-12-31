import contextlib
import hashlib
import http.client
import json
import os
import platform
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import web
from i18n import tr
from version import VERSION

API = "https://api.github.com/repos/Trawis/nas-tidy/releases/latest"
RELEASES = "https://github.com/Trawis/nas-tidy/releases"
ASSETS = {
    ("linux", "x86_64"): "nas-tidy-linux",
    ("win32", "amd64"): "nas-tidy.exe",
    ("darwin", "arm64"): "nas-tidy-macos",
}
BIGGEST = 300 << 20
SLOWEST = 1800
START = 90
AGAIN = 86

HOME = Path("/var/lib/nas-tidy-updater")
INBOX = HOME / "inbox"
CONF = Path("/etc/nas-tidy-updater.json")
UNITS = Path("/etc/systemd/system")


class UpdateError(ValueError):
    pass


def number(version):
    m = re.fullmatch(r"v?(\d{1,6})\.(\d{1,6})\.(\d{1,6})", str(version))
    return tuple(map(int, m.groups())) if m else ()


def asset():
    return ASSETS.get((sys.platform, platform.machine().lower()), "")


def latest():
    try:
        answer = web.get_json(API, timeout=10)
    except web.WebError as e:
        if e.code == 403:
            raise UpdateError(tr("web.limiting_requests_try_again", host="api.github.com")) from None
        raise
    answer = answer if isinstance(answer, dict) else {}
    version = str(answer.get("tag_name")).removeprefix("v")
    if not number(version) or answer.get("draft") or answer.get("prerelease"):
        raise UpdateError(tr("updates.no_release"))
    files = [a for a in answer.get("assets") or [] if isinstance(a, dict) and asset() and a.get("name") == asset()]
    size = files[0].get("size") if files else 0
    digest = re.fullmatch(r"sha256:([0-9a-f]{64})", str(files[0].get("digest"))) if files else None
    return {
        "version": version,
        "notes": str(answer.get("body") or "")[:20000],
        "size": size if isinstance(size, int) and 0 < size <= BIGGEST else 0,
        "sha256": digest[1] if digest else "",
    }


def room(folder, size):
    if shutil.disk_usage(folder).free < size:
        raise UpdateError(tr("updates.disk_full", folder=folder))


def fetch(release, folder, progress=lambda done: None, user=None):
    version, size = release["version"], release["size"]
    if not (asset() and size and release["sha256"]):
        raise UpdateError(tr("updates.no_file", version=version))
    room(folder, 3 * size)
    box = Path(tempfile.mkdtemp(prefix=".nas-tidy-", dir=folder))
    try:
        new, sha, got, end = box / asset(), hashlib.sha256(), 0, time.monotonic() + SLOWEST
        try:
            with web.stream(f"{RELEASES}/download/v{version}/{asset()}") as r, open(new, "xb") as f:
                if not r.answer.geturl().startswith("https://"):
                    raise UpdateError(tr("updates.damaged"))
                while got <= size and (part := r.read(1 << 18)):
                    got += len(part)
                    sha.update(part)
                    f.write(part)
                    progress(got)
                    if time.monotonic() > end:
                        raise TimeoutError
                f.flush()
                os.fsync(f.fileno())
        except web.WebError:
            raise
        except (OSError, http.client.HTTPException):
            raise UpdateError(tr("updates.interrupted")) from None
        if got < size:
            raise UpdateError(tr("updates.interrupted"))
        if got != size or sha.hexdigest() != release["sha256"]:
            raise UpdateError(tr("updates.damaged"))
        check(new, version, user)
        return new
    except BaseException:
        shutil.rmtree(box, ignore_errors=True)
        raise


def check(program, version, user=None):
    with open(program, "rb") as f:
        head = f.read(20)
    fits = (
        {
            "win32": head[:2] == b"MZ",
            "darwin": head[:8] == b"\xcf\xfa\xed\xfe\x0c\x00\x00\x01",
            "linux": head[:6] == b"\x7fELF\x02\x01" and head[18:20] == b"\x3e\x00",
        }[sys.platform]
    )
    if not fits:
        raise UpdateError(tr("updates.damaged"))
    os.chmod(program.parent, 0o755 if user else 0o700)
    os.chmod(program, 0o755)
    who = {"user": user[0], "group": user[1], "extra_groups": []} if user else {}
    try:
        r = subprocess.run(
            [str(program), "--version"], capture_output=True, text=True, timeout=120, env=environment(), **who
        )
    except (OSError, subprocess.SubprocessError):
        raise UpdateError(tr("updates.cant_run", version=version)) from None
    if r.returncode or r.stdout.strip() != f"NAS Tidy {version}":
        raise UpdateError(tr("updates.cant_run", version=version))


def environment(**more):
    env = dict(os.environ)
    if getattr(sys, "frozen", False):
        before = env.pop("LD_LIBRARY_PATH_ORIG", None)
        env.pop("LD_LIBRARY_PATH", None)
        if before:
            env["LD_LIBRARY_PATH"] = before
    return env | {"PYINSTALLER_RESET_ENVIRONMENT": "1"} | more


def read(path, most=1 << 16):
    try:
        with open(os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)), "rb") as f:
            return f.read(most).decode("utf-8", "replace") if stat.S_ISREG(os.fstat(f.fileno()).st_mode) else ""
    except OSError:
        return ""


def write(path, text):
    tmp = Path(f"{path}.tmp")
    tmp.unlink(missing_ok=True)
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def load(home):
    try:
        state = json.loads(read(home / "state.json"))
    except ValueError:
        state = {}
    return state if isinstance(state, dict) else {}


def save(home, **more):
    write(home / "state.json", json.dumps(load(home) | more | {"time": time.time()}))


def _sha(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _keep(program, home):
    room(home, program.stat().st_size + (1 << 20))
    tmp = home / "previous.tmp"
    tmp.unlink(missing_ok=True)
    shutil.copyfile(program, tmp)
    os.chmod(tmp, 0o600)
    os.replace(tmp, home / "previous")
    return _sha(home / "previous")


def last(home):
    state = load(home)
    if state.get("step") == "installing" and state.get("to") == VERSION:
        return state | {"step": "done", "previous": state.get("from")}
    if state.get("step") in ("installing", "downloading", "checking"):
        return state | {"step": "failed", "error": tr("updates.interrupted")}
    return state


def previous(home, folder, user=None):
    state = last(home)
    version = state.get("previous")
    if not number(version) or not (home / "previous").is_file():
        raise UpdateError(tr("updates.no_previous"))
    room(folder, 2 * (home / "previous").stat().st_size)
    new = _copy(home, folder)
    if _sha(new) != state.get("sha256"):
        shutil.rmtree(new.parent, ignore_errors=True)
        raise UpdateError(tr("updates.damaged"))
    check(new, version, user)
    return new, version


def _copy(home, folder):
    new = Path(tempfile.mkdtemp(prefix=".nas-tidy-", dir=folder)) / asset()
    shutil.copyfile(home / "previous", new)
    return new


def _put(new, program):
    now = program.stat()
    os.chmod(new, now.st_mode & 0o777)
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        os.chown(new, now.st_uid, now.st_gid)
    aside = new.with_name("old.exe")
    if sys.platform == "win32":
        os.replace(program, aside)
    try:
        os.replace(new, program)
    except OSError:
        if aside.exists():
            os.replace(aside, program)
        raise
    if sys.platform != "win32":
        at = os.open(program.parent, os.O_RDONLY)
        os.fsync(at)
        os.close(at)
    shutil.rmtree(new.parent, ignore_errors=True)


def switch(home, program, new, old, version, start, stop, answers, back=False):
    kept = ""
    try:
        kept = _keep(program, home)
        save(home, step="installing", to=version, error="", previous="", sha256=kept, **{"from": old})
        stop()
        _put(new, program)
        start()
        problem = "" if answers(version) else tr("updates.didnt_start", version=version)
    except Exception as e:
        problem = f"{tr('updates.didnt_start', version=version)} ({getattr(e, 'strerror', None) or type(e).__name__})"
    if not problem:
        save(home, step="done", previous=old, skip=old if back else "")
        return ""
    with contextlib.suppress(Exception):
        stop()
    if kept and _sha(program) != kept:
        _put(_copy(home, program.parent), program)
    shutil.rmtree(new.parent, ignore_errors=True)
    with contextlib.suppress(OSError):
        save(home, step="returned", to=version, error=problem, skip=version, **{"from": old})
    with contextlib.suppress(Exception):
        start()
        if answers(old):
            return problem
    with contextlib.suppress(OSError):
        save(home, error=f"{problem}. {tr('updates.didnt_start', version=old)}")
    return problem


def running(folder, version, alive=lambda: True, seconds=START):
    end = time.monotonic() + seconds
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    while time.monotonic() < end and alive():
        m = re.fullmatch(r"(http://127\.0\.0\.1:\d{1,5})\n([\d.]+)", read(folder / "url.txt"))
        if m and m[2] == version:
            with contextlib.suppress(OSError, ValueError), direct.open(m[1] + "/healthz", timeout=5) as r:
                if json.loads(r.read(1000)) == {"ok": True}:
                    return True
        time.sleep(0.5)
    return False


def first_answer(folder):
    if not running(folder, VERSION, seconds=20):
        raise UpdateError(tr("updates.cant_check"))


def supervise(config, args):
    home, program, child, old = config / "update", Path(os.path.realpath(sys.executable)), None, VERSION
    ending = False

    def start():
        nonlocal child
        child = subprocess.Popen([str(program), *args], env=environment(NAS_TIDY_SUPERVISED="1"))

    def stop():
        if not child or child.poll() is not None:
            return
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(child.pid)], capture_output=True)
        else:
            child.terminate()
        try:
            child.wait(20)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()

    def answers(version):
        up = running(config, version, lambda: not ending and child.poll() is None)
        if ending:
            raise KeyboardInterrupt
        return up

    def pass_on(n, _):
        nonlocal ending
        ending = True
        if child and child.poll() is None and sys.platform != "win32":
            child.send_signal(n)

    for name in ("SIGINT", "SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), pass_on)
    code = AGAIN
    try:
        while code == AGAIN:
            ready = load(home)
            new, version = Path(str(ready.get("new"))), ready.get("to")
            failed = switch(home, program, new, old, version, start, stop, answers, ready.get("back", False))
            old = old if failed else version
            code = child.wait()
    except KeyboardInterrupt:
        stop()
        code = 0
    return code


def clean_up(folder):
    for box in folder.glob(".nas-tidy-*"):
        with contextlib.suppress(OSError):
            if box.is_dir() and not box.is_symlink() and time.time() - box.stat().st_mtime > 86400:
                shutil.rmtree(box, ignore_errors=True)


def connected():
    if sys.platform != "linux" or "INVOCATION_ID" not in os.environ:
        return False
    try:
        conf = json.loads(read(CONF))
        return conf["program"] == os.path.realpath(sys.executable) and os.access(INBOX, os.W_OK)
    except (ValueError, KeyError, TypeError):
        return False


def to_restore(config):
    copy = Path(config) / "update" / "tidy.db"
    state = load(HOME if connected() else copy.parent)
    return copy if state.get("step") == "returned" and state.get("from") == VERSION and copy.is_file() else None


def _trusted(path):
    program = Path(path)
    if str(program) != os.path.realpath(program) or not program.is_file():
        raise UpdateError(f"{program} is not the program itself")
    for p in (program, *program.parents):
        s = os.lstat(p)
        if s.st_uid or s.st_mode & 0o002 or (s.st_mode & 0o020 and s.st_gid):
            raise UpdateError(f"Only root may be able to change {p}: sudo chown root:root {p} && sudo chmod go-w {p}")
    return program


def _systemctl(*args, ok=(0,)):
    r = subprocess.run(["systemctl", *args], capture_output=True, text=True, timeout=300, env=environment())
    if r.returncode not in ok:
        raise subprocess.CalledProcessError(r.returncode, r.args, r.stdout, r.stderr)
    return r.stdout


def serve_request():
    wanted = read(INBOX / "request", 20)
    (INBOX / "request").unlink(missing_ok=True)
    if wanted not in ("update", "rollback"):
        return
    old, version = VERSION, ""
    save(HOME, step="checking", to="", error="", **{"from": old})
    try:
        conf = json.loads(read(CONF))
        program, service, user = _trusted(conf["program"]), conf["service"], (conf["uid"], conf["gid"])
        clean_up(program.parent)
        if wanted == "rollback":
            new, version = previous(HOME, program.parent, user)
        else:
            release = latest()
            version = release["version"]
            if number(version) <= number(old):
                save(HOME, step="current", to=version)
                return
            save(HOME, step="downloading", to=version)
            new = fetch(release, program.parent, user=user)
        try:
            first_answer(INBOX)
        except UpdateError:
            shutil.rmtree(new.parent, ignore_errors=True)
            raise
    except Exception as e:
        print(f"Update failed: {e}", file=sys.stderr)
        save(HOME, step="failed", to=version, error=str(e))
        return

    def start():
        with contextlib.suppress(subprocess.SubprocessError):
            _systemctl("reset-failed", service)
        _systemctl("start", service)

    problem = switch(
        HOME,
        program,
        new,
        old,
        version,
        start,
        lambda: _systemctl("stop", service),
        lambda v: running(INBOX, v, lambda: _systemctl("is-failed", service, ok=(0, 1)).strip() != "failed"),
        back=wanted == "rollback",
    )
    print(problem or f"NAS Tidy {old} -> {version}", file=sys.stderr)


_SERVICE = """[Unit]
Description=Update of NAS Tidy
Wants=network-online.target
After=network-online.target

[Service]
Type=oneshot
ExecStart="{program}" --run-updater
TimeoutStartSec=1h
ProtectSystem=strict
ReadWritePaths="{folder}" {home}
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictSUIDSGID=yes
NoNewPrivileges=yes
"""
_PATH = """[Unit]
Description=Update of NAS Tidy on request

[Path]
PathExists={inbox}/request

[Install]
WantedBy=multi-user.target
"""


def _need_root():
    if sys.platform != "linux" or not getattr(sys, "frozen", False) or not os.path.isdir("/run/systemd/system"):
        raise UpdateError("Only for the Linux program as a systemd service")
    if os.geteuid():
        raise UpdateError("Run this with sudo")


def install(service):
    import pwd

    _need_root()
    service += "" if service.endswith(".service") else ".service"
    if not re.fullmatch(r"[\w@.:-]+", service, re.A):
        raise UpdateError(f"Not a service: {service}")
    unit = dict(
        x.split("=", 1)
        for x in _systemctl("show", service, "-pLoadState", "-pUser", "-pExecStart").splitlines()
        if "=" in x
    )
    if unit.get("LoadState") != "loaded":
        raise UpdateError(f"There is no service {service}")
    try:
        user = pwd.getpwnam(unit.get("User", ""))
    except KeyError:
        raise UpdateError(f"{service} needs a user of its own: User=nas-tidy") from None
    if not user.pw_uid:
        raise UpdateError(f"{service} runs as root. Give it a user of its own: User=nas-tidy")
    runs = re.search(r"path=(.*?) ;", unit.get("ExecStart", ""))
    mine = os.path.realpath(sys.executable)
    if not runs or os.path.realpath(runs[1]) != mine:
        raise UpdateError(
            f"{service} starts {runs[1] if runs else 'nothing'}, not {mine}. Use the program of the service"
        )
    if not re.fullmatch(r"[\w/.@+-]+", mine, re.A):
        raise UpdateError(f"Move the program to a folder with a plain name, such as /opt/nas-tidy, not {mine}")
    program = _trusted(mine)
    for folder, mode, group in ((HOME, 0o755, 0), (INBOX, 0o770, user.pw_gid)):
        folder.mkdir(exist_ok=True)
        os.chown(folder, 0, group)
        os.chmod(folder, mode)
    write(CONF, json.dumps({"service": service, "program": mine, "uid": user.pw_uid, "gid": user.pw_gid}))
    write(UNITS / "nas-tidy-updater.service", _SERVICE.format(program=program, folder=program.parent, home=HOME))
    write(UNITS / "nas-tidy-updater.path", _PATH.format(inbox=INBOX))
    _systemctl("daemon-reload")
    _systemctl("enable", "--now", "nas-tidy-updater.path")
    print(f"Ready. {service} can now be updated under Settings, Updates.")


def remove():
    _need_root()
    with contextlib.suppress(subprocess.SubprocessError):
        _systemctl("disable", "--now", "nas-tidy-updater.path")
    for path in (UNITS / "nas-tidy-updater.path", UNITS / "nas-tidy-updater.service", CONF):
        path.unlink(missing_ok=True)
    shutil.rmtree(HOME, ignore_errors=True)
    _systemctl("daemon-reload")
    print("Removed. NAS Tidy itself was not changed.")
