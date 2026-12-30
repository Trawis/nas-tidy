import io
import struct
import time

import content
import core
import plans
import queries
import similar
from conftest import scan, write
from PIL import Image, ImageDraw, ImageEnhance


def files():
    con = core.db()
    try:
        return sorted(r["path"] for r in con.execute("SELECT path FROM files"))
    finally:
        con.close()


def photo(seed):
    im = Image.effect_mandelbrot((1200, 800), (-2 + seed / 3, -1.2, 0.8 + seed / 5, 1.1 - seed / 4), 60).convert("RGB")
    ImageDraw.Draw(im).ellipse((100 + 150 * seed, 80, 500 + 90 * seed, 420), fill=(200, 60 * seed % 255, 90))
    return im


def jpg(im, quality=92, **more):
    out = io.BytesIO()
    im.save(out, "JPEG", quality=quality, **more)
    return out.getvalue()


def test_the_same_photo_in_other_sizes(tree):
    a, b = photo(1), photo(3)
    turned = Image.Exif()
    turned[274] = 6
    write("photo/a.jpg", jpg(a))
    write("photo/sub/a copy.jpg", jpg(a))
    write("photo/WhatsApp/IMG-20210701-WA0001.jpg", jpg(a.resize((600, 400)), 60))
    write("photo/a bright.png", jpg(ImageEnhance.Brightness(a).enhance(1.2)))
    write("photo/a upright.jpg", jpg(a.rotate(90, expand=True), exif=turned))
    write("photo/b.jpg", jpg(b))
    write("photo/b small.jpg", jpg(b.resize((300, 200))))
    write("photo/sky.jpg", jpg(Image.new("RGB", (800, 600), "blue")))
    write("photo/snow.jpg", jpg(Image.new("RGB", (900, 600), "white")))
    write("photo/broken.jpg", jpg(a)[:300])
    scan()
    similar.find(dict(core.JOB))
    got = [[f["path"].removeprefix("photo/") for f in g] for g in similar.groups()["groups"]]
    assert {frozenset(g) for g in got} == {
        frozenset(x)
        for x in (
            ("a.jpg", "a bright.png", "a upright.jpg", "WhatsApp/IMG-20210701-WA0001.jpg"),
            ("b.jpg", "b small.jpg"),
        )
    }
    assert ["b.jpg", "b small.jpg"] in got and got[0][-1] == "WhatsApp/IMG-20210701-WA0001.jpg"
    pid = plans.plan_quarantine(["photo/b small.jpg"], "x")["plan_id"]
    plans.apply_plan(dict(core.JOB), pid)
    assert similar.groups()["total"] == 1
    plans.undo_plan(dict(core.JOB), pid)
    assert "photo/b small.jpg" in files() and queries.status()["last_scan"] and similar.groups()["total"] == 2


def test_bills_and_letters_are_not_similar_photos(tree):
    for i, month in enumerate(("January", "February", "March", "April")):
        im = Image.new("RGB", (1240, 1754), (244, 244, 240))
        d = ImageDraw.Draw(im)
        d.rectangle((80, 80, 1160, 240), fill=(200, 30, 30))
        d.text((110, 130), f"Invoice for {month}", font_size=44, fill="white")
        for k in range(5):
            d.text((100, 500 + k * 60), f"stavka {k}      {(i + 3) * (k + 7) * 13},90", font_size=30, fill="black")
        write(f"photo/bill{i}.jpg", jpg(im, 80))
    scan()
    similar.find(dict(core.JOB))


def mp3(**tags):
    frames = b""
    for name, v in tags.items():
        body = b"\x00" + v if isinstance(v, bytes) else b"\x01" + v.encode("utf-16")
        frames += name.encode() + struct.pack(">IH", len(body), 0) + body
    n = len(frames)
    size = bytes([(n >> 21) & 127, (n >> 14) & 127, (n >> 7) & 127, n & 127])
    return b"ID3\x03\x00\x00" + size + frames + b"\xff\xfb\x90\x00" + b"\0" * 414


def test_wrong_endings(tree):
    png = io.BytesIO()
    Image.new("RGB", (9, 9)).save(png, "PNG")
    write("v/In/picture.jpg", png.getvalue())
    write("v/In/IMG_0001.JPG", b"\0\0\0\x18ftypheic\0\0\0\0")
    write("v/In/song.mp3", b"\0\0\0\x18ftypM4A \0\0\0\0")
    write("v/In/film.avi", b"\x1aE\xdf\xa3" + b"\0" * 30)
    write("v/In/invoice", b"%PDF-1.4 ...")
    write("v/In/right.jpeg", jpg(photo(1)))
    write("v/In/clip.mov", b"\0\0\0\x18ftypmp42\0\0\0\0")
    write("v/In/letter.docx", b"PK\3\4" + b"\0" * 30)
    write("v/In/data.dat", png.getvalue())
    scan()
    before = files()
    pid = plans.plan_rename("v/In", "{name}", clean=False, endings=True)["plan_id"]
    plans.apply_plan(dict(core.JOB), pid)
    assert files() == sorted(
        f"v/In/{n}"
        for n in (
            "picture.png",
            "IMG_0001.heic",
            "film.mkv",
            "song.m4a",
            "invoice.pdf",
            "right.jpeg",
            "clip.mov",
            "letter.docx",
            "data.dat",
        )
    )
    plans.undo_plan(dict(core.JOB), pid)
    assert files() == before


def test_an_endless_artist_is_read_at_once(tree):
    text = b"\3" + b"A" + b" " * 300_000 + b"x"
    frame = b"TPE1" + b"".join(bytes([len(text) >> n & 127]) for n in (21, 14, 7, 0)) + b"\0\0" + text
    write("m/a.mp3", b"ID3\4\0\0" + b"".join(bytes([len(frame) >> n & 127]) for n in (21, 14, 7, 0)) + frame)
    begin = time.monotonic()
    assert content.tags("m/a.mp3")["artist"] == "A" and time.monotonic() - begin < 2
