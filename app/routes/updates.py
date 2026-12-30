import updates
from fastapi import APIRouter

router = APIRouter()


@router.get("/api/updates")
def info():
    return updates.info()


@router.post("/api/updates/check")
def check():
    updates.check()
    return updates.info()


@router.post("/api/updates/install")
def install():
    updates.install()
    return updates.info()


@router.post("/api/updates/rollback")
def rollback():
    updates.rollback()
    return updates.info()
