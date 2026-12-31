import base64
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
HEIC = """
AAAAHGZ0eXBoZWljAAAAAG1pZjFoZWljbWlhZgAAAX1tZXRhAAAAAAAAACFoZGxyAAAAAAAAAABwaWN0AAAAAAAAAAAAAAAAAAAAACJpbG9jAAAAAERA
AAEAAQAAAAABoQABAAAAAAAAAR8AAAAjaWluZgAAAAAAAQAAABVpbmZlAgAAAAABAABodmMxAAAAAA5waXRtAAAAAAABAAAA/WlwcnAAAADdaXBjbwAA
AHZodmNDAQNwAAAAkAAAAAAAHvAA/P34+AAADwNgAAEAGEABDAH//wNwAAADAJAAAAMAAAMAHroCQGEAAQAqQgEBA3AAAAMAkAAAAwAAAwAeoCCBBZbq
5Ka5uAhoMCAAAAMDIAAAAwAhYgABAAZEAcFzwIkAAAATY29scm5jbHgAAQANAAaAAAAAFGlzcGUAAAAAAAAAQAAAAEAAAAAoY2xhcAAAAEAAAAABAAAA
MAAAAAEAAAAAAAAAAv////AAAAACAAAAEHBpeGkAAAAAAwgICAAAABhpcG1hAAAAAAAAAAEAAQWBAgMFhAAAASdtZGF0AAABGygBrxmAwnyh/Z/6zk3j
4jnaSTfzexV1/+xiTZPNYEyT3raQNwLUW5Efvr/m848aeX/eog/pJhlgXIjJoQYTutgdHHa0a34lSTmAPvSCDC6vdm9NiRvmelSs7/5ow4BIS2mJosXR
fhcgO/mTdx/Xw8bqvqrKdzjUnZz8gnbnl0A1JyuZLtCS0lVMrY4BilBu/rf06RZTOocR4c63Uc9Y6Uuk7yLGYqYNw56PtiuX/NQQ59aCqr8VMTuGq6e1
bqz4D2UE7DGUVNmKYmr5zO/Etv8uu08WuwlyfTAvbAa0LFcq+S94UupPt0umJJADKEz7m3U+LarGS3fl4CUY4Bgq+Phc2tPp80zOborkmSVGrwM7lMYx
wKOcM2W3ijw=
"""
MOVIE = "Movies/The.Third.Man.1949.DVDRip"
FILES = {
    f"{MOVIE}/man.avi": b"video",
    f"{MOVIE}/subs.fr.srt": b"text",
    "Reçus/Reçu.pdf": b"the same",
    "Reçus/Reçu (1).pdf": b"the same",
    "photo.heic": base64.b64decode(HEIC),
}


def main(command):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as top:
        check(command, Path(top) / "files", Path(top) / "config")
    print("OK")


def check(command, files, config):
    config.mkdir()
    for name, data in FILES.items():
        (files / name).parent.mkdir(parents=True, exist_ok=True)
        (files / name).write_bytes(data)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    stop = start(command, files, config, port)
    try:
        use(files, f"http://127.0.0.1:{port}", command[0] == "docker")
    finally:
        stop()


def start(command, files, config, port):
    if command[0] == "docker":
        user = f"{os.getuid()}:{os.getgid()}"
        rights = "--cap-drop ALL --read-only --tmpfs /tmp --security-opt no-new-privileges:true".split()
        mounts = ["-v", f"{config}:/config", "-v", f"{files}:/data/files"]
        run = ["docker", "run", "-d", "--rm", "-p", f"127.0.0.1:{port}:8765", "--user", user, *rights, *mounts]
        box = subprocess.run([*run, command[1]], check=True, capture_output=True, text=True).stdout.strip()

        def stop():
            print(subprocess.run(["docker", "logs", box], capture_output=True, text=True).stderr)
            subprocess.run(["docker", "stop", "-t", "5", box], capture_output=True)

        return stop
    p = subprocess.Popen(
        [*command, str(files), "--port", str(port), "--no-browser"],
        env={**os.environ, "CONFIG_DIR": str(config)},
        stdin=subprocess.DEVNULL,
    )

    def stop():
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
        p.terminate()
        p.wait(20)

    return stop


def use(files, url, in_docker):
    def call(method, path, body=None):
        r = urllib.request.Request(
            url + path, body and json.dumps(body).encode(), {"content-type": "application/json"}, method=method
        )
        with urllib.request.urlopen(r, timeout=60) as a:
            data = a.read()
            answer = json.loads(data) if "json" in a.headers["content-type"] else data
        while isinstance(answer, dict) and answer.get("pending"):
            answer = call("GET", f"/api/planned/{answer['pending']}")
        return answer

    def job(path, body=None):
        call("POST", path, body or {"a": 1})
        while (j := call("GET", "/api/status")["job"])["running"]:
            time.sleep(0.1)
        assert not j["error"], j["error"]

    def names():
        return {p.relative_to(files).as_posix() for p in files.rglob("*") if p.is_file()}

    for _ in range(240):
        try:
            call("GET", "/healthz")
            break
        except OSError:
            time.sleep(0.5)
    version = re.search(r'"(.+)"', (HERE / "app/version.py").read_text())[1]
    assert call("GET", "/api/status")["version"] == version
    assert b"<title>" in call("GET", "/") and b"import" in call("GET", "/static/js/app.js")
    with urllib.request.urlopen(url + "/static/js/app.js", timeout=60) as page:
        assert page.headers["cache-control"] == "no-cache" and page.headers["etag"], "an update needs new pages"
    before = names()
    job("/api/scan")
    job("/api/dupes/find")
    copies = call("POST", "/api/plans/dupes-auto", {"keep": []})["plan_id"]
    job(f"/api/plans/{copies}/apply")
    assert "Reçus/Reçu.pdf" in names() and "Reçus/Reçu (1).pdf" not in names(), ascii(names())
    call("POST", "/api/media/read", {"scopes": ["files/Movies"], "kind": "movie"})
    movie = call("POST", "/api/media/plan", {"a": 1})["plan_id"]
    job(f"/api/plans/{movie}/apply")
    title = "The Third Man (1949)"
    assert {f"Movies/{title}/{title}.avi", f"Movies/{title}/{title}.fr.srt"} <= names(), ascii(names())
    if in_docker:
        assert call("GET", "/api/similar?kind=video")["ready"], "FFmpeg is missing"
    call("PUT", "/api/settings", {"preview": "1"})
    assert call("GET", "/api/thumb?path=files/photo.heic").startswith(b"\xff\xd8"), "HEIC photos can't be read"
    for plan in (movie, copies):
        job(f"/api/plans/{plan}/undo")
    assert names() == before, ascii(names() ^ before)


if __name__ == "__main__":
    main(sys.argv[1:])
