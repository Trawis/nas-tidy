import json
import os
import re

import core
import media
import plans
import pytest
import queries
from conftest import D, scan, tree, write  # noqa: F401
from media import match, naming, parse


@pytest.mark.parametrize(
    "name, title, year",
    [
        ("The.Matrix.1999.1080p.BluRay.x264-GROUP.mkv", "The Matrix", 1999),
        ("The.Third.Man.1949.DVDRip.XviD.avi", "The Third Man", 1949),
        ("Сталкер 1979 720p.mkv", "Сталкер", 1979),
        ("Où est la maison [2004] DVDRip.avi", "Où est la maison", 2004),
        ("Das Boot (The Boat) 1981.mkv", "Das Boot", 1981),
        ("Metropolis.1927.DVDRip.GERMAN.avi", "Metropolis", 1927),
        ("Apollo.13.1995.720p.mkv", "Apollo 13", 1995),
        ("1917.2019.2160p.UHD.BluRay.x265.mkv", "1917", 2019),
        ("2012.mkv", "2012", None),
        ("Blade.Runner.2049.2017.1080p.WEB-DL.mkv", "Blade Runner 2049", 2017),
        ("Dune.Part.Two.2024.2160p.WEB-DL.mkv", "Dune Part Two", 2024),
        ("Star Wars Episode IV - A New Hope (1977).mkv", "Star Wars Episode IV - A New Hope", 1977),
        ("Spider-Man.No.Way.Home.2021.IMAX.1080p.mkv", "Spider-Man No Way Home", 2021),
        ("(500) Days of Summer (2009).mkv", "(500) Days of Summer", 2009),
        ("S.W.A.T..2003.mkv", "S.W.A.T", 2003),
    ],
)
def test_film_names(name, title, year):
    assert parse.read(name)[:2] == (title, year)


@pytest.mark.parametrize(
    "name, title, season, episodes",
    [
        ("Breaking.Bad.S01E05.720p.BluRay.x264.mkv", "Breaking Bad", 1, (5,)),
        ("Friends.S02E12E13.The.One.After.the.Superbowl.mkv", "Friends", 2, (12, 13)),
        ("Friends.S01E05-06.720p.mkv", "Friends", 1, (5, 6)),
        ("24.S01E01.mkv", "24", 1, (1,)),
        ("5x10 - Buried.mkv", "", 5, (10,)),
        ("S6E02-Unwrapped.mkv", "", 6, (2,)),
        ("The.Office.US.S02E01.720p.mkv", "The Office US", 2, (1,)),
        ("Avatar - The Last Airbender - 1x01.mkv", "Avatar - The Last Airbender", 1, (1,)),
        ("www.site.com - Dexter.S01E01.avi", "Dexter", 1, (1,)),
        ("[Group] One Piece - 05 [720p].mkv", "One Piece", None, (5,)),
        ("Creme Brulee 05. Folge.avi", "Creme Brulee", None, (5,)),
        ("Příběhy z nemocnice 2. Staffel 04.avi", "Příběhy z nemocnice", 2, (4,)),
        ("Tick, Trick, Track - Temporada 3 - Capitulo 14.mp4", "Tick, Trick, Track", 3, (14,)),
        ("Long Way Home 03 od 10.avi", "Long Way Home", None, (3,)),
        ("Series 1920x1080.mkv", "Series", None, ()),
    ],
)
def test_episode_names(name, title, season, episodes):
    i = parse.episode(name)
    assert (i.title, i.season, i.episodes) == (title, season, episodes)


def files():
    return sorted(os.path.relpath(os.path.join(a, f), D).replace(os.sep, "/") for a, _, fs in os.walk(D) for f in fs)


def folders():
    return sorted(os.path.relpath(os.path.join(a, d), D).replace(os.sep, "/") for a, ds, _ in os.walk(D) for d in ds)


def run(kind, scope, paths, target=""):
    for p in paths:
        write(f"{scope}/{p}", p.encode())
    scan()
    before = files(), folders()
    media.read(scope, kind)
    pid = media.make_plan(target)["plan_id"]
    plans.apply_plan(dict(core.JOB), pid)
    after = [p.removeprefix(scope + "/") for p in files()], folders()
    plans.undo_plan(dict(core.JOB), pid)
    assert (files(), folders()) == before
    return after


def test_films_with_everything_that_belongs_to_them(tree):
    after, dirs = run(
        "movie",
        "v/Movies",
        [
            "The.Matrix.1999.1080p.BluRay-GRP/the.matrix.1999.1080p.mkv",
            "The.Matrix.1999.1080p.BluRay-GRP/subs.it.srt",
            "The.Matrix.1999.1080p.BluRay-GRP/Sample/sample.mkv",
            "The.Matrix.1999.1080p.BluRay-GRP/folder.jpg",
            "Cartoon/Peter Pan 1995.avi",
            "Cartoon/Peter Pan 1995.zh-Latn.srt",
            "Cartoon/Pokémon 2001.avi",
            "Cartoon/list.txt",
            "Dune (2021)/Dune.2021.1080p.mkv",
            "Dune (2021)/Dune.2021.2160p.mkv",
            "Ben-Hur (1959)/CD1/ben.avi",
            "Ben-Hur (1959)/CD2/ben.avi",
            "Metropolis (1927)/VIDEO_TS/VTS_01_1.VOB",
            "Metropolis (1927)/VIDEO_TS/VIDEO_TS.IFO",
            "Heat (1995)/Heat (1995).mkv",
            "IMG_20230512_101010.mp4",
        ],
    )
    assert after == sorted(
        [
            "The Matrix (1999)/The Matrix (1999).mkv",
            "The Matrix (1999)/The Matrix (1999).it.srt",
            "The Matrix (1999)/Sample/sample.mkv",
            "The Matrix (1999)/folder.jpg",
            "Cartoon/Peter Pan (1995)/Peter Pan (1995).avi",
            "Cartoon/Peter Pan (1995)/Peter Pan (1995).zh-Latn.srt",
            "Cartoon/Pokémon (2001)/Pokémon (2001).avi",
            "Cartoon/list.txt",
            "Dune (2021)/Dune (2021) - 1080p.mkv",
            "Dune (2021)/Dune (2021) - 2160p.mkv",
            "Ben-Hur (1959)/Ben-Hur (1959) - cd1.avi",
            "Ben-Hur (1959)/Ben-Hur (1959) - cd2.avi",
            "Metropolis (1927)/VIDEO_TS/VTS_01_1.VOB",
            "Metropolis (1927)/VIDEO_TS/VIDEO_TS.IFO",
            "Heat (1995)/Heat (1995).mkv",
            "IMG_20230512_101010.mp4",
        ]
    )
    assert not [d for d in dirs if "GRP" in d or "CD1" in d]


MOVIES = {
    1398: ("Сталкер", "Stalker", "1980-05-25", []),
    11: ("Amélie 2", "Amélie 2", "2017-11-01", []),
    12: ("Amélie", "Amélie", "2002-10-15", []),
    21: ("Dune", "Dune", "1984-12-14", []),
    22: ("Dune", "Dune", "2021-09-15", []),
    31: ("Зеркало", "Mirror", "1975-03-07", ["Zerkalo"]),
    41: ("../../etc/passwd", "../../etc/passwd", "1999-01-01", []),
}


@pytest.fixture()
def tmdb(tree, monkeypatch):
    sent = []

    def movie(i):
        o, t, d, _ = MOVIES[i]
        return {"id": i, "original_title": o, "title": t, "release_date": d, "original_language": "fr"}

    def get_json(url, headers=None, params=None, **_):
        sent.append((url, dict(params or {})))
        path = url.partition("/3")[2]
        if params.get("api_key") != "k" * 32:
            raise match.web._error("api.themoviedb.org doesn't accept the key", 401)
        if path == "/search/movie":
            hits = [
                i
                for i, m in MOVIES.items()
                if set(naming.key(params["query"]).split())
                & {w for t in (*m[:2], *m[3]) for w in naming.key(t).split()}
                and ("year" not in params or str(params["year"]) == m[2][:4])
            ]
            return {"results": [movie(i) for i in hits]}
        if path == "/search/tv":
            return {
                "results": [
                    {"id": 5, "original_name": "Crème Brûlée", "name": "Better Life", "first_air_date": "1987-01-10"}
                ]
            }
        if path == "/tv/5/season/1":
            return {"episodes": [{"episode_number": n, "name": f"Title: {n}?"} for n in (1, 2)]}
        if m := re.fullmatch(r"/movie/(\d+)", path):
            i = int(m[1])
            return (
                {**movie(i), "alternative_titles": {"titles": [{"title": t} for t in MOVIES[i][3]]}}
                if i in MOVIES
                else None
            )
        return None

    monkeypatch.setattr(match.web, "get_json", get_json)
    core.set_setting("media_source", "tmdb")
    core.set_setting("tmdb_key", "k" * 32)
    return sent


def look_up(kind, paths):
    for p in paths:
        write(f"v/{p}")
    scan()
    media.read("v", kind)
    job = dict(core.JOB)
    match.lookup(job)
    return {r["example"][2:]: r for r in media.rows()["rows"]}


def test_how_sure_it_is_and_why(tmdb):
    r = look_up(
        "movie",
        [
            "Stalker (1979).avi",
            "Amelie 2002.avi",
            "Dune.mkv",
            "Dune 2021.mkv",
            "Zerkalo 1975.avi",
            "Holiday Rome 2019.mp4",
            "Matrix {tmdb-22} 2021.mkv",
        ],
    )
    got = {k: (v["confidence"], v["new_title"], v["new_year"], v["reason"], v["use"]) for k, v in r.items()}
    assert got["Stalker (1979).avi"][:3] == ("High", "Stalker", 1980)
    assert got["Amelie 2002.avi"][:3] == ("High", "Amélie", 2002)
    assert got["Dune.mkv"][0] == "Medium" and not got["Dune.mkv"][4]
    assert got["Dune 2021.mkv"][:3] == ("High", "Dune", 2021)
    assert got["Zerkalo 1975.avi"][:3] == ("High", "Zerkalo", 1975)
    assert got["Holiday Rome 2019.mp4"][:2] == ("Low", None)


def test_nothing_private_is_sent(tmdb):
    look_up("movie", ["Private/Metropolis.1927.DVDRip-GROUP.avi", "Dune.2021.mkv"])
    text = json.dumps(tmdb)
    assert "Metropolis" in text and not [w for w in ("Private", "GROUP", "DVDRip", ".avi", ".mkv", "v/") if w in text]
    tmdb.clear()
    media.read("v", "movie")
    media.make_plan()
    assert not tmdb
    media.update({"ids": [r["id"] for r in media.rows()["rows"] if r["title"] == "Metropolis"], "use": False})
    con = core.db()
    con.execute("DELETE FROM media_cache")
    con.commit()
    con.close()
    match.lookup(dict(core.JOB))
    assert tmdb and "Metropolis" not in json.dumps(tmdb)
    core.backup()
    with open(core.backups()[-1], "rb") as f:
        assert b"k" * 32 not in f.read()


def test_hostile_title_is_only_a_name(tmdb):
    r = look_up("movie", ["etc passwd 1999.mkv"])["etc passwd 1999.mkv"]
    match.choose(r["id"], "41")
    plans.apply_plan(dict(core.JOB), media.make_plan()["plan_id"])
    assert files() == ["v/etc-passwd (1999)/etc-passwd (1999).mkv"]


def test_a_video_that_was_left_out_stays(tree):
    after, _ = run("movie", "v/M", ["Fargo.mkv", "Fargo.it.srt", "Fargo-trailer.mkv", "Fargo S01E01.mkv", "Heat.mkv"])
    assert after == [
        "Fargo S01E01.mkv",
        "Fargo/Fargo-trailer.mkv",
        "Fargo/Fargo.it.srt",
        "Fargo/Fargo.mkv",
        "Heat/Heat.mkv",
    ]


def test_the_same_episode_twice(tree):
    for p in (
        "v/A/Show Y/Show.Y.S01E01.mkv",
        "v/A/Show Y/Show.Y.S01E01.srt",
        "v/B/Show.Y.S01E01.avi",
        "v/B/Show.Y.S01E01.srt",
    ):
        write(p, p.encode())
    scan()
    media.read(["v/A", "v/B"], "show")
    (r,) = media.rows()["rows"]
    assert media.episodes(r["id"])["files"][0]["to"] == "Season 01/Show Y - S01E01"
    plans.apply_plan(dict(core.JOB), media.make_plan()["plan_id"])
    assert files() == [
        "v/A/Show Y/Season 01/Show Y - S01E01.mkv",
        "v/A/Show Y/Season 01/Show Y - S01E01.srt",
        "v/B/Show.Y.S01E01.avi",
        "v/B/Show.Y.S01E01.srt",
    ]


def _movie_plan(scope):
    scan()
    left = media.read(scope, "movie")["left"]
    pid = media.make_plan()["plan_id"]
    return left, {o["src"]: o["dst"] for o in queries.plan_detail(pid)["ops"] if o["op"] == "move"}


def test_home_videos_and_homes(tree):
    for n in (
        "v/Trip/Jumping.mp4",
        "v/Trip/IMG_20230701.jpg",
        "homes/anna/M/Alien.1979.mkv",
        "homes/mark/Alien.1979.mkv",
    ):
        write(n, n.encode())
    left, moves = _movie_plan(["v", "homes"])
    assert left == 1 and moves == {
        "homes/anna/M/Alien.1979.mkv": "homes/anna/M/Alien (1979)/Alien (1979).mkv",
        "homes/mark/Alien.1979.mkv": "homes/mark/Alien (1979)/Alien (1979).mkv",
    }
