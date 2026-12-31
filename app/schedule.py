import json
import re
import threading
import time
from contextlib import closing
from datetime import datetime, timedelta

import core
import plans
import queries
import storage
from defaults import DEFAULT_RULES
from i18n import tr

EVERY = ("0", "1", "7")
STILL_COPYING = 600


def every():
    days = core.get_setting("schedule", "0")
    return days if days in EVERY else "0"


def at():
    return core.get_setting("schedule_at", "03:00")


def folders():
    return json.loads(core.get_setting("schedule_folders", "[]"))


def target():
    return core.get_setting("schedule_target")


def check(days, clock):
    if days not in EVERY:
        raise ValueError(tr("settings.period_required"))
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", clock):
        raise ValueError(tr("schedule.time_required"))


def _after(now, due, days):
    while due.timestamp() <= now:
        due += timedelta(days=days)
    return due.timestamp()


def plan_next(now=None):
    now = now or time.time()
    hour, minute = map(int, at().split(":"))
    first = datetime.fromtimestamp(now).replace(hour=hour, minute=minute, second=0, microsecond=0)
    core.set_setting("schedule_next", str(_after(now, first, 1)))


def status():
    last = json.loads(core.get_setting("schedule_last", "null"))
    return {"next": float(core.get_setting("schedule_next", "0")) if every() != "0" else 0, "last": last}


def _settled(row):
    try:
        now = storage.stat(row["path"])
    except OSError:
        return False
    return now.size == row["size"] and not any(0 <= time.time() - t < STILL_COPYING for t in (now.mtime, now.appeared))


def _edited(title):
    with closing(core.db()) as con:
        return con.execute(
            "SELECT 1 FROM plans p JOIN ops o ON o.plan_id=p.id WHERE p.title=? AND p.status='draft' "
            "AND o.status='left out' LIMIT 1",
            (title,),
        ).fetchone()


def sort_new():
    made, missing = 0, []
    for folder in folders():
        title = tr("schedule.new_files", folder=folder)
        if not storage.isdir(folder):
            missing.append(folder)
        elif not _edited(title):
            try:
                rules = core.get_setting("rules", DEFAULT_RULES)
                made += bool(plans.plan_organize(folder, target(), rules, "leave", title, _settled)["plan_id"])
            except ValueError as e:
                core.log.info("%s: %s", title, e)
    return made, missing


def run(job):
    result = {"time": time.time(), "error": ""}
    try:
        core.scan(job)
        if not job["cancel"]:
            result["plans"], missing = sort_new()
            if missing:
                result["error"] = tr("plans.folder_doesnt_exist", folder=", ".join(missing))
            core.find_dupes(job, **queries.last_search())
        found = queries.dupe_groups(0, **queries.last_search(), **queries.preferred())
        result |= {"files": queries.summary()["files"], "sets": found["groups_total"], "bytes": found["wasted_total"]}
        if job["cancel"]:
            result["error"] = tr("schedule.stopped")
    except Exception as e:
        result["error"] = storage.plain_error(e)
        raise
    finally:
        core.set_setting("schedule_last", json.dumps(result, ensure_ascii=False))


def due(now=None):
    now = now or time.time()
    if every() == "0" or core.JOB["running"] or now < float(core.get_setting("schedule_next", "0")):
        return False
    planned = datetime.fromtimestamp(float(core.get_setting("schedule_next", "0")))
    core.set_setting("schedule_next", str(_after(now, planned, int(every()))))
    return True


def _watch(start):
    while True:
        time.sleep(30)
        try:
            if due():
                start("schedule", run)
        except Exception as e:
            core.log.warning("Scheduled run not started: %s", e)


def watch(start):
    threading.Thread(target=_watch, args=(start,), name="schedule", daemon=True).start()
