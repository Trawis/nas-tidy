import functools
import ipaddress
import json
import os
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

from i18n import tr
from version import VERSION


class WebError(OSError):
    code = None


def local_name(host):
    try:
        ipaddress.ip_address(host.strip("[]"))
        return True
    except ValueError:
        return "." not in host or host.endswith((".local", ".lan", ".home", ".internal", ".home.arpa"))


@functools.cache
def _certificates():
    context = ssl.create_default_context()
    if not context.cert_store_stats()["x509_ca"] and not os.environ.get("SSL_CERT_FILE"):
        for path in (
            "/etc/ssl/certs/ca-certificates.crt",
            "/etc/pki/tls/certs/ca-bundle.crt",
            "/etc/ssl/ca-bundle.pem",
            "/etc/ssl/cert.pem",
        ):
            if os.path.exists(path):
                context.load_verify_locations(path)
                break
    return context


def _request(url, **more):
    headers = more.pop("headers", {})
    req = urllib.request.Request(url, headers={"User-Agent": f"NAS-Tidy/{VERSION}"}, **more)
    for name, value in headers.items():
        req.add_unredirected_header(name, value)
    return req


def size(url):
    try:
        with urllib.request.urlopen(_request(url, method="HEAD"), timeout=20, context=_certificates()) as r:
            return int(r.headers.get("Content-Length") or 0)
    except (OSError, ValueError):
        raise _error(tr("web.cant_connect", host=urllib.parse.urlsplit(url).hostname)) from None


class stream:  # noqa: N801
    def __init__(self, url):
        self.url, self.got = url, 0

    def __enter__(self):
        try:
            self.answer = urllib.request.urlopen(_request(self.url), timeout=60, context=_certificates())
        except OSError:
            raise _error(tr("web.cant_connect", host=urllib.parse.urlsplit(self.url).hostname)) from None
        return self

    def __exit__(self, *_):
        self.answer.close()

    def read(self, n=-1):
        b = self.answer.read(n)
        self.got += len(b)
        return b

    def tell(self):
        return self.got


def get_json(url, headers=None, params=None, body=None, timeout=20, stopped=lambda: False, form=None):
    host = urllib.parse.urlsplit(url).hostname
    full = url + ("?" + urllib.parse.urlencode(params) if params else "")
    data = urllib.parse.urlencode(form) if form else json.dumps(body) if body else None
    request = _request(
        full,
        data=data and data.encode(),
        headers={
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded" if form else "application/json",
            **(headers or {}),
        },
    )
    for last in (False, False, True):
        try:
            body, end = b"", time.monotonic() + 3 * timeout
            with urllib.request.urlopen(request, timeout=timeout, context=_certificates()) as r:
                while len(body) <= 8 << 20 and (part := r.read1(1 << 16)):
                    body += part
                    if time.monotonic() > end:
                        raise _error(tr("web.takes_too_long_answer", host=host))
            if len(body) > 8 << 20:
                raise _error(tr("web.sent_more_data_than", host=host))
            return json.loads(body)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code != 429 or last or stopped():
                raise _error(
                    {
                        401: tr("web.doesnt_accept_key_daily", host=host),
                        429: tr("web.limiting_requests_try_again", host=host),
                    }.get(e.code, tr("web.answered_error", host=host, code=e.code)),
                    e.code,
                ) from None
            wait = e.headers.get("Retry-After", "")
            time.sleep(min(int(wait) if wait.isdigit() else 5, 15))
        except ValueError:
            raise _error(tr("web.sent_answer_cant_read", host=host)) from None
        except (urllib.error.URLError, OSError) as e:
            if isinstance(e, WebError):
                raise
            if isinstance(getattr(e, "reason", None), ssl.SSLCertVerificationError):
                raise _error(tr("web.certificate_isnt_trusted", host=host)) from None
            raise _error(tr("web.cant_connect", host=host)) from None


def _error(text, code=None):
    e = WebError(text)
    e.code = code
    return e
