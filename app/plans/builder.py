import datetime
import json
import re
import time
from contextlib import closing

import platforms
import storage
from core import (
    JOB,
    db,
    excludes,
    is_excluded,
    marks_project,
    set_setting,
    split_name,
    split_rel,
    under,
)
from i18n import tr
from names import BAD_CHARS, nfc, same_key, unsafe_name
from storage import (
    CUT_OFF,
    Listings,
    canon_path,
    connected,
    entry_like,
    join,
    plain_error,
)
from storage.paths import QUARANTINES, clean_rel, quarantine_in, skip_dir, top_of


def collides(dst, src=None, listings=None):
    ex = entry_like(dst, listings)
    if ex is None:
        return False
    if src is not None:
        sd, _, sn = clean_rel(src).rpartition("/")
        dd = clean_rel(dst).rpartition("/")[0]
        if ex == sn and _same(sd, dd):
            return False
    return True


def _same(a, b):
    try:
        return a == b or storage.same(a, b)
    except OSError:
        return False


def excluded_text():
    return tr("plans.folder_excluded_settings")


class Builder:
    def __init__(self):
        self.ops, self.seen = [], 0
        self.taken = set()
        self.dirs = {}
        self.skipped = []
        self.listings = Listings()
        self._parents = {}
        self._bad_dirs = {}
        self._access = {}
        self._locked = {}
        self.readonly = 0
        self._last = {}
        self._isdir = {}
        self.excluded = excludes()
        self.went = {}
        self.mains = {}
        self.notes = {}
        self.renamed = 0
        self.split = set()

    def isdir(self, rel):
        if rel not in self._isdir:
            self._isdir[rel] = storage.isdir(rel)
        return self._isdir[rel]

    def _new_dir_problem(self, parent):
        parts = parent.split("/") if parent else []
        if not parts or not self.isdir(parts[0]):
            return (
                tr("common.not_connected", folder=parts[0])
                if parts and parts[0] in storage.tops()
                else tr("plans.new_place_outside_shared")
            )
        if any(skip_dir(p) for p in parts):
            return tr("plans.new_place_system_folder")
        for i in range(len(parts)):
            p = "/".join(parts[: i + 1])
            if not self.isdir(p):
                if storage.exists(p):
                    return tr("common.file_name_folder", folder=p)
                why = (
                    tr("plans.would_hidden")
                    if parts[i].startswith(".")
                    else unsafe_name(parts[i], storage.of(p).name_max(p))
                )
                if why:
                    return tr("plans.folder", folder=parts[i], why=why)
        return None

    def _no_access(self, folder):
        if folder not in self._access:
            self._access[folder] = (
                tr("common.not_connected", folder=top_of(folder))
                if not connected(folder)
                else excluded_text()
                if is_excluded(folder, self.excluded)
                else None
            )
        return self._access[folder]

    def _add(self, op, src, dst, size, *folders):
        for f in folders:
            if f not in self._locked:
                self._locked[f] = bool(storage.of(f).locked(f))
        self.readonly += any(self._locked[f] for f in folders)
        self.ops.append((op, src, dst, size))

    def _canon(self, rel):
        parent, _, name = clean_rel(rel).rpartition("/")
        key = nfc(parent)
        if parent and not storage.of(rel).caseless and self.isdir(parent):
            if key not in self._bad_dirs:
                self._bad_dirs[key] = self._new_dir_problem(parent)
            return f"{parent}/{name}"
        if key not in self._parents:
            self._parents[key] = canon_path(parent + "/x").rpartition("/")[0] if parent else ""
            self._bad_dirs[key] = self._new_dir_problem(self._parents[key])
        parts = (self._parents[key] + "/" + name).lstrip("/").split("/")
        for i in range(len(parts) - 1):
            k = nfc("/".join(parts[: i + 1]))
            if k in self.dirs:
                parts[: i + 1] = self.dirs[k].split("/")
            else:
                self.dirs[k] = "/".join(parts[: i + 1])
        return "/".join(parts)

    def _free(self, dst, src=None):
        return same_key(dst) not in self.taken and not collides(dst, src, self.listings)

    def collides(self, dst):
        return collides(dst, None, self.listings)

    def folder_problem(self, src, dst):
        return self._new_dir_problem(dst) or self._no_access(src) or self._no_access(dst)

    def _progress(self):
        self.seen += 1
        if self.seen % 1000 == 0 and JOB["name"] == "plan":
            JOB["message"] = tr("plans.creating_plan_files_checked", n=self.seen)
            if JOB["cancel"]:
                raise RuntimeError(tr("plans.stopped_no_plan_created"))

    def move(self, src, dst, size=None, collide="suffix", main=None, sides=()):
        self._progress()
        try:
            if main:
                self.mains[src] = main
            return self._move(src, dst, size, collide, sides)
        except (OSError, ValueError) as e:
            if storage.of(src) is not storage.LOCAL and not isinstance(e, FileExistsError):
                raise
            self.skipped.append((src, plain_error(e)))
            return False

    def _move(self, src, dst, size, collide, sides):
        dst = self._canon(dst)
        if src == dst:
            return False
        parent, _, name = dst.rpartition("/")
        if storage.of(src) is not storage.of(dst):
            self.skipped.append((src, tr("common.files_cant_moved_into")))
            return False
        undated = lambda p: re.sub(r"/\d{4}-\d\d-\d\d/", "/", same_key(p), count=1)
        removed = quarantine_in(dst) and undated(dst) == undated(quarantine_dst(src))
        why = None if removed else self._bad_dirs.get(nfc(parent))
        if not why and nfc(name) != nfc(src.rpartition("/")[2]):
            why = unsafe_name(name, storage.of(parent).name_max(parent))
        why = why or self._no_access(src.rpartition("/")[0]) or self._no_access(parent)
        if why:
            self.skipped.append((src, why))
            return False
        if not self._free(dst, src) or not all(self._free(name_for(dst), side) for side, name_for in sides):
            if collide == "skip":
                self.skipped.append((src, tr("plans.file_new_name_already")))
                return False
            d = split_rel(dst)[0]
            stem, ext = split_name(split_rel(dst)[1])
            limit = storage.of(d).name_max(d)
            key = same_key(dst)
            i = self._last.get(key, 1) + 1
            while True:
                tail = f" ({i})" + (f".{ext}" if ext else "")
                s = stem
                while len((s + tail).encode()) > limit and s:
                    s = s[:-1]
                cand = f"{d}/{s.rstrip()}{tail}"
                cand = cand.lstrip("/")
                if self._free(cand) and all(self._free(name_for(cand)) for _, name_for in sides):
                    self._last[key] = i
                    dst = cand
                    break
                i += 1
        self.renamed += nfc(name) != nfc(dst.rpartition("/")[2])
        self.taken.add(same_key(dst))
        self._add("move", src, dst, size, src.rpartition("/")[0], dst.rpartition("/")[0])
        self.went[src] = dst
        return True

    def mkdir(self, path):
        path = self._canon(path + "/x").rpartition("/")[0]
        why = self._new_dir_problem(path) or self._no_access(path)
        if why:
            self.skipped.append((path, why))
            return
        self.dirs.setdefault(nfc(path), path)
        if same_key(path) in self.taken:
            return
        self.taken.add(same_key(path))
        self._add("mkdir", None, path, None, path)

    def rmdir(self, path):
        why = self._no_access(path.rpartition("/")[0])
        if why:
            self.skipped.append((path, why))
            return
        self._add("rmdir", None, path, None, path.rpartition("/")[0])

    def save(self, kind, title, extra=None):
        summary = {
            "moves": sum(1 for o in self.ops if o[0] == "move"),
            "folders": sum(1 for o in self.ops if o[0] == "mkdir"),
            "removed": sum(1 for o in self.ops if o[0] == "rmdir"),
            "bytes": sum(o[3] or 0 for o in self.ops),
            "skipped": len(self.skipped),
            "skipped_examples": [f"{s}: {why}" for s, why in self.skipped[:200]],
        }
        if extra:
            summary.update(extra)
        if self.split:
            summary["split"] = len(self.split)
        if self.renamed and kind in ("organize", "jd-file"):
            summary["notes"] = [*summary.get("notes", []), tr("plans.files_get_number", n=self.renamed)]
        if self.readonly:
            summary["notes"] = [tr("plans.changes_need_write_access", n=self.readonly), *summary.get("notes", [])]
        if not self.ops:
            return {"plan_id": None, "summary": summary}
        con = db()
        scan = con.execute("SELECT MAX(finished) FROM scans").fetchone()[0]
        if days := int((time.time() - (scan or time.time())) // 86400):
            summary["notes"] = [
                *summary.get("notes", []),
                tr("plans.last_scan_days_ago", n=days),
            ]
        if kind in REPLACEABLE:
            old = con.execute(
                "SELECT id FROM plans WHERE kind=? AND status='draft' AND (title=? OR kind='ai') AND NOT EXISTS "
                "(SELECT 1 FROM ops WHERE plan_id=plans.id AND status='left out')",
                (kind, title),
            ).fetchall()
            summary["replaced"] = [oid for (oid,) in old if drop_draft(con, oid)]
        cur = con.execute(
            "INSERT INTO plans(created,kind,title,status,summary) VALUES(?,?,?,?,?)",
            (time.time(), kind, title, "draft", json.dumps(summary)),
        )
        pid = cur.lastrowid
        con.executemany(
            "INSERT INTO ops(plan_id,seq,op,src,dst,size,note,main) VALUES(?,?,?,?,?,?,?,?)",
            [
                (pid, i, o[0], o[1], o[2], o[3], self.notes.get(o[1]), self.mains.get(o[1]))
                for i, o in enumerate(self.ops)
            ],
        )
        con.commit()
        con.close()
        return {"plan_id": pid, "kind": kind, "summary": summary}


def retry_plan(pid):
    with closing(db()) as con:
        p = con.execute("SELECT * FROM plans WHERE id=? AND status='applied'", (pid,)).fetchone()
        steps = con.execute(
            "SELECT o.op, o.src, o.dst, o.size, o.note, o.error, o.main, f.size AS now FROM ops o LEFT JOIN files f ON f.path=o.src "
            "WHERE o.plan_id=? AND o.status IN ('skipped','error') ORDER BY o.seq",
            (pid,),
        ).fetchall()
        moved = {r[0] for r in con.execute("SELECT src FROM ops WHERE plan_id=? AND status='done'", (pid,))}
        if not p or not steps:
            raise ValueError(tr("plans.all_changes_plan_done"))
    rest = [
        o
        for o in steps
        if o["op"] != "move"
        or o["size"] is None
        or (o["now"] is not None and (p["kind"] != "quarantine" or o["now"] == o["size"]))
    ]
    there, gone = moved | {o["src"] for o in rest}, len(steps) - len(rest)
    stay = [o for o in rest if o["main"] and o["main"] not in there]
    rest = [o for o in rest if o not in stay]
    if not rest and not gone:
        raise ValueError(tr("plans.nothing_left_do_other"))
    if not rest:
        raise ValueError(tr("plans.files_gone_changed_scan"))
    b = Builder()
    b.ops = [(o["op"], o["src"], o["dst"], o["size"] if o["now"] is None else o["now"]) for o in rest]
    b.notes = {o["src"]: o["note"] for o in rest if o["note"]}
    b.mains = {o["src"]: o["main"] for o in rest if o["main"] and o["main"] not in moved}
    b.notes.update(
        {o["src"]: f"{CUT_OFF} · {o['note'] or ''}".strip(" ·") for o in rest if (o["error"] or "").startswith(CUT_OFF)}
    )
    notes = []
    if gone:
        notes.append(tr("plans.files_left_out_because", n=gone))
    if stay:
        notes.append(tr("plans.files_stay_photo_movie", n=len(stay)))
    return b.save(
        p["kind"],
        tr("plans.rest", plan=p["title"].partition(" · ")[0], id=pid),
        {"notes": notes},
    )


def drop_draft(con, pid):
    if not con.execute("UPDATE plans SET status='discarded' WHERE id=? AND status='draft'", (pid,)).rowcount:
        return False
    con.execute("DELETE FROM ops WHERE plan_id=?", (pid,))
    release_suggestions(con, pid)
    return True


def delete_plan(pid, was):
    with closing(db()) as con:
        if was == "draft":
            done = drop_draft(con, pid)
        else:
            done = con.execute("UPDATE plans SET status='deleted' WHERE id=? AND status=?", (pid, was)).rowcount
        con.commit()
    if not done:
        raise ValueError(tr("plans.plan_changed_another_window_reload_page", id=pid))


REPLACEABLE = {"organize", "rename", "jd-create", "jd-file", "ai", "afs", "cleanup", "media"}


def need_folder(con, scope):
    scope = clean_rel(scope)
    if not scope:
        con.close()
        raise ValueError(tr("plans.enter_folder"))
    w, p = under(scope)
    if not con.execute(f"SELECT 1 FROM files WHERE {w} LIMIT 1", p).fetchone():
        scanned = con.execute("SELECT 1 FROM scans LIMIT 1").fetchone()
        con.close()
        if not scanned:
            raise ValueError(tr("common.run_scan_overview_page_first"))
        raise ValueError(
            tr("plans.no_files_if_folder", folder=scope)
            if storage.isdir(scope)
            else tr("plans.folder_doesnt_exist", folder=scope)
        )
    return scope


def files_under(con, scope, recursive=True):
    w, p = under(scope)
    rows = con.execute(f"SELECT * FROM files WHERE {w} ORDER BY path", p).fetchall()
    if not recursive:
        s = clean_rel(scope)
        rows = [r for r in rows if r["dir"] == s]
    top = clean_rel(scope)
    projects = {r["dir"] for r in rows if marks_project(r["name"]) and r["dir"] != top}

    def in_project(d):
        while d and d != top:
            if d in projects:
                return True
            d = d.rpartition("/")[0]
        return False

    return [
        r
        for r in rows
        if not r["name"].startswith(".") and "/." not in "/" + r["dir"] and not (projects and in_project(r["dir"]))
    ]


def quarantine_dst(path):
    share, _, rest = path.partition("/")
    day = datetime.date.today().isoformat()
    folder = QUARANTINES[0]
    if not rest:
        return join(folder, day, share)
    if share == platforms.USER_HOMES and "/" in rest:
        user, _, sub = rest.partition("/")
        return join(share, user, folder, day, sub)
    return join(share, folder, day, rest)


def set_quarantine(name):
    name = nfc(name).strip()
    known = next((q for q in QUARANTINES if same_key(q) == same_key(name)), None)
    name = known or name
    if name == QUARANTINES[0]:
        return
    if JOB["running"]:
        raise ValueError(tr("common.wait_until_current_job"))
    if not known:
        if (
            not name
            or "/" in name
            or BAD_CHARS.search(name)
            or name.startswith(".")
            or skip_dir(name)
            or unsafe_name(name, 143)
        ):
            raise ValueError(tr("plans.cant_used_folder_name", name=name))
        used = _folder_in_use(name)
        if used:
            raise ValueError(tr("plans.already_used_other_files", folder=used))
    names = [name] + [q for q in QUARANTINES if q != name]
    set_setting("quarantine", json.dumps(names, ensure_ascii=False))
    QUARANTINES[:] = names


def _folder_in_use(name):
    key = same_key(name)
    con = db()
    if not con.execute("SELECT 1 FROM scans LIMIT 1").fetchone():
        con.close()
        raise ValueError(tr("plans.run_scan_first_nas"))
    dirs = [
        r[0]
        for r in con.execute(
            "SELECT DISTINCT dir FROM files UNION SELECT src FROM ops JOIN plans p ON p.id=plan_id "
            "WHERE p.status IN ('draft','applied','deleted') UNION SELECT dst FROM ops JOIN plans p "
            "ON p.id=plan_id WHERE p.status IN ('draft','applied','deleted')"
        )
        if r[0]
    ]
    con.close()
    for d in dirs:
        parts = d.split("/")
        for i, p in enumerate(parts):
            if same_key(p) == key:
                return "/".join(parts[: i + 1])
    for top in storage.user_folders():
        if same_key(top.partition("/")[0]) == key:
            return top.partition("/")[0]
        try:
            found = Listings().get(top).get(key)
        except OSError:
            continue
        if found and (nfc(found) != name or _has_entries(join(top, found))):
            return join(top, found)
    return None


def _has_entries(rel):
    try:
        return bool(storage.names(rel))
    except OSError:
        return True


def _removed_before(con, fhash):
    r = con.execute(
        "SELECT MAX(o.plan_id) FROM ops o JOIN plans p ON p.id=o.plan_id WHERE o.fhash=? "
        "AND o.op='move' AND o.status='done' AND p.status IN ('applied','deleted')",
        (fhash,),
    ).fetchone()
    return r[0]


def new_folder(target):
    return [tr("plans.new_folder_2", folder=target)] if target and not storage.isdir(target) else []


def _unmatched(paths):
    return {"unmatched": len(paths), "unmatched_examples": paths[:200]}


def release_suggestions(con, pid):
    con.execute("UPDATE ai_suggestions SET status='new', plan_id=NULL WHERE plan_id=?", (pid,))
