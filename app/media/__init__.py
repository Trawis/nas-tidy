import json
import re
import time
from collections import Counter

import platforms
import storage
from core import get_setting, set_setting, split_name, under, with_db
from i18n import tr
from plans import Builder, files_under, need_folder, new_folder, quarantine_dst
from storage import join
from storage.paths import clean_rel, home_of, skip_dir

from media import match, naming, parse, reading
from media.naming import key

IDS = {
    "movie": ("tmdb", "imdb", "tvdb"),
    "show": ("tvdb", "tmdb", "imdb"),
}
IDS["anime"] = IDS["show"]
MANY = {"movie": "movies", "show": "shows", "anime": "anime"}


def settings():
    source = get_setting("media_source")
    return {
        "source": source if source in match.SOURCES else "",
        "id": get_setting("media_id"),
        "id_style": get_setting("media_id_style") or "plex",
        "keep_names": get_setting("media_keep_names") == "1",
        "sources": [
            {
                "id": i,
                "name": s.name,
                "kinds": s.kinds,
                "needs_key": s.needs_key,
                "key_url": s.key_url,
                "has_key": bool(get_setting(f"{i}_key")),
                "download": s.download,
                "data": s.data(),
                "credit": s.credit,
            }
            for i, s in match.SOURCES.items()
        ],
    }


def save_settings(body):
    source = str(body.get("source") or "")
    if source and source not in match.SOURCES:
        raise ValueError(tr("movies.unknown_source"))
    k = str(body.get("key") or "").strip()
    if source and match.SOURCES[source].needs_key:
        if k:
            if not k.isprintable() or len(k) > 1000:
                raise ValueError(tr("movies.isnt_api_key_copy"))
            match.SOURCES[source].check(k)
            set_setting(f"{source}_key", k)
        elif not get_setting(f"{source}_key"):
            raise ValueError(tr("movies.enter_api_key", source=match.SOURCES[source].name))
    set_setting("media_source", source)
    if "id" in body:
        if body["id"] not in ("", *IDS["show"]) or body.get("id_style") not in ("plex", "jellyfin"):
            raise ValueError(tr("movies.unknown_id"))
        set_setting("media_id", body["id"])
        set_setting("media_id_style", body["id_style"])
    if "keep_names" in body:
        set_setting("media_keep_names", "1" if body["keep_names"] else "0")
    return settings()


@with_db
def read(con, scopes, kind):
    if kind not in IDS:
        raise ValueError(tr("movies.choose_movies_tv_shows"))
    scopes = {_above(need_folder(con, s), kind) for s in ([scopes] if isinstance(scopes, str) else scopes or [""])}
    scopes = sorted(s for s in scopes if not any(s.startswith(f"{x}/") for x in scopes))
    titles, left = [], []
    each = [u for s in scopes for u in (_homes() if s == platforms.USER_HOMES else [s])]
    for s in each:
        titles += (
            reading.movies(s, files_under(con, s), left)
            if kind == "movie"
            else reading.shows(s, files_under(con, s), left, kind == "anime")
        )
    titles = reading.together(titles, kind)
    con.execute("DELETE FROM media")
    con.execute(
        "INSERT OR REPLACE INTO settings(key,value) VALUES('media_scopes',?)", (json.dumps(scopes, ensure_ascii=False),)
    )
    for t in sorted(titles, key=lambda t: (not t["reason"], key(t["title"]), t["year"] or 0)):
        con.execute(
            "INSERT INTO media(scope,kind,title,year,alt,files,base,disc,reason,use) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                "",
                kind,
                t["title"],
                t["year"],
                t["alt"],
                json.dumps(t["files"], ensure_ascii=False),
                t["base"],
                t["disc"],
                t["reason"],
                int(kind == "movie" or not t["reason"]),
            ),
        )
    con.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('media_list',?)", (str(time.time()),))
    con.commit()
    why = Counter(why for _, why in left)
    return {
        "titles": len(titles),
        "files": sum(len(t["files"]) for t in titles),
        "left": len(left),
        "left_why": [tr("movies.files", n=n, reason=text[0].upper() + text[1:]) for text, n in why.most_common()],
        "hint": _hint(kind, why),
        "left_examples": [f"{p}: {text}" for p, text in left[:200]],
    }


def _homes():
    return [f for f in storage.user_folders() if home_of(f"{f}/")]


def _above(scope, kind):
    while "/" in scope and (
        re.fullmatch(r"(?:cd|disc|disk|dvd)[ ._-]?\d", scope.rpartition("/")[2], re.I)
        or (kind != "movie" and (found := parse.season(scope.rpartition("/")[2]))[0] is not None and not found[1].title)
    ):
        scope = scope.rpartition("/")[0]
    return scope


def _hint(kind, why):
    most = why.most_common(1)[0][0] if why else ""
    return (
        tr("movies.files_look_like_episodes")
        if most == tr("movies.looks_like_episode")
        else tr("movies.names_no_episode_numbers")
        if kind != "movie" and most in (tr("movies.no_episode_number"), tr("movies.looks_like_movie"))
        else ""
    )


def _folder_name(r, files, tags=None):
    known, found = {k: v for f in files for k, v in f["ids"].items()}, json.loads(r["ids"] or "{}")
    title, year = (r["new_title"], r["new_year"]) if r["new_title"] else (r["title"], r["year"])
    wanted, style = tags or (get_setting("media_id"), get_setting("media_id_style"))
    if wanted:
        text = naming.tag({**known, **found}, (wanted, *IDS[r["kind"]]), style)
    else:
        text = next((f["tags"] for f in files if f["tags"]), "")
        if any(k in found and found[k] != v for k, v in known.items()):
            text = ""
    return naming.folder(title, year, text) + (f" - {r['disc']}" if r["disc"] else "")


def same_list(body):
    if body.get("list") is not None and body["list"] != get_setting("media_list"):
        raise ValueError(tr("movies.list_changed_another_window_reload_page"))


def _gone(con, paths):
    paths = list(paths)
    there = {
        p
        for i in range(0, len(paths), 900)
        for (p,) in con.execute(
            f"SELECT path FROM files WHERE path IN ({','.join('?' * len(paths[i : i + 900]))})", paths[i : i + 900]
        )
    }
    return [p for p in paths if p not in there]


@with_db
def rows(con):
    out, paths, tags = [], [], (get_setting("media_id"), get_setting("media_id_style"))
    everything, have, aired = con.execute("SELECT * FROM media ORDER BY id").fetchall(), {}, {}
    for r in everything:
        if r["match_id"] and r["kind"] != "movie":
            have.setdefault(r["match_id"], []).extend(json.loads(r["files"]))
            aired.setdefault(r["match_id"], {}).update(json.loads(r["aired"] or "{}"))
    for r in everything:
        d, files = dict(r), json.loads(r["files"])
        paths += [f["path"] for f in files if not f.get("disc")]
        d["matches"] = json.loads(d["matches"] or "[]")
        d["seasons"] = sorted({f["s"] for f in files}) if d["kind"] != "movie" else []
        d["example"], d["count"], d["folder"] = files[0]["path"], len(files), _folder_name(r, files, tags)
        d["into"] = d.pop("base")
        d["places"] = len({f["root"] or f["path"].rpartition("/")[0] for f in files if f.get("whole") is not False})
        d["missing"] = _missing(have.get(d["match_id"], files), aired.get(d["match_id"], {}))
        for k in ("names", "files", "ids", "disc", "alt", "scope", "aired"):
            d.pop(k)
        out.append(d)
    return {
        "list": get_setting("media_list"),
        "rows": out,
        "scopes": json.loads(get_setting("media_scopes", "[]")),
        "kind": out[0]["kind"] if out else "",
        "stale": bool(_gone(con, paths)),
    }


def _missing(files, aired):
    if not aired:
        return []
    have, out = {(f["s"], e) for f in files for e in f["e"]}, []
    for season, numbers in sorted((int(s), n) for s, n in aired.items()):
        gaps = [e for e in numbers if (season, e) not in have and (season, e) < max(have)]
        if gaps == numbers:
            out.append(tr("movies.season_3", season=season))
            continue
        while gaps:
            n = next((i for i in range(1, len(gaps)) if gaps[i] != gaps[0] + i), len(gaps))
            out.append(f"S{season:02}E{gaps[0]:02}" + (f"-E{gaps[n - 1]:02}" if n > 1 else ""))
            gaps = gaps[n:]
    return out


@with_db
def episodes(con, rid):
    r = con.execute("SELECT * FROM media WHERE id=?", (rid,)).fetchone()
    if not r:
        raise ValueError(tr("movies.title_isnt_list_any"))
    files = json.loads(r["files"])
    new = _episode_names(r, files, _folder_name(r, files))
    return {
        "files": [
            {
                "path": f["path"],
                "s": f["s"],
                "e": "-".join(str(e) for e in (f["e"][0], f["e"][-1])[: len(f["e"])]),
                "to": f"Season {f['s']:02}/{new[f['path']]}"
                if f["path"] in new
                else tr("movies.stays_because_episode_twice"),
            }
            for f in sorted(files, key=lambda f: (f["s"], f["e"], f["path"]))
        ]
    }


@with_db
def update(con, body):
    ids = [int(i) for i in body.get("ids") or []]
    where = f"id IN ({','.join('?' * len(ids))})"
    r = con.execute(f"SELECT * FROM media WHERE {where}", ids).fetchone()
    if not r:
        raise ValueError(tr("movies.title_isnt_list_any"))
    if "use" in body:
        con.execute(f"UPDATE media SET use=? WHERE {where}", (int(bool(body["use"])), *ids))
    if "path" in body:
        m = re.fullmatch(r"(\d{1,4})(?:\s*-\s*(\d{1,4}))?", str(body.get("e") or "").strip())
        if (
            not m
            or not re.fullmatch(r"\d{1,4}", str(body.get("s", "")).strip())
            or not 0 <= int(m[2] or m[1]) - int(m[1]) < 60
        ):
            raise ValueError(tr("movies.enter_number_season_number"))
        files = json.loads(r["files"])
        for f in files:
            if f["path"] == body["path"]:
                f["s"], f["e"], f["name"] = int(body["s"]), list(range(int(m[1]), int(m[2] or m[1]) + 1)), ""
                f.pop("count", None)
        con.execute(
            f"UPDATE media SET files=?, reason=CASE WHEN match_id IS NULL THEN '' ELSE reason END, use=1 WHERE {where}",
            (json.dumps(files, ensure_ascii=False), *ids),
        )
    if "title" in body or "year" in body:
        title = naming.clean(str(body["title"])) if "title" in body else r["new_title"] or r["title"]
        year = str(body["year"] if "year" in body else (r["new_year"] if r["new_title"] else r["year"]) or "").strip()
        if not title:
            raise ValueError(tr("movies.enter_title"))
        if year and not re.fullmatch(r"(18|19|20)\d\d", year):
            raise ValueError(tr("movies.isnt_year", year=year))
        con.execute(
            f"UPDATE media SET title=?, year=?, alt='', match_id=NULL, new_title=NULL, new_year=NULL, confidence='Changed', "
            f"reason='', aired=NULL, names=NULL, ids=NULL, matches=NULL, use=1 WHERE {where}",
            (title, int(year) if year else None, *ids),
        )
    con.commit()
    return {"ok": True}


def _plan_title(kind, n, folder):
    if kind == "movie":
        return tr("movies.movies_2", n=n, folder=folder)
    if kind == "show":
        return tr("movies.shows", n=n, folder=folder)
    return tr("movies.anime_2", n=n, folder=folder)


@with_db
def make_plan(con, target=""):
    todo = con.execute("SELECT * FROM media WHERE use=1 ORDER BY id").fetchall()
    if not todo:
        raise ValueError(tr("movies.select_least_one_title"))
    listed = [f for r in con.execute("SELECT files FROM media") for f in json.loads(r["files"])]
    taken = {f["path"] for f in listed}
    if _gone(con, (f["path"] for r in todo for f in json.loads(r["files"]) if not f.get("disc"))):
        raise ValueError(tr("movies.some_files_changed_since_list_created"))
    b, old, target, done, twice = Builder(), set(), clean_rel(target), set(), []
    for r in todo:
        files = json.loads(r["files"])
        name, roots = _folder_name(r, files), {f["root"]: f.get("whole", True) for f in files if f["root"]}
        around = {}
        for root in sorted(roots):
            for f in con.execute(
                f"SELECT path,dir,name,ext,size FROM files WHERE {under(root)[0]} ORDER BY path", under(root)[1]
            ):
                around[f["path"]] = f, root
        for d in sorted({f["path"].rpartition("/")[0] for f in files if not f["root"]}):
            for f in con.execute(
                f"SELECT path,dir,name,ext,size FROM files WHERE {under(d)[0]} AND dir=? ORDER BY path",
                (*under(d)[1], d),
            ):
                around.setdefault(f["path"], (f, None))
        new_root = join(target or r["base"], name)
        steps = (_movie if r["kind"] == "movie" else _show)(r, files, around, name, new_root, taken, roots)
        for src, dst, size, own, main in sorted(steps, key=lambda s: not s[3] or bool(s[4])):
            if src not in done:
                done.add(src)
                b.move(src, dst, size, collide="skip" if own else "suffix", main=main)
        twice += [f["path"] for f in files if not f.get("disc") and f["path"] not in done]
        old |= set(roots)
    kept = _remove_old(b, old)
    scopes = json.loads(get_setting("media_scopes", "[]"))
    notes = [tr("movies.old_folders_stay_because", n=kept)] if kept else []
    if twice:
        notes.append(
            tr(
                "movies.files_stay_place_because",
                n=len(twice),
                file=twice[0],
            )
        )
    return b.save(
        "media",
        _plan_title(
            todo[0]["kind"], len(todo), scopes[0] if len(scopes) == 1 else tr("movies.folders_2", n=len(scopes))
        ),
        {"notes": notes + new_folder(target)},
    )


def _labels(files, stem_of):
    if get_setting("media_keep_names") == "1":
        return {f["path"]: split_name(f["path"].rpartition("/")[2])[0] for f in files}
    out, same = {}, Counter(stem_of(f) for f in files)
    for f in files:
        stem, cd = stem_of(f)
        size, edition = f["size"] if same[stem, cd] > 1 else "", f["edition"]
        if edition.startswith("{"):
            stem, edition = f"{stem} {edition.partition(' - ')[0]}", edition.partition(" - ")[2]
        new = " - ".join(filter(None, (stem, edition, size))) + (f" - cd{cd}" if cd else "")
        if new not in out.values():
            out[f["path"]] = new
    return out


def _beside(f, new):
    for path, stem in new.items():
        folder, _, name = path.rpartition("/")
        old = split_name(name)[0]
        if folder == f["dir"] and (side := naming.side_name(f["name"], old, stem)):
            return path, side
        if f["ext"] in parse.SUBTITLE and f["dir"].rpartition("/")[2] == old:
            return path, f"{stem}{naming.language(split_name(f['name'])[0])}.{f['ext']}"
    return None, None


def _movie(r, files, around, name, new_root, taken, roots):
    if files[0].get("disc"):
        for f, root in around.values():
            yield f["path"], new_root + f["path"][len(root) :], f["size"], True, None
        return
    new = _labels(files, lambda f: (name, f["cd"]))
    cds = {f["cd"]: f["path"] for f in files if f["path"] in new}
    twice = {f["path"]: "" for f in files if f["path"] not in new}
    used = {f"{new_root}/{n}.{split_name(p.rpartition('/')[2])[1]}" for p, n in new.items()}
    used |= {f"{new_root}/{side}" for f, _ in around.values() if (side := _beside(f, new)[1])}
    for f, root in around.values():
        if f["path"] in new:
            yield f["path"], f"{new_root}/{new[f['path']]}.{split_name(f['name'])[1]}", f["size"], True, None
        elif f["path"] not in taken and not _beside(f, twice)[0]:
            video, side = _beside(f, new)
            if not side and f["ext"] in parse.SUBTITLE and not parse.is_episode(f["name"]):
                i = parse.read(f["name"])
                video = cds.get(i.cd) if i.cd else next(iter(new)) if len(new) == 1 else None
                same = root or (
                    key(i.title) in (key(r["title"]), key(r["new_title"] or ""))
                    and i.year in (None, r["year"], r["new_year"])
                )
                side = video and same and f"{new[video]}{naming.language(split_name(f['name'])[0])}.{f['ext']}"
                side = side if f"{new_root}/{side}" not in used else None
            if side:
                used.add(f"{new_root}/{side}")
            if side or root:
                yield (
                    f["path"],
                    f"{new_root}/{side}" if side else new_root + f["path"][len(root) :],
                    f["size"],
                    bool(side),
                    video if side else next(iter(new), None),
                )


def _episode_names(r, files, folder):
    titles = json.loads(r["names"] or "{}")
    show = naming.folder(r["new_title"] or r["title"], r["new_year"] if r["new_title"] else r["year"])
    return _labels(
        files,
        lambda f: (
            naming.episode(
                show,
                f["s"],
                f["e"],
                " + ".join(filter(None, (titles.get(f"{f['s']}x{e}", "") for e in f["e"]))) or f["name"],
            ),
            None,
        ),
    )


def _show(r, files, around, name, new_root, taken, roots):
    new = _episode_names(r, files, name)
    season_of, in_dir, numbers = {}, {}, {}
    for f in files:
        season_of[f["path"]] = f["s"]
        for d in _up(f["path"].rpartition("/")[0], f["root"] or ""):
            in_dir.setdefault(d, set()).add(f["s"])
        numbers.setdefault((f["s"], tuple(f["e"])), []).append(f["path"])
    twice = {f["path"]: "" for f in files if f["path"] not in new}
    by_dir = {}
    for p, n in new.items():
        by_dir.setdefault(p.rpartition("/")[0], {})[p] = n
    place = lambda video: f"{new_root}/Season {season_of[video]:02}"
    for f, root in around.values():
        if f["path"] in new:
            yield f["path"], f"{place(f['path'])}/{new[f['path']]}.{split_name(f['name'])[1]}", f["size"], True, None
            continue
        if f["path"] in taken or _beside(f, twice)[0]:
            continue
        near = by_dir.get(f["dir"], {})
        video, side = _beside(f, near or (new if f["ext"] in parse.SUBTITLE else {}))
        if not side and f["ext"] in parse.SUBTITLE:
            i = parse.episode(f["name"])
            here = in_dir.get(f["dir"], {1})
            s = i.season if i.season is not None else next(iter(here)) if len(here) == 1 else 1
            found = (
                numbers.get((s, i.episodes))
                or (numbers.get((i.episodes[0] // 100, (i.episodes[0] % 100,))) if i.bare else None)
                or []
            )
            if len(found) == 1 and (root or found[0] in near):
                video, side = found[0], f"{new[found[0]]}{naming.language(split_name(f['name'])[0])}.{f['ext']}"
        if side:
            yield f["path"], f"{place(video)}/{side}", f["size"], True, video
        elif root:
            for d in _up(f["dir"], root):
                if len(in_dir.get(d, ())) == 1 and (d != root or not roots[root]):
                    yield (
                        f["path"],
                        f"{new_root}/Season {next(iter(in_dir[d])):02}{f['path'][len(d) :]}",
                        f["size"],
                        False,
                        None,
                    )
                    break
            else:
                yield f["path"], new_root + f["path"][len(root) :], f["size"], False, None


def _up(folder, root):
    while folder != root and len(folder) > len(root):
        yield folder
        folder = folder.rpartition("/")[0]
    if root:
        yield root


def _remove_old(b, roots):
    gone = {src for op, src, *_ in b.ops if op == "move"}
    used = {p for op, _, dst, _ in b.ops if op == "move" for p in _up(dst.rpartition("/")[0], dst.partition("/")[0])}
    kept = 0

    def empties(d):
        state, thumbs = 1, []
        for n, is_dir in storage.names(d):
            if is_dir and n.lower() in platforms.THUMBNAILS:
                thumbs.append(f"{d}/{n}")
            elif is_dir and skip_dir(n):
                state = state and 2
            elif not (empties(f"{d}/{n}") == 1 if is_dir else f"{d}/{n}" in gone):
                state = 0
        if state == 1 and d not in used:
            for t in thumbs:
                b.move(t, quarantine_dst(t))
            b.rmdir(d)
            return 1
        return state if d not in used else 0

    for root in sorted(r for r in roots if not any(r.startswith(f"{x}/") for x in roots)):
        try:
            kept += storage.of(root).has_folders and empties(root) == 2
        except OSError:
            continue
    return kept
