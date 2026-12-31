import io
import itertools
import json
import os
import re
import shutil
import subprocess
import time

import core
import similar
import storage
import updater
from i18n import tr
from storage.cloud import _NO_WINDOW
from storage.local import abspath

RULES = "1"
MOMENTS = 8
ENOUGH = 3
NEAR = 14


def ffmpeg():
    return shutil.which(os.environ.get("FFMPEG") or "ffmpeg")


def _run(*args):
    return subprocess.run(
        [ffmpeg(), "-hide_banner", *args],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=120,
        env=updater.environment(),
        **_NO_WINDOW,
    )


def measure(path):
    try:
        about = _run("-protocol_whitelist", "file", "-i", f"file:{path}").stderr.decode(errors="replace")
    except subprocess.TimeoutExpired:
        return "!"
    length = re.search(r"Duration: (\d+):(\d\d):(\d\d\.\d+)", about)
    size = re.search(r"Stream #.*: Video: .*?[ ,](\d{2,5})x(\d{2,5})[ ,]", about)
    if not length or not size:
        return "!"
    seconds = int(length[1]) * 3600 + int(length[2]) * 60 + float(length[3])
    return f"? {size[1]}x{size[2]} {seconds:.1f}" if seconds >= 1 else "-"


def _picture(path, at):
    source = ["-v", "error", "-protocol_whitelist", "file", "-ss", f"{at:.2f}", "-i", f"file:{path}"]
    small = ["-frames:v", "1", "-vf", "scale=256:256:force_original_aspect_ratio=decrease,format=gray"]
    done = _run(*source, *small, "-f", "image2pipe", "-c:v", "pgm", "-")
    with core.pillow().open(io.BytesIO(done.stdout)) as im:
        return similar.shape(im)


def look(path, measured):
    _, size, seconds = measured.split(" ")
    try:
        seen = [_picture(path, float(seconds) * (i + 0.5) / MOMENTS) for i in range(MOMENTS)]
    except (subprocess.TimeoutExpired, OSError):
        return "!"
    shapes = ["-" if s is None else f"{s:032x}" for s in seen]
    return f"{','.join(shapes)} {size} {seconds}" if MOMENTS - shapes.count("-") >= ENOUGH else "-"


def same_length(a, b):
    return abs(a - b) <= max(1, 0.002 * max(a, b))


def alike(a, b):
    pairs = [(x, y) for x, y in zip(a, b) if x is not None and y is not None]
    near = sum((x ^ y).bit_count() <= NEAR for x, y in pairs)
    return len(pairs) >= ENOUGH and near >= 0.75 * len(pairs)


def group(videos, job):
    videos = sorted({(v["shapes"], v["size"]): v for v in videos}.values(), key=lambda v: v["seconds"])
    taken, out = set(), []
    for i, v in enumerate(videos):
        if job["cancel"]:
            break
        if v["id"] in taken:
            continue
        found = [v]
        for other in videos[i + 1 :]:
            if not same_length(v["seconds"], other["seconds"]):
                break
            if other["id"] not in taken and alike(v["shapes"], other["shapes"]):
                found.append(other)
        if len(found) > 1:
            taken |= {f["id"] for f in found}
            out.append([f["key"] for f in sorted(found, key=lambda f: (f["pixels"], f["size"]), reverse=True)])
    return out


def _read(row, seen):
    shapes, size, seconds = seen.split(" ")
    width, height = map(int, size.split("x"))
    return {
        "id": row["id"],
        "key": f"{seen}|{row['size']}",
        "size": row["size"],
        "shapes": tuple(None if s == "-" else int(s, 16) for s in shapes.split(",")),
        "pixels": width * height,
        "seconds": float(seconds),
    }


@core.with_db
def find(con, job):
    if not con.execute("SELECT 1 FROM scans LIMIT 1").fetchone():
        raise RuntimeError(tr("common.run_scan_overview_page_first"))
    if not ffmpeg():
        raise RuntimeError(tr("duplicates.needs_ffmpeg"))
    job["cancellable"] = True
    if core.get_setting("video_rules") != RULES:
        con.execute("UPDATE files SET look=NULL WHERE kind='video'")
        con.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('video_rules',?)", (RULES,))
        con.commit()
    in_project = core.project_check(con)
    every = con.execute("SELECT id,path,dir,size,look FROM files WHERE kind='video' AND size>0").fetchall()
    rows = [r for r in every if storage.of(r["path"]) is storage.LOCAL and not in_project(r["dir"])]
    known = {r["id"]: r["look"] for r in rows if r["look"]}

    def ask(todo, message, fn):
        job["total"], job["done"] = len(todo), 0
        for r in todo:
            if job["cancel"]:
                return
            job["message"] = tr(message, n=job["done"] + 1, total=len(todo))
            try:
                known[r["id"]] = fn(r)
                con.execute("UPDATE files SET look=? WHERE id=?", (known[r["id"]], r["id"]))
                con.commit()
            except (OSError, ValueError):
                pass
            job["done"] += 1

    ask(
        [r for r in rows if r["id"] not in known],
        "duplicates.step_1_2_measuring",
        lambda r: measure(abspath(r["path"])),
    )
    long = sorted((float(seen.split(" ")[2]), i) for i, seen in known.items() if " " in seen)
    near = {i for a, b in itertools.pairwise(long) if same_length(a[0], b[0]) for i in (a[1], b[1])}
    ask(
        [r for r in rows if r["id"] in near and known[r["id"]].startswith("?")],
        "duplicates.step_2_2_looking",
        lambda r: look(abspath(r["path"]), known[r["id"]]),
    )
    videos = [
        _read(r, known[r["id"]]) for r in rows if known.get(r["id"], "?")[0] not in "?!" and " " in known[r["id"]]
    ]
    groups = group(videos, job)
    if not job["cancel"]:
        con.executemany(
            "INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)",
            [("similar_videos", json.dumps(groups)), ("similar_videos_at", str(time.time()))],
        )
        con.commit()
    bad, cloud = (
        list(known.values()).count("!"),
        len(every) > sum(storage.of(r["path"]) is storage.LOCAL for r in every),
    )
    notes = (
        tr("duplicates.groups_similar_videos", n=len(groups)),
        bad and tr("duplicates.videos_cant_read", n=bad),
        cloud and tr("duplicates.videos_cloud_left_out"),
    )
    job["message"] = tr("duplicates.stopped_what_read_far") if job["cancel"] else " · ".join(filter(None, notes))
