import re
import threading
import time

import core
import web
from version import VERSION

NEWEST = "https://api.github.com/repos/Trawis/nas-tidy/releases/latest"
_found = {"asked": None, "newest": ""}


def on():
    return core.get_setting("updates") != "0"


def _number(version):
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", version)
    return tuple(map(int, m.groups())) if m else ()


def _ask():
    try:
        answer = web.get_json(NEWEST, timeout=10)
    except OSError:
        return
    tag = str(answer.get("tag_name")) if isinstance(answer, dict) else ""
    _found["newest"] = tag.removeprefix("v") if _number(tag) else ""


def newer():
    if not on():
        return ""
    now = time.monotonic()
    if _found["asked"] is None or now - _found["asked"] > 24 * 3600:
        _found["asked"] = now
        threading.Thread(target=_ask, daemon=True).start()
    return _found["newest"] if _number(_found["newest"]) > _number(VERSION) else ""
