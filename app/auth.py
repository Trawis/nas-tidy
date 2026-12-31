import base64
import hashlib
import hmac
import html
import ipaddress
import json
import math
import os
import secrets
import sqlite3
import threading
import time
import urllib.parse

import core
import i18n
import oauth
import segno
import web
from i18n import tr
from names import nfc
from starlette.concurrency import run_in_threadpool
from starlette.responses import (
    HTMLResponse,
    JSONResponse,
    RedirectResponse,
)
from storage import paths
from storage.base import plain_error

PASSWORD = os.environ.get("APP_PASSWORD", "")
ALLOWED_HOSTS = {h.strip().lower() for h in os.environ.get("ALLOWED_HOSTS", "").split(",") if h.strip()}
LOCAL = paths.STANDALONE and not os.environ.get("NAS_TIDY_LAN")
FILE = os.path.join(core.CONFIG, "login.json")
COOKIE, SECURE, DAYS, IDLE = "nas_tidy", "__Host-nas_tidy", 30, 7
MAX_BODY = 50 << 20
OPEN = {"/api/login", "/oauth/login", "/oauth/callback", "/static/login.js"}
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}
_login = {}
_sessions = {}
_adding = {}


_renewed = False


async def check(request, call_next):
    global _renewed
    slow = "authorization" in request.headers
    r = (await run_in_threadpool(_refuse, request) if slow else _refuse(request)) or await call_next(request)
    if _renewed:
        _renewed = False
        await run_in_threadpool(_save)
    for k, v in HEADERS.items():
        r.headers.setdefault(k, v)
    r.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api/") else "no-cache"
    return r


def _refuse(request):
    path, h = request.url.path, request.headers
    if path.startswith("/api/") and h.get("sec-fetch-site", "") not in ("", "same-origin", "none"):
        return _json(tr("login.not_another_website"), 403)
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        site = h.get("sec-fetch-site", "")
        ctype = h.get("content-type", "").split(";")[0].strip().lower()
        if site not in ("", "same-origin", "none") or ctype != "application/json":
            return _json(tr("login.changes_need_same_site"), 403)
    size = h.get("content-length", "0")
    if (
        "transfer-encoding" in h
        or not size.isdigit()
        or int(size) > (10_000 if path.startswith("/api/login") else MAX_BODY)
    ):
        return _json(tr("login.request_too_large"), 413)
    if path in ("/healthz", "/static/style.css"):
        return None
    if not on():
        host = (request.url.hostname or "").lower()
        return (
            None
            if web.local_name(host) or host in ALLOWED_HOSTS
            else _page(
                tr("login.nas_tidy_no_login"),
                403,
                back="",
            )
        )
    if path in OPEN or _logged_in(request):
        return None
    if path == "/":
        return HTMLResponse(i18n.page("login.html"), status_code=401)
    basic = h.get("authorization", "")
    if basic.startswith("Basic ") and _has_password():
        if _login.get("code"):
            return _json(tr("login.scripts_cant_log_while"), 401)
        try:
            pw = base64.b64decode(basic[6:]).decode().partition(":")[2]
        except ValueError:
            pw = ""
        problem = _wrong_password(request, pw)
        return _json(*problem) if problem else None
    return _json(tr("common.log_continue"), 401)


def _json(text, status, **more):
    return JSONResponse({"detail": text, **more}, status_code=status)


def _page(text, status=400, back="/"):
    return HTMLResponse(
        f"""<!DOCTYPE html><html lang="{i18n.language()}"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<meta name="color-scheme" content="light dark"><title>NAS Tidy</title><link rel="stylesheet" href="/static/style.css">
<body class="login"><main><div class="panel form"><h1>NAS Tidy</h1><p>{html.escape(text)}</p>{back and f'<a class="button" href="{back}">{tr("common.back")}</a>'}</div></main>""",
        status,
    )


def _has_password():
    return bool(PASSWORD or _login.get("password"))


def on():
    return bool(_has_password() or _login.get("accounts"))


def load():
    _login.clear()
    try:
        with open(FILE, encoding="utf-8") as f:
            saved = json.load(f)
        if not isinstance(saved, dict) or not all(saved.values()):
            raise ValueError("it is damaged")
        _login.update(saved)
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        raise SystemExit(
            f"Can't read {FILE}: {plain_error(e)}. Repair it, or delete it to start without a login."
        ) from None
    _sessions.update(json.loads(core.get_setting("sessions", "{}")))


def _change(request, **new):
    kept = {k: v for k, v in {**_login, **new}.items() if v}
    tmp = FILE + ".tmp"
    try:
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump(kept, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, FILE)
    except OSError:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    global _basic_ok
    _login.clear()
    _login.update(kept)
    _sessions.clear()
    _adding.clear()
    _basic_ok = ""
    core.log.info("Login changed (%s) by %s", ", ".join(new), _who(request))


def settings():
    s = _login.get("service")
    return {
        "on": on(),
        "password": _has_password(),
        "fixed": bool(PASSWORD),
        "code": bool(_has_password() and _login.get("code")),
        "local": LOCAL,
        "service": s
        and {k: s[k] for k in ("kind", "issuer", "client_id", "redirect")}
        | {"name": oauth.label(s), "secret": bool(s["client_secret"])},
        "accounts": [a["name"] for a in _login.get("accounts", ())],
    }


def ways():
    return {"password": _has_password(), "service": oauth.label(_login["service"]) if _login.get("accounts") else None}


def notice():
    if LOCAL or core.get_setting("login_hint") == "off":
        return ""
    if not on():
        return tr("login.anyone_network_can_open")
    return tr("login.password_short_use_least") if PASSWORD and len(PASSWORD) < 4 else ""


class Tries:
    most, forget = 10, 86400

    def __init__(self, wait, longest):
        self.wait, self.longest, self.seen = wait, longest, {}

    def _of(self, who):
        last, tried, until = self.seen.get(who, (0, set(), 0))
        return (tried, until) if time.monotonic() - last <= self.forget else (set(), 0)

    def minutes(self, who):
        return max(0, math.ceil((self._of(who)[1] - time.monotonic()) / 60))

    def wrong(self, who, value):
        tried, until = self._of(who)
        if _hash(value) in tried:
            return
        tried, now = tried | {_hash(value)}, time.monotonic()
        if len(tried) >= self.most:
            until = now + min(self.longest, self.wait * 2 ** min(len(tried) - self.most, 20))
        if len(self.seen) > 1000:
            self.seen = dict(sorted(self.seen.items(), key=lambda x: x[1][0])[500:])
        self.seen[who] = now, tried, until

    def right(self, who):
        self.seen.pop(who, None)


_passwords = Tries(60, 900)
_codes = Tries(900, 3600)
_checking = threading.Lock()
_queue = threading.BoundedSemaphore(8)
_basic_ok = ""


def _who(request):
    return request.client.host if request.client else ""


def _from(request):
    try:
        ip = ipaddress.ip_address(_who(request).partition("%")[0])
    except ValueError:
        return _who(request)
    return str(ipaddress.ip_network((ip, 64), strict=False)) if ip.version == 6 else str(ip)


def _scrypt(pw, salt):
    return hashlib.scrypt(nfc(pw).encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=5, maxmem=64 << 20).hex()


def _is_password(pw):
    if PASSWORD:
        return secrets.compare_digest(nfc(pw).encode(), nfc(PASSWORD).encode())
    saved = _login.get("password")
    return bool(saved) and secrets.compare_digest(_scrypt(pw, saved["salt"]), saved["hash"])


def _wrong_password(request, pw):
    global _basic_ok
    who = _from(request)
    if not _queue.acquire(blocking=False):
        return tr("login.too_many_logins_once"), 429
    try:
        with _checking:
            if minutes := _passwords.minutes(who):
                return tr("login.too_many_wrong_passwords", n=minutes), 429
            if secrets.compare_digest(_hash(pw), _basic_ok) or _is_password(pw):
                _basic_ok = _hash(pw)
                _passwords.right(who)
                return None
            core.log.warning("Wrong password from %s", _who(request))
            _passwords.wrong(who, pw)
        return tr("login.wrong_password"), 401
    finally:
        _queue.release()


def _again(request, body):
    if _has_password() and (problem := _wrong_password(request, str(body.get("current") or ""))):
        raise ValueError(tr("login.current_password_wrong") if problem[1] == 401 else problem[0])


def set_password(request, body):
    if PASSWORD:
        raise ValueError(tr("login.password_set_app_password"))
    _again(request, body)
    pw = str(body.get("password") or "")
    if not pw:
        _change(request, password=None, code=None)
        return _answer(request)
    if len(pw) < 4:
        raise ValueError(tr("login.new_password_needs_least"))
    salt = secrets.token_hex(16)
    _change(request, password={"salt": salt, "hash": _scrypt(pw, salt)}, **({} if _has_password() else {"code": None}))
    return _answer(request)


def totp(secret, step):
    h = hmac.digest(base64.b32decode(secret), step.to_bytes(8, "big"), "sha1")
    at = h[-1] & 15
    return f"{(int.from_bytes(h[at : at + 4], 'big') & 0x7FFFFFFF) % 10**6:06}"


_used = 0


def _is_code(secret, code):
    global _used
    now = int(time.time()) // 30
    for step in (now, now - 1, now + 1):
        if step > max(_used, int(core.get_setting("code_used", "0"))) and secrets.compare_digest(
            totp(secret, step).encode(), code.encode()
        ):
            _used = step
            _keep("code_used", str(step))
            return True
    return False


def _digits(body):
    return "".join(str(body.get("code") or "").split())


def new_code(request):
    secret = base64.b32encode(secrets.token_bytes(20)).decode()
    url = f"otpauth://totp/NAS%20Tidy:{urllib.parse.quote(request.url.hostname or 'nas')}?secret={secret}&issuer=NAS%20Tidy"
    return {
        "secret": secret,
        "url": url,
        "qr": segno.make(url, error="m").svg_data_uri(scale=5, dark="#000", light="#fff"),
    }


def set_code(request, body):
    if not _has_password():
        raise ValueError(tr("login.set_password_first"))
    _again(request, body)
    secret = str(body.get("secret") or "")
    if secret:
        try:
            good = len(base64.b32decode(secret)) >= 16 and _is_code(secret, _digits(body))
        except ValueError:
            good = False
        if not good:
            raise ValueError(
                tr(
                    "login.code_wrong_enter_newest",
                    time=time.strftime("%H:%M:%S"),
                )
            )
    _change(request, code=secret)
    return _answer(request)


def _https(request):
    h = request.headers
    return "https" in (request.url.scheme, h.get("x-forwarded-proto"), h.get("origin", "").partition(":")[0])


TRIP = ("state", "verifier", "nonce")


def _remember(request, r, trip):
    r.set_cookie(
        COOKIE + "_away",
        ".".join(trip[k] for k in TRIP),
        max_age=600,
        path="/oauth",
        httponly=True,
        samesite="lax",
        secure=_https(request),
    )
    return r


def add_account(request, body):
    _again(request, body)
    here = urllib.parse.urlsplit(request.headers.get("origin") or str(request.base_url))
    service = oauth.service(body, _login.get("service") or {}, f"{here.scheme}://{here.netloc}")
    url, trip = oauth.start(service)
    now = time.time()
    for k in [k for k, (_, end) in _adding.items() if end < now] + list(_adding)[:-20]:
        _adding.pop(k, None)
    _adding[trip["state"]] = service, now + 600
    return _remember(request, JSONResponse({"url": url}), trip)


def remove_account(request, body):
    _again(request, body)
    left, n = list(_login.get("accounts", ())), int(body["n"])
    if [a["name"] for a in left[n : n + 1]] != [body.get("name")]:
        raise ValueError(tr("login.accounts_changed_reload_page"))
    del left[n]
    _change(request, accounts=left, **({} if left else {"service": None}))
    return _answer(request)


def go_to_service(request):
    if not _login.get("accounts"):
        return RedirectResponse("/", 303)
    service = _login["service"]
    home = urllib.parse.urlsplit(service["redirect"])
    if home.netloc != request.headers.get("host") and "here" not in request.query_params:
        return RedirectResponse(f"{home.scheme}://{home.netloc}/oauth/login?here=1", 303)
    try:
        url, trip = oauth.start(service)
    except (ValueError, OSError) as e:
        return _failed(service, e)
    return _remember(request, RedirectResponse(url, 303), trip)


def back_from_service(request):
    q = request.query_params
    trip = dict(zip(TRIP, request.cookies.get(COOKIE + "_away", "").split(".")))
    state = q.get("state", "")
    service, end = _adding.pop(state, (None, 0))
    adding = service is not None
    if (
        not state
        or not secrets.compare_digest(trip.get("state", "").encode(), state.encode())
        or adding
        and end < time.time()
    ):
        return _page(tr("login.login_expired_try_again"))
    if adding and on() and not _logged_in(request):
        return _page(tr("login.log_first_then_add"), 403)
    service = service or _login.get("accounts") and _login["service"]
    if not service:
        return _page(tr("login.logging_account_been_turned"))
    back = "/#settings" if adding else "/"
    name = oauth.label(service)
    if "code" not in q:
        why = q.get("error_description") or q.get("error") or tr("login.no_reason_given")
        return (
            _page(tr("login.login_cancelled"), back=back)
            if q.get("error") == "access_denied"
            else _failed(service, tr("login.refused_login", name=name, why=why[:300]), back)
        )
    try:
        who = oauth.finish(service, trip, q["code"])
    except (ValueError, OSError) as e:
        return _failed(service, e, back)
    same = lambda a: (a["iss"], a["sub"]) == (who["iss"], who["sub"])
    known = any(map(same, _login.get("accounts", ())))
    if adding:
        if known and _login.get("service") == service:
            return _page(
                tr(
                    "login.list_already_add_another",
                    name=who["name"],
                    service=name,
                ),
                back=back,
            )
        others = [a for a in _login.get("accounts", ()) if a["iss"] == who["iss"] and not same(a)]
        try:
            _change(request, service=service, accounts=[*others, who])
        except OSError as e:
            return _failed(service, plain_error(e), back)
        return _start(request, RedirectResponse("/#settings", 303))
    if not known:
        core.log.warning("%s (%s) isn't allowed to log in", who["name"], name)
        return _page(
            tr(
                "login.isnt_allowed_open_nas",
                name=who["name"],
                service=name,
            ),
            403,
        )
    return _start(request, RedirectResponse("/", 303))


def _failed(service, why, back="/"):
    core.log.warning("Login with %s failed: %s", oauth.label(service), why)
    return _page(_sentence(why), back=back)


def _sentence(e):
    t = str(e)
    return t if t.endswith(".") else t + "."


def _hash(text):
    return hashlib.sha256((text + "\n" + PASSWORD).encode()).hexdigest()


def login(request, body):
    if not _has_password():
        return _json(tr("login.no_password_reload_page"), 400)
    problem = _wrong_password(request, str(body.get("password") or ""))
    if problem:
        return _json(*problem)
    if secret := _login.get("code"):
        code = _digits(body)
        if not code:
            return _json(tr("login.enter_code_authenticator_app"), 401, code=True)
        with _checking:
            if minutes := _codes.minutes(""):
                return _json(tr("login.too_many_wrong_codes", n=minutes), 429, code=True)
            if not _is_code(secret, code):
                core.log.warning("Wrong code from %s", _who(request))
                _codes.wrong("", code)
                return _json(tr("login.wrong_code_each_code"), 401, code=True)
            _codes.right("")
    return _start(request, JSONResponse({"ok": True}))


def _start(request, r):
    token, now = secrets.token_urlsafe(32), time.time()
    for k in [k for k, ends in _sessions.items() if min(ends) < now]:
        del _sessions[k]
    _sessions[_hash(token)] = [now + DAYS * 86400, now + IDLE * 86400]
    _save()
    core.log.info("Login from %s", _who(request))
    r.set_cookie(
        SECURE if _https(request) else COOKIE,
        token,
        max_age=DAYS * 86400,
        httponly=True,
        samesite="lax",
        secure=_https(request),
    )
    return r


def _answer(request):
    r = JSONResponse(settings())
    if on():
        return _start(request, r)
    _save()
    return r


def logout(request):
    r = JSONResponse({"ok": True})
    for name in (COOKIE, SECURE):
        _sessions.pop(_hash(request.cookies.get(name, "")), None)
        r.delete_cookie(name, secure=name == SECURE)
    _save()
    return r


def _logged_in(request):
    global _renewed
    now = time.time()
    for name in (COOKIE, SECURE):
        ends = _sessions.get(_hash(request.cookies.get(name) or ""))
        if ends and min(ends) > now:
            if ends[1] < now + (IDLE - 1) * 86400:
                ends[1], _renewed = now + IDLE * 86400, True
            return True
    return False


def _save():
    _keep("sessions", json.dumps(dict(_sessions)))


def _keep(key, value):
    try:
        core.set_setting(key, value)
    except sqlite3.OperationalError as e:
        core.log.warning("Can't save a login: %s", e)
