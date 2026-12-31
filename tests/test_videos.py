import contextlib
import hashlib
import http.server
import io
import os
import platform
import shutil
import subprocess
import sys
import threading

import core
import ffmpeg
import pytest
import similar
import videos
from conftest import D, scan, tree, write  # noqa: F401

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs FFmpeg")


def make(rel, source, *options, size="640x360"):
    path = os.path.join(D, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    source = ["-f", "lavfi", "-i", f"{source}=s={size}:r=10"] if "/" not in source else ["-i", os.path.join(D, source)]
    subprocess.run(["ffmpeg", "-v", "error", *source, "-t", "8", *options, path], check=True)


def found():
    videos.find(dict(core.JOB))
    d = similar.groups(20, 0, "similar_videos", ("video_rules", videos.RULES))
    return [[f["path"] for f in g] for g in d["groups"]]


@needs_ffmpeg
def test_the_same_video_in_other_formats(tree):
    make("v/a.mp4", "testsrc2")
    make("v/a small.avi", "v/a.mp4", "-s", "320x180", "-c:v", "mpeg4")
    make("v/other.mp4", "mandelbrot")
    make("v/black.mp4", "color")
    make("v/black 2.mp4", "color", "-crf", "40")
    shutil.copy(os.path.join(D, "v/a.mp4"), os.path.join(D, "v/a copy.mp4"))
    write("v/broken.mp4", open(os.path.join(D, "v/other.mp4"), "rb").read()[:3000])
    write("v/empty.mp4", b"no video")
    scan()
    assert found() in ([["v/a.mp4", "v/a small.avi"]], [["v/a copy.mp4", "v/a small.avi"]])


@needs_ffmpeg
def test_a_stopped_search_goes_on(tree, monkeypatch):
    make("v/a.mp4", "testsrc2")
    make("v/b.avi", "v/a.mp4", "-c:v", "mpeg4")
    scan()
    job, seen, real = dict(core.JOB), [], videos.look

    def once(*args):
        job["cancel"] = True
        seen.append(args)
        return real(*args)

    monkeypatch.setattr(videos, "look", once)
    videos.find(job)
    assert len(seen) == 1
    assert found() == [["v/a.mp4", "v/b.avi"]] and len(seen) == 2


@needs_ffmpeg
def test_a_video_never_opens_an_address(tree):
    asked = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_port}/x.ts"
    path = write("v/list.mp4", f"#EXTM3U\n#EXT-X-TARGETDURATION:9\n#EXTINF:9,\n{address}\n#EXT-X-ENDLIST\n".encode())
    assert videos.measure(os.path.join(D, path)) == "!"
    assert videos.look(os.path.join(D, path), "? 1x1 9") == "!"
    server.shutdown()
    assert not asked


@pytest.mark.skipif(sys.platform == "win32", reason="needs sh")
def test_only_the_right_ffmpeg_is_installed(tree, tmp_path, monkeypatch):
    good, asked = b"#!/bin/sh\nexit 0\n", []
    here = (sys.platform, platform.machine().lower())
    monkeypatch.setattr(ffmpeg, "HOME", tmp_path / "ffmpeg")
    monkeypatch.setattr(ffmpeg, "FILES", {here: ("test", len(good), hashlib.sha256(good).hexdigest())})

    def install(data):
        monkeypatch.setattr(
            ffmpeg.web, "stream", lambda url: asked.append(url) or contextlib.nullcontext(io.BytesIO(data))
        )
        ffmpeg.install(dict(core.JOB))

    for bad in (b"#!/bin/sh\nexit 1\n", good[:9], good + good, b""):
        with pytest.raises(RuntimeError):
            install(bad)
        assert not list(ffmpeg.HOME.iterdir())
    install(good)
    name = f"ffmpeg-{ffmpeg.VERSION}-test"
    assert ffmpeg.path() == str(ffmpeg.HOME / name) and [f.name for f in ffmpeg.HOME.iterdir()] == [name]
    assert asked[-1].endswith(f"/download/ffmpeg-{ffmpeg.VERSION}/{name}")
