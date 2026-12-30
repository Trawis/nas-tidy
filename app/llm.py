import http.client
import json
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import cli_ai
from i18n import tr

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class LLMError(Exception):
    def __init__(self, msg, unreachable=False, status=None, log=""):
        super().__init__(msg)
        self.log = log or msg
        self.unreachable = unreachable
        self.status = status


class Stopped(LLMError):
    pass


class BadOutput(LLMError):
    pass


def program(url):
    name = url[4:] if (url or "").startswith("cli:") else ""
    return name if name in cli_ai.PROGRAMS else None


def base_url(url):
    url = (url or "").strip().rstrip("/")
    if not url or program(url):
        return url
    if "://" not in url:
        url = "http://" + url
    u = urllib.parse.urlsplit(url)
    try:
        ok = u.scheme in ("http", "https") and u.hostname and (u.port or 1)
    except ValueError:
        ok = False
    if not ok:
        raise ValueError(tr("ai.enter_server_url_like"))
    path = re.sub(r"/(chat/completions|models)$", "", u.path.rstrip("/"))
    if path in ("", "/"):
        path = "/v1"
    return urllib.parse.urlunsplit((u.scheme, u.netloc, path, "", ""))


def _request(url, key, body=None, timeout=30, stopped=lambda: False):
    out = {}

    def work():
        try:
            out["ok"] = _fetch(url, key, body, timeout)
        except LLMError as e:
            out["error"] = e
        except Exception as e:
            out["error"] = LLMError(tr("ai.ai_server_sent_answer", type=type(e).__name__))

    t = threading.Thread(target=work, daemon=True)
    t.start()
    end = time.time() + timeout
    while t.is_alive():
        t.join(0.2)
        if stopped():
            raise Stopped(tr("common.stopped"))
        if time.time() > end + 1 and t.is_alive():
            raise LLMError(tr("ai.server_didnt_answer_within", seconds=format(timeout, "g")))
    if "error" in out:
        raise out["error"]
    return out["ok"]


def _fetch(url, key, body, timeout):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method="POST" if data else "GET")
    req.add_header("Accept", "application/json")
    if data:
        req.add_header("Content-Type", "application/json")
    if key:
        req.add_unredirected_header("Authorization", f"Bearer {key}")
    try:
        with _OPENER.open(req, timeout=timeout) as r:
            raw = r.read(20 << 20)
    except urllib.error.HTTPError as e:
        detail = e.read(4000).decode("utf-8", "replace")
        try:
            detail = str(json.loads(detail)["error"]["message"])
        except (ValueError, KeyError, TypeError):
            detail = f"HTTP {e.code}: {detail}"
        raise LLMError(detail[:500], status=e.code, log=f"HTTP {e.code}") from None
    except TimeoutError:
        raise LLMError(tr("ai.server_didnt_answer_within", seconds=format(timeout, "g"))) from None
    except urllib.error.URLError as e:
        reason = getattr(e, "reason", e)
        if isinstance(reason, (socket.timeout, TimeoutError)):
            raise LLMError(tr("ai.server_didnt_answer_within", seconds=format(timeout, "g"))) from None
        raise LLMError(tr("ai.cant_reach_ai_server", why=_why(reason)), unreachable=True) from None
    except (OSError, http.client.HTTPException) as e:
        raise LLMError(tr("ai.cant_reach_ai_server", why=_why(e)), unreachable=True) from None
    try:
        return json.loads(raw)
    except ValueError:
        raise LLMError(
            tr("ai.not_answer_ai_server", answer=repr(raw[:200])),
            log="The server did not answer with JSON",
        ) from None


def _why(e):
    return getattr(e, "strerror", None) or type(e).__name__


def list_models(url, key="", timeout=4):
    if program(url):
        try:
            return cli_ai.models(program(url))
        except cli_ai.CliError as e:
            raise LLMError(str(e)) from None
    d = _request(base_url(url) + "/models", key, timeout=timeout)
    data = d.get("data") if isinstance(d, dict) else None
    if not isinstance(data, list):
        raise LLMError(tr("ai.no_ai_server_address"))
    names = {str(m["id"]) for m in data if isinstance(m, dict) and m.get("id")}
    return sorted(n for n in names if "embed" not in n.lower())


_THINK = re.compile(r"<think>.*?</think>", re.S | re.I)


def parse_json(text):
    text = _THINK.sub("", text or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.I)
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        pass
    for open_, close in (("{", "}"), ("[", "]")):
        i, j = text.find(open_), text.rfind(close)
        if 0 <= i < j:
            try:
                return json.loads(text[i : j + 1])
            except (ValueError, RecursionError):
                continue
    raise BadOutput(tr("ai.ais_answer_cant_read", answer=repr(text[:200])), log="The answer is not valid JSON")


_DROPPED = {}
OPTIONAL = {
    "reasoning_effort": ("reasoning",),
    "response_format": ("response_format", "json_schema", "schema", "format"),
}
_CONTEXT = ("context length", "context_length", "context window", "n_ctx", "tokens to keep", "maximum context")


def chat_json(cfg, messages, schema, max_tokens=4000, stopped=lambda: False):
    if name := program(cfg["url"]):
        t0 = time.time()
        try:
            text = cli_ai.complete(name, cfg["model"], messages, schema, float(cfg.get("timeout", 180)), stopped)
        except cli_ai.Stopped:
            raise Stopped(tr("common.stopped")) from None
        except cli_ai.CliError as e:
            raise LLMError(str(e), log=f"{name} failed") from None
        return parse_json(text), {"seconds": time.time() - t0, "prompt_tokens": 0, "completion_tokens": 0}
    url = base_url(cfg["url"]) + "/chat/completions"
    body = {
        "model": cfg["model"],
        "messages": messages,
        "temperature": 0,
        "stream": False,
        "max_tokens": int(max_tokens),
        "response_format": {"type": "json_schema", "json_schema": {"name": "result", "strict": True, "schema": schema}},
    }
    if not cfg.get("thinking"):
        body["reasoning_effort"] = "none"
    key = (url, cfg["model"])
    dropped = set(_DROPPED.get(key, ()))
    t0 = time.time()
    while True:
        b = {k: v for k, v in body.items() if k not in dropped}
        try:
            d = _request(url, cfg.get("key", ""), b, timeout=float(cfg.get("timeout", 180)), stopped=stopped)
            break
        except LLMError as e:
            msg = str(e).lower()
            if e.status in (400, 413, 422) and any(w in msg for w in _CONTEXT):
                raise LLMError(tr("ai.text_too_long_model")) from None
            field = next((k for k, words in OPTIONAL.items() if k in b and any(w in msg for w in words)), None)
            if e.status in (400, 422) and field:
                dropped.add(field)
                continue
            raise
    _DROPPED[key] = dropped
    try:
        msg = d["choices"][0]["message"]
        content = msg.get("content") or ""
        finish = d["choices"][0].get("finish_reason")
    except (KeyError, IndexError, TypeError):
        raise BadOutput(tr("ai.ais_answer_cant_read", answer=str(d)[:200]), log="Unexpected reply") from None
    if not isinstance(content, str):
        raise BadOutput(tr("ai.ais_answer_no_text"))
    usage = d.get("usage") if isinstance(d.get("usage"), dict) else {}
    info = {"seconds": time.time() - t0}
    for k in ("prompt_tokens", "completion_tokens"):
        info[k] = usage[k] if type(usage.get(k)) is int else 0
    if finish == "length":
        raise BadOutput(tr("ai.ais_answer_too_long"))
    return parse_json(content), info
