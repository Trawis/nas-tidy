import asyncio
import base64
import json
import os
import time
import urllib.parse
from types import SimpleNamespace

import auth
import core
import main
import oauth
import pytest
from starlette.requests import Request
from starlette.responses import Response


@pytest.fixture(autouse=True)
def fresh():
    auth.PASSWORD = ""
    auth._login.clear()
    auth._sessions.clear()
    auth._passwords.seen.clear()
    auth._codes.seen.clear()
    auth._used, auth._basic_ok = 0, ""
    core.set_setting("code_used", "0")
    oauth._known.clear()
    yield
    if os.path.exists(auth.FILE):
        os.remove(auth.FILE)


def request(method, headers, path="/api/scan"):
    return Request(
        {
            "type": "http",
            "method": method,
            "path": path,
            "scheme": "http",
            "query_string": b"",
            "client": ("10.0.0.9", 1),
            "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
        }
    )


def call(method, headers, password="pässword", path="/api/scan"):
    auth.PASSWORD = password

    async def ok(_):
        return Response("ok")

    return asyncio.run(auth.check(request(method, headers, path), ok)).status_code


def session(answer):
    return {"cookie": answer.headers["set-cookie"].split(";")[0]}


def basic(pw):
    return "Basic " + base64.b64encode(f"x:{pw}".encode()).decode()


JSON = {"content-type": "application/json"}


def test_without_a_password_only_local_names_open_the_app():
    auth.ALLOWED_HOSTS.add("nas.example.com")
    for host, code in (
        ("192.168.1.5:8765", 200),
        ("localhost", 200),
        ("nas.local", 200),
        ("[::1]:8765", 200),
        ("evil.example", 403),
        ("nas.example.com", 200),
    ):
        assert call("GET", {"host": host}, password="") == code, host


def test_cross_site_changes_are_refused():
    auth = {"authorization": basic("pässword")}
    assert call("POST", {**auth, **JSON}) == 200
    assert call("POST", {**auth, "content-type": "application/x-www-form-urlencoded"}) == 403
    assert call("POST", {**auth, "content-type": "text/plain"}) == 403
    assert call("POST", {**auth, **JSON, "sec-fetch-site": "cross-site"}) == 403
    assert call("POST", {**auth, **JSON, "sec-fetch-site": "same-origin"}) == 200
    assert call("GET", {**auth, "sec-fetch-site": "cross-site"}) == 403


def test_login_session():
    auth.PASSWORD = "pässword"
    assert auth.login(request("POST", JSON), {"password": "wrong"}).status_code == 401
    cookie = session(auth.login(request("POST", JSON), {"password": "pässword"}))
    assert call("GET", cookie) == 200
    assert call("GET", {}) == 401 and call("GET", {"cookie": "nas_tidy=x"}) == 401
    auth._sessions.clear()
    auth.load()
    assert call("GET", cookie) == 200
    assert call("GET", cookie, password="new password") == 401
    auth.PASSWORD = "pässword"
    ends = next(iter(auth._sessions.values()))
    ends[1] -= 5 * 86400
    assert call("GET", cookie) == 200 and ends[1] > time.time() + 6 * 86400
    ends[1] = time.time() - 1
    assert call("GET", cookie) == 401
    ends[1] = ends[0]
    auth.logout(request("POST", cookie))
    assert call("GET", cookie) == 401


def test_guessing_is_stopped(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(auth.time, "monotonic", lambda: now[0])
    for _ in range(30):
        assert call("GET", {"authorization": basic("old one")}) == 401
    assert call("GET", {"authorization": basic("pässword")}) == 200
    for i in range(10):
        call("GET", {"authorization": basic(f"guess {i}")})
    assert call("GET", {"authorization": basic("pässword")}) == 429
    tries, day = 10, now[0] + 86400
    while now[0] < day:
        now[0] += 15
        tries += call("GET", {"authorization": basic(f"more {tries}")}) == 401
    assert tries < 120
    now[0] += 901
    assert call("GET", {"authorization": basic("pässword")}) == 200
    assert call("GET", {"authorization": basic("one typo")}) == 401
    assert call("GET", {"authorization": basic("pässword")}) == 200


def test_neighbours_in_one_ipv6_network_count_as_one():
    def who(address):
        return auth._from(SimpleNamespace(client=SimpleNamespace(host=address)))

    assert who("2001:db8:0:1::5") == who("2001:db8:0:1:9::7") != who("2001:db8:0:2::5")
    assert who("192.168.1.5") != who("192.168.1.6")


def test_log_is_only_for_the_owner():
    core.init_log()
    assert os.name == "nt" or os.stat(core.LOGFILE).st_mode & 0o077 == 0


def test_a_huge_number_is_refused():
    said = []

    async def ask():
        async def receive():
            return {"type": "http.request", "body": b""}

        async def send(message):
            said.append(message)

        scope = request("GET", {"host": "127.0.0.1"}, f"/api/plans/{10**25}").scope
        await main.app({**scope, "http_version": "1.1", "server": ("127.0.0.1", 80), "root_path": ""}, receive, send)

    asyncio.run(ask())
    assert said[0]["status"] == 422


def ok(answer):
    assert answer.status_code == 200, answer.body
    return json.loads(answer.body)


def test_password_and_code_set_in_the_app():
    post = request("POST", JSON)
    assert not auth.on()
    with pytest.raises(ValueError):
        auth.set_password(post, {"password": "abc"})
    first = session(auth.set_password(post, {"password": "long pässword"}))
    assert call("GET", first, password="") == 200 and call("GET", {}, password="") == 401
    assert call("GET", {"authorization": basic("long pässword")}, password="") == 200
    assert "long" not in open(auth.FILE, encoding="utf-8").read()
    with pytest.raises(ValueError):
        auth.set_password(post, {"password": "another one", "current": "guess"})

    new = auth.new_code(post)
    now = int(time.time()) // 30
    with pytest.raises(ValueError):
        auth.set_code(post, {"current": "long pässword", "secret": new["secret"], "code": "000000x"})
    second = session(
        auth.set_code(
            post, {"current": "long pässword", "secret": new["secret"], "code": auth.totp(new["secret"], now - 1)}
        )
    )
    assert call("GET", first, password="") == 401 and call("GET", second, password="") == 200
    assert call("GET", {"authorization": basic("long pässword")}, password="") == 401

    asked = auth.login(post, {"password": "long pässword"})
    assert asked.status_code == 401 and json.loads(asked.body)["code"]
    code = auth.totp(new["secret"], now)
    assert auth.login(post, {"password": "wrong", "code": code}).status_code == 401
    assert auth.login(post, {"password": "long pässword", "code": f"{code[:3]} {code[3:]}"}).status_code == 200
    auth._used = 0
    assert auth.login(post, {"password": "long pässword", "code": code}).status_code == 401
    for i in range(10):
        auth.login(post, {"password": "long pässword", "code": f"x{i}"})
    assert auth.login(post, {"password": "long pässword", "code": auth.totp(new["secret"], now + 1)}).status_code == 429

    auth.load()
    assert auth.on() and auth.settings()["code"]
    assert not ok(auth.set_password(post, {"current": "long pässword", "password": ""}))["on"]
    assert call("GET", {}, password="") == 200


def test_codes_are_the_ones_of_rfc_6238():
    secret = base64.b32encode(b"12345678901234567890").decode()
    assert [auth.totp(secret, t // 30) for t in (59, 1111111109, 20000000000)] == ["287082", "081804", "353130"]


def test_a_damaged_login_file_does_not_open_the_app():
    for text in ("{", "null", "[]", '{"password": null}'):
        with open(auth.FILE, "w") as f:
            f.write(text)
        with pytest.raises(SystemExit):
            auth.load()


ISSUER = "https://auth.example.com"


class Service:
    def __init__(self, monkeypatch, sub="42"):
        self.sub, self.claims, self.nonce, self.sent = sub, {}, "", None
        monkeypatch.setattr(oauth.web, "get_json", self)

    def __call__(self, url, headers=None, form=None):
        if url.endswith("/openid-configuration"):
            return {"issuer": ISSUER, "authorization_endpoint": ISSUER + "/go", "token_endpoint": ISSUER + "/token"}
        assert url == ISSUER + "/token"
        self.sent = form
        claims = {
            "iss": ISSUER,
            "aud": "nas",
            "sub": self.sub,
            "exp": time.time() + 60,
            "nonce": self.nonce,
            "email": "anna@example.com",
            **self.claims,
        }
        return {
            "access_token": "t",
            "id_token": "x." + base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=") + ".x",
        }

    def back(self, left, url, state=None, cookie=True):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        self.nonce = q["nonce"]
        r = request("GET", session(left) if cookie else {}, "/oauth/callback")
        r.scope["query_string"] = urllib.parse.urlencode({"code": "c", "state": state or q["state"]}).encode()
        return auth.back_from_service(r)


HOME = {**JSON, "origin": "http://nas:8765", "host": "nas:8765"}
FORM = {
    "kind": "other",
    "issuer": ISSUER + "/.well-known/openid-configuration",
    "client_id": "nas",
    "client_secret": "s",
}


def test_login_with_an_account(monkeypatch):
    service = Service(monkeypatch)
    left = auth.add_account(request("POST", HOME), FORM)
    assert not auth.on()
    back = service.back(left, ok(left)["url"])
    assert back.status_code == 303 and service.sent["redirect_uri"] == "http://nas:8765/oauth/callback"
    assert auth.settings()["accounts"] == ["anna@example.com"]
    assert call("GET", session(back), password="") == 200 and call("GET", {}, password="") == 401
    assert "client_secret" not in json.dumps(auth.settings())

    def login(sub, **claims):
        service.sub, service.claims = sub, claims
        left = auth.go_to_service(request("GET", {"host": "nas:8765"}, "/oauth/login"))
        return service.back(left, left.headers["location"])

    assert call("GET", session(login("42")), password="") == 200
    assert login("43").status_code == 403
    for wrong in ({"aud": "other"}, {"iss": "https://evil.example"}, {"nonce": "old"}, {"exp": 1}):
        assert login("42", **wrong).status_code == 400, wrong
    service.claims = {}
    left = auth.go_to_service(request("GET", {"host": "nas:8765"}, "/oauth/login"))
    assert service.back(left, left.headers["location"], cookie=False).status_code == 400
    away = auth.go_to_service(request("GET", {"host": "10.0.0.2:8765"}, "/oauth/login"))
    assert away.headers["location"] == "http://nas:8765/oauth/login?here=1"
    assert not ok(auth.remove_account(request("POST", HOME), {"n": 0, "name": "anna@example.com"}))["on"]


def test_an_account_started_before_there_was_a_password_is_not_added(monkeypatch):
    stranger = Service(monkeypatch, "666")
    left = auth.add_account(request("POST", HOME), FORM)
    auth.set_password(request("POST", JSON), {"password": "long pässword"})
    back = stranger.back(left, ok(left)["url"])
    assert back.status_code == 400 and not auth.settings()["accounts"]
