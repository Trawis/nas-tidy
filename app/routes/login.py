import auth
from fastapi import APIRouter, Request

from routes.common import Body

router = APIRouter()


class Login(Body):
    password: str = ""
    code: str = ""
    secret: str = ""
    current: str = ""
    kind: str = ""
    issuer: str = ""
    client_id: str = ""
    client_secret: str = ""
    n: int = -1
    name: str = ""


@router.get("/api/login")
def ways():
    return auth.ways()


@router.post("/api/login")
def login(request: Request, body: Login):
    return auth.login(request, body.model_dump())


@router.post("/api/logout")
def logout(request: Request):
    return auth.logout(request)


@router.get("/api/login/settings")
def settings():
    return auth.settings()


@router.put("/api/login/password")
def password(request: Request, body: Login):
    return auth.set_password(request, body.model_dump())


@router.post("/api/login/code")
def new_code(request: Request):
    return auth.new_code(request)


@router.put("/api/login/code")
def code(request: Request, body: Login):
    return auth.set_code(request, body.model_dump())


@router.post("/api/login/accounts")
def add_account(request: Request, body: Login):
    return auth.add_account(request, body.model_dump())


@router.delete("/api/login/accounts")
def remove_account(request: Request, body: Login):
    return auth.remove_account(request, body.model_dump())


@router.get("/oauth/login")
def oauth_login(request: Request):
    return auth.go_to_service(request)


@router.get("/oauth/callback")
def oauth_callback(request: Request):
    return auth.back_from_service(request)
