from media.base import Match, Source, clean_ids, country


class TvMaze(Source):
    name = "TVmaze"
    address = "https://api.tvmaze.com"
    kinds = ("show",)
    credit = "TV data from TVmaze (www.tvmaze.com), CC BY-SA."
    pause = 0.5

    @staticmethod
    def _match(d):
        year, ids = (d.get("premiered") or "")[:4], d.get("externals") or {}
        where = ((d.get("network") or d.get("webChannel") or {}).get("country") or {}).get("code")
        return Match(
            str(int(d["id"])),
            str(d.get("name") or ""),
            str(d.get("name") or ""),
            int(year) if year.isdigit() else None,
            f"https://www.tvmaze.com/shows/{int(d['id'])}",
            country=country(where),
            ids=clean_ids({"tvdb": ids.get("thetvdb"), "imdb": ids.get("imdb")}),
        )

    def search(self, ask, kind, title, year=None):
        return [self._match(x["show"]) for x in ask("/search/shows", q=title) or []]

    def by_id(self, ask, kind, scheme, value):
        if scheme == "tmdb":
            return None
        d = ask("/lookup/shows", **{"thetvdb" if scheme == "tvdb" else scheme: value})
        return self._match(d) if d else None

    def titles(self, ask, kind, match):
        return tuple(str(x.get("name") or "") for x in ask(f"/shows/{match.id}/akas") or [])

    def episodes(self, ask, match, season):
        if not season:
            return None
        return {
            x["number"]: str(x.get("name") or "")
            for x in ask(f"/shows/{match.id}/episodes") or []
            if x["season"] == season and x["number"]
        }
