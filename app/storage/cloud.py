import atexit
import base64
import collections
import datetime
import json
import logging
import os
import queue
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

from i18n import tr

from storage.base import CUT_OFF, CopyStayed, Folder, Stat, Storage, Unclear
from storage.paths import bad_name, clean_rel

HASHES = ("md5", "sha256", "sha1", "quickxor", "dropbox", "mailru", "hidrive")
log = logging.getLogger("nas-tidy")
TEMPORARY = re.compile(
    r"rate.?limit|too many|\b(429|50[0234])\b|time.?out|timed out|no answer|\bconnect|"
    r"\bEOF\b|no such host|network|temporar|try again|unavailable",
    re.I,
)
WAITS = (1, 3, 10)
ONLY_ASKS = {"operations/stat", "operations/list", "operations/fsinfo", "operations/hashsumfile", "operations/mkdir"}
_NO_WINDOW = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _binary():
    path = shutil.which(os.environ.get("RCLONE", "rclone"))
    if not path:
        raise OSError(tr("storage.rclone_not_installed"))
    return path


def _env(**extra):
    return {
        **{k: v for k, v in os.environ.items() if k != "APP_PASSWORD"},
        "RCLONE_USE_SERVER_MODTIME": "true",
        **extra,
    }


def _error(text):
    low = text.lower()
    if "not found" in low and ("object" in low or "directory" in low):
        return FileNotFoundError(tr("common.not_found"))
    if "directory not empty" in low:
        return OSError(tr("storage.folder_not_empty"))
    if re.search(r"invalid_grant|couldn't fetch token|token expired|unauthorized|\berror 401\b", low):
        return OSError(tr("storage.login_cloud_expired_renew"))
    if "panic" in low and "read line" in low:
        return OSError(tr("storage.rclone_settings_protected_password"))
    if "failed to load config file" in low:
        return OSError(tr("storage.rclone_cant_read_settings"))
    if re.search(r"connection refused|no such host|unreachable|time.?out|deadline exceeded", low):
        return OSError(tr("storage.cant_connect_cloud"))
    return OSError(f"cloud: {text.strip()[:200]}")


class _Rclone:
    def __init__(self):
        self.lock, self.proc, self.url, self.auth = threading.Lock(), None, "", ""
        self.said = collections.deque(maxlen=20)

    def _start(self):
        with self.lock:
            if self.proc and self.proc.poll() is None:
                return
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
            user, password = "nas-tidy", secrets.token_urlsafe(24)
            self.auth = "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()
            self.url = f"http://127.0.0.1:{port}/"
            self.proc = subprocess.Popen(
                [_binary(), "rcd", "--rc-addr", f"127.0.0.1:{port}", "--low-level-retries", "1", "--contimeout", "15s"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                env=_env(RCLONE_RC_USER=user, RCLONE_RC_PASS=password),
            )
            threading.Thread(target=self._listen, args=(self.proc,), daemon=True).start()
            atexit.register(self.proc.kill)
            for _ in range(100):
                try:
                    self._post("rc/noop", {}, 5)
                    return
                except urllib.error.URLError:
                    if self.proc.poll() is not None:
                        break
                    time.sleep(0.1)
            raise OSError(
                tr("storage.rclone_doesnt_start") + " " + (self.said[-1] if self.said else tr("storage.no_message"))
            )

    def _listen(self, proc):
        for line in proc.stderr:
            self.said.append(line.decode("utf-8", "replace").strip())

    def _post(self, command, args, timeout):
        r = urllib.request.Request(
            self.url + command,
            json.dumps(args).encode(),
            {"Content-Type": "application/json", "Authorization": self.auth},
        )
        with _OPENER.open(r, timeout=timeout) as x:
            return json.loads(x.read())

    def __call__(self, command, timeout, **args):
        self._start()
        try:
            return self._post(command, args, timeout)
        except urllib.error.HTTPError as e:
            try:
                text = json.loads(e.read())["error"]
            except (ValueError, KeyError):
                text = f"HTTP {e.code}"
            raise _error(text) from None
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            raise OSError(tr("storage.cloud_didnt_answer")) from e


rclone = _Rclone()


def _time(text):
    try:
        return datetime.datetime.fromisoformat(text).timestamp()
    except ValueError:
        return 0.0


class Cloud(Storage):
    keeps_dates = False

    def __init__(self, name, remote):
        self.name, self.fs = name, remote
        self._info = None
        self._there = set()
        self.ask_again()

    def ask_again(self, folders=False):
        if folders:
            self._there = set()
        self._checked = (0, "")
        self._quiet = 0

    def _rel(self, rel):
        return clean_rel(rel).partition("/")[2]

    def _call(self, command, timeout=None, **args):
        job = threading.current_thread().name == "job"
        if not job and time.monotonic() < self._quiet:
            raise OSError(tr("storage.cloud_didnt_answer"))
        for wait in (*(WAITS if job and command in ONLY_ASKS else ()), None):
            try:
                return rclone(command, timeout or (600 if job else 15), **args)
            except FileNotFoundError:
                raise
            except OSError as e:
                temporary = TEMPORARY.search(str(e))
                if temporary and wait:
                    time.sleep(wait)
                    continue
                if temporary and not job:
                    self._quiet = time.monotonic() + 60
                elif temporary:
                    self._checked = (0, "")
                raise

    def info(self):
        if self._info is None:
            if (name := self.fs.partition(":")[0]) not in self._call("config/listremotes").get("remotes", []):
                raise OSError(tr("storage.isnt_set_up_rclone", cloud=name))
            d = self._call("operations/fsinfo", fs=self.fs)
            f, has = d.get("Features") or {}, d.get("Hashes") or []
            inner = f.get("BucketBased") and self._call("config/get", name=name).get("remote", "")
            self._info = {
                "no_bucket": f.get("BucketBased")
                and not (self.fs.partition(":")[2] or (inner or "").rpartition(":")[2]),
                "caseless": f.get("CaseInsensitive"),
                "twins": f.get("DuplicateFiles"),
                "no_empty": not f.get("CanHaveEmptyDirectories"),
                "move": f.get("Move") or f.get("Copy"),
                "hash": next((h for h in HASHES if h in has), None),
                "slow": f.get("SlowHash"),
            }
        return self._info

    @property
    def caseless(self):
        return bool(self.info()["caseless"])

    @property
    def has_folders(self):
        return not self.info()["no_empty"]

    def _item(self, rel, **opt):
        return self._call("operations/stat", fs=self.fs, remote=self._rel(rel), opt={"noMimeType": True, **opt}).get(
            "item"
        )

    def _state(self, top):
        when, state = self._checked
        if not when or time.monotonic() > when + 60:
            try:
                self.info()
                state = "" if self.names(top) else "empty"
            except OSError as e:
                if time.monotonic() > when + 60 or not when:
                    log.warning("%s: %s", self.fs, e)
                state = "offline"
                if threading.current_thread().name != "job":
                    return state
            self._checked = (time.monotonic(), state)
        return state

    def unplugged(self, top):
        return bool(self._state(top))

    def disk(self, top):
        return None if self._state(top) == "offline" else self.fs

    def names(self, rel):
        d = self._call(
            "operations/list", fs=self.fs, remote=self._rel(rel), opt={"noModTime": True, "noMimeType": True}
        )
        return [(i["Name"], i["IsDir"] and "\t" not in i.get("ID", "")) for i in d.get("list") or []]

    def isdir(self, rel):
        if not self._rel(rel):
            return self._state(rel) != "offline"
        if rel in self._there:
            return True
        item = self._item(rel)
        if item and item["IsDir"]:
            self._there.add(rel)
            return True
        return False

    def exists(self, rel):
        return self._item(rel, filesOnly=True) is not None

    def same(self, a, b):
        a, b = clean_rel(a), clean_rel(b)
        if a == b or not self.caseless or a.lower() != b.lower():
            return a == b
        return not (self._spelled(a) and self._spelled(b))

    def stat(self, rel):
        item = self._item(rel, filesOnly=True)
        if not item:
            raise FileNotFoundError(tr("common.not_found"))
        t = _time(item["ModTime"])
        return Stat(item["Size"], t, t)

    def _cant(self):
        if self.info()["no_bucket"]:
            return tr("storage.add_bucket_name_example", cloud=self.fs)
        return None if self._info["move"] else tr("storage.service_cant_move_files")

    def locked(self, rel):
        return self._cant()

    def why_no_access(self, rel):
        try:
            if why := self._cant():
                return why
            self.names(rel)
        except OSError as e:
            return tr("storage.cant_read", why=e)
        if self._info["no_empty"]:
            return None
        test = f"{self._rel(rel)}/.nastidy-check".lstrip("/")
        try:
            self._call("operations/mkdir", fs=self.fs, remote=test)
            self._call("operations/rmdir", fs=self.fs, remote=test)
        except OSError as e:
            return tr("storage.cant_change_files", why=e)
        return None

    def makedirs(self, rel):
        parts, made = clean_rel(rel).split("/"), []
        if not self.isdir(parts[0]):
            raise OSError(tr("common.not_connected", folder=parts[0]))
        for i in range(2, len(parts) + 1):
            p = "/".join(parts[:i])
            if self.isdir(p):
                continue
            if self.exists(p):
                raise FileExistsError(tr("common.file_name_folder", folder=p))
            if not self.info()["no_empty"]:
                self._call("operations/mkdir", fs=self.fs, remote=self._rel(p))
                self._there.add(p)
                made.append(p)
        return made

    def rmdir(self, rel):
        self._there = {p for p in self._there if p != rel and not p.startswith(rel + "/")}
        if self.exists(rel):
            raise OSError(tr("storage.file_not_folder"))
        self._call("operations/rmdir", fs=self.fs, remote=self._rel(rel))

    def move(self, src, dst, op_id):
        same = self.same(src, dst)
        if not same and self.exists(dst):
            raise FileExistsError(tr("storage.another_file_appeared_destination"))
        for wait in (*WAITS, None):
            error = None
            try:
                self._call(
                    "operations/movefile",
                    timeout=6 * 3600,
                    srcFs=self.fs,
                    srcRemote=self._rel(src),
                    dstFs=self.fs,
                    dstRemote=self._rel(dst),
                    _config={"IgnoreExisting": not same},
                )
            except OSError as e:
                error = e
            try:
                if same:
                    if not error or self._spelled(dst):
                        return
                    raise error
                at_src = self.exists(src)
                if not at_src and (not error or self.exists(dst)):
                    return
                at_dst = self.exists(dst)
            except OSError as e:
                if e is error:
                    raise
                raise Unclear(tr("storage.connection_lost_while_moving", file=src)) from None
            if at_src and at_dst:
                raise (
                    CopyStayed(f"{CUT_OFF} at {dst}")
                    if error
                    else FileExistsError(tr("storage.another_file_appeared_destination"))
                )
            if not wait or not at_src or not error or not TEMPORARY.search(str(error)):
                raise error or OSError(tr("storage.cloud_didnt_move_file"))
            time.sleep(wait)

    def finish_move(self, src, dst):
        if self.checksum(src) == self.checksum(dst) != "":
            self._call("operations/deletefile", fs=self.fs, remote=self._rel(src))

    def _spelled(self, rel):
        parent, _, name = rel.rpartition("/")
        return any(n == name for n, _ in self.names(parent))

    def clean_up(self, src, dst, op_id):
        if not self.same(src, dst):
            return
        for name in (src.rpartition("/")[2], dst.rpartition("/")[2]):
            parent = dst.rpartition("/")[0]
            for n, _ in self.names(parent):
                if n.startswith(name + "-rclone-move-"):
                    self._call(
                        "operations/movefile",
                        srcFs=self.fs,
                        srcRemote=self._rel(f"{parent}/{n}"),
                        dstFs=self.fs,
                        dstRemote=self._rel(src),
                        _config={"IgnoreExisting": True},
                    )

    def walk(self, tops, skip):
        for top in tops:
            yield from self._walk(top, skip)

    def _walk(self, top, skip):
        try:
            if self._state(top) == "offline":
                raise OSError(tr("storage.not_connected"))
            info, self._there = self.info(), set()
            args = [_binary(), "lsjson", self.fs, "-R", "--files-only", "--no-mimetype", "--contimeout", "15s"]
            if info["hash"] and not info["slow"]:
                args += ["--hash", "--hash-type", info["hash"]]
            proc = subprocess.Popen(
                args,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=_env(RCLONE_DRIVE_SKIP_GDOCS="true", RCLONE_DRIVE_SKIP_SHORTCUTS="true"),
                **_NO_WINDOW,
            )
        except OSError as e:
            log.warning("%s: %s", self.fs, e)
            yield Folder(top, unreadable=True)
            return
        lines, said = queue.Queue(), collections.deque(maxlen=300)

        def read():
            for x in proc.stdout:
                lines.put(x)
            lines.put(None)

        reader = threading.Thread(target=said.extend, args=(proc.stderr,), daemon=True)
        reader.start()
        threading.Thread(target=read, daemon=True).start()
        leave_out, seen, files, bad, here = {"": False}, set(), [], [], top

        def skipped(d):
            if d not in leave_out:
                up, _, name = d.rpartition("/")
                leave_out[d] = skipped(up) or skip(f"{top}/{d}", name)
                self._there.add(f"{top}/{d}")
            return leave_out[d]

        try:
            while True:
                try:
                    line = lines.get(timeout=0.5)
                except queue.Empty:
                    yield Folder(here)
                    continue
                if line is None:
                    break
                line = line.strip().rstrip(b",")
                if line in (b"[", b"]", b""):
                    continue
                i = json.loads(line)
                p, d = i["Path"], i["Path"].rpartition("/")[0]
                if skipped(d) or i["Size"] < 0:
                    continue
                rel, here = f"{top}/{p}", f"{top}/{d}".rstrip("/")
                if bad_name(p) or (sys.platform == "win32" and "\\" in p):
                    bad.append((None, rel.encode("utf-8", "replace").decode()))
                    continue
                if info["twins"]:
                    if p in seen:
                        bad.append((rel, tr("storage.more_than_one_file", file=rel)))
                        continue
                    seen.add(p)
                value = (i.get("Hashes") or {}).get(info["hash"] or "")
                files.append((rel, i["Size"], _time(i["ModTime"]), self._sum(value) or None))
                if len(files) >= 500:
                    yield Folder(here, files, bad)
                    files, bad = [], []
            yield Folder(here, files, bad)
            if proc.wait():
                reader.join(2)
                text = b"".join(said).decode("utf-8", "replace")
                log.warning("rclone lsjson %s: %s", self.fs, text[-500:])
                closed = re.findall(r"ERROR : (.+?): error listing", text)
                total = re.search(r"with (\d+) errors", text)
                if not total or int(total[1]) != len(closed):
                    closed = [""]
                for d in closed:
                    if not skipped(d):
                        yield Folder(f"{top}/{d}".rstrip("/"), unreadable=True)
        finally:
            proc.kill()
            proc.wait()

    def quick(self, rel, size):
        full = self.checksum(rel)
        return full and "full:" + full

    def checksum(self, rel, job=None):
        if not (kind := self.info()["hash"]):
            return ""
        d = self._call("operations/hashsumfile", timeout=6 * 3600, fs=self.fs, remote=self._rel(rel), hashType=kind)
        return self._sum(d.get("hash"))

    def _sum(self, value):
        return f"{self.name}:{self._info['hash']}:{value}" if re.fullmatch(r"[\w+/=-]+", value or "", re.A) else ""


def make(clouds):
    return {name: Cloud(name, remote) for name, remote in clouds.items()}
