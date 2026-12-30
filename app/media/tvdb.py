import re
import time

import web

from media.base import Match, Source, clean_ids, country


class Tvdb(Source):
    name = "TheTVDB"
    address = "https://api4.thetvdb.com/v4"
    needs_key = True
    key_url = "https://thetvdb.com/api-information/signup"
    credit = (
        "Metadata provided by TheTVDB (https://thetvdb.com). Please consider adding missing information or subscribing."
    )

    def __init__(self):
        self._token = ("", "", 0)

    def login(self, key):
        if self._token[0] != key or time.time() > self._token[2] + 86400:
            k, _, pin = re.sub(r"[\s,;:]+", " ", key).partition(" ")
            d = web.get_json(f"{self.address}/login", body={"apikey": k, **({"pin": pin} if pin else {})}) or {}
            self._token = (key, str(d["data"]["token"]), time.time())
        return {}, {"Authorization": f"Bearer {self._token[1]}"}

    def check(self, key):
        self._token = ("", "", 0)
        self.login(key)

    @staticmethod
    def _match(kind, d):
        i = int(d.get("tvdb_id") or d["id"])
        year = str(d.get("year") or "")[:4]
        names = d.get("translations") or {}
        remote = {
            str(x.get("sourceName") or "").upper()[:4]: x.get("id")
            for x in d.get("remote_ids") or d.get("remoteIds") or []
        }
        others = [*names.values(), *(a.get("name") if isinstance(a, dict) else a for a in d.get("aliases") or [])]
        slug = d.get("slug") or ""
        page = (
            f"https://thetvdb.com/{'movies' if kind == 'movie' else 'series'}/{slug}"
            if re.fullmatch(r"[\w-]+", slug)
            else "https://thetvdb.com"
        )
        return Match(
            str(i),
            str(names.get("eng") or d["name"]),
            str(d["name"]),
            int(year) if year.isdigit() else None,
            page,
            str(d.get("primary_language") or d.get("originalLanguage") or ""),
            tuple(str(x) for x in others if x),
            country=country(d.get("country") or d.get("originalCountry")),
            ids=clean_ids({"tvdb": i, "imdb": remote.get("IMDB"), "tmdb": remote.get("THEM")}),
        )

    def search(self, ask, kind, title, year=None):
        d = (
            ask(
                "/search",
                query=title,
                type="movie" if kind == "movie" else "series",
                limit=20,
                **({"year": year} if year and kind == "movie" else {}),
            )
            or {}
        )
        return [self._match(kind, x) for x in d.get("data") or []]

    def by_id(self, ask, kind, scheme, value):
        what = "movies" if kind == "movie" else "series"
        if scheme == "tvdb":
            d = (ask(f"/{what}/{value}") or {}).get("data")
        elif scheme == "imdb":
            found = (ask(f"/search/remoteid/{value}") or {}).get("data") or []
            d = next((x[k] for x in found for k in ("movie" if kind == "movie" else "series",) if x.get(k)), None)
        else:
            return None
        return self._match(kind, d) if d else None

    def episodes(self, ask, match, season):
        d = (ask(f"/series/{match.id}/episodes/default", page=0, season=season) or {}).get("data") or {}
        return {
            x["number"]: str(x.get("name") or "") for x in d.get("episodes") or [] if x.get("seasonNumber") == season
        }
