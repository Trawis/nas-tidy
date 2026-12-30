import functools
import json
import os
import re
import sys

import platforms
from i18n import tr
from names import cloud_folder, same_key

CONFIG = os.environ.get("CONFIG_DIR", "/config")
DATA = os.path.realpath(os.environ.get("DATA_ROOT", "/data"))
STANDALONE = "NAS_TIDY_SHARES" in os.environ
SHARES = {k: os.path.realpath(v) for k, v in json.loads(os.environ.get("NAS_TIDY_SHARES") or "{}").items()}
CASELESS = sys.platform in ("win32", "darwin")
OWN = {os.path.realpath(CONFIG)}


def is_own(path):
    if path in OWN or STANDALONE:
        return path in OWN
    for p in (path, os.path.join(path, os.path.basename(CONFIG))):
        try:
            if os.path.samestat(os.lstat(p), _config()):
                return p == path or os.path.isfile(os.path.join(path, "docker-compose.yml"))
        except OSError:
            pass
    return False


@functools.cache
def _config():
    return os.stat(CONFIG)


if STANDALONE:
    OWN.add(
        os.path.realpath(sys.executable)
        if getattr(sys, "frozen", False)
        else os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
    )

QUARANTINES = ["_to_delete"]


def parse_clouds(text):
    out = {}
    for item in filter(None, (x.strip().strip("'\"") for x in re.split(r"[,\n]", text or ""))):
        name, remote = cloud_folder(item) or ("", "")
        if not name:
            raise ValueError(tr("storage.isnt_cloud_folder_use", name=item))
        if out.setdefault(name, remote) != remote:
            raise ValueError(
                tr(
                    "storage.would_both_called_use",
                    first=out[name],
                    second=remote,
                    name=name,
                )
            )
    return out


if STANDALONE:
    CLOUDS = json.loads(os.environ.get("NAS_TIDY_CLOUDS") or "{}")
else:
    try:
        CLOUDS = parse_clouds(os.environ.get("CLOUDS"))
    except ValueError as e:
        raise SystemExit(f"CLOUDS in docker-compose.yml: {e}")
    if clash := [c for c in CLOUDS if os.path.isdir(os.path.join(DATA, c))]:
        raise SystemExit(f"'{clash[0]}' is a cloud and a shared folder. Give the folder another name after /data/.")


def clean_rel(rel):
    rel = (rel or "").strip("/")
    if sys.platform == "win32":
        rel = rel.replace("\\", "/").strip("/")
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise ValueError(tr("storage.not_allowed_paths"))
    return "/".join(parts)


def top_of(rel):
    return clean_rel(rel).partition("/")[0]


def home_of(path):
    parts = path.split("/")
    return parts[1] if parts[0] == platforms.USER_HOMES and len(parts) > 2 else None


def is_quarantine(name):
    return same_key(name) in [same_key(q) for q in QUARANTINES]


def quarantine_in(rel):
    return next((p for p in rel.split("/")[:-1] if is_quarantine(p)), None)


def skip_dir(name):
    n = name.lower()
    return (
        n in platforms.SKIP
        or n.endswith(platforms.BUNDLES)
        or is_quarantine(name)
        or (n.startswith(("@", ".@")) and not STANDALONE)
    )


def bad_name(name):
    try:
        name.encode("utf-8")
        return False
    except UnicodeEncodeError:
        return True
