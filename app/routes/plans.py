from contextlib import closing
from typing import Literal

import core
import plans
import queries
from defaults import DEFAULT_RULES
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from i18n import tr
from pydantic import Field
from storage import paths, typed_path

from routes.common import Body, job, planning
from routes.settings import not_changed, outline

router = APIRouter()


class Folder(Body):
    scope: str = ""
    recursive: bool = True


class Remove(Body):
    paths: list[str] = []
    title: str = ""
    junk: str | None = None
    not_these: list[str] = Field([], alias="except")


class Duplicates(Body):
    folders: list[str] = []
    kind: str = ""
    min_size: int = 1
    keep: list[str] = []


class Organize(Folder):
    target: str = ""
    subfolders: Literal["leave", "whole", "path", "split"] = "leave"
    rules: str | None = None
    was: str | None = None


class Rename(Folder):
    pattern: str = "{date} {name}"
    clean: bool = True
    kinds: list[str] = []
    find: str = ""
    replace: str = ""
    endings: bool = False


class Outline(Folder):
    base: str = ""
    outline: str = ""
    was: str | None = None
    folders: dict[str, str] = {}


class Steps(Body):
    on: bool
    seq: list[int] | None = None


@router.post("/api/plans/quarantine")
def remove(body: Remove):
    files = body.paths if body.junk is None else queries.junk_paths(body.junk, body.not_these)
    return planning(plans.plan_quarantine, files, body.title or tr("plans.move", folder=paths.QUARANTINES[0]))


@router.post("/api/plans/dupes-auto")
def duplicates(body: Duplicates = Duplicates()):
    folders = [typed_path(f) for f in body.folders]
    return planning(
        lambda: plans.plan_quarantine(
            plans.auto_dupe_selection(body.kind, body.min_size, folders, body.keep), tr("common.duplicates")
        )
    )


@router.post("/api/plans/empty-dirs")
def empty_dirs(body: Folder = Folder()):
    return planning(plans.plan_empty_dirs, typed_path(body.scope))


@router.post("/api/plans/organize")
def organize(body: Organize):
    now = core.get_setting("rules", DEFAULT_RULES)
    rules = now if body.rules is None else body.rules
    plans.parse_rules(rules)
    if rules != now:
        not_changed("rules", body.was, rules)
        core.set_setting("rules", rules)
    return planning(plans.plan_organize, typed_path(body.scope), typed_path(body.target), rules, body.subfolders)


@router.post("/api/plans/rename")
def rename(body: Rename):
    return planning(
        plans.plan_rename,
        typed_path(body.scope),
        body.pattern,
        body.recursive,
        body.clean,
        body.kinds or None,
        body.find,
        body.replace,
        body.endings,
    )


@router.post("/api/plans/jd-create")
def jd_create(body: Outline):
    return planning(plans.plan_jd_create, typed_path(body.base), _save_outline(body))


@router.post("/api/plans/jd-file")
def jd_file(body: Outline):
    return planning(
        plans.plan_jd_file,
        typed_path(body.base),
        typed_path(body.scope),
        _save_outline(body),
        body.recursive,
        body.folders,
    )


def _save_outline(body):
    text = body.outline or outline()
    errors = plans.parse_outline(text)[1]
    if errors:
        raise ValueError(" · ".join(errors[:3]))
    if text != outline():
        not_changed("outline", body.was, text)
        core.set_setting("outline", text)
    core.set_setting("jd_base", typed_path(body.base))
    return text


@router.get("/api/jd/folders")
def jd_folders(scope: str, base: str):
    return plans.jd_folders(typed_path(base), typed_path(scope), outline())


@router.get("/api/jd/check")
def jd_check(base: str = ""):
    return plans.jd_check(typed_path(base))


@router.post("/api/jd/parse")
def jd_parse(body: Outline):
    nodes, errors = plans.parse_outline(body.outline)
    return {"nodes": nodes, "errors": errors}


@router.get("/api/plans")
def list_plans():
    return queries.plans()


@router.get("/api/plans/{pid}")
def plan(pid: int, limit: int = 500, offset: int = 0, find: str = ""):
    d = queries.plan_detail(pid, limit, offset, find)
    if not d:
        raise HTTPException(404, tr("plans.plan_doesnt_exist_any_more"))
    return d


@router.get("/api/plans/{pid}/csv")
def plan_csv(pid: int):
    plans.need_status(pid, "draft", "applying", "applied", "undoing", "undone")
    return StreamingResponse(
        queries.plan_csv(pid),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="nas-tidy-plan-{pid}.csv"'},
    )


@router.post("/api/plans/{pid}/apply")
def apply(pid: int):
    plans.need_status(pid, "draft")
    return job("apply", lambda j: plans.run(plans.apply_plan, j, pid))


@router.post("/api/plans/{pid}/undo")
def undo(pid: int):
    plans.need_status(pid, "applied", "applying", "undoing")
    return job("undo", lambda j: plans.run(plans.undo_plan, j, pid))


@router.post("/api/plans/{pid}/retry")
def retry(pid: int):
    plans.need_status(pid, "applied")
    return planning(plans.retry_plan, pid)


@router.patch("/api/plans/{pid}/ops")
def choose_steps(pid: int, body: Steps):
    return plans.choose_steps(pid, body.seq, body.on)


@router.delete("/api/plans/{pid}")
def discard(pid: int):
    plans.need_status(pid, "draft")
    with closing(core.db()) as con:
        if not plans.drop_draft(con, pid):
            raise ValueError(tr("plans.only_draft_plans_can_discarded"))
        con.commit()
    return {"ok": True}
