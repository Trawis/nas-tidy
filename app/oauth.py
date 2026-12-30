import base64
import contextlib
import hashlib
import json
import secrets
import threading
import time
import urllib.parse

import web
from i18n import tr

ISSUERS = {"google": "https://accounts.google.com", "github": "https://github.com"}
NAMES = {"google": "Google", "github": "GitHub"}
WELL_KNOWN = "/.well-known/openid-configuration"
_talking = threading.BoundedSemaphore(4)
_known = {}


@contextlib.contextmanager
def talk(service):
    if not _talking.acquire(blocking=False):
        raise ValueError(tr("login.doesnt_answer_try_again", service=label(service)))
    try:
        yield
    except (TypeError, AttributeError, KeyError):
        raise ValueError(tr("login.sent_answer_cant_used", service=label(service))) from None
    finally:
        _talking.release()


def label(service):
    return NAMES.get(service["kind"]) or urllib.parse.urlsplit(service["issuer"]).hostname


def service(body, old, origin):
    kind = str(body.get("kind") or "")
    if kind not in (*ISSUERS, "other"):
        raise ValueError(tr("login.choose_service"))
    issuer = ISSUERS.get(kind) or _checked(
        str(body.get("issuer") or "").strip().removesuffix(WELL_KNOWN).rstrip("/"), tr("login.issuer_url")
    )
    client = str(body.get("client_id") or "").strip()
    if not client:
        raise ValueError(tr("login.enter_client_id"))
    secret = str(body.get("client_secret") or "").strip()
    if not secret and (old.get("issuer"), old.get("client_id")) == (issuer, client):
        secret = old.get("client_secret", "")
    return {
        "kind": kind,
        "issuer": issuer,
        "client_id": client,
        "client_secret": secret,
        "redirect": f"{origin}/oauth/callback",
    }


def _checked(url, what):
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(tr("login.start_https", address=what))
    if parts.scheme == "http" and not web.local_name(parts.hostname):
        raise ValueError(tr("login.needs_https", address=what))
    return url


def _addresses(service):
    if service["kind"] == "github":
        return {
            "authorization_endpoint": "https://github.com/login/oauth/authorize",
            "token_endpoint": "https://github.com/login/oauth/access_token",
        }
    issuer = service["issuer"]
    found, end = _known.get(issuer, (None, 0))
    if time.monotonic() < end:
        return found
    found = web.get_json(issuer + WELL_KNOWN)
    if not isinstance(found, dict) or not found.get("issuer"):
        raise ValueError(tr("login.no_openid_connect_service", issuer=issuer))
    if str(found["issuer"]).rstrip("/") != issuer:
        raise ValueError(
            tr(
                "login.service_calls_itself_enter",
                issuer=str(found["issuer"])[:200],
            )
        )
    for k in ("authorization_endpoint", "token_endpoint"):
        _checked(str(found.get(k) or ""), tr("login.address", service=label(service)))
    _known[issuer] = found, time.monotonic() + 3600
    return found


def start(service):
    state, verifier, nonce = (secrets.token_urlsafe(n) for n in (24, 48, 24))
    with talk(service):
        at = _addresses(service)
    q = {
        "response_type": "code",
        "client_id": service["client_id"],
        "redirect_uri": service["redirect"],
        "state": state,
        "code_challenge": _b64(hashlib.sha256(verifier.encode()).digest()),
        "code_challenge_method": "S256",
    }
    if service["kind"] != "github":
        known = at.get("scopes_supported") or ()
        q |= {"nonce": nonce, "scope": " ".join(s for s in ("openid", "profile", "email") if not known or s in known)}
    if service["kind"] in NAMES:
        q["prompt"] = "select_account"
    url = at["authorization_endpoint"]
    return url + ("&" if "?" in url else "?") + urllib.parse.urlencode(q), {
        "state": state,
        "verifier": verifier,
        "nonce": nonce,
    }


def finish(service, trip, code):
    with talk(service):
        return _finish(service, trip, code, _addresses(service))


def _finish(service, trip, code, at):
    name = label(service)
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": service["redirect"],
        "code_verifier": trip["verifier"],
    }
    client, secret, got = service["client_id"], service["client_secret"], None
    both = "Basic " + base64.b64encode(":".join(urllib.parse.quote_plus(x) for x in (client, secret)).encode()).decode()
    in_form = {"client_id": client, **({"client_secret": secret} if secret else {})}
    ways = [({"Authorization": both}, {}), ({}, in_form)] if secret and service["kind"] != "github" else [({}, in_form)]
    for headers, more in ways:
        try:
            got = web.get_json(at["token_endpoint"], headers, form=form | more)
            break
        except web.WebError as e:
            if e.code not in (400, 401, 403):
                raise
    if not isinstance(got, dict) or not isinstance(got.get("access_token"), str):
        raise ValueError(tr("login.didnt_accept_nas_tidy", service=name))
    bearer = {"Authorization": f"Bearer {got['access_token']}"}
    if service["kind"] == "github":
        user = web.get_json("https://api.github.com/user", bearer) or {}
        return _account(service, user.get("id"), user.get("login"))
    claims = _claims(got.get("id_token"))
    if not claims:
        raise ValueError(
            tr(
                "login.sent_id_token_cant",
                service=name,
            )
        )
    aud = claims.get("aud")
    for wrong, what in (
        (str(claims.get("iss")).rstrip("/") != service["issuer"], "another issuer"),
        (client not in (aud if isinstance(aud, list) else [aud]), "for another app"),
        (claims.get("azp", client) != client, "for another app"),
        (claims.get("nonce") != trip["nonce"], "not for this login"),
    ):
        if wrong:
            raise ValueError(tr("login.sent_answer_cant_used_2", service=name, why=what))
    if not isinstance(claims.get("exp"), (int, float)) or claims["exp"] < time.time() - 120:
        raise ValueError(
            tr(
                "login.login_expired_already_check",
                time=time.strftime("%H:%M"),
            )
        )
    if not _shown(claims) and at.get("userinfo_endpoint"):
        with contextlib.suppress(ValueError, OSError):
            more = web.get_json(_checked(str(at["userinfo_endpoint"]), tr("login.address", service=name)), bearer)
            if isinstance(more, dict) and more.get("sub") == claims.get("sub"):
                claims |= more
    return _account(service, claims.get("sub"), _shown(claims))


def _account(service, sub, name):
    if not isinstance(sub, (str, int)) or not str(sub):
        raise ValueError(tr("login.didnt_say_who_logged", service=label(service)))
    return {"iss": service["issuer"], "sub": str(sub), "name": str(name or sub)[:200]}


def _shown(claims):
    return next(
        (claims[k] for k in ("email", "preferred_username", "name") if isinstance(claims.get(k), str) and claims[k]), ""
    )


def _claims(token):
    try:
        middle = token.split(".")[1]
        out = json.loads(base64.urlsafe_b64decode(middle + "=" * (-len(middle) % 4)))
    except (AttributeError, IndexError, ValueError):
        out = None
    return out if isinstance(out, dict) else {}


def _b64(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")
