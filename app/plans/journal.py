import json
import sqlite3
import time
from contextlib import closing

import storage
from core import backup, db, excludes, is_excluded, kind_of, log, split_rel, under
from i18n import tr
from names import same_key
from storage import CUT_OFF, Listings, entry_like, join, plain_error
from storage.paths import clean_rel, quarantine_in

from plans.builder import (
    _removed_before,
    _same,
    collides,
    excluded_text,
    release_suggestions,
)


def _update_index(con, src, dst, keep=None):
    con.execute("DELETE FROM files WHERE path=?", (dst,))
    con.execute("UPDATE ai_suggestions SET path=? WHERE path=?", (dst, src))
    con.execute("DELETE FROM snippets WHERE path=?", (dst,))
    con.execute("UPDATE snippets SET path=? WHERE path=?", (dst, src))
    if quarantine_in(dst):
        con.execute("DELETE FROM files WHERE path=?", (src,))
        return
    d, n, ext = split_rel(dst)
    cur = con.execute(
        "UPDATE files SET path=?,dir=?,name=?,ext=?,taken=CASE WHEN name=? THEN taken END WHERE path=?",
        (dst, d, n, ext, n, src),
    )
    if cur.rowcount == 0 and not storage.isdir(dst):
        st = storage.stat(dst)
        k = keep or {}
        con.execute(
            "INSERT INTO files(path,dir,name,ext,size,mtime,kind,seen,qhash,fhash,taken,look) "
            "VALUES(?,?,?,?,?,?,?,0,?,?,?,?)",
            (
                dst,
                d,
                n,
                ext,
                st.size,
                st.mtime,
                kind_of(n, ext),
                k.get("qhash"),
                k.get("fhash"),
                k.get("taken"),
                k.get("look"),
            ),
        )


def _set_status(con, pid, status, old):
    con.execute("PRAGMA synchronous=FULL")
    ok = con.execute("UPDATE plans SET status=? WHERE id=? AND status=?", (status, pid, old)).rowcount
    con.commit()
    con.execute("PRAGMA synchronous=NORMAL")
    return ok


def _changed(row):
    try:
        st, store = storage.stat(row["path"]), storage.of(row["path"])
        if st.size == row["size"] and abs(st.mtime - row["mtime"]) > 2 and not store.keeps_dates and row["fhash"]:
            return store.checksum(row["path"]) != row["fhash"]
        return st.size != row["size"] or abs(st.mtime - row["mtime"]) > 2
    except (OSError, ValueError):
        return True


def _still_the_same(con, r):
    changed = storage.stat(r["path"]).changed
    if changed is None or changed == r["changed"]:
        return True
    same = storage.LOCAL.checksum(r["path"]) == r["fhash"]
    con.execute(
        "UPDATE files SET fhash=CASE WHEN ? THEN fhash END, qhash=CASE WHEN ? THEN qhash END, changed=? WHERE path=?",
        (same, same, changed, r["path"]),
    )
    con.commit()
    return same


def _why_not_quarantine(con, o):
    r = con.execute("SELECT * FROM files WHERE path=?", (o["src"],)).fetchone()
    if not (o["note"] or "").startswith("keeps "):
        if (
            r
            and r["fhash"]
            and not o["note"]
            and (pid := _removed_before(con, r["fhash"]))
            and not any(
                c["path"] != o["src"] and not _changed(c)
                for c in con.execute("SELECT * FROM files WHERE fhash=?", (r["fhash"],))
            )
        ):
            return tr("plans.last_copy_because_plan", id=pid)
        return None
    if not r or not r["fhash"] or _changed(r) or not _still_the_same(con, r):
        return tr("plans.file_changed_since_duplicate")
    for c in con.execute("SELECT * FROM files WHERE fhash=? AND path!=?", (r["fhash"], o["src"])).fetchall():
        if not _changed(c) and not _same(c["path"], o["src"]) and _still_the_same(con, c):
            return None
    return tr("plans.other_copy_changed_gone")


def choose_steps(pid, seq, on):
    with closing(db()) as con:
        q = (
            "UPDATE ops SET status=? WHERE plan_id=? AND status=? AND plan_id IN "
            "(SELECT id FROM plans WHERE status='draft')"
        )
        args = ["pending", pid, "left out"] if on else ["left out", pid, "pending"]
        if seq is not None:
            q += f" AND seq IN ({','.join('?' * len(seq))})"
            args += [int(x) for x in seq]
        con.execute(q, args)
        con.commit()
        return _counts(con, pid)


def need_status(pid, *status):
    con = db()
    p = con.execute("SELECT status FROM plans WHERE id=?", (pid,)).fetchone()
    con.close()
    if not p or p[0] not in status:
        raise ValueError(
            tr("plans.plan_changed_another_window_reload_page", id=pid)
            if p
            else tr("plans.plan_doesnt_exist_any", id=pid)
        )


def run(fn, job, pid):
    job["cancellable"] = True
    try:
        fn(job, pid)
    except Exception:
        recover_interrupted()
        raise
    if not try_backup():
        job["warn"], job["message"] = (
            True,
            tr(
                "plans.backup_settings_plans_failed",
                message=job["message"],
            ),
        )


def try_backup():
    try:
        return backup()
    except (OSError, sqlite3.Error) as e:
        log.error("Backup failed: %s", e)


class Disks:
    def __init__(self, con):
        self.con, self.known = con, {}

    def check(self, *rels):
        for rel in rels:
            top, sep, _ = clean_rel(rel).partition("/")
            if not sep:
                continue
            store = storage.of(top)
            try:
                if top not in self.known:
                    self.known[top] = store.disk(top) if not self._empty(store, top) else None
                ok = self.known[top] is not None and store.disk(top) == self.known[top]
            except OSError:
                ok = False
            if not ok:
                raise OSError(tr("common.not_connected", folder=top))

    def gone(self, *rels):
        try:
            self.check(*filter(None, rels))
        except OSError as e:
            return str(e)

    def _empty(self, store, top):
        w, p = under(top)
        return store.unplugged(top) and self.con.execute(f"SELECT 1 FROM files WHERE {w} LIMIT 1", p).fetchone()


def recover_interrupted():
    with closing(db()) as con:
        _recover(con)


KEEP_DAYS = 30


def forget_old_steps():
    with closing(db()) as con:
        con.execute(
            "DELETE FROM ops WHERE plan_id IN (SELECT id FROM plans WHERE status='undone' "
            "AND COALESCE(undone, applied, 0) < ?)",
            (time.time() - KEEP_DAYS * 86400,),
        )
        con.commit()


_BY_ANOTHER = """SELECT 1 FROM ops o JOIN plans p ON p.id=o.plan_id WHERE o.dst=:dst AND o.plan_id!=:me AND o.op='move'
    AND o.status='done' AND p.status IN ('applied','deleted') AND p.applied>
        (SELECT CASE status WHEN 'undoing' THEN applied ELSE created END FROM plans WHERE id=:me)
    AND NOT EXISTS (SELECT 1 FROM ops n JOIN plans q ON q.id=n.plan_id WHERE n.src=:dst AND n.op='move' AND n.status='done'
        AND q.status IN ('applied','deleted') AND q.applied>=p.applied) LIMIT 1"""


def _recover(con):
    for pid, status in con.execute("SELECT id, status FROM plans WHERE status IN ('applying','undoing')").fetchall():
        if not _recover_moves(con, pid, status):
            log.warning("Plan #%s was cut off, and its cloud isn't connected", pid)
            continue
        if status == "applying":
            _recover_folders(con, pid)
            con.execute(
                "UPDATE ops SET status='skipped', error=COALESCE(error, 'the plan was interrupted before this change') "
                "WHERE plan_id=? AND status='pending'",
                (pid,),
            )
            _finish_apply(con, pid)
        else:
            _finish_undo(con, pid)
        log.warning("Plan #%s was cut off while %s and has been recovered", pid, status)
    con.commit()


def _recover_moves(con, pid, status):
    doing, order = ("pending", "") if status == "applying" else ("done", "DESC")
    untouched = 0
    for o in con.execute(
        f"SELECT * FROM ops WHERE plan_id=? AND op='move' AND status=? ORDER BY seq {order}", (pid, doing)
    ).fetchall():
        in_cloud = storage.of(o["src"]) is not storage.LOCAL
        if untouched >= (20 if in_cloud else 1000):
            break
        try:
            untouched = _recover_move(con, o, status, untouched)
        except (OSError, ValueError):
            if in_cloud:
                return False
            untouched = 0
    return True


def _recover_move(con, o, status, untouched):
    src, dst, applying, store = o["src"], o["dst"], status == "applying", storage.of(o["src"])
    store.clean_up(src, dst, o["id"])
    there = storage.exact if same_key(src) == same_key(dst) and store.caseless else storage.exists
    at_src, at_dst = there(src), there(dst)
    place = dst if at_dst else src
    if at_src != at_dst and at_src == applying:
        return untouched + 1
    if at_src != at_dst and (
        not _is_it(con, o, place) or con.execute(_BY_ANOTHER, {"dst": place, "me": o["plan_id"]}).fetchone()
    ):
        return 1
    if applying and at_dst and not at_src:
        made = [*dict.fromkeys(_removed_folders(dst) + json.loads(o["created"] or "[]"))]
        con.execute("UPDATE ops SET status='done', created=?, error=NULL WHERE id=?", (json.dumps(made), o["id"]))
        _update_index(con, src, dst)
    elif not applying and at_src and not at_dst:
        con.execute("UPDATE ops SET status='undone' WHERE id=?", (o["id"],))
        if o["folder"]:
            store.set_details(src, json.loads(o["folder"]))
        _rmdirs(json.loads(o["created"] or "[]"))
        _update_index(con, dst, src, dict(o))
    elif at_src and _is_copy(src, dst):
        if applying:
            con.execute("UPDATE ops SET error=? WHERE id=?", (f"{CUT_OFF} at {dst}", o["id"]))
        else:
            done = (o["size"] or 0) < 2 << 30 and _finish_undo_move(src, dst)
            con.execute(
                "UPDATE ops SET status='undone', error=? WHERE id=?",
                (None if done else tr("plans.copy_stayed", folder=dst), o["id"]),
            )
            _update_index(con, dst, src, dict(o))
    return 0


def _recover_folders(con, pid):
    for o in con.execute("SELECT * FROM ops WHERE plan_id=? AND op!='move' AND status='pending'", (pid,)).fetchall():
        try:
            if storage.isdir(o["dst"]) == (o["op"] == "mkdir"):
                con.execute(
                    "UPDATE ops SET status='done', created=? WHERE id=?",
                    (json.dumps([o["dst"]] if o["op"] == "mkdir" else []), o["id"]),
                )
        except (OSError, ValueError):
            pass
    for o in con.execute(
        "SELECT id, created FROM ops WHERE plan_id=? AND op='move' AND status='pending' AND created IS NOT NULL", (pid,)
    ).fetchall():
        _rmdirs(json.loads(o["created"]))


def _is_it(con, o, place):
    r = con.execute("SELECT size, mtime FROM files WHERE path=?", (o["src"],)).fetchone()
    st = storage.stat(place)
    return o["size"] in (None, st.size) and not (r and storage.of(place).keeps_dates and abs(st.mtime - r["mtime"]) > 2)


def _is_copy(src, dst):
    if storage.same(src, dst):
        return False
    a, b, store = storage.stat(src), storage.stat(dst), storage.of(src)
    if not store.keeps_dates:
        return a.size == b.size and store.checksum(src) == store.checksum(dst) != ""
    return a.size == b.size and abs(a.mtime - b.mtime) <= 2


def _removed_folders(rel):
    parts = rel.split("/")[:-1]
    q = quarantine_in(rel)
    return ["/".join(parts[: i + 1]) for i in range(parts.index(q), len(parts))] if q else []


def _finish_apply(con, pid):
    last = con.execute("SELECT COALESCE(MAX(applied),0) FROM plans").fetchone()[0]
    con.execute("UPDATE plans SET status='applied', applied=? WHERE id=?", (max(time.time(), last + 0.001), pid))
    con.execute(
        "UPDATE ai_suggestions SET status='applied' WHERE plan_id=? AND path IN "
        "(SELECT dst FROM ops WHERE plan_id=? AND op='move' AND status='done')",
        (pid, pid),
    )
    con.execute("UPDATE ai_suggestions SET status='new', plan_id=NULL WHERE plan_id=? AND status='planned'", (pid,))


def _finish_undo(con, pid):
    left = con.execute("SELECT COUNT(*) FROM ops WHERE plan_id=? AND status='done'", (pid,)).fetchone()[0]
    con.execute(
        "UPDATE plans SET status=?, undone=? WHERE id=?",
        ("applied" if left else "undone", None if left else time.time(), pid),
    )
    _folder_details(con, pid)
    if not left:
        release_suggestions(con, pid)
    return left


def _folder_details(con, pid):
    for o in con.execute(
        "SELECT id, dst, folder FROM ops WHERE plan_id=? AND op='rmdir' AND "
        "status='undone' AND folder IS NOT NULL ORDER BY seq",
        (pid,),
    ).fetchall():
        try:
            storage.of(o["dst"]).set_details(o["dst"], json.loads(o["folder"]))
        except (OSError, ValueError):
            pass
        con.execute("UPDATE ops SET folder=NULL WHERE id=?", (o["id"],))


def _counts(con, pid):
    return {r[0]: r[1] for r in con.execute("SELECT status, COUNT(*) FROM ops WHERE plan_id=? GROUP BY status", (pid,))}


def apply_plan(job, pid):
    with closing(db()) as con:
        _apply(con, job, pid)


def undo_plan(job, pid):
    with closing(db()) as con:
        _undo(con, job, pid)


def _step(con, o, listings, disks, excluded):
    src, dst = o["src"], o["dst"]
    if any(p and is_excluded(p, excluded) for p in (src, dst)):
        return "skipped", excluded_text(), []
    disks.check(*[p for p in (src, dst) if p])
    if o["op"] == "mkdir":
        if made := storage.makedirs(dst):
            return "done", None, made
        return (
            "skipped",
            tr("plans.folder_already_exists") if storage.isdir(dst) else tr("plans.cloud_no_empty_folders"),
            [],
        )
    if o["op"] == "rmdir":
        try:
            storage.rmdir(dst)
        except FileNotFoundError:
            return "skipped", tr("plans.folder_isnt_any_more"), []
        except OSError:
            return "skipped", tr("plans.folder_isnt_empty_any"), []
        return "done", None, []
    try:
        was = storage.stat(src)
    except FileNotFoundError:
        return "skipped", tr("plans.file_isnt_any_more"), []
    if (o["note"] or "").startswith(CUT_OFF) and storage.exists(dst):
        why = None
        if not (
            quarantine_in(dst) and (why := _why_not_quarantine(con, {**dict(o), "note": o["note"].partition(" · ")[2]}))
        ):
            storage.of(src).finish_move(src, dst)
        if storage.exists(src):
            return "skipped", why or tr("plans.two_files_not_same"), []
        _update_index(con, src, dst)
        return "done", None, []
    if collides(dst, src, listings):
        return "skipped", tr("common.file_name_already"), []
    if o["size"] is not None and was.size != o["size"]:
        return "skipped", tr("plans.file_changed_since_scan"), []
    if why := next(filter(None, (storage.of(p).locked(p.rpartition("/")[0]) for p in (src, dst))), None):
        return "skipped", why, []
    if quarantine_in(dst):
        if why := _why_not_quarantine(con, o):
            return "skipped", why, []
        con.execute(
            "UPDATE ops SET (qhash,fhash,taken,look)=(SELECT qhash,fhash,taken,look FROM files WHERE path=?) WHERE id=?",
            (src, o["id"]),
        )
        con.commit()
    made = storage.makedirs(dst.rpartition("/")[0])
    if made:
        con.execute("UPDATE ops SET created=? WHERE id=?", (json.dumps(made), o["id"]))
        con.commit()
    rights = storage.of(src).details(src)
    try:
        storage.move(src, dst, o["id"])
    except Exception:
        _rmdirs(made)
        raise
    listings.moved(src, dst)
    try:
        _update_index(con, src, dst)
        if was.changed is not None and (now := storage.stat(dst)) and (now.size, now.mtime) == (was.size, was.mtime):
            con.execute("UPDATE files SET changed=? WHERE path=? AND changed=?", (now.changed, dst, was.changed))
    except OSError as e:
        return (
            "done",
            tr("plans.file_moved_but_list", why=plain_error(e)),
            made,
        )
    return "done", _other_rights(con, o, rights, storage.of(dst).details(dst)), made


def _other_rights(con, o, was, now):
    if was == now or not was or not now:
        return None
    if was[0] != now[0]:
        con.execute("UPDATE ops SET folder=? WHERE id=?", (json.dumps(was), o["id"]))
    return tr("plans.file_another_owner_now") if was[1] != now[1] else None


def _apply(con, job, pid):
    if not _set_status(con, pid, "applying", "draft"):
        raise RuntimeError(tr("plans.only_draft_plans_can"))
    storage.ask_again(folders=True)
    try_backup()
    ops = con.execute("SELECT * FROM ops WHERE plan_id=? AND status='pending' ORDER BY seq", (pid,)).fetchall()
    job["total"] = len(ops)
    listings, disks, excluded, halt, moved = Listings(), Disks(con), excludes(), None, set()
    storage.local.stop = job
    for o in ops:
        if o["op"] == "rmdir":
            try:
                details = storage.of(o["dst"]).details(o["dst"])
            except (OSError, ValueError):
                continue
            if details:
                con.execute("UPDATE ops SET folder=? WHERE id=?", (json.dumps(details), o["id"]))
    con.commit()
    for i, o in enumerate(ops):
        if job["cancel"] or halt:
            con.execute(
                "UPDATE ops SET status='skipped', error=? WHERE plan_id=? AND status='pending'",
                (halt or tr("plans.stopped_plan"), pid),
            )
            break
        try:
            status, err, created = (
                _step(con, o, listings, disks, excluded)
                if not o["main"] or o["main"] in moved
                else ("skipped", tr("plans.file_belongs_stays_where"), [])
            )
            if status == "done":
                moved.add(o["src"])
        except (sqlite3.Error, storage.Unclear):
            raise
        except Exception as e:
            status, err, created = "error", disks.gone(o["src"], o["dst"]) or plain_error(e), []
            if isinstance(e, storage.CopyStayed):
                err, halt = str(e), tr("plans.plan_stopped_because_files")
            elif isinstance(e, storage.Stopped):
                status, err = "skipped", tr("plans.stopped_plan")
            log.warning("Plan #%s: %s: %s", pid, o["src"] or o["dst"], err)
        con.execute("UPDATE ops SET status=?,error=?,created=? WHERE id=?", (status, err, json.dumps(created), o["id"]))
        job["done"] = i + 1
        job["message"] = tr("plans.applying_plan", id=pid, n=i + 1, total=len(ops))
        con.commit()
    _finish_apply(con, pid)
    c = _counts(con, pid)
    con.commit()
    done, skipped, failed = c.get("done", 0), c.get("skipped", 0), c.get("error", 0)
    if job["cancel"]:
        job["message"] = tr("plans.plan_stopped_after_undo", id=pid, changes=_changes(done))
        return
    job["warn"] = bool(failed)
    job["message"] = tr("plans.plan_applied", id=pid) if done else tr("plans.plan_didnt_change_anything", id=pid)
    parts = [
        done and tr("plans.changes_made", n=done),
        skipped and tr("plans.skipped_2", n=skipped),
        failed and tr("plans.failed", n=failed),
    ]
    if any(parts):
        job["message"] += f" · {', '.join(filter(None, parts))}"


def _changes(n):
    return tr("plans.changes_2", n=n)


def _rmdirs(created):
    for p in reversed(created or []):
        try:
            storage.rmdir(p)
        except OSError:
            pass


def _parents(path):
    while path := path.rpartition("/")[0]:
        yield path


def _finish_undo_move(src, dst):
    storage.of(src).finish_move(dst, src)
    return not storage.exists(dst)


def _new_twin(con, src_rel, since, own, listings):
    twin = entry_like(src_rel, listings)
    if not twin or twin == src_rel.rpartition("/")[2] or join(src_rel.rpartition("/")[0], twin) in own:
        return None
    here = join(src_rel.rpartition("/")[0], twin)
    if con.execute("SELECT 1 FROM ops WHERE src=? AND op='move' LIMIT 1", (here,)).fetchone():
        return None
    try:
        return twin if storage.stat(here).appeared > (since or 0) else None
    except OSError:
        return None


class _Undo:
    def __init__(self, con, pid, ops):
        self.applied = con.execute("SELECT applied FROM plans WHERE id=?", (pid,)).fetchone()[0]
        self.moves = {o["src"]: o for o in ops if o["op"] == "move"}
        self.listings, self.disks, self.blocked = Listings(), Disks(con), set()
        self.newer = {
            place: r["id"]
            for r in con.execute(
                "SELECT o.src, o.dst, p.id FROM ops o JOIN plans p ON p.id=o.plan_id WHERE p.status IN ('applied','deleted') AND "
                "p.applied>? AND o.op='move' AND o.status='done' ORDER BY p.applied",
                (self.applied,),
            )
            for place in (r["src"], r["dst"])
        }
        self.deleted = {r[0] for r in con.execute("SELECT id FROM plans WHERE status='deleted'")}
        self.newer_in = (
            {d: pid for p, pid in self.newer.items() for d in _parents(p)}
            if any(o["op"] == "mkdir" for o in ops)
            else {}
        )

    def first(self, plan):
        if plan in self.deleted:
            return tr("plans.newer_plan_deleted", id=plan)
        self.blocked.add(plan)
        return tr("plans.undo_plan_first", id=plan)


def _undo(con, job, pid):
    if not _set_status(con, pid, "undoing", "applied"):
        now = con.execute("SELECT status FROM plans WHERE id=?", (pid,)).fetchone()
        raise RuntimeError(
            tr("plans.cloud_isnt_connected_try")
            if now and now[0] in ("applying", "undoing")
            else tr("plans.only_applied_plans_can")
        )
    storage.ask_again(folders=True)
    try_backup()
    again = con.execute("SELECT 1 FROM ops WHERE plan_id=? AND status='undone' LIMIT 1", (pid,)).fetchone()
    ops = con.execute("SELECT * FROM ops WHERE plan_id=? AND status='done' ORDER BY seq DESC", (pid,)).fetchall()
    job["total"], u = len(ops), _Undo(con, pid, ops)
    storage.local.stop = job
    for i, o in enumerate(ops):
        if job["cancel"]:
            break
        try:
            u.disks.check(*[p for p in (o["src"], o["dst"]) if p])
            if why := {"move": _undo_move, "mkdir": _undo_mkdir, "rmdir": _undo_rmdir}[o["op"]](con, o, u):
                con.execute("UPDATE ops SET error=? WHERE id=?", (why, o["id"]))
            else:
                _rmdirs(json.loads(o["created"] or "[]"))
        except (sqlite3.Error, storage.Unclear):
            raise
        except storage.Stopped:
            break
        except Exception as e:
            stayed = isinstance(e, storage.CopyStayed)
            why = (not stayed and u.disks.gone(o["src"], o["dst"])) or plain_error(e)
            con.execute(
                "UPDATE ops SET error=? WHERE id=? AND status='done'",
                (tr("plans.cant_undo", why=why), o["id"]),
            )
            if stayed:
                break
        con.commit()
        job["done"] = i + 1
        job["message"] = tr("plans.undoing_plan", id=pid, n=i + 1, total=len(ops))
    _remove_empty_quarantine(ops)
    left = _finish_undo(con, pid)
    con.commit()
    if again and not left:
        for r in con.execute("SELECT created FROM ops WHERE plan_id=? AND created!='[]' ORDER BY seq DESC", (pid,)):
            _rmdirs(json.loads(r["created"]))
    job["warn"] = bool(left)
    job["message"] = _undo_result(pid, len(ops), left, job["cancel"], u.blocked)


def _stuck(con, o, u):
    src, dst = o["src"], o["dst"]
    if first := u.newer.get(dst) or u.newer.get(src):
        return u.first(first)
    there, taken = storage.exists(dst), storage.exists(src)
    same = there and taken and same_key(src) == same_key(dst) and storage.same(src, dst)
    if not same and (twin := _new_twin(con, src, u.applied, u.moves, u.listings)):
        return tr("plans.cant_undo_added_next", file=twin)
    if not there:
        return tr("plans.cant_undo_file_isnt")
    cut_off = CUT_OFF in (o["error"] or "")
    if taken and not same and not (cut_off and _is_copy(src, dst)):
        return o["error"] if cut_off else tr("plans.cant_undo_another_file")
    if o["main"] in u.moves and _stuck(con, u.moves[o["main"]], u):
        return tr("plans.cant_undo_file_belongs")


def _undo_move(con, o, u):
    src, dst = o["src"], o["dst"]
    if why := _stuck(con, o, u):
        return why
    if CUT_OFF in (o["error"] or "") and storage.exists(src) and not storage.same(src, dst):
        if not _finish_undo_move(src, dst):
            return o["error"]
        edited = False
    else:
        storage.makedirs(src.rpartition("/")[0])
        edited = storage.stat(dst).mtime > (u.applied or 0)
        storage.move(dst, src, o["id"])
    con.execute("UPDATE ops SET status='undone', error=NULL WHERE id=?", (o["id"],))
    if o["folder"]:
        storage.of(src).set_details(src, json.loads(o["folder"]))
    _update_index(con, dst, src, None if edited else dict(o))


def _undo_rmdir(con, o, u):
    made = storage.makedirs(o["dst"])
    con.execute("UPDATE ops SET status='undone', folder=CASE WHEN ? THEN folder END WHERE id=?", (bool(made), o["id"]))


def _undo_mkdir(con, o, u):
    created = json.loads(o["created"] or "[]")
    _rmdirs(created)
    if created and storage.isdir(o["dst"]):
        first = u.newer_in.get(o["dst"])
        return u.first(first) if first else tr("plans.cant_undo_folder_isnt")
    con.execute("UPDATE ops SET status='undone', error=NULL WHERE id=?", (o["id"],))


def _remove_empty_quarantine(ops):
    for d in sorted(
        {o["dst"].rpartition("/")[0] for o in ops if o["op"] == "move" and quarantine_in(o["dst"])}, reverse=True
    ):
        for up in (d, *_parents(d)):
            if not quarantine_in(f"{up}/x"):
                break
            try:
                storage.rmdir(up)
            except OSError:
                break


def _undo_result(pid, steps, left, stopped, blocked):
    if not left:
        return tr("plans.plan_undone", id=pid)
    if stopped:
        return tr("plans.undo_stopped_left_select", changes=_changes(left))
    text = (
        tr("plans.plan_couldnt_undone", id=pid) + " · "
        if left == steps
        else tr("plans.plan_partly_undone_couldnt", id=pid, changes=_changes(left)) + " · "
    )
    first = ", ".join(f"#{p}" for p in sorted(blocked, reverse=True))
    return text + (tr("plans.undo_first_then_try", plans=first) if blocked else tr("plans.plan_shows_why"))
