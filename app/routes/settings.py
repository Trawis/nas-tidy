import json
import os

import core
import i18n
import plans
import preview
import schedule
import storage
import updates
from defaults import DEFAULT_OUTLINE, DEFAULT_RULES
from fastapi import APIRouter
from fastapi.responses import FileResponse
from i18n import tr
from storage import paths

from routes.common import Body, is_folder, lenient_folder

router = APIRouter()

SAVED = (
    "exclude rules outline jd_base setup preview updates auto_update login_hint schedule schedule_at schedule_folders schedule_target"
).split()


class Settings(Body):
    exclude: str = ""
    rules: str = ""
    outline: str = ""
    quarantine: str = ""
    was: dict[str, str | list[str]] = {}
    jd_base: str = ""
    setup: str = ""
    preview: str = ""
    updates: str = ""
    auto_update: str = ""
    schedule: str = ""
    schedule_at: str = ""
    schedule_folders: list[str] = []
    schedule_target: str = ""
    login_hint: str = ""
    language: str = ""


def outline():
    return core.get_setting("outline", DEFAULT_OUTLINE)


@router.get("/api/settings")
def get_settings():
    return {
        "exclude": core.get_setting("exclude", core.DEFAULT_EXCLUDE),
        "rules": core.get_setting("rules", DEFAULT_RULES),
        "outline": outline(),
        "jd_base": core.get_setting("jd_base", ""),
        "preview": preview.on(),
        "updates": updates.period(),
        "auto_update": updates.automatic(),
        "schedule": schedule.every(),
        "schedule_at": schedule.at(),
        "schedule_folders": schedule.folders(),
        "schedule_target": schedule.target(),
        "language": i18n.language(),
        "languages": i18n.languages(),
        "quarantine": paths.QUARANTINES,
        "backups": core.BACKUPS if paths.STANDALONE else "",
        "not_found": [x for x in core.excludes() if x != "docker" and not is_folder(x)],
        "default_rules": DEFAULT_RULES,
        "default_outline": DEFAULT_OUTLINE,
    }


@router.put("/api/settings")
def put_settings(body: Settings):
    new = body.given()
    if "exclude" in new:
        new["exclude"] = _exclude_lines(new["exclude"])
    for k in ("quarantine", "exclude", "rules", "outline"):
        if k in new:
            not_changed(k, body.was.get(k), new[k])
    if "jd_base" in new:
        new["jd_base"] = storage.typed_path(new["jd_base"])
    if "quarantine" in new:
        plans.set_quarantine(new["quarantine"])
    if new.get("updates", "1") not in updates.PERIODS:
        raise ValueError(tr("settings.period_required"))
    if new.get("auto_update") == "1" and (why := updates.problem()):
        raise ValueError(why)
    if "schedule_folders" in new:
        new["schedule_folders"] = json.dumps(
            [storage.typed_path(f) for f in new["schedule_folders"]], ensure_ascii=False
        )
    if "schedule_target" in new:
        new["schedule_target"] = storage.typed_path(new["schedule_target"])
    schedule.check(new.get("schedule", "0"), new.get("schedule_at", "03:00"))
    for k in SAVED:
        if k in new:
            core.set_setting(k, new[k])
    if "schedule" in new or "schedule_at" in new:
        schedule.plan_next()
    if "language" in new:
        i18n.use(new["language"])
        core.set_setting("language", i18n.language())
    core.log.info("Settings changed")
    return get_settings()


def not_changed(key, was, new):
    now = get_settings()[key]
    now = now[0] if key == "quarantine" else now
    if was is not None and now not in (*(was if isinstance(was, list) else [was]), new):
        raise ValueError(tr("settings.changed_another_window_copy"))


def _exclude_lines(text):
    return "\n".join(
        lenient_folder(line) if line.strip() and not line.strip().startswith("#") else line
        for line in text.splitlines()
    )


@router.post("/api/access")
def access():
    return storage.check_access(json.loads(core.get_setting("gone", "[]")))


@router.get("/api/backup")
def backup():
    path = core.backup()
    return FileResponse(path, filename=os.path.basename(path))


@router.get("/api/log")
def read_log():
    return {"text": core.read_log()}
