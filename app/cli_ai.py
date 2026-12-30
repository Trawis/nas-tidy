import hmac
import http.server
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from typing import NamedTuple

from i18n import tr

DEFAULT = "default"
SYSTEM = "You help organize files. Answer with JSON only."


class CliError(Exception):
    pass


class Stopped(CliError):
    pass


def _path():
    h = os.path.expanduser("~")
    more = (
        [
            f"{h}/.local/bin",
            f"{h}/.opencode/bin",
            f"{h}/.bun/bin",
            f"{h}/.npm-global/bin",
            "/opt/homebrew/bin",
            "/usr/local/bin",
        ]
        if sys.platform != "win32"
        else [os.path.join(os.environ.get("APPDATA", h), "npm"), os.path.join(h, ".local", "bin")]
    )
    return os.pathsep.join([os.environ.get("PATH", ""), *more])


def find(name):
    return shutil.which(name, path=_path()) if name in PROGRAMS else None


def found():
    return [{"id": f"cli:{n}", "name": p.label, "sends_to": p.sends_to} for n, p in PROGRAMS.items() if find(n)]


def _env(**extra):
    env = {k: v for k, v in os.environ.items() if k not in ("APP_PASSWORD", "NAS_TIDY_SHARES", "NAS_TIDY_CLOUDS")}
    if getattr(sys, "frozen", False):
        orig = env.pop("LD_LIBRARY_PATH_ORIG", None)
        env.pop("LD_LIBRARY_PATH", None)
        if orig:
            env["LD_LIBRARY_PATH"] = orig
    return {**env, "PATH": _path(), "NO_COLOR": "1", **extra}


def _run(args, text="", timeout=30, stopped=lambda: False, cwd=None, env=None):
    group = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {"start_new_session": True}
    try:
        p = subprocess.Popen(
            args,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=cwd,
            env=env or _env(),
            **group,
        )
    except OSError as e:
        raise CliError(tr("ai.cant_start", program=args[0], why=e.strerror or e)) from None
    end, data = time.time() + timeout, text.encode("utf-8", "replace")
    while True:
        try:
            out, err = p.communicate(data, timeout=0.3)
            return p.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")
        except subprocess.TimeoutExpired:
            data = None
        if stopped() or time.time() > end:
            _kill(p)
            if stopped():
                raise Stopped(tr("common.stopped"))
            raise CliError(tr("ai.no_answer_within_s", seconds=format(timeout, "g")))


def _kill(p):
    try:
        if sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(p.pid)],
                capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        else:
            os.killpg(p.pid, signal.SIGKILL)
    except OSError:
        pass
    p.communicate()


def _last_line(err, out=""):
    lines = [re.sub(r"\x1b\[[0-9;]*m", "", x).strip() for x in (err or out).splitlines()]
    lines = [x for x in lines if x and "reconnecting" not in x.lower()]
    text = next(
        (x for x in reversed(lines) if x.lower().startswith("error")), lines[-1] if lines else tr("ai.no_answer")
    )
    return re.sub(r"^error:\s*", "", text, flags=re.I)[:300]


def _program(name):
    path = find(name)
    if not path:
        raise CliError(tr("ai.program_not_found", program=PROGRAMS[name].label if name in PROGRAMS else name))
    return path


class Question(NamedTuple):
    system: str
    user: str
    schema: dict
    model: list
    path: str
    folder: str
    run: Callable
    file: Callable


class Claude:
    label, sends_to, model_option = "Claude Code", "Anthropic", "--model"

    def models(self, path):
        if re.search(r'"loggedIn"\s*:\s*false', _run([path, "auth", "status"])[1]):
            raise CliError(tr("ai.not_logged_run_claude", program=self.label))
        return ["haiku", "sonnet", "opus"]

    def ask(self, q):
        args = [
            "-p",
            "--output-format",
            "json",
            "--tools",
            "",
            "--safe-mode",
            "--strict-mcp-config",
            "--setting-sources",
            "",
            "--disable-slash-commands",
            "--no-session-persistence",
            "--system-prompt-file",
            q.file("system.txt", q.system or SYSTEM),
            *q.model,
        ]
        if not q.path.lower().endswith((".cmd", ".bat")):
            args += ["--json-schema", json.dumps(q.schema)]
        code, out, err = q.run(args, q.user)
        try:
            d = json.loads(out[out.index("{") :])
        except ValueError:
            raise CliError(_last_line(err, out)) from None
        if d.get("is_error") or code:
            raise CliError(str(d.get("result") or _last_line(err))[:300])
        return json.dumps(d["structured_output"]) if d.get("structured_output") else str(d.get("result") or "")


class Codex:
    label, sends_to, model_option = "Codex", "OpenAI", "-m"

    def models(self, path):
        if not os.environ.get("CODEX_API_KEY") and _run([path, "login", "status"])[0]:
            raise CliError(tr("ai.not_logged_run_codex", program=self.label))
        self.locked(path)
        try:
            found_ = json.loads(_run([path, "debug", "models"])[1])["models"]
            return [DEFAULT] + [m["slug"] for m in found_ if m.get("visibility") == "list"]
        except (ValueError, KeyError, TypeError):
            return [DEFAULT]

    def locked(self, path):
        on = [x.split() for x in _run([path, "features", "list"])[1].splitlines()]
        if "shell_tool" not in [x[0] for x in on if x]:
            raise CliError(tr("ai.version_codex_cant_used"))
        return [a for x in on if len(x) > 2 and x[-1] == "true" for a in ("--disable", x[0])]

    def ask(self, q):
        answer = os.path.join(os.path.dirname(q.folder), "answer.txt")
        code, out, err = q.run(
            [
                "exec",
                "--sandbox",
                "read-only",
                "--skip-git-repo-check",
                "--ephemeral",
                "--ignore-user-config",
                "--ignore-rules",
                "--color",
                "never",
                "-c",
                "web_search=disabled",
                *self.locked(q.path),
                *q.model,
                "--output-schema",
                q.file("schema.json", json.dumps(q.schema)),
                "-o",
                answer,
                "-",
            ],
            f"{q.system}\n\n{q.user}",
        )
        if code or not os.path.exists(answer):
            raise CliError(_last_line(err, out))
        with open(answer, encoding="utf-8", errors="replace") as f:
            return f.read()


class OpenCode:
    label, sends_to, model_option = "OpenCode", tr("ai.provider_model_pick"), "-m"
    settings = {
        "share": "disabled",
        "autoupdate": False,
        "agent": {"nas-tidy": {"mode": "primary", "prompt": SYSTEM, "permission": {"*": "deny"}}},
    }

    def models(self, path):
        _, out, err = _run([path, "models"], timeout=60)
        names = [x.strip() for x in out.splitlines() if re.fullmatch(r"[\w.-]+/\S+", x.strip())]
        if not names:
            raise CliError(tr("ai.no_models", program=self.label, why=_last_line(err)))
        return names

    def ask(self, q):
        _, out, err = q.run(
            ["run", "--pure", "--format", "json", "--agent", "nas-tidy", "--title", "NAS Tidy", *q.model],
            f"{q.system}\n\n{q.user}",
            OPENCODE_CONFIG_CONTENT=json.dumps(self.settings),
        )
        events = []
        for line in out.splitlines():
            try:
                events.append(json.loads(line))
            except ValueError:
                pass
        sid = next((e.get("sessionID") for e in events if e.get("sessionID")), "")
        if re.fullmatch(r"ses_\w+", sid):
            _run([q.path, "session", "delete", sid], cwd=q.folder)
        if bad := next((e["error"] for e in events if e.get("type") == "error" and e.get("error")), None):
            raise CliError(str((bad.get("data") or {}).get("message") or bad.get("name"))[:300])
        text = "".join(e["part"].get("text", "") for e in events if e.get("type") == "text")
        if not text:
            raise CliError(_last_line(err, out))
        return text


class Llm:
    label, sends_to, model_option = "llm", tr("ai.provider_model_pick"), "-m"

    def models(self, path):
        _, out, err = _run([path, "models", "list", "--json"], timeout=60)
        try:
            return [DEFAULT] + [m["model_id"] for m in json.loads(out)]
        except (ValueError, KeyError, TypeError):
            raise CliError(f"{self.label}: {_last_line(err, out)}") from None

    def ask(self, q):
        args, text = ["prompt", "--no-log", "--no-stream", *q.model], f"{q.system}\n\n{q.user}"
        code, out, err = q.run([*args, "--schema", q.file("schema.json", json.dumps(q.schema))], text)
        if code and "support schema" in err:
            code, out, err = q.run(args, text)
        if code:
            raise CliError(_last_line(err, out))
        return out


PROGRAMS = {"claude": Claude(), "codex": Codex(), "opencode": OpenCode(), "llm": Llm()}


def models(name):
    path = _program(name)
    return PROGRAMS[name].models(path)


def complete(name, model, messages, schema, timeout=180, stopped=lambda: False):
    path = _program(name)
    if model and not re.fullmatch(r"[\w.:/@+-]+", model):
        raise CliError(tr("ai.not_model_name", name=model))
    pick = [PROGRAMS[name].model_option, model] if model and model != DEFAULT else []
    with tempfile.TemporaryDirectory(prefix="nas-tidy-ai-", ignore_cleanup_errors=True) as tmp:
        work = os.path.join(tmp, "empty")
        os.mkdir(work)

        def file(fname, text):
            with open(os.path.join(tmp, fname), "w", encoding="utf-8") as f:
                f.write(text)
            return f.name

        def run(args, text, **env):
            return _run([path, *args], text, timeout, stopped, work, _env(**env))

        return PROGRAMS[name].ask(
            Question(
                "\n\n".join(m["content"] for m in messages if m["role"] == "system"),
                "\n\n".join(m["content"] for m in messages if m["role"] != "system"),
                schema,
                pick,
                path,
                work,
                run,
                file,
            )
        )


def lan_address():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return "<this computer>"


def make_server(name, key, host="0.0.0.0", port=8766):
    one = threading.Lock()

    class Handler(http.server.BaseHTTPRequestHandler):
        timeout = 60

        def log_message(self, *a):
            pass

        def _send(self, code, body):
            b = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def _allowed(self):
            sent = self.headers.get("Authorization", "").encode()
            if hmac.compare_digest(sent, f"Bearer {key}".encode()):
                return True
            self._send(401, {"error": {"message": "Wrong API key"}})

        def do_GET(self):
            if not self._allowed():
                return None
            if self.path != "/v1/models":
                return self._send(404, {"error": {"message": "Not found"}})
            try:
                self._send(200, {"object": "list", "data": [{"id": m, "object": "model"} for m in models(name)]})
            except CliError as e:
                self._send(502, {"error": {"message": str(e)}})

        def do_POST(self):
            if not self._allowed():
                return None
            size = self.headers.get("Content-Length", "")
            if self.path != "/v1/chat/completions" or not size.isdigit() or int(size) > 2 << 20:
                return self._send(400, {"error": {"message": "Bad request"}})
            try:
                d = json.loads(self.rfile.read(int(size)))
                schema = d["response_format"]["json_schema"]["schema"]
                messages = [{"role": str(m["role"]), "content": str(m["content"])} for m in d["messages"]]
                model = str(d.get("model") or "")
            except (ValueError, KeyError, TypeError):
                return self._send(400, {"error": {"message": "Bad request"}})
            t = time.time()
            try:
                with one:
                    text = complete(name, model, messages, schema, timeout=600)
            except CliError as e:
                print(f"  {time.strftime('%H:%M:%S')} {e}", flush=True)
                return self._send(502, {"error": {"message": str(e)}})
            print(f"  {time.strftime('%H:%M:%S')} answered in {time.time() - t:.0f} s", flush=True)
            self._send(200, {"choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": "stop"}]})

    return http.server.ThreadingHTTPServer((host, port), Handler)
