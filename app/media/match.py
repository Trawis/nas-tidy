import difflib
import json
import re
import time
import urllib.parse

import web
from core import JOB, get_setting, log, with_db
from i18n import tr
from names import scripts

from media import naming
from media.base import Match
from media.imdb import Imdb
from media.naming import key
from media.omdb import Omdb
from media.parse import COUNTRIES
from media.tmdb import Tmdb
from media.tvdb import Tvdb
from media.tvmaze import TvMaze

SOURCES = {"imdb": Imdb(), "tmdb": Tmdb(), "tvdb": Tvdb(), "tvmaze": TvMaze(), "omdb": Omdb()}
KEEP_DAYS = 30


def _asker(con, source):
    params_, headers = source.login(get_setting(f"{get_setting('media_source')}_key")) if source.needs_key else ({}, {})

    def ask(path, **params):
        url = f"{source.address}{path}?{urllib.parse.urlencode(sorted(params.items()))}"
        r = con.execute("SELECT body FROM media_cache WHERE key=?", (url,)).fetchone()
        if r:
            return json.loads(r["body"])
        answer = web.get_json(source.address + path, headers, {**params, **params_}, stopped=lambda: JOB["cancel"])
        con.execute(
            "INSERT OR REPLACE INTO media_cache(key,body,fetched) VALUES(?,?,?)", (url, json.dumps(answer), time.time())
        )
        con.commit()
        time.sleep(source.pause)
        return answer

    return ask


def _asked(r):
    return "movie" if r["kind"] == "movie" else "show"


def _source(kind):
    source = SOURCES.get(get_setting("media_source"))
    if not source:
        raise ValueError(tr("movies.choose_source_under_look"))
    if kind not in source.kinds:
        raise ValueError(tr("movies.only_tv_shows_choose", source=source.name))
    if source.download and not source.data():
        raise ValueError(tr("movies.download_title_list_first", source=source.name))
    return source


def _key(title):
    return re.sub(r"^(?:the|an?) (?=.)", "", key(title))


def _same(title, m):
    names, head, land = {_key(t) for t in (m.title, m.original, *m.others)}, *_country(title)
    return _key(title) in names or bool(land) and _key(head) in names and m.country in ("", land)


def _country(title):
    head, _, land = title.rpartition(" ")
    return (head, land) if head and land in COUNTRIES else (title, "")


def _likeness(title, m):
    return max(difflib.SequenceMatcher(None, _key(title), _key(t)).ratio() for t in (m.title, m.original, *m.others))


def _known(same):
    best = max(same, key=lambda m: m.votes, default=None)
    if best and best.votes >= 100 and all(m is best or m.votes * 20 < best.votes for m in same):
        return [best]
    return same


def judge(kind, title, year, found, anime=False):

    def several(n):
        if kind == "movie":
            return tr("movies.movies_title", n=n)
        return tr("movies.shows_title", n=n)

    same = [m for m in found if _same(title, m)]
    if anime:
        same = [m for m in same if m.country.startswith("JP")] or same
    if year:
        close = _known([m for m in same if m.year and abs(m.year - year) <= 1])
        close.sort(key=lambda m: abs(m.year - year))
        if len(close) == 1:
            return (
                close[0],
                "High",
                "" if close[0].year == year else tr("movies.year_but_file_says", year=close[0].year, wanted=year),
            )
        if close:
            return close[0], "Medium", several(len(close))
        if same:
            return (
                same[0],
                "Low",
                tr("movies.year_but_file_says", year=same[0].year or "?", wanted=year),
            )
    elif len(_known(same)) == 1:
        sure = kind == "show" and len(same) == 1
        return (
            _known(same)[0],
            "High" if sure else "Medium",
            ""
            if sure
            else tr("movies.name_no_year")
            if len(same) == 1
            else several(len(same)) + ". " + tr("movies.best_known"),
        )
    elif same:
        return (
            same[0],
            "Medium" if found[0] is same[0] else "Low",
            several(len(same)),
        )
    if not found:
        return None, "Low", tr("movies.not_found")
    best = max(found, key=lambda m: (_likeness(title, m), bool(year) and m.year == year))
    if year and best.year == year and _likeness(title, best) >= 0.85:
        return best, "Medium", tr("movies.title_only_similar")
    return best, "Low", tr("movies.title_different")


def _find(ask, source, r, files):
    kind, title, year = _asked(r), r["title"], r["year"]
    for scheme, value in {k: v for f in files for k, v in f["ids"].items()}.items():
        m = source.by_id(ask, kind, scheme, value)
        if m and (_same(title, m) or m.year == year or _likeness(title, m) > 0.6):
            return [m], m, "High", ""
    found = source.search(ask, kind, title, year)
    head, land = _country(title)
    for text in ([title] if year and kind == "movie" else []) + ([head] if land else []):
        if not any(_same(title, m) for m in found):
            found += [m for m in source.search(ask, kind, text) if m.id not in {f.id for f in found}]
    if not any(_same(title, m) for m in found):
        found = [m._replace(others=source.titles(ask, kind, m)) for m in found[:3]] + found[3:]
    found = found[:10]
    best, sure, why = judge(kind, title, year, found, r["kind"] == "anime")
    if sure == "Low" and r["alt"]:
        other = _find(ask, source, {**dict(r), "title": r["alt"], "alt": ""}, [])
        if other[2] != "Low":
            return other
    return found, best, sure, why


def _ids(con, source, ask, kind, m):
    wanted = get_setting("media_id")
    if not wanted or wanted in m.ids:
        return m.ids
    ids = source.ids(ask, kind, m)
    if wanted == "tvdb" and kind == "show" and wanted not in ids and "imdb" in ids:
        other = SOURCES["tvmaze"].by_id(_asker(con, SOURCES["tvmaze"]), kind, "imdb", ids["imdb"])
        ids = {**(other.ids if other else {}), **ids}
    return ids


def _count(ask, source, m, files):
    counted, order, season = [f for f in files if f.get("count")], [], 1
    last = max((n for f in counted for n in f["count"]), default=0)
    while m and len(order) < last and season < 100 and (listed := source.episodes(ask, m, season)):
        order += [(season, e) for e in sorted(listed)]
        season += 1
    for f in counted:
        places = [order[n - 1] for n in f["count"] if 0 < n <= len(order)]
        same = len(places) == len(f["count"]) and len({s for s, _ in places}) == 1
        f["s"], f["e"] = (places[0][0], [e for _, e in places]) if same else (1, f["count"])


def _seasons(con, r):
    return {
        f["s"]
        for x in con.execute("SELECT title,files FROM media WHERE kind=?", (r["kind"],))
        if key(x["title"]) == key(r["title"])
        for f in json.loads(x["files"])
    }


def _not_listed(missing):
    return tr("movies.episode_list_doesnt", names=", ".join(missing[:3]) + ("…" if len(missing) > 3 else ""))


def _episodes(ask, source, m, files, others=()):
    _count(ask, source, m, files)
    names, missing, aired, have = {}, [], {}, {f["s"] for f in files}
    whole = (have | set(others)) - {0}
    between = range(min(whole, default=0), max(whole, default=0) + 1)
    for season in sorted(have | set(between if len(between) < 60 else ())):
        listed = source.episodes(ask, m, season)
        if listed and season:
            aired[season] = sorted(listed)
        for e in sorted({e for f in files if f["s"] == season for e in f["e"]}):
            if listed is not None and e not in listed:
                missing.append(f"S{season:02}E{e:02}")
            elif listed:
                names[f"{season}x{e}"] = listed[e]
    return names, missing, aired


def _script(names, title):
    return {k: naming.pick_title(title, v, v) for k, v in names.items() if v.isascii() or scripts(v)}


def _take(con, r, found, m, sure, why, names=None, ids=None, files=(), aired=None):
    if sure == "Low":
        m, names, ids = None, None, None
    if not m:
        _count(None, None, None, files)
    con.execute(
        "UPDATE media SET files=? WHERE id=? AND kind='anime'", (json.dumps(files, ensure_ascii=False), r["id"])
    )
    con.execute("UPDATE media SET aired=? WHERE id=?", (json.dumps(aired) if m and aired else None, r["id"]))
    con.execute(
        "UPDATE media SET source=?, matches=?, match_id=?, confidence=?, reason=?, new_title=?, new_year=?, names=?, ids=?, "
        "use=? WHERE id=?",
        (
            get_setting("media_source"),
            json.dumps([f._replace(others=()) for f in found], ensure_ascii=False),
            m and m.id,
            sure,
            why,
            m and naming.pick_title(r["title"], m.original, m.title),
            m and m.year,
            json.dumps(names or {}, ensure_ascii=False),
            json.dumps(ids or {}),
            int(sure not in ("Medium", "Low")),
            r["id"],
        ),
    )
    con.commit()


@with_db
def lookup(con, job):
    todo = con.execute("SELECT * FROM media WHERE use=1 ORDER BY id").fetchall()
    if not todo:
        raise ValueError(tr("movies.select_least_one_title"))
    source = _source(_asked(todo[0]))
    con.execute("DELETE FROM media_cache WHERE fetched<?", (time.time() - KEEP_DAYS * 86400,))
    con.commit()
    ask, failed, sure_ones = _asker(con, source), 0, 0

    def edited(r):
        now = con.execute("SELECT * FROM media WHERE id=?", (r["id"],)).fetchone()
        return not now or any(now[k] != r[k] for k in ("title", "year", "files", "match_id", "use"))

    job["cancellable"], job["total"] = True, len(todo)
    for i, r in enumerate(todo):
        if job["cancel"]:
            break
        job["message"] = tr("movies.looking_up_title", n=i + 1, total=len(todo), title=r["title"])
        files = json.loads(r["files"])
        try:
            found, m, sure, why = _find(ask, source, r, files)
            names, missing, aired = (
                _episodes(ask, source, m, files, _seasons(con, r)) if m and _asked(r) == "show" else ({}, [], {})
            )
            if missing:
                sure = "Low" if sure == "Low" or len(missing) > 2 else "Medium"
                why = ". ".join(
                    filter(
                        None,
                        (
                            why,
                            _not_listed(missing),
                        ),
                    )
                )
            if edited(r):
                continue
            _take(
                con,
                r,
                found,
                m,
                sure,
                why,
                _script(names, r["title"]),
                m and sure != "Low" and _ids(con, source, ask, _asked(r), m),
                files,
                aired,
            )
            failed, sure_ones = 0, sure_ones + (sure == "High")
        except web.WebError as e:
            failed += 1
            if e.code in (401, 403, 429) or failed == 3:
                raise RuntimeError(str(e)) from None
            if not edited(r):
                con.execute("UPDATE media SET confidence='Low', reason=?, use=0 WHERE id=?", (str(e), r["id"]))
                con.commit()
        except (KeyError, TypeError, ValueError, AttributeError) as e:
            log.warning("%s: strange answer for a title: %s", source.name, type(e).__name__)
            if not edited(r):
                con.execute(
                    "UPDATE media SET confidence='Low', reason=?, use=0 WHERE id=?",
                    (tr("movies.sent_answer_cant_read", source=source.name), r["id"]),
                )
                con.commit()
        finally:
            job["done"] = i + 1
    job["message"] = (tr("movies.stopped") + " " if job["cancel"] else "") + tr(
        "movies.titles_sure_match", n=sure_ones, total=job["done"]
    )


def _row(con, rid):
    r = con.execute("SELECT * FROM media WHERE id=?", (int(rid),)).fetchone()
    if not r:
        raise ValueError(tr("movies.title_isnt_list_any"))
    return r


@with_db
def search(con, rid, text):
    r = _row(con, rid)
    kind, source = _asked(r), _source(_asked(r))
    m = re.fullmatch(r"(.*?)[ (]*\b((?:18|19|20)\d\d)\)?\s*", text.strip())
    title, year = (m[1], int(m[2])) if m and m[1].strip() else (text.strip(), None)
    if not title:
        raise ValueError(tr("movies.enter_title_search"))
    ask = _asker(con, source)
    found = (source.search(ask, kind, title, year) or source.search(ask, kind, title))[:10]
    if not found:
        raise ValueError(tr("movies.no_title_like", source=source.name))
    con.execute(
        "UPDATE media SET source=?, matches=?, match_id=NULL, confidence='Low', reason=? WHERE id=?",
        (
            get_setting("media_source"),
            json.dumps(found, ensure_ascii=False),
            tr("movies.titles_found_choose_one", n=len(found)),
            r["id"],
        ),
    )
    con.commit()
    return {"matches": len(found)}


@with_db
def choose(con, rid, match_id):
    r = _row(con, rid)
    found = [Match(*x) for x in json.loads(r["matches"] or "[]")]
    m = next((x for x in found if x.id == str(match_id)), None)
    names, why, ids, aired, files = {}, "", {}, {}, json.loads(r["files"])
    if m:
        source = _source(_asked(r))
        ask = _asker(con, source)
        ids = _ids(con, source, ask, _asked(r), m)
    if m and _asked(r) == "show":
        names, missing, aired = _episodes(ask, source, m, files, _seasons(con, r))
        why = _not_listed(missing) if missing else ""
    _take(
        con,
        r,
        found,
        m,
        "Picked" if m else None,
        why or ("" if m else tr("movies.name_files_used")),
        _script(names, r["title"]),
        ids,
        files,
        aired,
    )
    return {"ok": True}
