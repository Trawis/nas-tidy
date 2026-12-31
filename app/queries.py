import csv
import io
import json
import re
import time

import platforms
import storage
from core import VERSION, db, get_setting, inside, under
from i18n import tr
from names import copy_marks, in_spare_folder, is_spare, match_key, nfc
from storage import paths
from storage.paths import QUARANTINES, bad_name, clean_rel, home_of, quarantine_in, skip_dir

TEMP_DIRS = {
    *("downloads", "download", "desktop", "inbox", "unsorted", "temp", "tmp"),
    *("schreibtisch", "unsortiert"),
    *("téléchargements", "téléchargement"),
    *("descargas", "escritorio"),
    *("scaricati", "scrivania"),
    *("transferências", "área de trabalho"),
    *("bureaublad", "pobrane", "pulpit"),
    *("загрузки", "рабочий стол"),
    *("preuzimanja", "radna površina"),
    *("преузимања", "радна површ"),
    *("prejemi", "namizje"),
}


def staying(ranked, keep):
    mine, out = home_of(keep), {}
    for f in ranked if mine else ():
        home = home_of(f["path"])
        if home and home != mine:
            out.setdefault(home, f["path"])
    return list(out.values())


def _row(r):
    return {"path": r["path"], "size": r["size"], "mtime": r["mtime"], "kind": r["kind"]}


def status():
    con = db()
    s = con.execute("SELECT * FROM scans ORDER BY id DESC LIMIT 1").fetchone()
    con.close()
    return {
        "shares": storage.places(),
        "docker": not paths.STANDALONE,
        "last_scan": dict(s) if s else None,
        "hashed": get_setting("compared") == "1",
        "dupes_note": get_setting("dupes_note"),
        "dupes_stopped": get_setting("dupes_stopped") == "1",
        "dupes_old": bool(s) and s["finished"] > float(get_setting("compared_at", "inf")),
        "gone": json.loads(get_setting("gone", "[]")),
        "bad_names": json.loads(get_setting("bad_names", "[]")),
        "denied": json.loads(get_setting("denied", "[]")),
        "readonly": json.loads(get_setting("readonly", "[]")),
        "setup": not s and get_setting("setup") != "done",
        "quarantine": QUARANTINES[0],
        "notice": get_setting("notice"),
        "version": VERSION,
    }


def last_search():
    return {"min_size": int(get_setting("dupes_min", "1")), "folders": json.loads(get_setting("dupes_folders", "[]"))}


PREFER = ("", "oldest", "newest", "folder")


def preferred():
    rule = get_setting("dupes_keep")
    return {
        "prefer": rule if rule in PREFER else "",
        "prefer_in": json.loads(get_setting("dupes_keep_in", "[]")),
    }


def dupe_groups(limit=50, offset=0, kind="", min_size=1, folders=(), each=None, prefer="", prefer_in=()):
    skip = get_setting("dupes_skip", "[]")
    con = db()
    con.create_function("spare", 1, is_spare, deterministic=True)
    con.create_function("inside", 1, inside(folders), deterministic=True)
    wanted = inside(prefer_in) if prefer == "folder" and prefer_in else lambda path: False
    con.create_function("wanted", 1, wanted, deterministic=True)
    shared = "SUM(h IS NULL)" if prefer in ("oldest", "newest") else "SUM(h IS NULL AND (NOT o OR all_o))"
    con.execute("BEGIN")
    kw = "AND size>=?" + (" AND kind=?" if kind else "") + (" AND inside(path)" if folders else "")
    args = (min_size, kind) if kind else (min_size,)
    n = len(platforms.USER_HOMES) + 1
    home = f"CASE WHEN path GLOB '{platforms.USER_HOMES}/*/*' THEN substr(path, 1, instr(substr(path, {n + 1}), '/') + {n}) END"
    con.execute(
        f"""CREATE TEMP TABLE sets AS SELECT fhash, size, n, size * (n - MAX(1, (open=0) * homes)) frees FROM
                    (SELECT fhash, MAX(size) size, COUNT(*) n, COUNT(DISTINCT h) homes,
                            CASE WHEN SUM(w) THEN SUM(w AND h IS NULL) ELSE {shared} END open
                     FROM (SELECT *, MIN(o) OVER (PARTITION BY fhash) all_o FROM
                          (SELECT fhash, size, {home} h, spare(dir) o, wanted(path) w FROM files
                           WHERE fhash IS NOT NULL AND fhash NOT LIKE 'err:%' {kw}))
                     GROUP BY fhash HAVING n>1)""",
        args,
    )
    tot = con.execute(
        "SELECT COUNT(*), COALESCE(SUM(frees * chosen), 0), COALESCE(SUM(chosen AND frees), 0) FROM "
        "(SELECT frees, fhash NOT IN (SELECT value FROM json_each(?)) chosen FROM sets)",
        (skip,),
    ).fetchone()
    groups = con.execute("SELECT * FROM sets ORDER BY frees DESC, fhash LIMIT ? OFFSET ?", (limit, offset)).fetchall()
    out, skipped = [], set(json.loads(skip))
    for g in groups:
        files = [
            _row(r)
            for r in con.execute(
                f"SELECT path,size,mtime,kind FROM files WHERE fhash=? {kw} ORDER BY path", (g["fhash"],) + args
            )
        ]

        def rank(f):
            fp = nfc(f["path"])
            temp = any(p.casefold() in TEMP_DIRS for p in fp.split("/")[:-1])
            return (
                in_spare_folder(fp),
                home_of(f["path"]) is not None,
                copy_marks(f["path"].rsplit("/", 1)[-1]),
                temp,
                f["mtime"],
                len(f["path"]),
            )

        def first(f):
            at_home = home_of(f["path"]) is not None
            if prefer in ("oldest", "newest"):
                return at_home, f["mtime"] if prefer == "oldest" else -f["mtime"]
            return (0, at_home) if wanted(f["path"]) else (1, 0)

        ranked = sorted(files, key=lambda f: (first(f), rank(f)))
        keep = ranked[0]["path"]
        stay = staying(ranked, keep)
        (each or out.append)(
            {
                "hash": g["fhash"],
                "size": g["size"],
                "count": g["n"],
                "wasted": g["frees"],
                "keep": keep,
                "stay": stay,
                "files": ranked,
                "skip": g["fhash"] in skipped,
            }
        )
    con.close()
    return {"groups_total": tot[0], "wasted_total": tot[1], "chosen": tot[2], "groups": out}


def summary():
    con = db()
    kinds = [
        dict(r)
        for r in con.execute(
            "SELECT kind, COUNT(*) count, COALESCE(SUM(size),0) bytes FROM files GROUP BY kind ORDER BY bytes DESC"
        )
    ]
    t = con.execute("SELECT COUNT(*), COALESCE(SUM(size),0) FROM files").fetchone()
    removed = [
        _trash(con, r[0])
        for r in con.execute("SELECT id FROM plans WHERE kind='quarantine' AND status IN ('applied','deleted')")
    ]
    con.close()
    return {
        "files": t[0],
        "bytes": t[1],
        "kinds": kinds,
        "trash_bytes": sum(size for size, there in removed if there),
        "trash": sorted({f for _, there in removed for f in there}),
    }


def folders(path=""):
    path = clean_rel(path)
    w, p = under(path)
    con = db()
    agg, loose_n, loose_b = {}, 0, 0
    cut = len(path) + 2 if path else 1
    for head, n, size, newest in con.execute(
        f"""SELECT CASE WHEN i THEN substr(r,1,i-1) END, COUNT(*), SUM(size), MAX(mtime) FROM
                (SELECT r, instr(r,'/') i, size, mtime FROM
                 (SELECT substr(path,{cut}) r, size, mtime FROM files WHERE {w})) GROUP BY 1""",
        p,
    ):
        if head is None:
            loose_n, loose_b = n, size
        else:
            agg[head] = (n, size, newest)
    con.close()
    items = [
        {"name": k, "path": (path + "/" + k) if path else k, "count": v[0], "bytes": v[1], "newest": v[2]}
        for k, v in agg.items()
    ]
    items.sort(key=lambda x: -x["bytes"])
    return {"path": path, "folders": items, "loose_files": loose_n, "loose_bytes": loose_b}


def large(limit=200, path="", kind=""):
    w, p = under(path)
    con = db()
    q = f"SELECT * FROM files WHERE {w}" + (" AND kind=?" if kind else "") + " ORDER BY size DESC LIMIT ?"
    rows = [_row(r) for r in con.execute(q, p + ((kind,) if kind else ()) + (limit,))]
    con.close()
    return rows


def old(years=5, limit=300, path=""):
    cutoff = time.time() - years * 365.25 * 86400
    w, p = under(path)
    con = db()
    t = con.execute(
        f"SELECT COUNT(*), COALESCE(SUM(size),0) FROM files WHERE {w} AND mtime<?", p + (cutoff,)
    ).fetchone()
    rows = [
        _row(r)
        for r in con.execute(
            f"SELECT * FROM files WHERE {w} AND mtime<? ORDER BY size DESC LIMIT ?", p + (cutoff, limit)
        )
    ]
    con.close()
    return {"count": t[0], "bytes": t[1], "files": rows}


def junk(limit=500, path=""):
    w, p = under(path)
    con = db()
    t = con.execute(f"SELECT COUNT(*), COALESCE(SUM(size),0) FROM files WHERE kind='junk' AND {w}", p).fetchone()
    rows = [
        _row(r)
        for r in con.execute(f"SELECT * FROM files WHERE kind='junk' AND {w} ORDER BY path LIMIT ?", (*p, limit))
    ]
    con.close()
    return {"count": t[0], "bytes": t[1], "files": rows}


def junk_paths(path, but):
    w, p = under(path)
    con = db()
    rows = [r[0] for r in con.execute(f"SELECT path FROM files WHERE kind='junk' AND {w} ORDER BY path", p)]
    con.close()
    but = set(but)
    return [r for r in rows if r not in but]


def _subfolders(path):
    try:
        found = [(n, True) for n in storage.tops()] if not path else storage.names(path)
    except (OSError, ValueError):
        return []
    return sorted(
        f"{path}/{n}".lstrip("/")
        for n, is_dir in found
        if is_dir and not bad_name(n) and not skip_dir(n) and not n.startswith(".")
    )


def browse(text=""):
    text = text.strip().strip("/") + ("/" if text.strip().endswith("/") else "")
    if ".." in text.split("/"):
        return []
    out = _subfolders(text.rpartition("/")[0])
    out += [] if not text or text.endswith("/") else _subfolders(text)
    if len(text) >= 3 and "/" not in text:
        con = db()
        t = text.casefold()
        esc = re.sub(r"([%_!])", r"!\1", text)
        for (d,) in con.execute("SELECT DISTINCT dir FROM files WHERE dir LIKE ? ESCAPE '!' LIMIT 200", (f"%{esc}%",)):
            parts = d.split("/")
            i = next((i for i, x in enumerate(parts) if t in x.casefold()), None)
            if i is not None:
                out.append("/".join(parts[: i + 1]))
        con.close()
    return list(dict.fromkeys(out))[:300]


def plans():
    con = db()
    out = []
    for r in con.execute("SELECT * FROM plans WHERE status NOT IN ('discarded','deleted') ORDER BY id DESC LIMIT 200"):
        d = dict(r)
        d["summary"] = json.loads(d["summary"] or "{}")
        for k in ("skipped_examples", "unmatched_examples"):
            d["summary"].pop(k, None)
        out.append(d)
    counts = {}
    for pid, st, n in con.execute(
        "SELECT plan_id, status, COUNT(*) FROM ops WHERE plan_id IN (SELECT id FROM plans "
        "WHERE status IN ('applied','undone') ORDER BY id DESC LIMIT 200) GROUP BY 1, 2"
    ):
        counts.setdefault(pid, {})[st] = n
    for d in out:
        d["counts"] = counts.get(d["id"], {})
    _without_left_out(con, out)
    con.close()
    return out


def _without_left_out(con, found):
    names = {"move": "moves", "rmdir": "removed", "mkdir": "folders"}
    for d in found:
        for op, n, size in con.execute(
            "SELECT op, COUNT(*), SUM(size) FROM ops WHERE plan_id=? AND status='left out' GROUP BY op", (d["id"],)
        ):
            d["summary"][names[op]] = d["summary"].get(names[op], n) - n
            d["summary"]["bytes"] = d["summary"].get("bytes", 0) - (size or 0)


def plan_detail(pid, limit=500, offset=0, find=""):
    con = db()
    con.create_function("has", 2, lambda src, dst: find in match_key(f"{src or ''} {dst or ''}"))
    find = match_key(find).strip()
    p = con.execute("SELECT * FROM plans WHERE id=?", (pid,)).fetchone()
    if not p:
        con.close()
        return None
    d = dict(p)
    d["summary"] = json.loads(d["summary"] or "{}")
    _without_left_out(con, [d])
    d["counts"] = {
        r["status"]: r["n"]
        for r in con.execute("SELECT status, COUNT(*) n FROM ops WHERE plan_id=? GROUP BY status", (pid,))
    }
    if d["status"] == "draft":
        d["stale"] = con.execute(
            "SELECT COUNT(*) FROM ops o WHERE plan_id=? AND op='move' AND NOT EXISTS "
            "(SELECT 1 FROM files f WHERE f.path=o.src)",
            (pid,),
        ).fetchone()[0]
    if d["status"] == "applied":
        d["newer"] = (
            [
                r[0]
                for r in con.execute(
                    "SELECT DISTINCT p.id FROM ops o JOIN ops n ON n.src=o.dst AND n.op='move' AND n.status='done' JOIN plans p ON p.id=n.plan_id "
                    "WHERE o.plan_id=? AND o.op='move' AND o.status='done' AND p.status='applied' AND p.applied>? ORDER BY p.id DESC",
                    (pid, d["applied"]),
                )
            ]
            if con.execute("SELECT 1 FROM plans WHERE status='applied' AND applied>?", (d["applied"],)).fetchone()
            else []
        )
    d["ops"] = [
        dict(r)
        for r in con.execute(
            "SELECT o.seq,o.op,o.src,o.dst,o.size,o.status,o.error,o.note,o.op='move' AND ? AND f.path IS NULL stale FROM ops o "
            "LEFT JOIN files f ON f.path=o.src WHERE o.plan_id=? AND (?='' OR has(o.src,o.dst)) ORDER BY stale DESC, "
            "CASE WHEN o.error IS NOT NULL OR o.status IN ('error','skipped') THEN 0 ELSE 1 END, o.seq LIMIT ? OFFSET ?",
            (d["status"] == "draft", pid, find, limit, offset),
        )
    ]
    if find:
        d["found"] = con.execute("SELECT COUNT(*) FROM ops WHERE plan_id=? AND has(src,dst)", (pid,)).fetchone()[0]
    if d["kind"] == "quarantine" and d["counts"].get("done"):
        d["trash"] = _trash(con, pid)[1]
    for o in d["ops"]:
        o["error"] = _in_their_language(o["error"])
        o["quarantine"] = quarantine_in(o["dst"]) if o["op"] == "move" else None
    con.close()
    return d


def _in_their_language(error):
    before, found, place = (error or "").partition(f"{storage.CUT_OFF} at ")
    return tr("plans.move_interrupted_copy_stayed", place=place) if found and not before else error


def _trash(con, pid):
    done = "FROM ops WHERE plan_id=? AND op='move' AND status='done'"
    size = con.execute(f"SELECT COALESCE(SUM(size),0) {done}", (pid,)).fetchone()[0]
    found = {
        r[0]
        for q in QUARANTINES
        for r in con.execute(
            f"SELECT DISTINCT substr(dst, 1, instr(dst, ?) + ?) {done} AND instr(dst, ?)",
            (f"/{q}/", len(q), pid, f"/{q}/"),
        )
    }
    return size, sorted(f for f in found if storage.of(f) is not storage.LOCAL or storage.isdir(f))


def plan_csv(pid):
    last, head = -1, True
    while True:
        con = db()
        rows = con.execute(
            "SELECT seq,op,src,dst,size,status,error,note FROM ops WHERE plan_id=? AND seq>? ORDER BY seq LIMIT 5000",
            (pid, last),
        ).fetchall()
        con.close()
        if rows or head:
            yield ("\ufeff" if head else "") + _csv(rows, head)
        if not rows:
            return
        last, head = rows[-1]["seq"], False


def _csv(rows, head):
    out = io.StringIO()
    w = csv.writer(out, delimiter=";")
    if head:
        w.writerow(["Step", "Action", "From", "To", "Bytes", "Status", "Reason", "Note"])
    for r in rows:
        text = ["'" + x if x and x[0] in "=+-@\t\r" else x for x in (r["src"], r["dst"], r["error"], r["note"])]
        w.writerow([r["seq"] + 1, r["op"], text[0], text[1], r["size"], r["status"], text[2], text[3]])
    return out.getvalue()
