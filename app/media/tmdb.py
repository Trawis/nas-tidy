import web
from i18n import tr

from media.base import Match, Source, clean_ids, country


class Tmdb(Source):
    name = "TMDB"
    address = "https://api.themoviedb.org/3"
    needs_key = True
    key_url = "https://www.themoviedb.org/settings/api"
    credit = (
        "This application uses TMDB and the TMDB APIs but is not endorsed, certified, or otherwise approved by TMDB."
    )

    def login(self, key):
        return ({}, {"Authorization": f"Bearer {key}"}) if len(key) > 40 else ({"api_key": key}, {})

    def check(self, key):
        params, headers = self.login(key)
        if not key.isprintable() or " " in key:
            raise ValueError(tr("movies.isnt_tmdb_key"))
        web.get_json(f"{self.address}/authentication", headers, params)

    @staticmethod
    def _match(kind, d):
        movie = kind == "movie"
        date = d.get("release_date" if movie else "first_air_date") or ""
        return Match(
            str(int(d["id"])),
            str(d.get("title" if movie else "name") or ""),
            str(d.get("original_title" if movie else "original_name") or ""),
            int(date[:4]) if date[:4].isdigit() else None,
            f"https://www.themoviedb.org/{'movie' if movie else 'tv'}/{int(d['id'])}",
            str(d.get("original_language") or ""),
            votes=int(d.get("vote_count") or 0),
            country=country(next(iter(d.get("origin_country") or []), "")),
            ids={"tmdb": str(int(d["id"]))},
        )

    def search(self, ask, kind, title, year=None):
        d = ask(
            "/search/" + ("movie" if kind == "movie" else "tv"),
            query=title,
            include_adult="false",
            language="en-US",
            **({"year": year} if year and kind == "movie" else {}),
        )
        return [self._match(kind, x) for x in (d or {}).get("results") or []]

    def by_id(self, ask, kind, scheme, value):
        if scheme == "tmdb":
            d = ask(f"/{'movie' if kind == 'movie' else 'tv'}/{value}", language="en-US")
        else:
            found = ask(f"/find/{value}", external_source=f"{scheme}_id", language="en-US") or {}
            d = next(iter(found.get("movie_results" if kind == "movie" else "tv_results") or []), None)
        return self._match(kind, d) if d else None

    def ids(self, ask, kind, match):
        d = ask(f"/{'movie' if kind == 'movie' else 'tv'}/{match.id}/external_ids") or {}
        return {**match.ids, **clean_ids({"imdb": d.get("imdb_id"), "tvdb": d.get("tvdb_id")})}

    def titles(self, ask, kind, match):
        movie = kind == "movie"
        d = ask(f"/{'movie' if movie else 'tv'}/{match.id}", append_to_response="alternative_titles,translations") or {}
        more = (d.get("alternative_titles") or {}).get("titles" if movie else "results") or []
        return tuple(str(x.get("title") or "") for x in more) + tuple(
            str((x.get("data") or {}).get("title" if movie else "name") or "")
            for x in (d.get("translations") or {}).get("translations") or []
        )

    def episodes(self, ask, match, season):
        other = match.language in (
            "",
            "ja",
            "ko",
            "zh",
            "cn",
            "th",
            "hi",
            "ar",
            "he",
        )
        d = ask(f"/tv/{match.id}/season/{season}", language="en" if other else match.language) or {}
        return {x["episode_number"]: str(x.get("name") or "") for x in d.get("episodes") or []}
