import io
import os

import core
import preview
import pytest
from conftest import D, write
from PIL import Image


@pytest.fixture()
def on(tree):
    core.set_setting("preview", "1")
    return tree


def photo(kind):
    out = io.BytesIO()
    im = Image.new("RGB", (40, 20))
    exif = im.getexif()
    exif[274] = 6
    im.save(out, kind, exif=exif)
    return out.getvalue()


def refused(path):
    for ask in (preview.about, lambda p: preview.send(p, True)):
        with pytest.raises((ValueError, OSError)):
            ask(path)
    return True


def test_nothing_opens_until_it_is_turned_on(tree):
    write("photo/a.txt")
    assert refused("photo/a.txt")
    core.set_setting("preview", "1")
    assert preview.about("photo/a.txt")["text"] == "x"


def test_only_files_of_the_shared_folders_open(on):
    write("photo/a.txt")
    write("photo/Private/diary.txt")
    write("photo/@eaDir/a.txt")
    write("photo/_to_delete/old.txt")
    write("photo/PRIVATE/diary.txt")
    core.set_setting("exclude", "photo/Private")
    secret = os.path.join(core.CONFIG, "login.json")
    with open(secret, "w") as f:
        f.write("{}")
    os.symlink("/etc/hostname", os.path.join(D, "photo/out.txt"))
    os.symlink(os.path.join(D, "photo/Private"), os.path.join(D, "photo/in"))
    os.link(secret, os.path.join(D, "photo/login.txt"))
    for path in (
        "photo/../../etc/hostname",
        "../etc/hostname",
        "/etc/hostname",
        "photo/out.txt",
        "photo/in/diary.txt",
        "photo/Private/diary.txt",
        "photo/PRIVATE/diary.txt",
        "photo/@eaDir/a.txt",
        "photo/login.txt",
        "photo",
        "",
        "photo/gone.txt",
    ):
        assert refused(path), path
    os.remove(secret)
    assert preview.about("photo/_to_delete/old.txt")["type"] == "text"


def test_nothing_runs_in_the_browser(on):
    for name in ("page.html", "page.svg", "page.xhtml", "page.xml", "page.js", "page.exe", "page"):
        write(f"photo/{name}", b"<script>alert(1)</script>")
        r = preview.send(f"photo/{name}", False)
        assert (
            r.media_type == "text/plain"
            or r.headers["content-disposition"].startswith("attachment")
            and r.media_type == "application/octet-stream"
        ), name
        assert preview.send(f"photo/{name}", True).headers["content-disposition"].startswith("attachment")
    write("photo/fake.jpg", b"<script>alert(1)</script>")
    r = preview.send("photo/fake.jpg", False)
    assert r.media_type == "image/jpeg" and "default-src 'none'" in r.headers["content-security-policy"]
