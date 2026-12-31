import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext

import core
import storage
from dates import exif_of
from i18n import tr
from storage.local import abspath

EXTS = {"jpg", "jpeg", "png", "webp", "gif", "bmp", "heic", "heif", "avif", "jfif", "tif", "tiff"}
NEAR = 10
RULES = "3"


_large = threading.Lock()
_NEEDS = {"HEIF": 2.6, "AVIF": 2.6, "WEBP": 5.2, "JPEG": 0, "MPO": 0}
_TURN = {2: 0, 3: 3, 4: 1, 5: 5, 6: 4, 7: 6, 8: 2}


def _room():

    def read(name, word=None):
        with open(name) as f:
            return int(f.read() if word is None else next(x.split()[1] for x in f if x.startswith(word)))

    try:
        free = read("/proc/meminfo", "MemAvailable") * 1024
    except (OSError, StopIteration, ValueError):
        return 1 << 40
    for top, most, now, cache in (
        ("/sys/fs/cgroup", "memory.max", "memory.current", "inactive_file"),
        ("/sys/fs/cgroup/memory", "memory.limit_in_bytes", "memory.usage_in_bytes", "total_inactive_file"),
    ):
        try:
            return min(free, read(f"{top}/{most}") - read(f"{top}/{now}") + read(f"{top}/memory.stat", cache))
        except (OSError, StopIteration, ValueError):
            pass
    return free


def need(im):
    return (
        im.width
        * im.height
        * len(im.getbands())
        * (4 if im.mode in "IF" else 1)
        * (1.1 if im.info.get("progressive") else _NEEDS.get(im.format, 1.7))
    )


def fits(memory):
    return memory < min(1 << 30, _room() - (30 << 20))


def shape(im):
    from PIL import Image

    small = im.copy()
    small.thumbnail((128, 128))
    across, down = (im.resize(size, Image.Resampling.LANCZOS).tobytes() for size in ((9, 8), (8, 9)))
    count = small.histogram()
    if (
        max(across) - min(across) < 8
        or max(sum(count[i : i + 16]) for i in range(241)) > 0.55 * small.width * small.height
    ):
        return None
    bits = [across[y * 9 + x + 1] > across[y * 9 + x] for y in range(8) for x in range(8)] + [
        down[y * 8 + x + 8] > down[y * 8 + x] for y in range(8) for x in range(8)
    ]
    return sum(b << i for i, b in enumerate(b for k in range(8) for b in bits[k::8]))


def look(path):
    try:
        with core.pillow().open(path) as im:
            (w, h), exif = im.size, exif_of(im)
            camera, turn = " camera" if exif.get(271) else "", _TURN.get(exif.get(274))
            memory = need(im)
            im.draft("L", (128, 128))
            with _large if memory > 40 << 20 else nullcontext():
                if not fits(memory):
                    return "!"
                full, im = im, im.convert("L")
                full.close()
                im.thumbnail((256, 256))
            seen = shape(im.transpose(turn) if turn is not None else im)
    except (FileNotFoundError, PermissionError):
        raise
    except Exception:
        return "!"
    if seen is None:
        return "-"
    if turn in (2, 4, 5, 6):
        w, h = h, w
    return f"{seen:032x} {w}x{h}{camera}"


def _look(row):
    try:
        return look(abspath(row["path"]))
    except (OSError, ValueError):
        return None


def group(photos, job):
    photos = sorted({(p[1], p[3]): p for p in reversed(photos)}.values(), key=lambda p: (p[2], p[3]), reverse=True)
    parts, turned = {}, [0, *(1 << i for i in range(16))]
    for i, p in enumerate(photos):
        for k in range(8):
            parts.setdefault((k, p[1] >> 16 * k & 0xFFFF), []).append(i)
    taken, out = set(), []
    for i, p in enumerate(photos):
        if i % 500 == 0:
            job["message"] = tr("duplicates.step_2_2_comparing", n=i + 1, total=len(photos))
            if job["cancel"]:
                break
        if i in taken:
            continue
        near = {
            j
            for k in range(8)
            for t in turned
            for j in parts.get((k, (p[1] >> 16 * k & 0xFFFF) ^ t), ())
            if j > i and j not in taken and (photos[j][1] ^ p[1]).bit_count() <= NEAR
        }
        if near:
            taken |= near
            out.append([p[0], *(photos[j][0] for j in sorted(near))])
    return out


@core.with_db
def find(con, job):
    if not con.execute("SELECT 1 FROM scans LIMIT 1").fetchone():
        raise RuntimeError(tr("common.run_scan_overview_page_first"))
    job["cancellable"] = True
    if core.get_setting("look_rules") != RULES:
        con.execute("UPDATE files SET look=NULL WHERE kind='image'")
        con.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('look_rules',?)", (RULES,))
        con.commit()
    in_project = core.project_check(con)
    every = con.execute("SELECT id,path,dir,ext,size,look FROM files WHERE kind='image' AND size>0").fetchall()
    rows = [
        r for r in every if r["ext"] in EXTS and storage.of(r["path"]) is storage.LOCAL and not in_project(r["dir"])
    ]
    job["total"], photos, known = len(rows), [], {r["id"]: r["look"] for r in rows if r["look"]}
    deadly = set(json.loads(core.get_setting("similar_reading") or "[]"))
    todo = [[r] for r in rows if not r["look"] and r["id"] in deadly]
    rest = [r for r in rows if not r["look"] and r["id"] not in deadly]
    todo += [rest[i : i + 8] for i in range(0, len(rest), 8)]
    job["done"] = len(known)
    with ThreadPoolExecutor(2) as pool:
        for some in todo:
            if job["cancel"]:
                break
            job["message"] = tr("duplicates.step_1_2_looking", n=job["done"] + 1, total=len(rows))
            con.execute(
                "INSERT OR REPLACE INTO settings(key,value) VALUES('similar_reading',?)",
                (json.dumps([r["id"] for r in some]),),
            )
            if some[0]["id"] in deadly:
                con.execute("UPDATE files SET look='!' WHERE id=?", (some[0]["id"],))
            con.commit()
            new = dict(zip((r["id"] for r in some), pool.map(_look, some)))
            con.executemany("UPDATE files SET look=? WHERE id=?", [(seen, i) for i, seen in new.items()])
            con.commit()
            known |= {i: seen for i, seen in new.items() if seen}
            job["done"] += len(some)
    con.execute("DELETE FROM settings WHERE key='similar_reading'")
    keys = {}
    for r in rows:
        n, *size = known.get(r["id"], "-").split(" ")
        if size:
            w, h = map(int, size[0].split("x"))
            photos.append((r["id"], int(n, 16), (w * h, len(size)), r["size"]))
            keys[r["id"]] = f"{known[r['id']]}|{r['size']}"
    if not job["cancel"]:
        groups = [[keys[i] for i in g] for g in group(photos, job)]
    if not job["cancel"]:
        con.executemany(
            "INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)",
            [("similar", json.dumps(groups)), ("similar_at", str(time.time()))],
        )
    con.commit()
    bad, cloud = list(known.values()).count("!"), sum(storage.of(r["path"]) is not storage.LOCAL for r in every)
    job["message"] = (
        tr("duplicates.stopped_what_read_far")
        if job["cancel"]
        else " · ".join(
            filter(
                None,
                (
                    tr("duplicates.groups_similar_photos_found", n=len(groups)),
                    bad and tr("duplicates.photos_cant_read_too", n=bad),
                    cloud and tr("duplicates.photos_cloud_left_out"),
                ),
            )
        )
    )


@core.with_db
def groups(con, limit=20, offset=0, name="similar", rules=("look_rules", RULES)):
    searched = bool(core.get_setting(f"{name}_at")) and core.get_setting(rules[0]) == rules[1]
    lists = json.loads(core.get_setting(name, "[]")) if searched else []
    rows = {}
    for r in con.execute(
        "SELECT path,size,mtime,look FROM files WHERE look IN (SELECT value FROM json_each(?)) ORDER BY path",
        (json.dumps(list({k.partition("|")[0] for g in lists for k in g})),),
    ):
        rows.setdefault(f"{r['look']}|{r['size']}", r)
    left = [g for keys in lists if len(g := [rows[k] for k in keys if k in rows]) > 1]
    return {
        "searched": searched,
        "total": len(left),
        "groups": [
            [
                {
                    "path": r["path"],
                    "size": r["size"],
                    "mtime": r["mtime"],
                    **dict(zip(("pixels", "seconds"), r["look"].split(" ")[1:])),
                }
                for r in g
            ]
            for g in left[offset : offset + limit]
        ],
    }
