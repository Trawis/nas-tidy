import hashlib
import http.cookiejar
import http.server
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

BROKEN = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
int main(int n, char **a) {
  char path[4096];
  if (n > 1 && !strcmp(a[1], "--version")) return puts("NAS Tidy 9.0.1") < 0;
  snprintf(path, sizeof path, "%s/tidy.db", getenv("CONFIG_DIR"));
  FILE *f = fopen(path, "r+b");
  if (f) { fseek(f, 60, SEEK_SET); fwrite("\0\0\0\143", 1, 4, f); fclose(f); }
  return 1;
}
"""
FILE = {"win32": "nas-tidy.exe", "darwin": "nas-tidy-macos"}.get(sys.platform, "nas-tidy-linux")
SERVICE = "nas-tidy-check"
USER = "nas-tidy-check"


class GitHub:
    def __init__(self, top):
        names = "subjectAltName=DNS:github.com,DNS:api.github.com"
        make = ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=github.com"]
        subprocess.run(
            [*make, "-addext", names, "-keyout", str(top / "key.pem"), "-out", str(top / "cert.pem")],
            check=True,
            capture_output=True,
        )
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(top / "cert.pem", top / "key.pem")
        github = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_CONNECT(self):
                self.send_response(200)
                self.end_headers()
                self.connection = tls.wrap_socket(self.connection, server_side=True)
                self.rfile, self.wfile = self.connection.makefile("rb"), self.connection.makefile("wb")
                self.close_connection = False

            def do_GET(self):
                data = github.answer(self.path)
                self.send_response(200 if data else 404)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                self.wfile.flush()

            def log_message(self, *_):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.env = {
            "HTTPS_PROXY": f"http://127.0.0.1:{self.server.server_port}",
            "https_proxy": f"http://127.0.0.1:{self.server.server_port}",
            "SSL_CERT_FILE": str(top / "cert.pem"),
        }

    def offer(self, version, file):
        self.version, self.data = version, Path(file).read_bytes()

    def answer(self, path):
        if path == "/repos/Trawis/nas-tidy/releases/latest":
            digest = "sha256:" + hashlib.sha256(self.data).hexdigest()
            files = [{"name": FILE, "size": len(self.data), "digest": digest}]
            return json.dumps({"tag_name": f"v{self.version}", "body": "Notes", "assets": files}).encode()
        return self.data if path == f"/Trawis/nas-tidy/releases/download/v{self.version}/{FILE}" else b""


class App:
    def __init__(self, port):
        self.url = f"http://127.0.0.1:{port}"
        cookies = urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        self.web = urllib.request.build_opener(urllib.request.ProxyHandler({}), cookies)

    def call(self, method, path, body=None):
        r = urllib.request.Request(
            self.url + path, json.dumps(body or {}).encode(), {"content-type": "application/json"}, method=method
        )
        with self.web.open(r, timeout=30) as a:
            return json.loads(a.read())

    def wait(self, version, seconds=150):
        end, now = time.monotonic() + seconds, None
        while time.monotonic() < end:
            try:
                now = self.call("GET", "/api/status")
                if now["version"] == version and not now["job"]["running"]:
                    return now
            except OSError:
                pass
            time.sleep(0.3)
        raise AssertionError(f"{version} isn't running: {now}")


def run(github, app, old, new, program, broken, state):
    was, will = version_of(old), version_of(new)
    app.wait(was)
    try:
        app.call("POST", "/api/updates/install")
        raise AssertionError("an update without a login")
    except urllib.error.HTTPError as e:
        assert e.code == 400
    app.call("PUT", "/api/login/password", {"password": "long password"})
    app.call("PUT", "/api/settings", {"jd_base": "", "outline": "10-19 A\n  11 B\n    11.01 C | before"})
    app.call("POST", "/api/scan")
    app.wait(was)

    found = app.call("POST", "/api/updates/check")
    assert found["newer"] == will and found["notes"] == "Notes" and not found["problem"], found

    if broken:
        github.offer("9.0.1", broken)
        app.call("POST", "/api/updates/install")
        time.sleep(3)
        app.wait(was, 200)
        after = finished(app, state, "returned")
        assert after["result"]["error"] and after["installed"] == was and not after["previous"], after
        assert "before" in app.call("GET", "/api/settings")["outline"] and same(program, old)
        print("  broken version taken back, database restored: ok")

    github.offer(will, new)
    app.call("POST", "/api/updates/install")
    app.wait(will)
    after = finished(app, state)
    assert after["previous"] == was and same(program, new), after
    assert "before" in app.call("GET", "/api/settings")["outline"] and app.call("GET", "/api/summary")["files"] == 1
    print("  update, settings, index and login kept: ok")

    app.call("PUT", "/api/settings", {"outline": "10-19 A\n  11 B\n    11.01 C | after"})
    app.call("POST", "/api/updates/rollback")
    app.wait(was)
    after = finished(app, state)
    assert after["previous"] == will and same(program, old), after
    assert "after" in app.call("GET", "/api/settings")["outline"]
    print("  back to the previous version, later changes kept: ok")

    app.call("POST", "/api/updates/install")
    app.wait(will)
    finished(app, state)
    print("  second update in a row: ok")


def finished(app, state, step="done"):
    end = time.monotonic() + 100
    while (now := json.loads(state.read_text()))["step"] != step and time.monotonic() < end:
        time.sleep(0.3)
    assert now["step"] == step, now
    return app.call("GET", "/api/updates")


def same(a, b):
    return Path(a).read_bytes() == Path(b).read_bytes()


def version_of(program):
    return subprocess.run([program, "--version"], capture_output=True, text=True, check=True).stdout.split()[-1]


def compiled(top):
    out = top / ("broken.exe" if os.name == "nt" else "broken")
    (top / "broken.c").write_text(BROKEN)
    if not shutil.which("gcc"):
        return None
    subprocess.run(["gcc", "-O1", "-o", str(out), str(top / "broken.c")], check=True)
    return out


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def stops_at_once(old, new, top):
    github, port, program = GitHub(top), free_port(), top / "bin" / FILE
    env = {**os.environ, **github.env, "CONFIG_DIR": str(top / "config2")}
    shutil.copy(old, program)
    github.offer(version_of(new), new)
    p = subprocess.Popen([str(program), str(top / "files"), "--port", str(port), "--no-browser"], env=env)
    app = App(port)
    app.wait(version_of(old))
    app.call("PUT", "/api/login/password", {"password": "long password"})
    app.call("POST", "/api/updates/install")
    while program.read_bytes() == Path(old).read_bytes():
        time.sleep(0.01)
    p.terminate()
    p.wait(40)
    time.sleep(1)
    assert not subprocess.run(["pgrep", "-f", str(program)], capture_output=True).stdout, "still running"
    p = subprocess.Popen([str(program), str(top / "files"), "--port", str(port), "--no-browser"], env=env)
    app.wait(version_of(new))
    assert app.call("POST", "/api/login", {"password": "long password"})["ok"]
    assert app.call("GET", "/api/updates")["previous"] == version_of(old)
    p.terminate()
    p.wait(40)
    print("  stopped in the middle of an update, the next start works: ok")


def as_program(old, new, top):
    github, port, program = GitHub(top), free_port(), top / "bin" / FILE
    for folder in ("bin", "files"):
        (top / folder).mkdir()
    (top / "files/a.txt").write_text("a")
    shutil.copy(old, program)
    github.offer(version_of(new), new)
    env = {**os.environ, **github.env, "CONFIG_DIR": str(top / "config")}
    p = subprocess.Popen([str(program), str(top / "files"), "--port", str(port), "--no-browser"], env=env)
    try:
        run(github, App(port), old, new, program, compiled(top), top / "config/update/state.json")
        assert p.poll() is None
    finally:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
        p.terminate()
        code = p.wait(40)
    if os.name != "nt":
        time.sleep(1)
        left = subprocess.run(["pgrep", "-f", str(program)], capture_output=True, text=True).stdout.split()
        assert not left, f"still running: {left}"
        print(f"  everything stops with the first process ({code}): ok")
        stops_at_once(old, new, top)


def as_service(old, new, top):
    top.chmod(0o755)
    github, port, folder = GitHub(top), free_port(), Path("/var/lib") / SERVICE
    github.offer(version_of(new), new)
    unit, drop = Path(f"/etc/systemd/system/{SERVICE}.service"), Path(f"/etc/systemd/system/{SERVICE}.service.d")
    more = Path("/etc/systemd/system/nas-tidy-updater.service.d")
    program = folder / "nas-tidy-linux"
    env = "".join(f'Environment="{k}={v}"\n' for k, v in github.env.items())
    ctl = lambda *a: subprocess.run(["systemctl", *a], check=True, capture_output=True, text=True).stdout
    assert not unit.exists() and not folder.exists() and not Path("/etc/nas-tidy-updater.json").exists(), "in use"
    subprocess.run(["useradd", "--system", "--no-create-home", USER], check=True)
    try:
        for d in (folder, drop, more, top / "files", top / "config"):
            d.mkdir()
            d.chmod(0o755)
        for d in (top / "files", top / "config"):
            shutil.chown(d, USER)
        (top / "files/a.txt").write_text("a")
        shutil.copy(old, program)
        program.chmod(0o755)
        unit.write_text(
            f"[Service]\nUser={USER}\nExecStart={program} {top}/files --port {port} --no-browser\nRestart=on-failure\n"
        )
        (drop / "more.conf").write_text(f"[Service]\nEnvironment=CONFIG_DIR={top}/config\n{env}")
        (more / "more.conf").write_text(f"[Service]\n{env}BindReadOnlyPaths={top}\n")
        before = [f.read_bytes() for f in (unit, drop / "more.conf")]
        ctl("daemon-reload")
        ctl("start", SERVICE)
        app = App(port)
        app.wait(version_of(old))
        assert app.call("GET", "/api/updates")["problem"], "a program of root, but no updater"
        program.chmod(0o777)
        refused = subprocess.run([program, "--install-updater", SERVICE], capture_output=True, text=True)
        assert refused.returncode and "Only root" in refused.stdout, refused
        program.chmod(0o755)
        subprocess.run([program, "--install-updater", SERVICE], check=True)
        inbox, state = Path("/var/lib/nas-tidy-updater/inbox"), Path("/var/lib/nas-tidy-updater/state.json")
        run(github, app, old, new, program, compiled(top), state)
        assert before == [f.read_bytes() for f in (unit, drop / "more.conf")] and program.stat().st_uid == 0
        user = ctl("show", SERVICE, "-pUser", "--value").strip()
        assert user == USER and ctl("is-active", SERVICE).strip() == "active"
        was = state.read_bytes()
        as_user = ["setpriv", f"--reuid={USER}", f"--regid={USER}", "--clear-groups", "sh", "-c"]
        subprocess.run([*as_user, f"echo 'update; id' > {inbox}/request"], check=True)
        time.sleep(4)
        assert state.read_bytes() == was and not (inbox / "request").exists()
        for bad in (f"echo > {state}", f"rm {state}", f"echo >> {program}", "echo > /etc/nas-tidy-updater.json"):
            assert subprocess.run([*as_user, bad], capture_output=True).returncode, bad
        print("  the service can only ask, not write: ok")
        subprocess.run([program, "--remove-updater"], check=True)
        assert not state.exists() and not Path("/etc/systemd/system/nas-tidy-updater.path").exists()
        app.wait(version_of(new))
        print("  removed again, the service still runs: ok")
    except BaseException:
        for name in (SERVICE, "nas-tidy-updater.service", "nas-tidy-updater.path"):
            print(
                subprocess.run(
                    ["journalctl", "-u", name, "-n", "40", "--no-pager"], capture_output=True, text=True
                ).stdout
            )
        raise
    finally:
        subprocess.run(["systemctl", "disable", "nas-tidy-updater.path"], capture_output=True)
        for name in ("nas-tidy-updater.path", "nas-tidy-updater.service", SERVICE):
            subprocess.run(["systemctl", "stop", name], capture_output=True)
        for f in (unit, Path("/etc/nas-tidy-updater.json"), *Path("/etc/systemd/system").glob("nas-tidy-updater.*")):
            if f.is_file():
                f.unlink()
        for d in (folder, drop, more, Path("/var/lib/nas-tidy-updater")):
            shutil.rmtree(d, ignore_errors=True)
        subprocess.run(["systemctl", "daemon-reload"], capture_output=True)
        subprocess.run(["userdel", USER], capture_output=True)


if __name__ == "__main__":
    first, second, *how = sys.argv[1:]
    os.umask(0o022)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        (as_service if how else as_program)(os.path.abspath(first), os.path.abspath(second), Path(folder))
    print("OK")
