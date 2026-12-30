import difflib
import gzip
import io
import os
import sqlite3
from contextlib import closing

import web
from i18n import tr
from names import scripts
from storage.paths import CONFIG

from media.base import Match, Source
from media.naming import key

FILE = os.path.join(CONFIG, "imdb.db")
ADDRESS = "https://datasets.imdbws.com"
KINDS = {"movie": 0, "tvMovie": 0, "video": 0, "short": 0, "tvSpecial": 0, "tvSeries": 1, "tvMiniSeries": 1}
MINOR = {"video", "short", "tvSpecial"}
OURS = {"HR", "RS", "SI", "BA", "MK", "ME", "XKO", "XYU", "YUCS", "CSXX"}
REGIONS = OURS | {"US", "GB", "CA", "AU", "XWW"}
_IDS = 60_000_000


class Imdb(Source):
    name = "IMDb"

    @property
    def download(self):
        return tr("movies.imdb_needs_title_list")

    credit = "Information courtesy of IMDb (https://www.imdb.com). Used with permission. For personal, non-commercial use only."

    def data(self):
        try:
            s = os.stat(FILE)
            return {"date": s.st_mtime, "size": s.st_size}
        except OSError:
            return None

    @staticmethod
    def _rows(sql, args):
        with closing(sqlite3.connect(FILE)) as con:
            return con.execute(sql, args).fetchall()

    @staticmethod
    def _match(row, *others):
        i, title, original, year, votes = row
        return Match(
            f"tt{i:07}",
            title,
            original or title,
            year,
            f"https://www.imdb.com/title/tt{i:07}/",
            "",
            others,
            votes,
            ids={"imdb": f"tt{i:07}"},
        )

    def search(self, ask, kind, title, year=None):
        k, what = key(title), int(kind == "show")
        rows = self._rows(
            "SELECT DISTINCT t.id,t.title,t.original,t.year,t.votes FROM name n JOIN title t ON t.id=n.id "
            "WHERE n.key IN (?,?,?) AND t.kind=? ORDER BY t.votes DESC LIMIT 20",
            (k, f"the {k}", k.removeprefix("the "), what),
        )
        if rows:
            return [self._match(r, title) for r in rows]
        start = " ".join(k.split()[: 1 if len(k.split()[0]) > 4 else 2]) if k else ""
        if len(start) < 3:
            return []
        near = self._rows(
            "SELECT DISTINCT key FROM name WHERE key>=? AND key<? LIMIT 5000", (start, start + "\U0010ffff")
        )
        out = {}
        for name in difflib.get_close_matches(k, [n for (n,) in near], 5, 0.75):
            for r in self._rows(
                "SELECT t.id,t.title,t.original,t.year,t.votes FROM name n JOIN title t ON t.id=n.id "
                "WHERE n.key=? AND t.kind=? ORDER BY t.votes DESC LIMIT 3",
                (name, what),
            ):
                out.setdefault(r[0], self._match(r, name))
        return list(out.values())

    def by_id(self, ask, kind, scheme, value):
        if scheme != "imdb":
            return None
        rows = self._rows(
            "SELECT id,title,original,year,votes FROM title WHERE id=? AND kind=?",
            (int(value[2:]), int(kind == "show")),
        )
        return self._match(rows[0]) if rows else None

    def episodes(self, ask, match, season):
        rows = self._rows("SELECT episodes FROM season WHERE id=? AND season=?", (int(match.id[2:]), season))
        if not rows:
            return {} if self._rows("SELECT 1 FROM season WHERE id=? LIMIT 1", (int(match.id[2:]),)) else None
        return {int(n): "" for n in rows[0][0].split(",")}


def remove():
    if os.path.exists(FILE):
        os.remove(FILE)


def build(job):
    names = ["title.basics", "title.ratings", "title.episode", "title.akas"]
    job["cancellable"], job["total"] = True, sum(web.size(f"{ADDRESS}/{n}.tsv.gz") for n in names)
    tmp = FILE + ".part"
    if os.path.exists(tmp):
        os.remove(tmp)
    try:
        with closing(sqlite3.connect(tmp)) as con:
            con.executescript("""PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;
                CREATE TABLE title(id INTEGER PRIMARY KEY, kind INTEGER, title TEXT, original TEXT, year INTEGER, votes INTEGER DEFAULT 0);
                CREATE TABLE name(key TEXT, id INTEGER, PRIMARY KEY(key, id)) WITHOUT ROWID;
                CREATE TABLE season(id INTEGER, season INTEGER, episodes TEXT, PRIMARY KEY(id, season)) WITHOUT ROWID;""")
            _titles(con, job, names)
            con.commit()
        os.replace(tmp, FILE)
        job["message"] = tr("movies.imdb_title_list_ready")
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _lines(job, name):
    before = job["done"]
    job["message"] = tr("movies.downloading_title_list_imdb")
    with web.stream(f"{ADDRESS}/{name}.tsv.gz") as raw:
        text = io.TextIOWrapper(gzip.GzipFile(fileobj=raw), "utf-8", errors="replace", newline="\n")
        next(text)
        for i, line in enumerate(text):
            if not i % 20000:
                if job["cancel"]:
                    raise RuntimeError(
                        tr("movies.stopped_nothing_changed") if os.path.exists(FILE) else tr("common.stopped")
                    )
                job["done"] = before + raw.tell()
            yield line.rstrip("\n").split("\t")
        job["done"] = before + raw.tell()


def _number(text):
    return int(text) if text.isdigit() else None


def _many(con, sql, rows):
    batch = []
    for r in rows:
        batch.append(r)
        if len(batch) == 20000:
            con.executemany(sql, batch)
            batch.clear()
    con.executemany(sql, batch)


def _titles(con, job, names):
    basics, ratings, episodes, akas = names
    _many(
        con,
        "INSERT OR IGNORE INTO title(id,kind,title,original,year,votes) VALUES(?,?,?,?,?,?)",
        (
            (
                int(r[0][2:]),
                KINDS[r[1]],
                r[2],
                None if r[3] == r[2] else r[3],
                _number(r[5]),
                -1 if r[1] in MINOR else 0,
            )
            for r in _lines(job, basics)
            if r[1] in KINDS and r[4] != "1"
        ),
    )
    _many(con, "UPDATE title SET votes=? WHERE id=?", ((int(r[2]), int(r[0][2:])) for r in _lines(job, ratings)))
    con.execute("DELETE FROM title WHERE votes<0")
    wanted, series = bytearray(_IDS >> 3), bytearray(_IDS >> 3)
    for i, kind, votes in con.execute("SELECT id,kind,votes FROM title WHERE id<?", (_IDS,)):
        wanted[i >> 3] |= 1 << (i & 7)
        if kind and votes >= 5:
            series[i >> 3] |= 1 << (i & 7)

    def has(bits, text):
        i = int(text[2:])
        return i < _IDS and bits[i >> 3] >> (i & 7) & 1

    seasons = {}
    for r in _lines(job, episodes):
        if r[2].isdigit() and r[3].isdigit() and has(series, r[1]):
            k = int(r[1][2:]), int(r[2])
            seasons[k] = seasons.get(k, 0) | 1 << min(int(r[3]), 5000)
    _many(
        con,
        "INSERT INTO season VALUES(?,?,?)",
        (
            (i, s, ",".join(str(n) for n in range(bits.bit_length()) if bits >> n & 1))
            for (i, s), bits in seasons.items()
        ),
    )
    seasons.clear()
    job["message"] = tr("movies.preparing_title_list")
    with closing(con.cursor()) as read:
        _many(
            con,
            "INSERT OR IGNORE INTO name VALUES(?,?)",
            ((key(t), i) for i, a, b in read.execute("SELECT id,title,original FROM title") for t in {a, b or a}),
        )
    accents = {}

    def known_as():
        for r in _lines(job, akas):
            if r[3] in REGIONS and has(wanted, r[0]):
                i, k = int(r[0][2:]), key(r[2])
                if r[3] in OURS and not r[2].isascii() and "cyrillic" not in scripts(r[2]):
                    accents[i] = r[2]
                yield k, i

    _many(con, "INSERT OR IGNORE INTO name VALUES(?,?)", known_as())
    con.execute("DELETE FROM name WHERE key=''")
    for i, better in accents.items():
        title, original = con.execute("SELECT title,original FROM title WHERE id=?", (i,)).fetchone()
        if key(better) == key(original or title):
            con.execute("UPDATE title SET original=? WHERE id=?", (better, i))
