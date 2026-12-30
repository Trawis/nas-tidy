import afs
import ai
import storage
from fastapi import APIRouter

from routes.common import Body, planning
from routes.settings import outline

router = APIRouter()


class Analyze(Body):
    scope: str = ""
    recursive: bool = True
    limit: int = 50
    kinds: list[str] = []


class Change(Body):
    ids: list[int] = []
    use_jd: bool = False
    use_name: bool = False
    status: str = ""
    jd_id: str = ""
    new_name: str = ""


class Base(Body):
    base: str = ""


class Import(Body):
    plan: dict = {}
    pc_prefix: str = ""
    nas_prefix: str = ""


@router.get("/api/ai/settings")
def settings():
    return ai.public_settings()


@router.put("/api/ai/settings")
def save_settings(body: dict[str, str | int | float | None]):
    return ai.save_settings({k: v for k, v in body.items() if v is not None})


@router.get("/api/ai/status")
def status(force: bool = False):
    return ai.status(force)


@router.post("/api/ai/analyze")
def analyze(body: Analyze):
    return ai.start_analysis(storage.typed_path(body.scope), outline(), body.recursive, body.limit, body.kinds or None)


@router.get("/api/ai/runs")
def runs():
    return ai.runs()


@router.get("/api/ai/runs/{rid}")
def run(rid: int):
    return ai.run_detail(rid, outline())


@router.patch("/api/ai/suggestions")
def update(body: Change):
    return ai.update(body.given(), outline())


@router.post("/api/ai/runs/{rid}/plan")
def plan(rid: int, body: Base = Base()):
    return planning(ai.make_plan, rid, body.base, outline())


@router.post("/api/import/afs")
def import_afs(body: Import):
    return planning(afs.import_plan, body.plan, body.pc_prefix, body.nas_prefix)
