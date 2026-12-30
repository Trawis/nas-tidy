import functools
import re
from collections import Counter

from core import JOB, split_name
from i18n import tr
from names import CAMERA
from storage import join
from storage.paths import home_of, top_of

from media import parse
from media.naming import key
from media.parse import Info

_DISC_DIR = re.compile(r"(?:cd|disc|disk|dvd|part|pt)[ ._-]?(\d)", re.I)
_COMMON = set(
    """all anime akcija akcioni action backup classic classics comedies comedy crtaci crtani crtici cartoon
    cartoons cela cijela complete deca djeca decije djecje djecji decji divx dokumentarac dokumentarci dokumentarni documentaries
    documentary domaca domace domaci domaca done download downloads drama drame dvd dvdrip epska ex fantastika family fantasy film
    films filmovi filmova gledano hd hevc hdd hdtv horor horror horori igrani incomplete
    kids kino klasici komedija komedije koncerti kratki krimi kolekcija library master media mix mkv avi mp4 movie movies
    new nova nove novi novo old ostalo other others pogledano porodicni preuzimanja ratni razno sci fi sd serija serijal
    serije serial serials series show shows skidanje skinuti skinuto sport stare stari staro strane strani strano sve temp tmp torrent torrents
    triler trileri thriller thrillers tv uhd unsorted unwatched usb video videos videoteka war watch watched western westerni x264 x265
    xvid yu zbirka 3d 4k 720p 1080p 2160p bluray blu ray misc""".split()
)
_FILL = set("a an and by for i la my na od of sa the to u za".split())
_MANY = set(
    "collection kolekcija zbirka trilogy trilogija saga movies filmovi films serije shows downloads preuzimanja torrents".split()
)


def is_common(name):
    if re.match(r"\d{1,4}[ ._(\[]+(19|20)\d\d(?!\d)", name):
        return False
    if re.fullmatch(r"\W*(?:(?:18|19|20)\d\d|\d+\s*-\s*\d+|\w|\w\s*-\s*\w)\W*", name):
        return not re.fullmatch(r"\d", name)
    words = {w for w in key(name).split() if not w.isdigit()}
    return bool(_MANY & words) or bool(_COMMON & words) and words <= _COMMON | _FILL


def _within(a, b):
    a, b = key(a), key(b)
    return bool(a) and f" {a} " in f" {b} "


def _related(file, folder):
    a, b = key(file), key(folder)
    return (
        _within(file, folder)
        or _within(folder, file)
        or not re.search(r"[aeiou]", a)
        or a in ("movie", "film", "video")
        or bool({w for w in a.split() if len(w) > 2} & {w for w in b.split() if len(w) > 2} - {"the"})
    )


def _code(title, folder):
    a = key(title).replace(" ", "")
    return not re.search(r"[aeiou]", a) or (len(a) > 1 and a == "".join(w[0] for w in key(folder).split()))


def videos(scope, rows, left=()):
    for i, r in enumerate(rows):
        if r["ext"] not in parse.VIDEO or (r["ext"] == "ts" and r["size"] < 10 << 20):
            continue
        if i % 50 == 0 and JOB["name"] == "plan" and JOB["running"]:
            JOB["message"] = tr("movies.finding_titles_file", n=i, total=len(rows))
            if JOB["cancel"]:
                raise RuntimeError(tr("common.stopped"))
        rel = r["path"][len(scope) + 1 :]
        if parse.is_extra(rel):
            if left != () and ("/" not in rel or rel.split("/")[0].lower() in parse.EXTRA_DIRS):
                left.append((r["path"], tr("movies.extra_name_folder")))
            continue
        yield r, rel.split("/")[:-1]


def _up(folder, top):
    while folder != top and len(folder) > len(top):
        yield folder
        folder = folder.rpartition("/")[0]


def _titles_inside(found, scope):
    inside = {}
    for f in found:
        for d in (*_up(f["dir"], scope), scope):
            inside.setdefault(d, set()).add(f["key"])
    return inside


def _merge(groups):
    out = {}
    for (name, year), files in sorted(groups.items(), key=lambda g: (g[0][0], g[0][1] is None)):
        years = [y for n, y in out if n == name]
        out.setdefault((name, years[0] if year is None and len(years) == 1 else year), []).extend(files)
    return out


def _films(scope, rows, left):
    found, discs = [], {}
    photos = {r["dir"] for r in rows if r["ext"] in ("jpg", "jpeg", "heic") and CAMERA.match(r["name"])}
    for r, dirs in videos(scope, rows, left):
        disc = next((i for i, d in enumerate(dirs) if d.lower() in parse.DISC_DIRS), None)
        if disc is None and parse.DISC_FILE.fullmatch(r["name"]):
            disc = len(dirs)
        if disc is not None:
            own = join(scope, *dirs[:disc])
            if own != scope and own not in discs:
                discs[own] = True
                i = parse.read(dirs[disc - 1])
                found.append(
                    {
                        "path": own,
                        "dir": own,
                        "info": i,
                        "disc": "DVD" if r["ext"] == "vob" else "BluRay",
                        "key": key(i.title),
                    }
                )
            continue
        why = parse.why_private(r["name"]) or (
            tr("movies.looks_like_episode")
            if parse.is_episode(r["name"]) or any(parse.season(d)[0] is not None for d in dirs)
            else tr("movies.next_photos_camera")
            if r["dir"] in photos
            else None
        )
        info = parse.read(split_name(r["name"])[0] + ".mkv")
        if not why and (not info.title or (r["ext"] == "iso" and not info.year)):
            why = tr("movies.disc_image_without_year") if r["ext"] == "iso" else tr("movies.no_title_name")
        if why:
            left.append((r["path"], why))
            continue
        own, cd = r["dir"], info.cd
        if own != scope and (m := _DISC_DIR.fullmatch(own.rpartition("/")[2])):
            own, cd = own.rpartition("/")[0], cd or int(m[1])
            whole = parse.read(own.rpartition("/")[2])
            if whole.title and not is_common(own.rpartition("/")[2]):
                info = info._replace(title=whole.title, year=whole.year or info.year)
        found.append({"path": r["path"], "dir": own, "info": info, "cd": cd, "key": key(info.title)})
    return found


def _with_folder(info, above, name, alone):
    release = alone and above.title and bool(parse.SCENE.search(name))
    if (
        alone
        and not info.year
        and (release or (above.year and _related(info.title, above.title)))
        or (release and key(info.title).endswith(f" {key(above.title)}"))
    ):
        info = info._replace(title=above.title, year=above.year or info.year)
    if key(info.title) == key(above.title):
        info = info._replace(
            title=max(above.title, info.title, key=lambda t: (not t.islower(), " " in t, not t.isascii()))
        )
    return info


def movies(scope, rows, left):
    found = _films(scope, rows, left)
    inside, named, beside = (
        _titles_inside(found, scope),
        {},
        {r["dir"] for r in rows if r["ext"] in (*parse.SUBTITLE, "nfo", "jpg", "png")},
    )
    groups = {}
    for f in found:
        own = f["dir"]
        name = own.rpartition("/")[2]
        above = named[own] if own in named else named.setdefault(own, parse.read(name))
        alone = len(inside[own]) == 1 and not is_common(name)
        info = _with_folder(f["info"], above, name, alone)
        related = _related(info.title, above.title)
        mine = f.get("disc") or (alone and "/" in own and (related if own == scope else related or own in beside))
        groups.setdefault((key(info.title), info.year, bool(f.get("disc"))), []).append(
            {
                "path": f["path"],
                "root": own if mine else None,
                "base": own.rpartition("/")[0] if mine else own,
                "title": info.title,
                "cd": f.get("cd"),
                "size": info.size,
                "edition": info.edition,
                "ids": {**(above.ids if mine else {}), **info.ids},
                "tags": info.tags or (above.tags if mine else ""),
                "name": "",
                **({"disc": f["disc"]} if f.get("disc") else {}),
            }
        )
    both = {k[:2] for k in groups if not k[2]} & {k[:2] for k in groups if k[2]}
    return [
        _title(
            files,
            year,
            why="" if year or any(f["ids"] for f in files) else tr("movies.no_year_may_be_home"),
            disc=files[0]["disc"] if disc and (name, year) in both else "",
        )
        for (name, year, disc), files in groups.items()
    ]


def _title(files, year, alt="", why="", disc=""):
    names = Counter(f.pop("title") for f in files)
    title = max(names, key=lambda t: (not t.islower(), not t.isascii(), names[t]))
    bases = Counter(f.pop("base") for f in sorted(files, key=lambda f: f["root"] is None))
    owned = Counter(f["root"] for f in files if f["root"])
    base = owned.most_common(1)[0][0].rpartition("/")[0] if owned else bases.most_common(1)[0][0]
    return {
        "title": title[0].upper() + title[1:] if title.islower() else title,
        "year": year,
        "files": files,
        "base": base,
        "alt": alt,
        "reason": why,
        "disc": disc,
    }


def together(titles, kind):
    out = {}
    for t in sorted(titles, key=lambda t: t["year"] is None):
        same = out.setdefault((home_of(f"{t['base']}/") or top_of(t["base"]), key(t["title"]), t["disc"]), [])
        other = [o for o in same if t["year"] == o["year"] or (t["year"] is None and kind != "movie")]
        if len(other) == 1:
            other[0]["files"] += t["files"]
            other[0]["reason"] = other[0]["reason"] or t["reason"]
        else:
            same.append(t)
    return [t for same in out.values() for t in same]


def _is_film(stem, folder):
    return bool(
        re.search(r"\((?:19|20)\d\d\)", folder)
        and re.fullmatch(re.escape(folder) + r"(?: - (?:\d{3,4}p|cd\d|\D.*))?", stem)
    )


@functools.lru_cache(4096)
def _folder(name, parent):
    season, info = parse.season(name)
    if season is None and parent and not is_common(parent):
        m = re.fullmatch(r"(.*?)[ ._-]*(\d{1,2}|(?:19|20)\d\d)", name)
        if m and (not m[1] or key(m[1]) == key(parse.season(parent)[1].title)):
            return int(m[2]), Info()
    return season, info


def _episodes(scope, rows, left, anime):
    found, scope_name = [], scope.rpartition("/")[2]
    alone = {d for d, n in Counter(r["dir"] for r, _ in videos(scope, rows)).items() if n == 1}
    for r, dirs in videos(scope, rows, left):
        if parse.DISC_FILE.fullmatch(r["name"]) or any(d.lower() in parse.DISC_DIRS for d in dirs):
            left.append((r["path"], tr("movies.part_dvd_blu_ray")))
            continue
        if dirs and _is_film(split_name(r["name"])[0], dirs[-1]):
            left.append((r["path"], tr("movies.looks_like_movie")))
            continue
        season, named, up = None, Info(), len(dirs)
        info = (parse.anime if anime else parse.episode)(r["name"])
        if (
            info.season is None
            and dirs
            and r["dir"] in alone
            and re.search(r"s\d{1,4}[ ._]?e\d|\d{1,2}x\d\d", dirs[-1], re.I)
            and (above := parse.episode(dirs[-1] + ".")).episodes
            and above.season is not None
        ):
            info = above
        while up and not (info.title and key(dirs[up - 1]) == key(info.title)):
            if not _DISC_DIR.fullmatch(dirs[up - 1]):
                s, i = _folder(dirs[up - 1], dirs[up - 2] if up > 1 else scope_name)
                if s is None:
                    break
                season, named = s if season is None else season, named if named.title else i
            up -= 1
        folder = dirs[up - 1] if up else scope_name
        about = Info() if is_common(folder) else _folder(folder, "")[1]
        if info.bare and key(split_name(r["name"])[0]) == key(about.title):
            info = info._replace(episodes=())
        why = parse.why_private(r["name"]) or (None if info.episodes else tr("movies.no_episode_number"))
        if why:
            left.append((r["path"], why))
            continue
        found.append(
            {
                "path": r["path"],
                "name": r["name"],
                "dir": r["dir"],
                "show": join(scope, *dirs[:up]),
                "info": info,
                "season": season,
                "named": named,
                "about": about,
            }
        )
    return found


def shows(scope, rows, left, anime=False):
    found = _name_shows(_episodes(scope, rows, left, anime), left)
    _read_numbers(found, anime)
    inside, videos_in = _titles_inside(found, scope), Counter(f["show"] for f in found)
    groups, at = {}, {}
    for f in found:
        f["many"] = videos_in[f["show"]] > 1
        f["root"], f["whole"] = _root(f, inside, scope)
        at.setdefault((f["root"] or f["show"], f["key"]), Counter())[f["year"]] += f["year"] is not None
    for f in found:
        years = at[f["root"] or f["show"], f["key"]]
        f["year"] = max(years, key=lambda y: (years[y], -(y or 9999))) if any(years.values()) else None
        groups.setdefault((f["key"], f["year"]), []).append(f)
    out = []
    for (_, year), files in _merge(groups).items():
        alt = next((f["alt"] for f in files if f["alt"]), "")
        why = next((f["why"] for f in files if f["why"]), "")
        ids = {k: v for f in files for k, v in {**f["about"].ids, **f["named"].ids, **f["info"].ids}.items()}
        tags = next((f[x].tags for f in files for x in ("about", "named") if f[x].tags), "")
        out.append(
            _title(
                [
                    {
                        "path": f["path"],
                        "s": f["s"],
                        "e": f["e"],
                        "root": f["root"],
                        "whole": f["whole"],
                        "size": f["info"].size,
                        "edition": "",
                        "name": f["info"].name,
                        "ids": ids,
                        "tags": tags,
                        "title": f["title"],
                        "base": f["root"].rpartition("/")[0] if f["root"] else f["show"],
                        **({"count": f["e"]} if f.get("count") else {}),
                    }
                    for f in files
                ],
                year,
                alt,
                why,
            )
        )
    return out


def _name_shows(found, left):
    in_folder, out = {}, []
    for f in found:
        in_folder.setdefault(f["show"], set()).add(key(f["info"].title))
    for f in found:
        info, folders = f["info"], [i for i in (f["about"], f["named"]) if i.title]
        same = next((i for i in folders if _within(i.title, info.title) or _within(info.title, i.title)), None)
        f["alt"], titles = "", in_folder[f["show"]] - {""}
        if len(titles) > 1 and f["about"].title and f["dir"] != f["show"] and not same:
            f["alt"], info = info.title, info._replace(title="")
        elif info.title and not same and folders and len(titles) == 1:
            if _code(info.title, folders[0].title):
                info = info._replace(title="")
            else:
                f["alt"] = folders[0].title
        if not info.title or (same and key(re.sub(r" (?:US|UK|AU|NZ|CA)$", "", same.title)) == key(info.title)):
            best = same or next(iter(folders), None)
            if not best:
                left.append((f["path"], tr("movies.no_show_name_neither")))
                continue
            f["title"] = max(
                best.title, info.title or best.title, key=lambda t: (not t.islower(), not t.isupper(), t == best.title)
            )
        else:
            f["title"] = info.title
        f["key"] = key(f["title"])
        f["year"] = info.year or next(
            (i.year for i in folders if i.year and (i is same or not info.title or f["alt"])), None
        )
        out.append(f)
    return out


def _read_numbers(found, anime):
    groups = {}
    for f in found:
        f["s"], f["e"], f["why"] = f["info"].season, list(f["info"].episodes), ""
        if f["s"] is None and anime:
            f["count"], f["s"] = f["season"] is None, 1 if f["season"] is None else f["season"]
        elif f["s"] is None and f["info"].pair:
            a, b = f["info"].pair
            if f["season"] is not None and f["season"] != a:
                f["s"], f["e"] = f["season"], list(range(a, b + 1))
            else:
                f["s"], f["e"] = a, [b]
                f["why"] = (
                    ""
                    if f["season"] == a
                    else tr(
                        "movies.can_mean_season_episode",
                        a=a,
                        b=b,
                    )
                )
        elif f["s"] is None:
            groups.setdefault((f["dir"], f["key"]), []).append(f)
    for files in groups.values():
        bare = [f for f in files if f["info"].bare]
        numbers, season = {f["e"][0] for f in bare}, files[0]["season"]
        low = any(not f["info"].bare for f in files)
        split = (
            bool(numbers)
            and not low
            and all(1 <= n % 100 <= 40 for n in numbers)
            and (all(n // 100 == season for n in numbers) if season is not None else any(n % 100 <= 3 for n in numbers))
        )
        for f in files:
            n = f["e"][0]
            f["s"] = season
            if f["info"].bare and split and not f["name"].startswith("["):
                f["s"], f["e"] = n // 100, [x % 100 for x in f["e"]]
            elif f["info"].bare and not low and season is None and 1 <= n % 100 <= 40:
                f["why"] = tr(
                    "movies.can_mean_episode_season",
                    number=n,
                    season=n // 100,
                    episode=n % 100,
                )
            if f["s"] is None:
                f["s"] = 1


def _root(f, inside, scope):
    only = lambda d: len(inside.get(d, ())) == 1
    show, name = f["show"], f["show"].rpartition("/")[2]
    related = _related(f["title"], f["about"].title) if f["about"].title else False
    if (
        "/" in show
        and only(show)
        and not is_common(name)
        and (related or not f["info"].title or (show != scope and (f["dir"] != show or f["many"])))
    ):
        while (
            (up := show.rpartition("/")[0]) != scope
            and up.startswith(scope + "/")
            and only(up)
            and key(_folder(up.rpartition("/")[2], "")[1].title) == f["key"]
        ):
            show = up
        return show, True
    for d in reversed(list(_up(f["dir"], f["show"]))):
        if only(d):
            return d, False
    return None, False
