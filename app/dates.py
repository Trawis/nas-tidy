import json
import re
import time

import storage
from core import day, pillow, split_name
from names import find_date, find_month, nfc, same_key, valid_date
from storage.local import abspath

EXIF_EXT = {"jpg", "jpeg", "tif", "tiff", "png", "webp", "heic", "heif", "dng"}
VIDEO_EXT = {"mp4", "mov", "m4v", "3gp", "avi"}


def exif_of(im):
    from PIL import Image

    return im.getexif() if im.width * im.height < 25_000_000 else Image.Image.getexif(im)


def _exif(path):
    with pillow().open(path) as im:
        ex = exif_of(im)
        try:
            own = ex.get_ifd(0x8769)
        except Exception:
            own = {}
        for v in (own.get(36867), own.get(36868), ex.get(306)):
            m = re.match(r"(\d{4})[:\-](\d{2})[:\-](\d{2})", str(v or ""))
            if m and (d := valid_date(*m.groups())):
                return d
    return None


_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_1904 = 2082844800


def _video(path):
    with open(path, "rb") as f:
        head = f.read(12)
        if head[:4] == b"RIFF":
            m = re.search(rb"IDIT....([ -~]{10,40})", f.read(1 << 16), re.S)
            text = m[1].decode() if m else ""
            if m := re.match(r"\w{3} (\w{3}) +(\d{1,2}) [\d:]+ (\d{4})", text):
                return valid_date(m[3], _MONTHS.index(m[1].lower()) + 1, m[2])
            m = re.match(r"(\d{4})[/:-](\d\d)[/:-](\d\d)", text)
            return valid_date(*m.groups()) if m else None
        pos, moov = 0, b""
        while not moov:
            f.seek(pos)
            box = f.read(16)
            size, kind = int.from_bytes(box[:4], "big"), box[4:8]
            if size == 1:
                size = int.from_bytes(box[8:16], "big")
            if size < 8 or not re.fullmatch(rb"[ -~\xa9]{4}", kind):
                return None
            if kind == b"moov":
                f.seek(pos)
                moov = f.read(min(size, 8 << 20))
            pos += size
    if b"com.apple.quicktime.creationdate" in moov and (m := re.search(rb"(\d{4})-(\d\d)-(\d\d)T\d\d:\d\d:\d\d", moov)):
        return valid_date(*(x.decode() for x in m.groups()))
    i = moov.find(b"mvhd")
    if i < 0:
        return None
    t = int.from_bytes(moov[i + 8 : i + (16 if moov[i + 4] == 1 else 12)], "big")
    t -= _1904 if t >= _1904 else 0
    return day(t) if 788918400 < t < time.time() + 86400 else None


_NUMBER = re.compile(r"\((\d+)\)$")
_EDITED = re.compile(
    r"-(?:edited|effects|smile|mix|edytowane|bearbeitet|bewerkt|編集済み|modificato|modifié|ha editado|editat)$", re.I
)
_MAYBE_EDITED = re.compile(r"-[^\W\d_]{2,}(?: [^\W\d_]+)?$")
_MOST = 46


def _split_number(s):
    m = _NUMBER.search(s)
    return (s[: m.start()], m[1]) if m else (s, "")


def takeout(rows):
    named, cut, stems = {}, {}, {}
    for r in rows:
        if r["ext"] == "json":
            name, number = _split_number(nfc(r["name"])[:-5])
            front, dot, end = name.rpartition(".")
            if end and "supplemental-metadata".startswith(end.lower()):
                name = front
            named.setdefault((r["dir"], same_key(name), number), r["path"])
            cut.setdefault((r["dir"], same_key(name)), []).append((r["path"], number))
            stems.setdefault((r["dir"], same_key(split_name(name)[0]), number), r["path"])
    exact, others, there = {}, {}, {(r["dir"], same_key(r["name"])) for r in rows}
    for r in rows if named else ():
        if r["kind"] not in ("image", "video"):
            continue
        stem, ext = split_name(nfc(r["name"]))
        base, number = _split_number(stem)
        whole = lambda s: f"{s}.{ext}" if ext else s
        j = named.get((r["dir"], same_key(whole(stem)), "")) or named.get((r["dir"], same_key(whole(base)), number))
        if not j and len(whole(base)) > _MOST:
            same = sorted(cut.get((r["dir"], same_key(whole(base)[:_MOST])), []), key=lambda x: x[1] != number)
            told = {x: _takeout(x).get("title") for x, _ in same}
            j = next((x for x, _ in same if same_key(str(told[x])) == same_key(whole(base))), None) or (
                same[0][0] if len(same) == 1 and same[0][1] == number and not told[same[0][0]] else None
            )
        if j:
            exact[r["path"]] = j
            continue
        own = _EDITED.sub("", base)
        if own == base and (r["dir"], same_key(whole(_MAYBE_EDITED.sub("", base)))) in there:
            own = _MAYBE_EDITED.sub("", base)
        others[r["path"]] = (
            stems.get((r["dir"], same_key(stem), ""))
            or stems.get((r["dir"], same_key(base), number))
            or (
                own != base
                and (
                    named.get((r["dir"], same_key(whole(own)), number))
                    or named.get((r["dir"], same_key(whole(own)), ""))
                )
            )
        )
    return {**exact, **{p: j for p, j in others.items() if j}}


def _takeout(path):
    if storage.of(path) is not storage.LOCAL:
        return {}
    try:
        with open(abspath(path), "rb") as f:
            d = json.loads(f.read(1 << 20))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def takeout_date(path):
    try:
        t = int(_takeout(path)["photoTakenTime"]["timestamp"])
        return day(t) if t and t < time.time() + 86400 else None
    except (ValueError, KeyError, TypeError):
        return None


def file_date(con, row, side=None):
    d, changed = row["taken"], day(row["mtime"])
    if not d or (side and d in ("-", changed)):
        d = find_date(row["name"])
        if not d and storage.of(row["path"]) is storage.LOCAL:
            try:
                d = (
                    _exif(abspath(row["path"]))
                    if row["ext"] in EXIF_EXT
                    else _video(abspath(row["path"]))
                    if row["ext"] in VIDEO_EXT
                    else None
                )
            except Exception:
                d = None
            d = d or (takeout_date(side) if side else None)
        con.execute("UPDATE files SET taken=? WHERE path=?", (d or "-", row["path"]))
        con.commit()
    d = None if d == "-" else d
    if d in (None, changed) and not find_date(row["name"]):
        d = find_month(row["name"]) or d
    return d or changed, bool(d)
