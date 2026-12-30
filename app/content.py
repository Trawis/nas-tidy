import re
from collections import Counter, defaultdict

import storage
from i18n import tr
from names import RESERVED, match_key, nfc, visible
from storage.local import abspath
from storage.paths import skip_dir


def _code_page(texts, path):
    text = "\n".join(t for t in texts if all(ord(c) < 256 for c in t))
    try:
        if text.encode("latin-1").decode("utf-8") != text:
            return "utf-8"
    except UnicodeError:
        pass
    if re.search(r"[\xc0-\xff\x80\x81\x83\x8a\x8c-\x90\x9a\x9c-\x9f\xa3\xbc-\xbe]{4}", text):
        return "cp1251"
    if re.search(
        r"[A-Za-z][\x80-\x9f]|[\x80-\x9f][A-Za-z]|[a-z][³¹][a-z]|[aeiou]è[aeiou]|\bÈ[aeiou]|\bÐ[aeiou]|[aeiou]æ(?:[aeiou]|\b)|\bÆ[iu]",
        text,
    ):
        return "cp1250"
    named = set(match_key(re.sub(r"[-.,/\\]", " ", path)).split())
    for word in re.findall(r"[^\W\d_]{3,}", text):
        try:
            if (
                not word.isascii()
                and match_key(word) not in named
                and match_key(word.encode("latin-1").decode("cp1250")) in named
            ):
                return "cp1250"
        except UnicodeError:
            pass
    return None


def _repair(s, page):
    try:
        return s.encode("latin-1").decode(page) if page else s
    except UnicodeError:
        return s


def _part(s):
    s = re.sub(r"\s+", " ", re.sub(r"[/\\]", "-", visible(nfc(s)))).strip(" .")[:120].strip(" .")
    return s + "_" if s.casefold() in RESERVED or skip_dir(s) else s


def tags(path):
    from tinytag import TinyTag

    try:
        t = TinyTag.get(abspath(path), duration=False)
    except Exception:
        return {}
    raw = {k: str(getattr(t, k) or "")[:500].strip(" \t\r\n\0") for k in ("artist", "albumartist", "album")}
    page = _code_page(raw.values(), path)
    return {
        k: v
        for k in raw
        if (v := _part(_WITH.sub("", _repair(raw[k], page)) if k == "artist" else _repair(raw[k], page)))
    }


_WITH = re.compile(r"\s+[(\[]?(?:feat|ft|featuring)\b.*$", re.I)
_DISC = re.compile(r"/(?:cd|disc|disk)[ ._-]?\d$", re.I)


def _same_name(s):
    return match_key(s) if " " in s or len(s) > 7 else s.casefold()


def music(rows, job):
    found, albums, spelling = {}, defaultdict(list), defaultdict(Counter)
    songs = [r for r in rows if r["kind"] == "audio" and storage.of(r["path"]) is storage.LOCAL]
    for i, r in enumerate(songs):
        if i % 50 == 0:
            job["message"] = tr("scan.reading_tags_song", n=i + 1, total=len(songs))
            if job["cancel"]:
                raise RuntimeError(tr("common.stopped"))
        t = tags(r["path"])
        if t.get("artist") or t.get("albumartist"):
            found[r["path"]] = t
            albums[_DISC.sub("", r["dir"]), match_key(t.get("album", ""))].append(t)
    for (_, album), group in albums.items():
        if not album:
            continue
        most, n = Counter(match_key(t.get("artist", "")) for t in group).most_common(1)[0]
        name = next((t["artist"] for t in group if match_key(t.get("artist", "")) == most and t.get("artist")), "")
        whole = next(
            (t["albumartist"] for t in group if t.get("albumartist")),
            name if n == len(group) or n > 1 and n * 4 >= len(group) else "Various Artists",
        )
        for t in group:
            t["albumartist"] = t.get("albumartist") or whole
    for t in found.values():
        for k in ("albumartist", "album"):
            if v := t.get(k) or (t["artist"] if k == "albumartist" else ""):
                t[k] = v
                spelling[_same_name(v)][v] += 1
    best = {
        k: max(c, key=lambda v: (not v.isascii(), not v.isupper() and not v.islower(), c[v]))
        for k, c in spelling.items()
    }
    return {
        p: (best[_same_name(t["albumartist"])], best.get(_same_name(t.get("album", "")), "")) for p, t in found.items()
    }


def existing(folder, path, listings):
    for name in path.split("/"):
        there = listings.get(folder).values() if folder and storage.isdir(folder) else ()
        folder = storage.join(
            folder, name if name in there else next((d for d in there if _same_name(nfc(d)) == _same_name(name)), name)
        )
    return folder


_KINDS = (
    (rb"\xff\xd8\xff", "jpg jpeg jpe jfif mpo thm"),
    (rb"\x89PNG\r\n\x1a\n", "png"),
    (rb"GIF8[79]a", "gif"),
    (rb"RIFF....WEBP", "webp"),
    (rb"....ftyp(?:hei[cxs]|hevc|mif1|msf1)", "heic heif hif avif"),
    (rb"....ftypavi[fs]", "avif"),
    (rb"%PDF-", "pdf ai"),
    (rb"\x1aE\xdf\xa3", "mkv webm mka mks"),
    (rb"....ftypM4[AB]", "m4a m4b mp4 m4v mov aac 3gp"),
    (rb"....ftyp", "mp4 m4v mov m4a m4b 3gp 3g2 qt aac cr3 f4v heic heif hif avif"),
    (rb"RIFF....AVI ", "avi divx"),
    (rb"RIFF....WAVE", "wav"),
    (rb"fLaC", "flac"),
    (rb"Rar!\x1a\x07", "rar cbr"),
    (rb"7z\xbc\xaf\x27\x1c", "7z cb7"),
)
_KINDS = [(re.compile(start, re.S), ends.split()) for start, ends in _KINDS]
_KNOWN = {e for _, ends in _KINDS for e in ends} | {"bmp", "wmv", "mp3", "ogg", "mpg", "mpeg", "tif", "tiff"}


def right_ending(row):
    if row["ext"] and row["ext"] not in _KNOWN or not row["size"] or storage.of(row["path"]) is not storage.LOCAL:
        return None
    try:
        with open(abspath(row["path"]), "rb") as f:
            start = f.read(16)
    except OSError:
        return None
    ends = next((ends for pattern, ends in _KINDS if pattern.match(start)), None)
    return ends[0] if ends and row["ext"] not in ends else None
