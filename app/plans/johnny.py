import re
from collections import defaultdict

import storage
from core import split_name, with_db
from i18n import tr
from names import BAD_CHARS, keyword_re, keyword_weight, match_key, same_key, unsafe_name, visible
from storage import join, plain_error
from storage.paths import bad_name, clean_rel, skip_dir

from plans.builder import Builder, _unmatched, files_under, need_folder
from plans.whole import folders_in, move_folder

RE_AREA = re.compile(r"^(\d)0-(\d)9\s+(.+)$")
RE_CAT = re.compile(r"^(\d\d)\s+(.+)$")
RE_ID = re.compile(r"^(\d\d)\.(\d\d)\s+(.+)$")


def parse_outline(text):
    nodes, errors, seen = [], [], set()
    area = cat = None
    for ln, raw in enumerate(text.splitlines(), 1):
        line = visible(raw).strip()
        if not line or line.startswith("#"):
            continue
        label, _, kw = line.partition("|")
        label = label.strip()
        if unsafe_name(label):
            errors.append(
                tr(
                    "johnny.line_cant_folder_name",
                    line=ln,
                    name=label,
                    why=unsafe_name(label),
                )
            )
            continue
        if BAD_CHARS.search(label) or "/" in label:
            errors.append(tr("johnny.line_character_folder_names", line=ln, name=label))
            continue
        code = label.split(" ")[0]
        if code in seen:
            errors.append(tr("johnny.line_number_used_twice", line=ln, number=code))
            continue
        seen.add(code)
        kws = [k.strip().lower() for k in kw.split(",") if k.strip()]
        if re.match(r"^\d0\s*[-–]\s*\d9\b", label) and not RE_AREA.match(label):
            errors.append(tr("johnny.line_write_like_10", line=ln, name=label))
        elif m := RE_AREA.match(label):
            if m.group(1) != m.group(2):
                errors.append(
                    tr(
                        "johnny.line_numbers_must_same",
                        line=ln,
                        name=label,
                    )
                )
                continue
            area = {
                "type": "area",
                "code": f"{m.group(1)}0-{m.group(1)}9",
                "digit": m.group(1),
                "label": label,
                "keywords": kws,
                "children": [],
            }
            nodes.append(area)
            cat = None
        elif m := RE_ID.match(label):
            if not cat or m.group(1) != cat["code"]:
                errors.append(tr("johnny.line_put_under_folder", line=ln, name=label, group=m.group(1)))
                continue
            cat["children"].append(
                {"type": "id", "code": f"{m.group(1)}.{m.group(2)}", "label": label, "keywords": kws}
            )
        elif m := RE_CAT.match(label):
            if not area or m.group(1)[0] != area["digit"]:
                errors.append(
                    tr(
                        "johnny.line_put_under_folder_0_9",
                        line=ln,
                        name=label,
                        group=m.group(1)[0],
                    )
                )
                continue
            cat = {"type": "category", "code": m.group(1), "label": label, "keywords": kws, "children": []}
            area["children"].append(cat)
        else:
            errors.append(
                tr(
                    "johnny.line_needs_number_start",
                    line=ln,
                    name=label,
                )
            )
    return nodes, errors


def _existing_child(parent_rel, code):
    try:
        for name, is_dir in storage.names(parent_rel):
            if is_dir and not bad_name(name) and (name == code or name.startswith(code + " ")):
                return name
    except FileNotFoundError:
        pass
    return None


def resolve_outline(base, nodes):
    mk, ids, notes = [], [], []

    def place(parent, node):
        ex = _existing_child(parent, node["code"])
        if ex and ex != node["label"]:
            notes.append(tr("johnny.already_exists_used", folder=join(parent, ex), name=node["label"]))
        p = node["path"] = join(parent, ex or node["label"])
        if not ex:
            mk.append(p)
        return p

    for a in nodes:
        ap = place(base, a)
        for c in a["children"]:
            cp = place(ap, c)
            for i in c["children"]:
                ip = place(cp, i)
                ids.append((i, ip))
    return mk, ids, notes


def plan_jd_create(base, text):
    nodes, errors = parse_outline(text)
    if errors:
        raise ValueError(" · ".join(errors[:3]))
    base = clean_rel(base)
    if not base:
        raise ValueError(tr("johnny.enter_main_folder"))
    if not storage.of(base).has_folders:
        raise ValueError(tr("johnny.cloud_cant_empty_folders"))
    mk, _, notes = resolve_outline(base, nodes)
    b = Builder()
    for p in mk:
        b.mkdir(p)
    return b.save("jd-create", tr("johnny.create_johnny_decimal_folders", folder=base or "/"), {"notes": notes})


JD_PATH = re.compile(r"(^|/)\d0-\d9 [^/]+/\d\d [^/]+/\d\d\.\d\d [^/]+(/|$)")


def _starts(key):
    return [word[:2] for word in re.findall(r"[^\W_]+", key)] or [""]


def _outline(base, text):
    nodes, errors = parse_outline(text)
    if errors:
        raise ValueError(" · ".join(errors[:3]))
    base = clean_rel(base)
    if not base:
        raise ValueError(tr("johnny.enter_main_folder"))
    return base, nodes, resolve_outline(base, nodes)[1]


def _finder(ids):
    index = defaultdict(list)
    for i, (node, _) in enumerate(ids):
        for k in node["keywords"]:
            if rx := keyword_re(k):
                index[_starts(match_key(k))[0]].append((i, rx, keyword_weight(k)))

    def find(text):
        name, points = match_key(text), {}
        for start in set(_starts(name)):
            for i, rx, n in index.get(start, ()):
                if rx.search(name):
                    points[i] = max(n, points.get(i, 0))
        return ids[min(points, key=lambda i: (-points[i], ids[i][1]))] if points else None

    return find, bool(index)


def _unsorted(con, base, scope):
    inside = same_key(base) + "/"
    return {
        folder: rows
        for folder, rows in folders_in(con, scope).items()
        if not inside.startswith(same_key(folder) + "/")
        and not (same_key(scope) == same_key(base) and re.match(r"\d0-\d9 ", folder.rpartition("/")[2]))
        and not JD_PATH.search(folder)
    }


@with_db
def jd_folders(con, base, scope, text):
    base, _, ids = _outline(base, text)
    find, _ = _finder(ids)
    out = []
    for folder, rows in _unsorted(con, base, need_folder(con, scope)).items():
        name = folder.rpartition("/")[2]
        best = find(name)
        out.append({"path": folder, "name": name, "files": len(rows), "to": best[0]["code"] if best else ""})
    return out


def _own_number(category, name, used):
    numbers = [int(i["code"][3:]) for i in category["children"]] + used[category["code"]]
    try:
        numbers += [
            int(n[3:5])
            for n, is_dir in storage.names(category["path"])
            if is_dir and RE_ID.match(n) and n[:2] == category["code"]
        ]
    except FileNotFoundError:
        pass
    n = max(numbers, default=0) + 1
    if n > 99:
        raise ValueError(tr("johnny.no_number_left", folder=category["label"]))
    used[category["code"]].append(n)
    return join(category["path"], f"{category['code']}.{n:02d} {name}")


@with_db
def plan_jd_file(con, base, scope, text, recursive=True, folders=None):
    base, nodes, ids = _outline(base, text)
    find, has_keywords = _finder(ids)
    if not has_keywords and not folders:
        raise ValueError(tr("johnny.none_folders_keywords_add"))
    scope = need_folder(con, scope)
    b = Builder()
    unmatched, moved, used = [], [], defaultdict(list)
    categories = {c["code"]: c for area in nodes for c in area["children"]}
    places = {node["code"]: path for node, path in ids}
    there = _unsorted(con, base, scope) if folders else {}
    for folder, code in (folders or {}).items():
        folder = clean_rel(folder)
        if folder not in there or code not in {*categories, *places}:
            raise ValueError(tr("plans.folder_doesnt_exist", folder=folder))
        name = folder.rpartition("/")[2]
        to = join(places[code], name) if code in places else _own_number(categories[code], name, used)
        moved.append(folder + "/")
        move_folder(b, folder, to, there[folder])

    rows = [r for r in files_under(con, scope, recursive) if not r["path"].startswith(tuple(moved))]
    if not rows and not moved:
        raise ValueError(tr("plans.only_subfolders", folder=scope))
    for r in rows:
        if r["kind"] in ("junk", "program", "code", "audio", "video") or JD_PATH.search(r["path"]):
            continue
        best = find(split_name(r["name"])[0])
        if not best and r["kind"] != "image":
            best = find(r["dir"].rsplit("/", 1)[-1])
        if best:
            b.move(r["path"], join(best[1], r["name"]), r["size"])
            if r["dir"] != scope:
                b.split.add(r["dir"])
        else:
            unmatched.append(r["path"])
    return b.save("jd-file", tr("johnny.sort_documents", folder=scope), _unmatched(unmatched))


def jd_check(base):
    base = clean_rel(base)
    if not base or not storage.isdir(base):
        raise ValueError(tr("johnny.main_folder_doesnt_exist") if base else tr("johnny.enter_main_folder"))
    levels = [
        (re.compile(r"^\d0-\d9 .+"), tr("johnny.name_should_look_like")),
        (re.compile(r"^\d\d .+"), tr("johnny.name_should_look_like_11_name")),
        (re.compile(r"^\d\d\.\d\d .+"), tr("johnny.name_should_look_like_11_01")),
    ]
    issues, todo = [], [(base, 0)]
    while todo and len(issues) < 500:
        here, depth = todo.pop()
        try:
            entries = sorted(storage.names(here))
        except OSError as e:
            issues.append({"path": here, "problem": tr("johnny.cant_read", why=plain_error(e))})
            continue
        for name, is_dir in entries:
            path = f"{here}/{name}"
            if bad_name(name) or (is_dir and skip_dir(name)):
                continue
            if is_dir and not levels[depth][0].match(name):
                issues.append({"path": path, "problem": levels[depth][1]})
            elif is_dir and depth < 2:
                todo.append((path, depth + 1))
            elif not is_dir and depth and not name.startswith("."):
                issues.append({"path": path, "problem": tr("johnny.file_outside_id_folder")})
    return issues[:500]
