import json
from typing import Literal

import core
import ffmpeg
import plans
import preview
import queries
import similar
import storage
import videos
from fastapi import APIRouter
from i18n import tr
from storage import typed_path

from routes.common import Body, job, planning

router = APIRouter()


class Search(Body):
    min_size: int = 1
    folders: list[str] = []


class Prefer(Body):
    prefer: Literal["", "oldest", "newest", "folder"] = ""
    prefer_in: list[str] = []


class Skip(Body):
    hash: str
    skip: bool = False
    kind: str = ""


@router.get("/api/summary")
def summary():
    return {
        **queries.summary(),
        "folders_changed": core.get_setting("scanned", "") not in ("", json.dumps(sorted(storage.tops()))),
    }


@router.post("/api/dupes/find")
def find_dupes(body: Search = Search()):
    if not queries.status()["last_scan"]:
        raise ValueError(tr("common.run_scan_overview_page_first"))
    return job("duplicates", core.find_dupes, body.min_size, [typed_path(f) for f in body.folders])


@router.get("/api/dupes")
def dupes(limit: int = 50, offset: int = 0, kind: str = ""):
    search = queries.last_search()
    prefer = queries.preferred()
    return {**queries.dupe_groups(limit, offset, kind, **search, **prefer), "search": search, **prefer}


@router.put("/api/dupes/prefer")
def dupes_prefer(body: Prefer):
    if body.prefer == "folder" and not body.prefer_in:
        raise ValueError(tr("plans.enter_folder"))
    core.set_setting("dupes_keep", body.prefer)
    core.set_setting("dupes_keep_in", json.dumps([typed_path(f) for f in body.prefer_in], ensure_ascii=False))
    return queries.preferred()


@router.post("/api/dupes/skip")
def dupes_skip(body: Skip):
    skip = set(json.loads(core.get_setting("dupes_skip", "[]"))) - {body.hash}
    core.set_setting("dupes_skip", json.dumps(sorted(skip | ({body.hash} if body.skip else set()))))
    return queries.dupe_groups(0, 0, body.kind, **queries.last_search(), **queries.preferred())


@router.post("/api/similar/find")
def find_similar(kind: Literal["image", "video"] = "image"):
    return job("similar", similar.find if kind == "image" else videos.find)


@router.post("/api/ffmpeg/install")
def install_ffmpeg():
    return job("ffmpeg", ffmpeg.install)


@router.get("/api/similar")
def similar_files(limit: int = 20, offset: int = 0, kind: Literal["image", "video"] = "image"):
    if kind == "image":
        return {**similar.groups(limit, offset), "ready": True}
    return {
        **similar.groups(limit, offset, "similar_videos", ("video_rules", videos.RULES)),
        "ready": bool(ffmpeg.path()),
        "size": ffmpeg.size(),
    }


@router.get("/api/folders")
def folders(path: str = ""):
    return queries.folders(path)


@router.get("/api/large")
def large(limit: int = 200, path: str = "", kind: str = ""):
    return queries.large(limit, path, kind)


@router.get("/api/old")
def old(years: float = 5, path: str = ""):
    return queries.old(years, path=path)


@router.get("/api/junk")
def junk(path: str = ""):
    return queries.junk(path=path)


@router.get("/api/empty")
def empty(path: str = ""):
    def find():
        dirs = plans.empty_dirs(path)
        return {"count": len(dirs), "folders": dirs[:300]}

    return planning(find, message=tr("space.reading_folders"))


@router.get("/api/browse")
def browse(text: str = ""):
    return {"folders": queries.browse(text)}


@router.get("/api/preview")
def file_preview(path: str):
    return preview.about(path)


@router.get("/api/thumb")
def thumb(path: str):
    return preview.thumb(path)


@router.get("/api/file")
def file(path: str, download: bool = False):
    return preview.send(path, download)
