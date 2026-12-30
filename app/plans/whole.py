from collections import defaultdict

import platforms
import storage
from core import _ex_key, marks_project, split_rel, under
from i18n import tr
from names import nfc, same_key
from storage import join
from storage.paths import home_of


def folders_in(con, scope):
    depth = 2 if scope == platforms.USER_HOMES else 1
    where, args = under(scope)
    found = defaultdict(list)
    for r in con.execute(f"SELECT * FROM files WHERE {where} ORDER BY path", args):
        parts = r["path"][len(scope) + 1 :].split("/")
        if len(parts) > depth and not any(p.startswith(".") for p in parts[:depth]):
            found[join(scope, "/".join(parts[:depth]))].append(r)
    return found


def move_folder(b, src, dst, rows):
    if why := _stays(b, src, dst, rows):
        b.skipped.append((src, why))
        return False
    to, n = dst, 1
    while same_key(to) in b.taken or b.collides(to):
        n += 1
        to = f"{dst} ({n})"
    b.taken.add(same_key(to))
    for r in rows:
        b.move(r["path"], to + r["path"][len(src) :], r["size"])
    _remove_emptied(b, src, rows)
    return True


def _stays(b, src, dst, rows):
    if storage.of(src) is not storage.of(dst):
        return tr("common.files_cant_moved_into")
    if same_key(dst + "/").startswith(same_key(src + "/")):
        return tr("plans.folder_inside_itself")
    if any(marks_project(r["name"]) for r in rows):
        return tr("plans.folder_has_project")
    dirs = sorted({r["dir"] for r in rows})
    if any("/." in d[len(src) :] for d in dirs):
        return tr("plans.folder_has_hidden")
    if any(x.startswith(_ex_key(src) + "/") for x in b.excluded):
        return tr("plans.folder_has_excluded")
    return next(filter(None, (b.folder_problem(d, dst + d[len(src) :]) for d in dirs)), None)


def _remove_emptied(b, src, rows):
    if not storage.of(src).has_folders:
        return
    gone, dirs = {nfc(r["path"]) for r in rows if r["path"] in b.went}, {src}
    for r in rows:
        d = r["dir"]
        while d != src:
            dirs.add(d)
            d = split_rel(d)[0]
    for d in sorted(dirs, key=lambda d: -d.count("/")):
        try:
            if all(nfc(join(d, name)) in gone for name, _ in storage.names(d)):
                b.rmdir(d)
                gone.add(nfc(d))
        except OSError:
            pass


def base_for(target, path):
    return join(target, home_of(path) or "") if target == platforms.USER_HOMES else target
