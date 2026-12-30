import io
import os
import threading
import urllib.parse

import core
import storage
from extract import TEXT_EXT, ZIP_DOCS, decode_text, extract
from i18n import tr
from names import same_key
from similar import fits, need
from starlette.responses import FileResponse, Response
from storage import paths
from storage.local import abspath, relpath
from storage.paths import clean_rel, is_quarantine, skip_dir

SHOWN = {
    "image": {
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "jfif": "image/jpeg",
        "png": "image/png",
        "gif": "image/gif",
        "webp": "image/webp",
        "avif": "image/avif",
        "bmp": "image/bmp",
        "ico": "image/x-icon",
    },
    "pdf": {"pdf": "application/pdf"},
    "video": {"mp4": "video/mp4", "m4v": "video/mp4", "mov": "video/mp4", "webm": "video/webm", "mkv": "video/webm"},
    "audio": {
        "mp3": "audio/mpeg",
        "m4a": "audio/mp4",
        "aac": "audio/aac",
        "flac": "audio/flac",
        "wav": "audio/wav",
        "ogg": "audio/ogg",
        "opus": "audio/ogg",
    },
}
TYPES = {ext: (kind, mime) for kind, exts in SHOWN.items() for ext, mime in exts.items()}
CONVERTED = {"heic", "heif", "tif", "tiff"}
TEXT = (TEXT_EXT | {"nfo", "conf", "cfg", "sub"} | {e for e, k in core.EXT_KIND.items() if k == "code"}) - {"rtf"}
MAX_TEXT = 200_000
MAX_PHOTO = 400 << 20
_converting = threading.Lock()


def on():
    return core.get_setting("preview") == "1"


def _find(path):
    if not on():
        raise ValueError(tr("preview.previews_turned_off_settings"))
    if storage.of(path) is not storage.LOCAL:
        raise ValueError(tr("preview.files_cloud_no_preview"))
    p = abspath(path)
    left_out = [same_key(x) for x in core.excludes()]
    for rel in (clean_rel(path), relpath(p)):
        if any((same_key(rel) + "/").startswith(x + "/") for x in left_out) or any(
            skip_dir(d) and not is_quarantine(d) for d in rel.split("/")[:-1]
        ):
            raise ValueError(tr("preview.file_folder_nas_tidy"))
    if not os.path.isfile(p):
        raise ValueError(tr("preview.file_isnt_any_more"))
    if _own(p):
        raise ValueError(tr("preview.file_belongs_nas_tidy"))
    return p


def _own(p):
    if any(p == o or p.startswith(o + os.sep) for o in paths.OWN):
        return True
    st = os.stat(p)
    for e in os.scandir(core.CONFIG):
        try:
            if os.path.samestat(st, os.stat(e.path)):
                return True
        except FileNotFoundError:
            pass
    return False


def about(path):
    p, ext = _find(path), core.split_rel(path)[2]
    st = os.stat(p)
    out = {"type": "image" if ext in CONVERTED else TYPES.get(ext, ("",))[0], "size": st.st_size, "mtime": st.st_mtime}
    if not st.st_size:
        out |= {"type": "", "why": tr("preview.file_empty")}
    elif ext in TEXT:
        if (text := _text(p)) is not None:
            out |= {"type": "text", "text": text, "cut": st.st_size > MAX_TEXT}
    elif ext in ZIP_DOCS:
        how, text = extract(path, ext, st.st_size, MAX_TEXT)
        if text:
            out |= {
                "type": "text",
                "text": text,
                "cut": len(text) >= MAX_TEXT,
                "only_text": "words" if ext in ("xlsx", "ods") else "text",
            }
        else:
            out["why"] = tr("preview.document_no_text_damaged")
    return out


def _text(p):
    with open(p, "rb") as f:
        raw = f.read(MAX_TEXT)
    return decode_text(raw) if b"\0" not in raw or raw[:2] in (b"\xff\xfe", b"\xfe\xff") else None


def send(path, download):
    p, ext = _find(path), core.split_rel(path)[2]
    kind, mime = TYPES.get(ext, ("", ""))
    text = _text(p) if ext in TEXT and not download else None
    if text is None and (download or not (kind or ext in CONVERTED)):
        return FileResponse(p, media_type="application/octet-stream", filename=os.path.basename(path))
    headers = {
        "Content-Security-Policy": "default-src 'none'; img-src 'self'; media-src 'self'; style-src 'unsafe-inline'; "
        "object-src 'self'; frame-ancestors 'self'",
        "X-Frame-Options": "SAMEORIGIN",
        "Content-Disposition": "inline; filename*=UTF-8''" + urllib.parse.quote(os.path.basename(path)),
    }
    if text is not None:
        return Response(text, media_type="text/plain", headers=headers)
    if ext in CONVERTED:
        return Response(_jpeg(p), media_type="image/jpeg", headers=headers)
    return FileResponse(p, media_type=mime, headers=headers)


def thumb(path):
    p = _find(path)
    if core.kind_of("", core.split_rel(path)[2]) != "image":
        raise ValueError(tr("preview.no_photo"))
    return Response(_jpeg(p, 320), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


def _jpeg(p, most=2400):
    from PIL import ImageOps

    out = io.BytesIO()
    try:
        with _converting, core.pillow().open(p) as im:
            if im.width * im.height * len(im.getbands()) * (4 if im.mode in "IF" else 1) > MAX_PHOTO or not fits(
                need(im)
            ):
                raise ValueError
            im.thumbnail((most, most))
            ImageOps.exif_transpose(im).convert("RGB").save(out, "JPEG", quality=85)
    except Exception:
        raise ValueError(tr("preview.photo_damaged_too_large")) from None
    return out.getvalue()
