import mimetypes
import os
import sqlite3

import ai
import auth
import core
import i18n
import plans
import preview
import queries
import schedule
import storage
import updates
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from i18n import tr
from routes import ai as ai_routes
from routes import common, files, login, media, settings
from routes import plans as plan_routes
from routes import updates as update_routes
from storage import paths

app = FastAPI(title="NAS Tidy", openapi_url=None)
core.init_log()
if not paths.STANDALONE:
    core.lock_config()
core.init_db()
i18n.use(core.get_setting("language"))
auth.load()
try:
    ai.mark_interrupted()
    plans.recover_interrupted()
    plans.forget_old_steps()
except sqlite3.OperationalError as e:
    raise SystemExit(
        f"Can't write to the database in {core.CONFIG}: {e}. Free some space there if the disk is full."
    ) from None
core.log.info("NAS Tidy %s started", core.VERSION)
schedule.watch(common.job)

app.middleware("http")(auth.check)
for part in (common, login, files, settings, update_routes, plan_routes, media, ai_routes):
    app.include_router(part.router)


@app.exception_handler(ValueError)
@app.exception_handler(RuntimeError)
@app.exception_handler(OSError)
async def bad_request(_, exc):
    return JSONResponse({"detail": storage.plain_error(exc)}, status_code=400)


@app.exception_handler(OverflowError)
async def too_large(_, exc):
    return JSONResponse({"detail": tr("app.number_too_large")}, status_code=422)


@app.exception_handler(RequestValidationError)
async def bad_body(_, exc):
    e = exc.errors()[0]
    return JSONResponse({"detail": f"{'.'.join(map(str, e['loc'][1:])) or 'request'}: {e['msg']}"}, status_code=422)


@app.exception_handler(sqlite3.OperationalError)
async def database(request, exc):
    if not core.disk_full(exc):
        return await unexpected(request, exc)
    return JSONResponse(
        {"detail": storage.plain_error(sqlite3.OperationalError("database or disk is full"))}, status_code=507
    )


@app.exception_handler(Exception)
async def unexpected(request, exc):
    core.log.error("%s %s failed", request.method, request.url.path, exc_info=exc)
    return JSONResponse({"detail": tr("app.something_went_wrong_details")}, status_code=500)


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/api/status")
def status():
    return {
        **queries.status(),
        "job": core.JOB,
        "login_notice": auth.notice(),
        "login": auth.on(),
        "local": auth.LOCAL,
        "preview": preview.on(),
        "update": updates.newer(),
        "schedule": schedule.status(),
        "clouds": list(storage.CLOUDS),
    }


@app.post("/api/scan")
def scan():
    return common.job("scan", core.scan)


@app.post("/api/job/cancel")
def cancel_job():
    if core.JOB["running"] and core.JOB.get("cancellable"):
        core.JOB["cancel"] = True
    return core.JOB


STATIC = os.path.join(os.path.dirname(__file__), "static")
mimetypes.add_type("text/javascript", ".js")
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return HTMLResponse(i18n.page("index.html"))
