import re
from collections import Counter
from functools import partial

import content
import platforms
import storage
from core import (
    EXT_KIND,
    JOB,
    KIND_EXT,
    excludes,
    is_excluded,
    split_name,
    split_rel,
    with_db,
)
from dates import file_date, takeout, takeout_date
from i18n import tr
from names import (
    BAD_CHARS,
    CAMERA,
    COPY_PREFIX,
    COPY_SUFFIX,
    RESERVED,
    clean_stem,
    copy_marks,
    find_date,
    in_spare_folder,
    is_dated,
    nfc,
    same_key,
)
from queries import dupe_groups, staying
from storage import join
from storage.paths import bad_name, clean_rel, skip_dir

from plans.builder import (
    Builder,
    _removed_before,
    _unmatched,
    files_under,
    need_folder,
    new_folder,
    quarantine_dst,
)
from plans.whole import base_for, folders_in, move_folder


@with_db
def plan_quarantine(con, paths, title):
    rows = []
    for p in dict.fromkeys(paths):
        r = con.execute("SELECT path,size,fhash FROM files WHERE path=?", (clean_rel(p),)).fetchone()
        if r:
            rows.append(r)
    chosen, stay = {r["path"] for r in rows}, set()
    for h in {r["fhash"] for r in rows if r["fhash"] and not r["fhash"].startswith("err")}:
        copies = [x["path"] for x in con.execute("SELECT path FROM files WHERE fhash=?", (h,))]
        if len(copies) > 1 and all(c in chosen for c in copies):
            stay.add(
                min(
                    copies,
                    key=lambda c: (
                        copy_marks(c.rpartition("/")[2]),
                        in_spare_folder(c),
                        len(c),
                    ),
                )
            )
    chosen -= stay
    rows = [r for r in rows if r["path"] in chosen]
    b, kept = Builder(), {}
    for r in rows:
        h = r["fhash"]
        if h and not h.startswith("err"):
            if h not in kept:
                kept[h] = next(
                    (c[0] for c in con.execute("SELECT path FROM files WHERE fhash=?", (h,)) if c[0] not in chosen),
                    None,
                )
            if kept[h]:
                b.notes[r["path"]] = f"keeps {kept[h]}"
            elif pid := _removed_before(con, h):
                b.notes[r["path"]] = tr("plans.last_copy_because_plan", id=pid)
        b.move(r["path"], quarantine_dst(r["path"]), r["size"])
    return b.save(
        "quarantine",
        title,
        {
            "notes": [
                tr(
                    "plans.files_stay_because_no",
                    n=len(stay),
                    names=", ".join(sorted(stay)[:3]),
                )
                + ("…" if len(stay) > 3 else "")
            ]
            if stay
            else []
        },
    )


def auto_dupe_selection(kind="", min_size=1, folders=(), keep=(), prefer="", prefer_in=()):
    out, keep = [], set(keep)

    def one_set(g):
        if g["skip"]:
            return
        k = next((f["path"] for f in g["files"] if f["path"] in keep), g["keep"])
        out.extend(f["path"] for f in g["files"] if f["path"] not in (k, *staying(g["files"], k)))

    dupe_groups(10**9, 0, kind, min_size, folders, one_set, prefer, prefer_in)
    return out


def parse_rules(text):
    rules = []
    for ln, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "->" not in line:
            raise ValueError(tr("plans.line_needs_between_type", line=ln))
        left, right = line.split("->", 1)
        right = right.strip().replace("\\", "/")
        if not right:
            raise ValueError(tr("plans.line_no_folder_after", line=ln))
        toks = [re.sub(r"^\*\.", ".", t.strip().lower()) for t in left.split(",") if t.strip()]
        kinds = {t for t in toks if not t.startswith(".")}
        for k in sorted(kinds - set(KIND_EXT) - {"other", "*"}):
            raise ValueError(
                tr("plans.line_isnt_known_type", line=ln, type=k)
                + (
                    " · " + tr("plans.write_extensions_dot", type=k)
                    if k in EXT_KIND
                    else " · " + tr("plans.use_other_extension_such", types=", ".join(KIND_EXT))
                )
            )
        if re.match(r"[A-Za-z]:", right):
            raise ValueError(
                tr(
                    "plans.not_folder_nas_tidy",
                    folder=right.partition("/{")[0],
                    example=(storage.tops() or ["photo"])[0],
                )
            )
        for v in re.findall(r"\{(\w*)\}", right):
            if v not in ("yyyy", "mm", "dd", "kind", "ext", "parent", "artist", "album"):
                raise ValueError(
                    tr(
                        "plans.cant_used_folder_name_use",
                        name=v,
                    )
                )
        exts = {t[1:] for t in toks if t.startswith(".")}
        rules.append((kinds, exts, right))
    if not rules:
        raise ValueError(tr("common.enter_folder_least_one"))
    return rules


def _fill(tpl, row, date, **extra):
    y, m, d = date.split("-")
    vals = {
        "date": date,
        "yyyy": y,
        "mm": m,
        "dd": d,
        "kind": row["kind"],
        "ext": row["ext"] or "no-ext",
        "parent": row["dir"].rsplit("/", 1)[-1] if row["dir"] else "",
        **extra,
    }
    return re.sub(r"\{(\w+)\}", lambda mm: vals.get(mm.group(1), mm.group(0)), tpl)


def render(tpl, row, date, **extra):
    return clean_rel(re.sub(r"//+", "/", BAD_CHARS.sub("-", _fill(tpl, row, date, **extra))))


@with_db
def plan_organize(con, scope, target, rules_text, subfolders="split", title="", ready=lambda r: True):
    rules = parse_rules(rules_text)
    scope = need_folder(con, scope)
    target = clean_rel(target) if target else scope
    for _, _, tpl in rules:
        top = tpl.strip("/").partition("/")[0]
        if tpl.startswith("/") and "{" not in top and top not in storage.tops():
            raise ValueError(
                tr(
                    "plans.no_shared_folder_use",
                    folder=top,
                    folders=", ".join(storage.tops()),
                )
            )
    b = Builder()
    unmatched, mixed = [], []

    def inside(r):
        below = r["dir"][len(scope) + 1 :]
        return below.partition("/")[2] if scope == platforms.USER_HOMES else below

    whole = folders_in(con, scope) if subfolders == "whole" else {}
    rows = [r for r in files_under(con, scope) if (subfolders in ("path", "split") or not inside(r)) and ready(r)]
    if not rows and not whole:
        raise ValueError(tr("plans.only_subfolders", folder=scope))

    homes = {
        same_key(home) + "/"
        for tpl in {tpl for *_, tpl in rules}
        for base in {base_for(target, r["path"]) for r in (*rows, *(files[0] for files in whole.values()))}
        if (home := _home(tpl, base)).startswith(scope + "/") and _fixed(tpl)
    }
    sorted_already = lambda folder: any(same_key(folder + "/").startswith(h) for h in homes)
    for folder, files in whole.items():
        if sorted_already(folder) or any(h.startswith(same_key(folder) + "/") for h in homes):
            continue
        votes = Counter(_rule(rules, r) for r in files if r["kind"] != "junk")
        tpl, n = votes.most_common(1)[0] if votes else ("", 0)
        if not tpl or not _fixed(tpl) or n * 3 < votes.total() * 2:
            mixed.append(folder)
            continue
        to = join(_home(tpl, base_for(target, files[0]["path"])), folder.rpartition("/")[2])
        if same_key(to) != same_key(folder):
            move_folder(b, folder, to, files)
    google = takeout(rows)
    owner, sides = _side_files(rows, google)
    shots = {}
    for r in rows:
        if r["kind"] in ("image", "video"):
            shots.setdefault((r["dir"], same_key(split_name(r["name"])[0])), []).append(r)
    songs, untagged, far, undated = None, 0, 0, 0
    for r in rows:
        if r["path"] in owner or r["kind"] == "junk":
            continue
        below = inside(r)
        for kinds, exts, tpl in rules:
            if r["kind"] in kinds or r["ext"] in exts or "*" in kinds:
                if below and subfolders == "path":
                    if not sorted_already(r["dir"]):
                        to = join(_home(tpl, base_for(target, r["path"])), below)
                        _move_all(b, r, join(to, r["name"]), sides)
                    break
                dated = "{yyyy}" in tpl or "{mm}" in tpl or "{dd}" in tpl
                date, known = file_date(con, r, google.get(r["path"])) if dated else ("0000-00-00", True)
                undated += not known
                song = {}
                if "{artist}" in tpl or "{album}" in tpl:
                    songs = content.music(rows, JOB) if songs is None else songs
                    if r["path"] not in songs:
                        far, untagged = (
                            (far, untagged + 1) if storage.of(r["path"]) is storage.LOCAL else (far + 1, untagged)
                        )
                        break
                    song = dict(zip(("artist", "album"), songs[r["path"]]))
                into, to = "" if tpl.startswith("/") else base_for(target, r["path"]), render(tpl, r, date, **song)
                if song:
                    top, _, to = join(into, to).partition("/")
                    into, to = "", content.existing(top, to, b.listings) if to else top
                dst = join(into, to, r["name"])
                if below and same_key(join(into, to)) != same_key(r["dir"]):
                    b.split.add(r["dir"])
                _move_all(b, r, dst, sides, shot=shots.get((r["dir"], same_key(split_name(r["name"])[0])), ()))
                break
        else:
            unmatched.append(r["path"])
    return b.save(
        "organize",
        title or tr("plans.organize", folder=scope),
        {
            **_unmatched(unmatched),
            "notes": new_folder(target)
            + ([tr("plans.mixed_folders_stay", n=len(mixed), names=_some(mixed))] if mixed else [])
            + ([tr("plans.files_sorted_day_last", n=undated)] if undated else [])
            + ([tr("plans.songs_cloud_where_tags", n=far)] if far else [])
            + ([tr("plans.files_no_artist_tags", n=untagged)] if untagged else []),
        },
    )


def _fixed(tpl):
    return tpl.strip("/").partition("{")[0].rpartition("/")[0] if "{" in tpl else clean_rel(tpl.strip("/"))


def _home(tpl, base):
    return join("" if tpl.startswith("/") else base, _fixed(tpl))


def _rule(rules, r):
    return next((tpl for kinds, exts, tpl in rules if r["kind"] in kinds or r["ext"] in exts or "*" in kinds), None)


def _some(folders):
    return ", ".join(f.rpartition("/")[2] for f in folders[:5]) + ("…" if len(folders) > 5 else "")


def _some_files(con, scope, recursive):
    rows = files_under(con, scope, recursive)
    if not rows and not recursive:
        raise ValueError(tr("plans.all_files_subfolders_select", folder=scope))
    return rows


RAW = set("raw cr2 cr3 nef arw dng orf rw2 raf".split())
WITH_VIDEO = set("srt sub idx ass ssa vtt smi nfo".split())


def _side_files(rows, google):
    main, films = {}, {}
    for r in sorted(rows, key=lambda r: (r["kind"] == "image", r["ext"] in RAW)):
        if r["kind"] in ("image", "video"):
            main[r["dir"], same_key(r["name"])] = main[r["dir"], same_key(split_name(r["name"])[0])] = r
        if r["kind"] == "video":
            films[r["dir"], same_key(split_name(r["name"])[0])] = r

    def film(r):
        stem = split_name(r["name"])[0]
        names = (
            stem,
            re.sub(r"\.[a-z-]{2,8}$", "", stem, flags=re.I),
            re.sub(r"(\.[a-z-]{2,8}){2}$", "", stem, flags=re.I),
        )
        return next((films[r["dir"], same_key(n)] for n in names if (r["dir"], same_key(n)) in films), None)

    by_path = {r["path"]: r for r in rows}
    ours = lambda j: takeout_date(j) if storage.of(j) is storage.LOCAL else "." in split_name(split_rel(j)[1])[0]
    owner = {
        **{j: by_path[p] for p, j in reversed(google.items()) if ours(j)},
        **{
            r["path"]: m
            for r in rows
            if r["ext"] in ("aae", "xmp", "thm") and (m := main.get((r["dir"], same_key(split_name(r["name"])[0]))))
        },
        **{r["path"]: m for r in rows if r["ext"] in WITH_VIDEO and (m := film(r))},
    }

    sides = {}
    for path, photo in owner.items():
        sides.setdefault(photo["path"], []).append(by_path[path])
    return owner, sides


def _move_all(b, r, dst, sides, collide="suffix", shot=()):
    beside = lambda to, x: f"{to.rpartition('.')[0]}.{split_name(x['name'])[1]}"
    others = [x for x in shot if x is not r]
    for x in others:
        to = b.went.get(x["path"], "")
        if to and same_key(to.rpartition("/")[0]) == same_key(dst.rpartition("/")[0]):
            dst = beside(to, r)
            break
    others = [x for x in others if x["path"] not in b.went]
    own = sides.get(r["path"], [])
    names = [(s["path"], partial(_side_name, s, r)) for s in own] + [(x["path"], partial(beside, x=x)) for x in others]
    if b.move(r["path"], dst, r["size"], collide, sides=names):
        for s in own:
            b.move(s["path"], _side_name(s, r, b.went[r["path"]]), s["size"], collide, main=r["path"])


def _side_name(side, photo, to):
    folder, _, name = to.rpartition("/")
    if side["ext"] == "json" and name == photo["name"]:
        return f"{folder}/{side['name']}"
    whole = side["ext"] == "json" or same_key(side["name"]).startswith(same_key(photo["name"]) + ".")
    if whole:
        return f"{folder}/{name}.{split_name(side['name'])[1]}"
    return f"{folder}/{split_name(name)[0]}{nfc(side['name'])[len(nfc(split_name(photo['name'])[0])) :]}"


NUMBER = re.compile(r"\s*(\([1-9]\d?\))$")


def _without_number(r):
    stem, ext = split_name(r["name"])
    base = NUMBER.sub("", stem)
    if COPY_SUFFIX.search(base):
        return None
    return r["dir"], same_key(base), ext.lower()


def _new_name(con, r, stem, ext, pattern, clean, numbered, google):
    name = clean_stem(stem) if clean else stem
    m = NUMBER.search(stem)
    if clean and m and numbered[_without_number(r)] > 1:
        name = f"{clean_stem(stem[: m.start()])} {m.group(1)}"
    if "{date}" in pattern and is_dated(stem):
        pattern = "{name}"
    need_date = any(k in pattern for k in ("{date}", "{yyyy}", "{mm}", "{dd}"))
    date, known = file_date(con, r, google.get(r["path"])) if need_date else ("0000-00-00", True)
    new = _fill(pattern, r, date, name=name, orig=stem)
    new = re.sub(r"\s+", " ", BAD_CHARS.sub("-", new).replace("/", "-")).strip().lstrip(".")
    new = re.sub(r"\s*-+$", "", new).strip() or new
    if not ext:
        new = new.rstrip(" .")
    if new.split(".", 1)[0].strip().casefold() in RESERVED:
        new += "_"
    return new and new + (f".{ext}" if ext else ""), not known


@with_db
def plan_rename(con, scope, pattern, recursive=True, clean=True, kinds=None, find="", replace="", endings=False):
    for v in re.findall(r"\{(\w*)\}", pattern):
        if v not in ("name", "orig", "date", "yyyy", "mm", "dd", "kind", "ext", "parent"):
            raise ValueError(tr("plans.cant_used_name", name=v))
    if "{name}" not in pattern and "{orig}" not in pattern:
        raise ValueError(tr("plans.add_name_custom_name"))
    scope = need_folder(con, scope)
    b, camera, same, changed, fixed = Builder(), 0, [], 0, 0
    kinds, find = set(kinds or []), find and re.compile(re.escape(nfc(find)), re.I)

    files = files_under(con, scope, recursive)
    numbered = Counter(k for r in files if (k := _without_number(r)))

    def copy_last(r):
        st = nfc(r["name"]).rsplit(".", 1)[0]
        return (bool(COPY_SUFFIX.search(st) or COPY_PREFIX.match(st)), r["path"])

    google = takeout(files)
    owner, sides = _side_files(files, google)
    for r in sorted(files, key=copy_last):
        if r["path"] in owner:
            continue
        if r["kind"] == "junk" or (kinds and r["kind"] not in kinds):
            continue
        if r["kind"] in ("program", "code"):
            same.append(r["path"])
            continue
        n = r["name"]
        stem, ext = split_name(n)
        if endings and (right := content.right_ending(r)):
            ext, fixed = right, fixed + 1
            if r["kind"] in ("image", "video") and (CAMERA.match(stem) or find_date(stem)):
                _move_all(b, r, join(r["dir"], f"{stem}.{ext}"), sides, "skip")
                continue
        if r["kind"] in ("image", "video") and (CAMERA.match(stem) or find_date(stem)):
            camera += 1
            continue
        if find:
            stem = find.sub(lambda _: replace, nfc(stem))
        new, guessed = _new_name(con, r, stem, ext, pattern, clean, numbered, google)
        if not new:
            continue
        if nfc(new) == nfc(n):
            same.append(r["path"])
            continue
        changed += guessed
        _move_all(b, r, join(r["dir"], new), sides, "skip")
    con.commit()
    return b.save(
        "rename",
        tr("plans.rename", folder=scope or "/"),
        {
            "camera": camera,
            "same": len(same),
            "same_examples": same[:200],
            "notes": ([tr("plans.files_get_day_last", n=changed)] if changed else [])
            + (
                [tr("plans.file_extensions_only_checked")]
                if endings and any(storage.of(r["path"]) is not storage.LOCAL for r in files)
                else []
            )
            + ([tr("plans.files_wrong_file_extension", n=fixed)] if fixed else []),
        },
    )


JD_NAME = re.compile(r"^(\d0-\d9|\d\d|\d\d\.\d\d) ")


def _keep_empty(rel, name):
    parts = rel.split("/")
    return (len(parts) == 2 and parts[0] == platforms.USER_HOMES) or (name in platforms.KEEP_EMPTY and len(parts) <= 3)


def empty_dirs(scope=""):
    ex, out, seen = excludes(), [], 0

    def walk(here, depth=0):
        nonlocal seen
        if depth > 500:
            return False
        seen += 1
        if JOB["name"] == "plan" and JOB["running"]:
            JOB["message"] = tr("plans.reading_folders", n=seen)
            if JOB["cancel"]:
                raise RuntimeError(tr("common.stopped"))
        try:
            entries = storage.names(here)
        except OSError:
            if not depth and scope:
                raise
            return False
        empty = True
        for name, is_dir in entries:
            rel = f"{here}/{name}"
            if (
                not is_dir
                or bad_name(name)
                or skip_dir(name)
                or JD_NAME.match(name)
                or is_excluded(rel, ex)
                or storage.is_own(rel)
            ):
                empty = False
            elif walk(rel, depth + 1) and not _keep_empty(rel, name):
                out.append(rel)
            else:
                empty = False
        return empty

    for top in [clean_rel(scope)] if clean_rel(scope) else storage.tops():
        if not skip_dir(top) and not is_excluded(top, ex):
            walk(top)
    return [p for p in out if "/" in p]


def plan_empty_dirs(scope):
    b = Builder()
    for p in empty_dirs(scope):
        b.rmdir(p)
    return b.save(
        "cleanup",
        tr("plans.remove_empty_folders", folder=clean_rel(scope)) if scope else tr("plans.remove_empty_folders_2"),
    )
