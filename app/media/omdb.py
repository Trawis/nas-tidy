import re

import web
from i18n import tr

from media.base import Match, Source


class Omdb(Source):
    name = "OMDb"
    address = "https://www.omdbapi.com"
    needs_key = True
    key_url = "https://www.omdbapi.com/apikey.aspx"
    credit = "Data from OMDb (www.omdbapi.com), CC BY-NC 4.0."

    def login(self, key):
        return {"apikey": key}, {}

    def check(self, key):
        web.get_json(self.address + "/", params={"apikey": key, "i": "tt0133093"})

    @staticmethod
    def _match(d):
        year = re.match(r"\d{4}", str(d.get("Year") or ""))
        i = str(d["imdbID"])
        if not re.fullmatch(r"tt\d{7,9}", i):
            raise ValueError(tr("movies.not_imdb_number"))
        return Match(
            i,
            str(d["Title"]),
            str(d["Title"]),
            int(year[0]) if year else None,
            f"https://www.imdb.com/title/{i}/",
            ids={"imdb": i},
        )

    @staticmethod
    def _type(kind):
        return "movie" if kind == "movie" else "series"

    def search(self, ask, kind, title, year=None):
        d = ask("/", s=title, type=self._type(kind), **({"y": year} if year and kind == "movie" else {})) or {}
        return [self._match(x) for x in d.get("Search") or []]

    def by_id(self, ask, kind, scheme, value):
        d = ask("/", i=value) if scheme == "imdb" else None
        return self._match(d) if d and d.get("Type") == self._type(kind) else None

    def episodes(self, ask, match, season):
        d = ask("/", i=match.id, Season=season) or {}
        return {
            int(x["Episode"]): str(x.get("Title") or "")
            for x in d.get("Episodes") or []
            if str(x.get("Episode")).isdigit()
        }
