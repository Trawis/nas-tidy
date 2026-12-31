import hashlib
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

import core
import updater
import web
from i18n import tr
from storage.cloud import _NO_WINDOW

VERSION = "9.1"
FILES = {
    ("linux", "x86_64"): ("linux-x64", 24398432, "7ea19000e70235a3899abe3e26b6df1a40380472c635a4e2aff20fc608937dda"),
    ("linux", "aarch64"): ("linux-arm64", 18488408, "da68374589ecbf748973af2ef65f88706e0bc40484146868fb0ef3f294f4a9df"),
    ("win32", "amd64"): (
        "windows-x64.exe",
        23402496,
        "4825adb410a578447959e2a626b7567db8727bca6571fda0a6f317f1fe35b366",
    ),
    ("darwin", "arm64"): ("macos-arm64", 16353208, "ebd8a13056d46f1d313578ea82179f87a033f28df4bae4e34d4c16077c1bcc15"),
}
HOME = Path(core.CONFIG) / "ffmpeg"


def _ours():
    end, size, digest = FILES.get((sys.platform, platform.machine().lower()), ("", 0, ""))
    return (f"ffmpeg-{VERSION}-{end}", size, digest) if end else ("", 0, "")


def path():
    name = _ours()[0]
    return str(HOME / name) if name and (HOME / name).is_file() else shutil.which("ffmpeg")


def size():
    return _ours()[1]


def run(*args):
    return subprocess.run(
        [path(), "-hide_banner", *args],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=120,
        env=updater.environment(),
        **_NO_WINDOW,
    )


def install(job):
    name, size, digest = _ours()
    if not name:
        raise RuntimeError(tr("duplicates.needs_ffmpeg"))
    HOME.mkdir(mode=0o700, exist_ok=True)
    updater.room(HOME, 2 * size)
    part, sha = HOME / f"{name}.part", hashlib.sha256()
    job.update({"done": 0, "total": size, "cancellable": True, "message": tr("ffmpeg.downloading")})
    try:
        with web.stream(f"{updater.RELEASES}/download/ffmpeg-{VERSION}/{name}") as r, open(part, "wb") as f:
            while job["done"] <= size and (some := r.read(1 << 18)):
                f.write(some)
                sha.update(some)
                job["done"] += len(some)
                if job["cancel"]:
                    job["message"] = tr("ffmpeg.stopped")
                    return
        if sha.hexdigest() != digest:
            raise RuntimeError(tr("ffmpeg.damaged"))
        os.chmod(part, 0o755)
        os.replace(part, HOME / name)
    finally:
        part.unlink(missing_ok=True)
    try:
        works = run("-version").returncode == 0
    except OSError:
        works = False
    if not works:
        (HOME / name).unlink()
        raise RuntimeError(tr("ffmpeg.cant_run"))
    for old in HOME.glob("ffmpeg-*"):
        if old.name != name:
            old.unlink()
    job["message"] = tr("ffmpeg.installed")
