import http.client
import http.server
import os
import re
import shutil
import socket
import subprocess
import threading
import time
import unicodedata

import core
import plans
import pytest
import queries
import storage
from conftest import scan, tree  # noqa: F401
from storage import cloud, paths

RCLONE = shutil.which("rclone")
pytestmark = pytest.mark.skipif(not RCLONE, reason="needs rclone")
NFC, NFD = "École", unicodedata.normalize("NFD", "École")
JOB = lambda: dict(core.JOB)


@pytest.fixture(params=["webdav", "s3"])
def box(request, tree, tmp_path, monkeypatch):
    kind, files = request.param, tmp_path / "files" / "bucket"
    files.mkdir(parents=True)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    (tmp_path / "rclone.conf").write_text(
        f"[test]\ntype = {kind}\n"
        + (
            f"provider = Rclone\nendpoint = http://127.0.0.1:{port}\naccess_key_id = keykeykey\nsecret_access_key = secretsecret\n"
            if kind == "s3"
            else f"url = http://127.0.0.1:{port}\nvendor = other\n"
        )
    )
    monkeypatch.setenv("RCLONE_CONFIG", str(tmp_path / "rclone.conf"))
    server = subprocess.Popen(
        [
            RCLONE,
            "serve",
            kind,
            str(tmp_path / "files"),
            "--addr",
            f"127.0.0.1:{port}",
            "--no-unicode-normalization",
            "--dir-cache-time",
            "1ms",
            *(["--auth-key", "keykeykey,secretsecret"] if kind == "s3" else []),
        ],
        stderr=subprocess.DEVNULL,
    )
    for _ in range(50):
        with socket.socket() as s:
            if not s.connect_ex(("127.0.0.1", port)):
                break
        time.sleep(0.1)
    monkeypatch.setattr(cloud, "rclone", cloud._Rclone())
    monkeypatch.setitem(storage.CLOUDS, "box", cloud.Cloud("box", "test:bucket"))
    monkeypatch.setitem(paths.CLOUDS, "box", "test:bucket")

    def fill(contents):
        for rel, text in contents.items():
            p = files / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, "utf-8")

    def state():
        return {p.relative_to(files).as_posix(): p.read_text("utf-8") for p in files.rglob("*") if p.is_file()}

    fill.state, fill.kind = state, kind
    yield fill
    for p in (cloud.rclone.proc, server):
        if p:
            p.kill()
            p.wait()


def status(pid):
    return queries.plan_detail(pid, 1, 0)["status"]


def test_scan_plan_apply_undo(box):
    box(
        {
            "Reçus/scan_reçu (1).pdf": "a",
            "Reçus/contract_of work.pdf": "bb",
            "Photos/IMG_1.jpg": "ccc",
            "Thumbs.db": "j",
        }
    )
    before = box.state()
    scan()
    assert [a["problem"] for a in storage.check_access()] == [None]
    assert queries.summary()["files"] == 4 and queries.folders("box")["loose_files"] == 1
    pid = plans.plan_rename("box/Reçus", "{name}")["plan_id"]
    plans.apply_plan(JOB(), pid)
    assert "Reçus/scan reçu.pdf" in box.state()
    second = plans.plan_organize("box", "", "document -> Papers/{parent}")["plan_id"]
    plans.apply_plan(JOB(), second)
    assert "Papers/Reçus/scan reçu.pdf" in box.state()
    trash = plans.plan_quarantine(["box/Thumbs.db"], "junk")["plan_id"]
    plans.apply_plan(JOB(), trash)
    assert [p for p in box.state() if p.startswith("_to_delete/")]
    scan()
    assert queries.summary()["files"] == 3
    for p in (trash, second, pid):
        plans.undo_plan(JOB(), p)
    assert box.state() == before


def test_look_alike_names_are_never_overwritten(box):
    box({f"A/{NFC}/f.txt": "from a PC", f"A/{NFD}/f.txt": "from a Mac", "A/x.txt": "low", "A/X.txt": "UP"})
    before = box.state()
    with pytest.raises(FileExistsError):
        storage.move(f"box/A/{NFD}/f.txt", f"box/A/{NFC}/f.txt", 1)
    with pytest.raises(FileExistsError):
        storage.move("box/A/x.txt", "box/A/X.txt", 1)
    with pytest.raises(FileNotFoundError):
        storage.move("box/A/none.txt", "box/A/new.txt", 1)
    assert box.state() == before
    scan()
    pid = plans.plan_organize("box/A", "", f"* -> {NFC}")["plan_id"]
    plans.apply_plan(JOB(), pid)
    assert sorted(box.state().values()) == sorted(before.values())
    plans.undo_plan(JOB(), pid)
    assert box.state() == before


def in_job(fn, *args):
    out = []

    def run():
        try:
            out.append(fn(*args))
        except Exception as e:
            out.append(e)

    t = threading.Thread(target=run, name="job")
    t.start()
    t.join(60)
    return out[0]


def test_server_that_moves_but_never_answers(box, monkeypatch):
    if box.kind != "webdav":
        pytest.skip("S3 copies")
    moves, real = [], int(storage_url().rpartition(":")[2])

    class Proxy(http.server.BaseHTTPRequestHandler):
        def do(self):
            c = http.client.HTTPConnection("127.0.0.1", real, timeout=10)
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            c.request(self.command, self.path, body, {k: v for k, v in self.headers.items() if k != "Accept-Encoding"})
            r = c.getresponse()
            data = r.read()
            if self.command == "MOVE":
                moves.append(self.path)
                return self.connection.close()
            self.send_response(r.status)
            for k in ("Content-Type", "Last-Modified"):
                if r.getheader(k):
                    self.send_header(k, r.getheader(k))
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_PROPFIND = do_MOVE = do_MKCOL = do_HEAD = do_GET = do_DELETE = do

        def log_message(self, *a):
            pass

    proxy = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Proxy)
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    storage_url(f"http://127.0.0.1:{proxy.server_port}")
    box({"in/a.pdf": "a"})
    assert in_job(storage.move, "box/in/a.pdf", "box/in/b.pdf", 1) is None
    assert box.state() == {"in/b.pdf": "a"} and len(moves) == 1
    proxy.shutdown()


def storage_url(new=None):
    path = os.environ["RCLONE_CONFIG"]
    with open(path) as f:
        text = f.read()
    old = re.search(r"(?m)^(?:url|endpoint) = (.*)", text)[1]
    if new:
        with open(path, "w") as f:
            f.write(text.replace(old, new))
    return old


def test_connection_lost_right_after_a_move(box, monkeypatch):
    box({f"in/{n}.txt": n for n in "abc"})
    scan()
    before, real, down = box.state(), cloud.rclone._post, []

    def post(command, args, timeout):
        if down:
            raise ConnectionRefusedError
        r = real(command, args, timeout)
        if command == "operations/movefile":
            down.append(1)
            raise ConnectionResetError
        return r

    monkeypatch.setattr(cloud, "WAITS", ())
    monkeypatch.setattr(cloud.rclone, "_post", post)
    pid = plans.plan_organize("box/in", "box", "* -> out")["plan_id"]
    assert isinstance(in_job(plans.apply_plan, JOB(), pid), storage.Unclear)
    in_job(plans.recover_interrupted)
    assert in_job(plans.undo_plan, JOB(), pid)
    down.clear()
    monkeypatch.setattr(cloud.rclone, "_post", real)
    storage.ask_again()
    in_job(plans.recover_interrupted)
    in_job(plans.undo_plan, JOB(), pid)
    assert box.state() == before
    con = core.db()
    assert con.execute("SELECT status FROM plans").fetchone()[0] == "undone"
    con.close()


def test_listing_that_fails_is_not_an_empty_folder(box, monkeypatch):
    box({"in/letter.pdf": "new", "out/Letter.pdf": "old"})
    scan()
    real = storage.CLOUDS["box"].names

    def names(rel):
        if rel == "box/out":
            raise OSError("no answer from the cloud")
        return real(rel)

    monkeypatch.setattr(storage.CLOUDS["box"], "names", names)
    try:
        plans.plan_organize("box/in", "box", "* -> out")
        planned = True
    except OSError:
        planned = False
    assert not planned


@pytest.mark.parametrize("text", [":local:/etc", "x,ssh=touch /tmp/x:", "gdrive", "gdrive:../..", ":sftp,ssh=id:"])
def test_only_names_from_rclones_settings(text):
    with pytest.raises(ValueError):
        paths.parse_clouds(text)
    assert paths.parse_clouds("gdrive:, onedrive:Pictures/2020") == {
        "gdrive": "gdrive:",
        "onedrive 2020": "onedrive:Pictures/2020",
    }


def test_a_file_with_the_name_of_a_folder_is_never_removed(box):
    box({"in/song.mp3": "a", "in/song2.mp3": "b", "Music": "a file without an ending"})
    before = box.state()
    scan()
    r = plans.plan_organize("box/in", "box", "audio -> Music")
    assert not r["plan_id"]
    if box.kind == "s3":
        return
    pid = plans.plan_organize("box/in", "box", "audio -> Songs")["plan_id"]
    folders = plans.plan_jd_create("box", "10-19 Life\n11 Me\n11.01 Papers")["plan_id"]
    box({"Songs": "new", "10-19 Life": "also new"})
    for p in (pid, folders):
        plans.apply_plan(JOB(), p)
        plans.undo_plan(JOB(), p) if status(p) == "applied" else None
    after = box.state()
    assert {**before, "Songs": "new", "10-19 Life": "also new"} == after
