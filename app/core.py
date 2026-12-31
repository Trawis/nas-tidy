import contextlib
import datetime
import errno
import functools
import json
import logging
import logging.handlers
import os
import re
import shutil
import sqlite3
import threading
import time
from contextlib import closing

import storage
import updater
from i18n import tr
from names import nfc, same_key
from storage import paths
from storage.paths import CASELESS, CONFIG, QUARANTINES, clean_rel, skip_dir
from version import VERSION  # noqa: F401

SCHEMA = 1
DBPATH = os.path.join(CONFIG, "tidy.db")
NEW = DBPATH + ".new"
LOGFILE = os.path.join(CONFIG, "nas-tidy.log")
BACKUPS = os.path.join(CONFIG, "backup")

JUNK_NAMES = {
    ".ds_store",
    "thumbs.db",
    "ehthumbs.db",
    "ehthumbs_vista.db",
    "desktop.ini",
    ".localized",
    ".directory",
    "icon\r",
    "albumartsmall.jpg",
    ".bash_history~",
}
JUNK_EXT = {"tmp", "crdownload", "part", "partial", "download", "!ut"}
_JUNK_RE = re.compile(
    r"^(\._|~\$|~wrl\d+\.tmp$|\.~lock\..*#$|albumart_\{.*\}_(large|small)\.jpg$)|"
    r"(~|\.sw[op])$",
    re.I,
)

KIND_EXT = {
    "image": "jpg jpeg png gif heic heif webp avif jfif tif tiff bmp raw cr2 cr3 nef arw dng orf rw2 raf psd svg",
    "video": "mp4 mov m4v avi mkv wmv mts m2ts 3gp webm mpg mpeg",
    "audio": "mp3 m4a aac flac wav ogg opus wma aiff",
    "document": "pdf doc docx odt rtf txt md pages epub",
    "spreadsheet": "xls xlsx ods csv numbers",
    "presentation": "ppt pptx odp key",
    "archive": "zip rar 7z tar gz tgz bz2 xz",
    "program": "exe msi dmg pkg apk iso app deb rpm appimage bat cmd ps1 msix appx scr com",
    "code": "py js ts html css json xml yml yaml sh java c cpp h cs go rs php rb sql ipynb",
}
EXT_KIND = {e: k for k, exts in KIND_EXT.items() for e in exts.split()}


PROJECT = {
    "package.json",
    "pyproject.toml",
    "setup.py",
    "cargo.toml",
    "go.mod",
    "pom.xml",
    "build.gradle",
    "makefile",
    "cmakelists.txt",
    "composer.json",
    "gemfile",
}
PROJECT_ENDS = (".sln", ".slnx", ".csproj", ".vbproj", ".fsproj", ".vcxproj")


def marks_project(name):
    name = name.lower()
    return name in PROJECT or name.endswith(PROJECT_ENDS)


def kind_of(name, ext):
    n = name.lower()
    if n in JUNK_NAMES or ext in JUNK_EXT or _JUNK_RE.search(n):
        return "junk"
    return EXT_KIND.get(ext, "other")


log = logging.getLogger("nas-tidy")


class _Line(logging.Formatter):
    def formatMessage(self, record):  # noqa: N802
        return super().formatMessage(record).replace("\n", "\\n").replace("\r", "\\r")


class _Log(logging.handlers.RotatingFileHandler):
    def _open(self):
        f = open(self.baseFilename, self.mode, encoding=self.encoding, opener=lambda p, how: os.open(p, how, 0o600))
        with contextlib.suppress(OSError):
            os.chmod(self.baseFilename, 0o600)
        return f


def init_log():
    console = logging.StreamHandler()
    console.setLevel(logging.WARNING if paths.STANDALONE else logging.INFO)
    out = [console]
    try:
        os.makedirs(CONFIG, exist_ok=True)
        out.append(_Log(LOGFILE, maxBytes=1_000_000, backupCount=2, encoding="utf-8"))
    except OSError:
        pass
    for h in out:
        h.setFormatter(_Line("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S"))
        log.addHandler(h)
    log.setLevel(logging.INFO)
    log.propagate = False


def read_log(lines=300):
    try:
        with open(LOGFILE, encoding="utf-8", errors="replace") as f:
            return "".join(f.readlines()[-lines:])
    except OSError:
        return ""


def db():
    con = sqlite3.connect(DBPATH, timeout=60)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA synchronous=NORMAL")
    return con


def with_db(fn):

    @functools.wraps(fn)
    def call(*args, **kwargs):
        with closing(db()) as con:
            return fn(con, *args, **kwargs)

    return call


def _create_tables(con):
    con.executescript(
        """
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS files(
          id INTEGER PRIMARY KEY, path TEXT UNIQUE, dir TEXT, name TEXT, ext TEXT,
          size INTEGER, mtime REAL, kind TEXT, qhash TEXT, fhash TEXT, taken TEXT, seen INTEGER,
          changed INTEGER, look TEXT);
        CREATE INDEX IF NOT EXISTS i_size ON files(size);
        CREATE INDEX IF NOT EXISTS i_qhash ON files(qhash);
        CREATE INDEX IF NOT EXISTS i_fhash ON files(fhash);
        CREATE INDEX IF NOT EXISTS i_kind ON files(kind);
        CREATE TABLE IF NOT EXISTS scans(id INTEGER PRIMARY KEY, started REAL, finished REAL,
          files INTEGER, bytes INTEGER);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS plans(id INTEGER PRIMARY KEY, created REAL, kind TEXT,
          title TEXT, status TEXT, summary TEXT, applied REAL, undone REAL);
        CREATE TABLE IF NOT EXISTS ops(id INTEGER PRIMARY KEY, plan_id INTEGER, seq INTEGER,
          op TEXT, src TEXT, dst TEXT, size INTEGER, status TEXT DEFAULT 'pending',
          error TEXT, created TEXT, fhash TEXT, qhash TEXT, taken TEXT, note TEXT, folder TEXT, look TEXT,
          main TEXT);  -- the photo or video that this file belongs to
        CREATE INDEX IF NOT EXISTS i_ops ON ops(plan_id, seq);
        CREATE INDEX IF NOT EXISTS i_ops_src ON ops(src) WHERE op='move';
        CREATE INDEX IF NOT EXISTS i_ops_hash ON ops(fhash) WHERE fhash IS NOT NULL;
        CREATE INDEX IF NOT EXISTS i_look ON files(look) WHERE look IS NOT NULL;
        CREATE TABLE IF NOT EXISTS snippets(path TEXT PRIMARY KEY, size INTEGER, mtime REAL,
          method TEXT, text TEXT, chars INTEGER, created REAL);
        CREATE TABLE IF NOT EXISTS ai_runs(id INTEGER PRIMARY KEY, created REAL, finished REAL,
          scope TEXT, model TEXT, status TEXT, files INTEGER DEFAULT 0, done INTEGER DEFAULT 0,
          failed INTEGER DEFAULT 0, seconds REAL DEFAULT 0, prompt_tokens INTEGER DEFAULT 0,
          completion_tokens INTEGER DEFAULT 0, error TEXT, notes TEXT);
        CREATE TABLE IF NOT EXISTS ai_suggestions(id INTEGER PRIMARY KEY, run_id INTEGER,
          path TEXT, size INTEGER, mtime REAL, task TEXT, value_json TEXT, confidence REAL,
          model TEXT, created REAL, status TEXT DEFAULT 'new', jd_id TEXT, new_name TEXT,
          use_jd INTEGER DEFAULT 0, use_name INTEGER DEFAULT 0, plan_id INTEGER);
        CREATE TABLE IF NOT EXISTS media(id INTEGER PRIMARY KEY, scope TEXT, kind TEXT, title TEXT,
          year INTEGER, alt TEXT, files TEXT, base TEXT, disc TEXT, use INTEGER DEFAULT 1, source TEXT, match_id TEXT,
          ids TEXT, matches TEXT, names TEXT, confidence TEXT, reason TEXT, new_title TEXT, new_year INTEGER, aired TEXT);
        CREATE TABLE IF NOT EXISTS media_cache(key TEXT PRIMARY KEY, body TEXT, fetched REAL);
        CREATE INDEX IF NOT EXISTS i_sugg_run ON ai_suggestions(run_id);
        CREATE INDEX IF NOT EXISTS i_sugg_path ON ai_suggestions(path);
        """
    )


def disk_full(e):
    if "full" in str(e) or getattr(e, "errno", None) == errno.ENOSPC:
        return True
    try:
        return "disk I/O" in str(e) and shutil.disk_usage(CONFIG).free < 1 << 20
    except OSError:
        return False


_lock_con = None


def lock_config():
    global _lock_con
    try:
        os.makedirs(CONFIG, exist_ok=True)
        _lock_con = sqlite3.connect(os.path.join(CONFIG, "lock.db"), timeout=5, check_same_thread=False)
        _lock_con.execute("BEGIN EXCLUSIVE")
    except (OSError, sqlite3.OperationalError) as e:
        if "locked" in str(e):
            raise SystemExit(
                f"NAS Tidy is already running with the config folder {CONFIG}. Stop that one first."
            ) from None


def init_db():
    try:
        os.makedirs(CONFIG, exist_ok=True)
        if not os.path.exists(DBPATH) and os.path.exists(NEW) and not _damaged(NEW):
            os.replace(NEW, DBPATH)
        notice = _restore() if not _restore_chosen() and _damaged() else ""
        if not notice and not os.path.exists(DBPATH) and (old := backups()):
            notice = tr("scan.no_database_found_restore", file=os.path.basename(old[-1]))
        con = db()
        os.chmod(DBPATH, 0o600)
        if con.execute("PRAGMA user_version").fetchone()[0] > SCHEMA and (copy := updater.to_restore(CONFIG)):
            con.close()
            for name in ("login.json", "folders.json", "rclone.conf"):
                if copy.with_name(name).is_file():
                    shutil.copy2(copy.with_name(name), os.path.join(CONFIG, name))
            _put_in_place(copy, "newer", tr("updates.settings_as_before"))
            con = db()
            os.chmod(DBPATH, 0o600)
        if con.execute("PRAGMA user_version").fetchone()[0] > SCHEMA:
            raise SystemExit(f"{DBPATH} was made by a newer version of NAS Tidy. Install that one.")
        con.execute(f"PRAGMA user_version={SCHEMA}")
    except (OSError, sqlite3.OperationalError) as e:
        if disk_full(e):
            raise SystemExit(
                f"The disk with the config folder {CONFIG} is full. Free some space there, then start again."
            ) from None
        who = " " + tr("scan.user", getuid=os.getuid(), getgid=os.getgid()) if hasattr(os, "getuid") else ""
        raise SystemExit(f"Can't write to the config folder {CONFIG}{who}: {e}") from None
    _create_tables(con)
    con.commit()
    con.close()
    if notice:
        set_setting("notice", notice)
    QUARANTINES[:] = json.loads(get_setting("quarantine", '["_to_delete"]'))


def _damaged(path=DBPATH):
    if not os.path.exists(path):
        return False
    if not os.path.getsize(path):
        return bool(backups())
    try:
        with closing(sqlite3.connect(path, timeout=60)) as con:
            return con.execute("PRAGMA quick_check(1)").fetchone()[0] != "ok"
    except sqlite3.OperationalError:
        raise
    except sqlite3.DatabaseError:
        return True


def backups():
    if not os.path.isdir(BACKUPS):
        return []
    return [os.path.join(BACKUPS, f) for f in sorted(os.listdir(BACKUPS)) if re.fullmatch(r"tidy-[\d-]+\.db", f)]


_backup_lock = threading.Lock()


def backup():
    with _backup_lock:
        return _backup()


def _backup():
    os.makedirs(BACKUPS, exist_ok=True)
    path = os.path.join(BACKUPS, time.strftime("tidy-%Y-%m-%d-%H%M%S.db"))
    tmp = os.path.join(BACKUPS, "new.tmp")
    if os.path.exists(tmp):
        os.remove(tmp)
    try:
        _copy_db(tmp)
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    keep, size = 0, 0
    for old in reversed(backups()):
        keep, size = keep + 1, size + os.path.getsize(old)
        if keep > 10 or (keep > 3 and size > 1 << 30):
            os.remove(old)
    return path


def _copy_db(tmp):
    with closing(sqlite3.connect(tmp)) as con:
        _create_tables(con)
        con.execute("PRAGMA journal_mode=DELETE")
        con.execute(f"PRAGMA user_version={SCHEMA}")
    with closing(db()) as con:
        con.execute("ATTACH ? AS b", (tmp,))
        for t in ("settings", "plans", "ops", "ai_runs", "ai_suggestions"):
            cols = ",".join(r[1] for r in con.execute(f"PRAGMA b.table_info({t})"))
            keep = " WHERE key NOT IN ('sessions','notice') AND key NOT GLOB '*_key'" if t == "settings" else ""
            con.execute(f"INSERT INTO b.{t}({cols}) SELECT {cols} FROM main.{t}{keep}")
        con.commit()


def _set_aside(name):
    when = time.strftime("%Y-%m-%d-%H%M%S")
    for ext in ("", "-wal", "-shm"):
        if os.path.exists(DBPATH + ext):
            os.replace(DBPATH + ext, os.path.join(CONFIG, f"{name}-{when}.db{ext}"))


def _put_in_place(source, old, notice):
    for ext in ("-wal", "-shm", ""):
        if os.path.exists(NEW + ext):
            os.remove(NEW + ext)
    shutil.copyfile(source, NEW)
    with closing(sqlite3.connect(NEW)) as con:
        con.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('notice',?)", (notice,))
        con.commit()
    with open(NEW, "rb+") as f:
        os.fsync(f.fileno())
    _set_aside(old)
    os.replace(NEW, DBPATH)


def _restore_chosen():
    chosen = os.path.join(CONFIG, "restore.db")
    if not os.path.exists(chosen):
        return False
    if not os.path.getsize(chosen) or _damaged(chosen):
        raise SystemExit(f"{chosen} is damaged. Use another backup, or remove it.")
    try:
        with closing(sqlite3.connect(chosen)) as con:
            for t, cols in (
                ("settings", "key,value"),
                ("plans", "id,kind,title,status,summary"),
                ("ops", "plan_id,seq,op,src,dst,status"),
            ):
                con.execute(f"SELECT {cols} FROM {t} LIMIT 0")
    except sqlite3.OperationalError:
        raise SystemExit(
            f"{chosen} is not a backup of NAS Tidy. Use a file from the folder backup, or remove it."
        ) from None
    _put_in_place(chosen, "before-restore", tr("scan.settings_plans_restored_scan"))
    os.remove(chosen)
    log.warning("Restored from restore.db")
    return True


def _restore():
    for b in reversed(backups()):
        if os.path.getsize(b) and not _damaged(b):
            text = tr(
                "scan.database_damaged_settings_plans",
                file=os.path.basename(b),
            )
            _put_in_place(b, "damaged", text + ", " + tr("scan.scan_again"))
            log.error(text)
            return ""
    _set_aside("damaged")
    text = tr("scan.database_damaged_no_backup")
    log.error(text)
    return text + ", " + tr("scan.scan_again")


def get_setting(key, default=""):
    con = db()
    r = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    con.close()
    return r["value"] if r else default


def set_setting(key, value):
    con = db()
    con.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (key, value))
    con.commit()
    con.close()


def under(prefix, col="path"):
    prefix = clean_rel(prefix)
    if not prefix:
        return "1=1", ()
    p = prefix + "/"
    return f"({col} >= ? AND {col} < ?)", (p, p + "\U0010ffff")


def split_rel(rel):
    d, _, n = rel.rpartition("/")
    stem, dot, ext = n.rpartition(".")
    ext = ext.lower() if dot and stem else ""
    return d, n, ext


def split_name(name):
    stem, dot, ext = name.rpartition(".")
    return (stem, ext) if dot and stem else (name, "")


JOB = {
    "name": None,
    "running": False,
    "done": 0,
    "total": 0,
    "message": "",
    "error": None,
    "finished": None,
    "cancel": False,
    "cancellable": False,
}
_lock = threading.Lock()


def start_job(name, fn, *args):
    with _lock:
        if JOB["running"]:
            raise RuntimeError(tr("common.another_job_running_wait"))
        JOB.update(
            name=name,
            running=True,
            done=0,
            total=0,
            message=tr("scan.starting"),
            error=None,
            finished=None,
            cancel=False,
            cancellable=False,
            warn=False,
        )

    def run():
        start = time.time()
        log.info("Started: %s", name)
        try:
            storage.ask_again()
            fn(JOB, *args)
            JOB["message"] = JOB.get("message") or tr("common.done_2")
            log.info("%s (%.0f s)", JOB["message"], time.time() - start)
        except (RuntimeError, ValueError) as e:
            log.warning("%s: %s", name, getattr(e, "log", e))
            JOB["error"] = str(e)
        except Exception as e:
            log.exception("%s failed", name)
            JOB["error"] = storage.plain_error(e)
        finally:
            JOB["running"] = False
            JOB["finished"] = time.time()

    threading.Thread(target=run, name="job", daemon=True).start()


UPSERT = """
INSERT INTO files(path,dir,name,ext,size,mtime,kind,seen,qhash) VALUES(?,?,?,?,?,?,?,?,?)
ON CONFLICT(path) DO UPDATE SET
  qhash=COALESCE(excluded.qhash, CASE WHEN files.size=excluded.size AND files.mtime=excluded.mtime THEN files.qhash END),
  fhash=CASE WHEN files.size=excluded.size AND files.mtime=excluded.mtime AND files.qhash=COALESCE(excluded.qhash, files.qhash) THEN files.fhash END,
  taken=CASE WHEN files.size=excluded.size AND files.mtime=excluded.mtime THEN files.taken END,
  look=CASE WHEN files.size=excluded.size AND files.mtime=excluded.mtime THEN files.look END,
  dir=excluded.dir, name=excluded.name, ext=excluded.ext, size=excluded.size,
  mtime=excluded.mtime, kind=excluded.kind
WHERE size!=excluded.size OR mtime!=excluded.mtime OR kind!=excluded.kind OR qhash IS NOT COALESCE(excluded.qhash, qhash)
"""


def _save(con, batch):
    con.executemany(UPSERT, batch)
    con.executemany("UPDATE files SET seen=? WHERE path=?", [(r[7], r[0]) for r in batch])
    con.commit()
    batch.clear()


DEFAULT_EXCLUDE = "" if paths.STANDALONE else "docker"


def excludes():
    out = []
    for line in get_setting("exclude", DEFAULT_EXCLUDE).splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            out.append(_ex_key(clean_rel(line)))
    return out


def _ex_key(rel):
    return same_key(rel) if CASELESS else nfc(rel)


def is_excluded(rel, ex):
    rel = _ex_key(rel)
    return any(rel == x or rel.startswith(x + "/") for x in ex)


def _keep_known(con, batch, rel, seen):
    _save(con, batch)
    w, p = under(rel)
    con.execute(f"UPDATE files SET seen=? WHERE {w}", (seen, *p))
    con.commit()


def _gone_shares(con, ex):
    tops = (
        storage.tops()
        if paths.STANDALONE
        else [
            r[0]
            for r in con.execute(
                "SELECT DISTINCT substr(path, 1, instr(path, '/') - 1) FROM files WHERE instr(path, '/')"
            )
        ]
    )
    out = []
    for t in tops:
        w, p = under(t)
        if (
            not is_excluded(t, ex)
            and con.execute(f"SELECT 1 FROM files WHERE {w} LIMIT 1", p).fetchone()
            and storage.of(t).unplugged(t)
        ):
            out.append(t)
    return out


def _walks(gone, ex):

    def skip(rel, name):
        return skip_dir(name) or is_excluded(rel, ex)

    disks = [t for t in paths.SHARES if t not in gone] if paths.STANDALONE else [""]
    yield from storage.LOCAL.walk(disks, lambda rel, name: skip(rel, name) or rel in storage.CLOUDS)
    for name, cloud in storage.CLOUDS.items():
        if name not in gone and not is_excluded(name, ex):
            yield from cloud.walk([name], skip)


def scan(job):
    ex = excludes()
    bad, denied, readonly, parts = [], [], set(), []
    con = db()
    before = con.execute("SELECT COUNT(*) FROM files").fetchone()[0]
    if not storage.tops():
        con.close()
        raise RuntimeError(tr("scan.no_shared_folders_check", folder=paths.DATA))
    seen = int(time.time() * 1000)
    started = time.time()
    gone = _gone_shares(con, ex)
    for t in gone:
        _keep_known(con, [], t, seen)
    batch, n, total = [], 0, 0
    job["cancellable"] = True
    for d in _walks(gone, ex):
        if job["cancel"]:
            con.commit()
            con.close()
            job["message"] = tr("scan.scan_stopped")
            return
        for rel, size, mtime, checksum in d.files:
            folder, name, ext = split_rel(rel)
            if part := re.fullmatch(r"\.nastidy-(\d+)\.part", name):
                parts.append((rel, int(part[1])))
                continue
            kind = kind_of(name, ext)
            checksum = checksum if size and kind != "junk" else None
            batch.append((rel, folder, name, ext, size, mtime, kind, seen, checksum and "full:" + checksum))
            total += size
        n += len(d.files)
        bad += d.bad
        if d.readonly and d.files:
            readonly.add(d.readonly)
        if d.unreadable:
            _keep_known(con, batch, "" if d.rel == "/" else d.rel, seen)
            denied.append(d.rel)
        if len(batch) >= 2000:
            _save(con, batch)
        job["done"] = n
        job["message"] = tr("scan.scanning_files_found_now", n=n, folder=d.rel)
    _save(con, batch)
    if before and not n and not denied and not gone:
        con.close()
        raise RuntimeError(tr("scan.no_files_found_but"))
    con.executemany("DELETE FROM files WHERE path=?", [(rel,) for rel, _ in bad if rel])
    con.execute("DELETE FROM files WHERE seen != ?", (seen,))
    con.execute("INSERT INTO scans(started,finished,files,bytes) VALUES(?,?,?,?)", (started, time.time(), n, total))
    con.execute(
        "INSERT OR REPLACE INTO settings(key,value) VALUES('bad_names',?)",
        (json.dumps([text for _, text in bad[:200]], ensure_ascii=False),),
    )
    _remove_parts(con, parts)
    con.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('scanned',?)", (json.dumps(sorted(storage.tops())),))
    con.execute("DELETE FROM settings WHERE key='notice'")
    con.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('gone',?)", (json.dumps(gone, ensure_ascii=False),))
    con.execute(
        "INSERT OR REPLACE INTO settings(key,value) VALUES('denied',?)", (json.dumps(denied[:200], ensure_ascii=False),)
    )
    con.execute(
        "INSERT OR REPLACE INTO settings(key,value) VALUES('readonly',?)",
        (json.dumps(sorted(readonly)[:200], ensure_ascii=False),),
    )
    con.commit()
    con.close()
    job["warn"] = bool(gone)
    job["message"] = (
        tr("scan.scan_finished_files_found", n=n)
        + (" · " + tr("scan.not_connected", names=", ".join(gone)) if gone else "")
        + (" · " + tr("scan.files_left_out_because", n=len(bad)) if bad else "")
        + (" · " + tr("scan.folders_cant_read", n=len(denied)) if denied else "")
        + (" · " + tr("scan.folders_read_only", n=len(readonly)) if readonly else "")
    )


def _remove_parts(con, parts):
    for rel, op in parts:
        o = con.execute("SELECT src, dst FROM ops WHERE id=?", (op,)).fetchone()
        try:
            if (
                o
                and any(p.rpartition("/")[0] == rel.rpartition("/")[0] for p in o)
                and (storage.exists(o["src"]) or storage.exists(o["dst"]))
            ):
                storage.of(rel).clean_up(o["src"], o["dst"], op)
        except OSError:
            pass


def project_check(con):
    con.create_function("marks_project", 1, marks_project, deterministic=True)
    projects = {r[0] for r in con.execute("SELECT DISTINCT dir FROM files WHERE marks_project(name)") if "/" in r[0]}
    known = {"": False}

    def check(d):
        if d not in known:
            known[d] = d in projects or check(d.rpartition("/")[0])
        return known[d]

    return check if projects else lambda d: False


def inside(folders):
    tops = tuple(nfc(f) + "/" for f in folders)
    return lambda path: not tops or nfc(path).startswith(tops)


@with_db
def find_dupes(con, job, min_size=1, folders=()):
    m = max(1, int(min_size))
    con.create_function("inside", 1, inside(folders), deterministic=True)
    if not con.execute("SELECT 1 FROM scans LIMIT 1").fetchone():
        raise RuntimeError(tr("common.run_scan_overview_page_first"))
    job["cancellable"] = True
    stopped = tr("scan.search_stopped_list_not")
    con.executemany(
        "INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)",
        [
            ("compared", "1"),
            ("dupes_stopped", "1"),
            ("dupes_note", stopped),
            ("dupes_min", str(m)),
            ("dupes_folders", json.dumps([*folders])),
        ],
    )
    con.commit()
    rows = con.execute(
        """SELECT id,path,dir,size,qhash FROM files WHERE size>=? AND kind!='junk' AND inside(path) AND size IN
           (SELECT size FROM files WHERE size>=? AND kind!='junk' AND inside(path) GROUP BY size HAVING COUNT(*)>1)""",
        (m, m),
    ).fetchall()
    job["total"] = len(rows)
    job["done"] = 0
    seen = set()
    in_project, left_out, again = project_check(con), 0, ("err", "link", "project", "none")
    for i, r in enumerate(rows):
        if job["cancel"]:
            break
        q = r["qhash"] or "err"
        try:
            if in_project(r["dir"]):
                q, left_out = f"project:{r['id']}", left_out + 1
            else:
                store = storage.of(r["path"])
                me = store.identity(r["path"])
                if me and me in seen:
                    q = f"link:{r['id']}"
                elif q.startswith(again):
                    q = store.quick(r["path"], r["size"]) or f"none:{r['id']}"
                seen.add(me)
        except (OSError, ValueError):
            if q.startswith(again):
                q = f"err:{r['id']}"
        if q != r["qhash"]:
            con.execute("UPDATE files SET qhash=?, fhash=NULL WHERE id=?", (q, r["id"]))
        job["done"] = i + 1
        job["message"] = tr("scan.step_1_2_checking", n=i + 1, total=len(rows))
        con.commit()
    cands = con.execute(
        """SELECT id,path,size,qhash,fhash FROM files WHERE size>=? AND kind!='junk' AND inside(path) AND qhash IN
           (SELECT qhash FROM files WHERE qhash IS NOT NULL AND qhash NOT LIKE 'err:%'
            AND size>=? AND kind!='junk' AND inside(path) GROUP BY qhash HAVING COUNT(*)>1)""",
        (m, m),
    ).fetchall()
    todo = [r for r in cands if r["fhash"] is None or r["fhash"].startswith("err")]
    job["total"] = sum(r["size"] for r in todo) or 1
    job["done"] = done = 0
    for i, r in enumerate(todo):
        if job["cancel"]:
            break
        job["message"] = tr("scan.step_2_2_comparing", n=i + 1, total=len(todo))
        changed = None
        try:
            full, known = r["qhash"].partition("full:")[1:]
            changed = None if full else storage.stat(r["path"]).changed
            fh = known if full else storage.of(r["path"]).checksum(r["path"], job)
        except (OSError, ValueError):
            fh = f"err:{r['id']}"
        if fh is None:
            break
        done += r["size"]
        job["done"] = done
        con.execute("UPDATE files SET fhash=?, changed=? WHERE id=?", (fh, changed, r["id"]))
        con.commit()
    bad = con.execute("SELECT path FROM files WHERE qhash LIKE 'err:%' OR fhash LIKE 'err:%' ORDER BY path").fetchall()
    none = con.execute("SELECT COUNT(*) FROM files WHERE qhash LIKE 'none:%'").fetchone()[0]
    notes = [
        left_out and tr("scan.files_software_projects_left", n=left_out),
        none and tr("scan.cloud_files_no_checksum", n=none),
        bad
        and tr(
            "scan.files_cant_read_example",
            n=len(bad),
            file=bad[0][0],
        ),
    ]
    note = " · ".join(filter(None, notes))
    if job["cancel"]:
        note = f"{stopped} · {note}".strip(" ·")
    con.executemany(
        "INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)",
        [("dupes_note", note), ("compared_at", str(time.time())), ("dupes_stopped", "1" if job["cancel"] else "")],
    )
    con.commit()
    job["message"] = note if job["cancel"] else tr("scan.duplicate_search_finished", note=note).strip(" ·")


@functools.cache
def pillow():
    from PIL import Image

    try:
        import pillow_heif

        pillow_heif.register_heif_opener()
    except Exception as e:
        log.warning("HEIC photos can't be read: %s", e)
    return Image


def day(ts):
    try:
        return datetime.date.fromtimestamp(ts).isoformat()
    except (OSError, OverflowError, ValueError):
        return "1970-01-01"
