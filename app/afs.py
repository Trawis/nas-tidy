import collections
import re
import unicodedata

import storage
from ai import check_name
from core import EXT_KIND, split_name, split_rel, with_db
from i18n import tr
from names import BAD_CHARS, nfc
from plans import Builder
from storage import canon_path, entry_like, join
from storage.paths import clean_rel, skip_dir

_DRIVE = re.compile(r"^[A-Za-z]:")


def _parts(p):
    return [x for x in nfc(str(p or "")).replace("\\", "/").split("/") if x not in ("", ".")]


def _same(a, b):
    return nfc(a).casefold() == nfc(b).casefold()


def _bare(name):
    name = nfc(str(name or "")).strip()
    if not name or "/" in name or "\\" in name or name in (".", "..") or _DRIVE.match(name):
        return None
    return BAD_CHARS.sub("-", name)


def _folder_ok(name):
    return bool(name) and not name.startswith(".") and not skip_dir(name)


def _existing(dest):
    out, exists = [], True
    for part in dest.split("/"):
        here = "/".join(out)
        found = entry_like(storage.join(here, part)) if exists else None
        if found and storage.isdir(storage.join(here, found)):
            out.append(found)
        else:
            exists = False
            out.append(part)
    return "/".join(out), exists


class Mapping:
    def __init__(self, pc, nas):
        self.pc, self.nas = _parts(pc), clean_rel(nas)

    def __call__(self, pc_path):
        p = _parts(pc_path)
        n = len(self.pc)
        if len(p) < n or not all(_same(a, b) for a, b in zip(p, self.pc)):
            return None
        if any(x == ".." for x in p[n:]):
            return None
        return clean_rel(join(self.nas, *p[n:]))

    def describe(self):
        return {"pc": "/".join(self.pc), "nas": self.nas}


def guess_mapping(con, entries):
    votes = collections.Counter()
    for e in entries[:30]:
        src = _parts(e.get("filePath")) + [nfc(str(e.get("fileName") or ""))]
        name = src[-1]
        rows = con.execute(
            "SELECT path FROM files WHERE name IN (?,?)", (name, unicodedata.normalize("NFD", name))
        ).fetchall()
        for r in rows:
            nas = r["path"].split("/")
            k = 0
            while k < min(len(nas), len(src)) and _same(nas[-1 - k], src[-1 - k]):
                k += 1
            if k >= 2:
                votes[("/".join(src[: len(src) - k]), "/".join(nas[: len(nas) - k]))] += 1
    if not votes:
        return None
    (pc, nas), _ = votes.most_common(1)[0]
    return Mapping(pc, nas)


def _source(con, rel):
    r = con.execute("SELECT * FROM files WHERE path=?", (rel,)).fetchone()
    if r:
        return r
    c = canon_path(rel)
    parent = c.rpartition("/")[0]
    on_disk = entry_like(c)
    if on_disk:
        return con.execute("SELECT * FROM files WHERE path=?", (join(parent, on_disk),)).fetchone()
    return None


def _destination(e, opts, base):
    if base is None:
        raise ValueError(tr("import.new_place_outside_folder"))
    if not e.get("folderTreeMode"):
        cat = _bare(e.get("category"))
        sub = _bare(e.get("subcategory")) if opts.get("useSubcategories") else None
        if not cat:
            raise ValueError(tr("import.no_category"))
        if not _folder_ok(cat) or (sub and not _folder_ok(sub)):
            raise ValueError(tr("import.category_system_folder_hidden"))
        return _existing(join(base, cat, sub or ""))[0]
    target = str(e.get("targetFolder") or "")
    parts = _parts(target)
    if not parts:
        raise ValueError(tr("import.no_folder_chosen"))
    if target.startswith(("/", "\\")) or _DRIVE.match(target) or ".." in parts:
        raise ValueError(tr("import.folder_must_inside_chosen"))
    if not all(map(_folder_ok, parts)):
        raise ValueError(tr("import.folder_system_folder_hidden"))
    dest, exists = _existing(clean_rel(join(base, *parts)))
    if not exists and not (opts.get("allowNewFolderTargets") or e.get("folderTreeAllowNewFolders")):
        raise ValueError(tr("import.folder_doesnt_exist", folder=dest))
    return dest


def _new_name(suggested, name, ext):
    sug = _bare(suggested)
    if not sug:
        raise ValueError(tr("import.suggested_name_folder"))
    sext = split_rel(sug)[2]
    if sext and (sext == ext or sext in EXT_KIND):
        sug = sug[: -(len(sext) + 1)]
    stem, own = split_name(name)
    clean, problem = check_name(sug, stem, ext, strict=False)
    if problem:
        raise ValueError(tr("import.suggested_name", problem=problem))
    return clean + (f".{own}" if ext else "") if clean else name


@with_db
def import_plan(con, data, pc_prefix="", nas_prefix=""):
    if not isinstance(data, dict) or data.get("kind") != "aifs.headlessReviewPlan":
        raise ValueError(tr("import.isnt_review_plan_ai"))
    if data.get("schemaVersion") != 1:
        raise ValueError(tr("import.unsupported_plan_version", version=data.get("schemaVersion")))
    entries = [e for e in data.get("entries") or [] if isinstance(e, dict)]
    opts = data.get("applyOptions")
    opts = opts if isinstance(opts, dict) else {}
    if not entries:
        raise ValueError(tr("import.plan_empty"))
    if nas_prefix.strip() and not pc_prefix.strip():
        raise ValueError(tr("import.enter_folder_pc_too"))
    if pc_prefix.strip():
        m = Mapping(pc_prefix, nas_prefix)
    else:
        m = guess_mapping(con, entries)
        if not m:
            raise ValueError(tr("import.none_files_found_scan"))
    base = m(opts.get("baseDir")) if opts.get("baseDir") else None
    b = Builder()
    for e in entries:
        if e.get("type") not in (None, "file"):
            b.skipped.append((str(e.get("fileName")), tr("import.folders_not_moved")))
            continue
        src_dir = m(e.get("filePath"))
        cur_name = e.get("suggestedName") if e.get("renameApplied") else e.get("fileName")
        cur_name = _bare(cur_name)
        label = f"{e.get('filePath')}/{e.get('fileName')}"
        if src_dir is None or not cur_name:
            b.skipped.append((label, tr("import.outside_folder_pc")))
            continue
        row = _source(con, join(src_dir, cur_name))
        if not row:
            why = (
                tr("import.plan_only_short_name")
                if re.search(r"~[0-9A-Z]", str(e.get("fileName")))
                else tr("common.not_found")
            )
            b.skipped.append((label, why))
            continue
        d, name, ext = split_rel(row["path"])
        dest, new = d, name
        try:
            if not e.get("renameOnly") and opts.get("moveCategorizedEntries", True):
                dest = _destination(e, opts, base)
            if opts.get("applySuggestedNames") and not e.get("renameApplied") and e.get("suggestedName"):
                new = _new_name(e["suggestedName"], name, ext)
        except ValueError as why:
            b.skipped.append((row["path"], str(why)))
            continue
        b.move(row["path"], join(dest, new), row["size"], collide="skip" if new != name else "suffix")
    title = f"AI File Sorter: {data.get('operation', 'plan')}" + (f" ({data['jobId']})" if data.get("jobId") else "")
    return b.save(
        "afs",
        title,
        {"mapping": m.describe(), "notes": [f"{m.describe()['pc'] or '/'} → {m.describe()['nas'] or '/'}"]},
    )
