import errno
import os
import re

import platforms
from i18n import tr
from names import nfc, same_key

from storage import cloud, local, paths
from storage.base import CUT_OFF, CopyStayed, Stopped, Unclear, plain_error  # noqa: F401
from storage.paths import SHARES, bad_name, clean_rel, skip_dir, top_of

LOCAL = local.Local()
CLOUDS = cloud.make(paths.CLOUDS)


def of(rel):
    return CLOUDS.get(top_of(rel), LOCAL)


def isdir(rel):
    return of(rel).isdir(rel)


def exists(rel):
    return of(rel).exists(rel)


def stat(rel):
    return of(rel).stat(rel)


def names(rel):
    return of(rel).names(rel)


def same(a, b):
    return of(a) is of(b) and of(a).same(a, b)


def makedirs(rel):
    return of(rel).makedirs(rel)


def rmdir(rel):
    return of(rel).rmdir(rel)


def move(src, dst, op_id):
    if of(src) is not of(dst):
        raise OSError(tr("common.files_cant_moved_into"))
    of(src).move(src, dst, op_id)


def tops():
    found = list(SHARES) if paths.STANDALONE else sorted(n for n, is_dir in _names_or_none("") if is_dir)
    return [*found, *(c for c in CLOUDS if c not in found)]


def places():
    return {t: paths.CLOUDS.get(t) or SHARES.get(t) or f"{paths.DATA}/{t}" for t in tops()}


def is_open(rel):
    return not paths.STANDALONE or top_of(rel) in SHARES or top_of(rel) in CLOUDS


def is_own(rel):
    return of(rel) is LOCAL and paths.is_own(local.entrypath(rel))


def connected(rel):
    top = top_of(rel)
    try:
        return not top or isdir(top)
    except OSError:
        return False


def user_folders():
    out = []
    for s in tops():
        out += [f"{s}/{n}" for n, _ in sorted(_names_or_none(s))] if s == platforms.USER_HOMES else [s]
    return [f for f in out if not skip_dir(f.rpartition("/")[2]) and not bad_name(f) and (f in CLOUDS or isdir(f))]


def check_access(gone=()):
    here = user_folders()
    empty = {f for f in here if f in gone and of(f).unplugged(f)}
    return [
        {"folder": f, "problem": tr("storage.not_connected") if f in empty else of(f).why_no_access(f)} for f in here
    ] + [
        {"folder": t, "problem": tr("storage.not_connected")}
        for t in tops()
        if t not in here and t != platforms.USER_HOMES and not connected(t)
    ]


def _names_or_none(rel):
    try:
        return names(rel)
    except OSError:
        return []


_NOT_THERE = {errno.ENOENT, errno.ENOTDIR, errno.ENAMETOOLONG, errno.EINVAL, errno.ELOOP}


def _names_in(rel):
    try:
        return names(rel)
    except OSError as e:
        if isinstance(e, FileNotFoundError) or e.errno in _NOT_THERE:
            return []
        raise


def ask_again(folders=False):
    for c in CLOUDS.values():
        c.ask_again(folders)


def exact(rel):
    parent, _, name = clean_rel(rel).rpartition("/")
    return any(n == name for n, _ in names(parent))


class Listings:
    def __init__(self):
        self.dirs = {}

    def get(self, rel):
        rel = clean_rel(rel)
        if rel not in self.dirs:
            m = self.dirs[rel] = {}
            try:
                for name, _ in _names_in(rel):
                    m.setdefault(same_key(name), name)
            except OSError as e:
                self.dirs[rel] = type(e), e.args
        if isinstance(self.dirs[rel], tuple):
            kind, args = self.dirs[rel]
            raise kind(*args)
        return self.dirs[rel]

    def moved(self, src, dst):
        for rel, add in ((src, False), (dst, True)):
            parent, _, name = clean_rel(rel).rpartition("/")
            m = self.dirs.get(parent)
            if isinstance(m, dict):
                if add:
                    m[same_key(name)] = name
                elif m.get(same_key(name)) == name:
                    del m[same_key(name)]


def join(*parts):
    return "/".join(p.strip("/") for p in parts if p and p.strip("/"))


def entry_like(rel, listings=None):
    parent, _, name = clean_rel(rel).rpartition("/")
    found = (listings or Listings()).get(parent).get(same_key(name))
    if not found and of(rel) is not LOCAL:
        return None
    if found != name and exists(join(parent, name)):
        if not found or not same(join(parent, found), join(parent, name)):
            return name
    return found


def canon_path(rel):
    parts, here = clean_rel(rel).split("/"), ""
    for part in parts[:-1]:
        if of(rel).caseless:
            part = entry_like(join(here, part)) or part
        if not isdir(join(here, part)):
            part = next((n for n, d in _names_in(here) if d and nfc(n) == nfc(part)), part)
        here = join(here, part)
    return join(here, parts[-1])


def typed_path(text):
    t = (text or "").strip().strip('"')
    known = {same_key(n): n for n in tops()}
    if paths.STANDALONE:
        full = os.path.expanduser(t)
        if os.path.isabs(full):
            if rel := local.in_share(os.path.realpath(full)):
                return rel
    else:
        for pattern in platforms.PATHS:
            inside = re.sub(pattern, "", t)
            if inside != t and same_key(top_of(inside)) in known:
                t = inside
                break
    rel = clean_rel(t)
    if not rel:
        return ""
    first, *rest = rel.split("/")
    here = first if first in known.values() else known.get(same_key(first))
    if not here:
        raise ValueError(
            tr(
                "storage.isnt_shared_folder_use",
                folder=first,
                folders=", ".join(sorted(n for n in known.values() if not skip_dir(n))),
            )
        )
    for part in rest:
        if of(here).caseless or not isdir(join(here, part)):
            part = Listings().get(here).get(same_key(part), part)
        here = join(here, part)
    return here
