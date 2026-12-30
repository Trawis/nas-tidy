import re
from typing import NamedTuple


class Match(NamedTuple):
    id: str
    title: str
    original: str
    year: int | None
    link: str
    language: str = ""
    others: tuple = ()
    votes: int = 0
    country: str = ""
    ids: dict = {}


def country(code):
    return {"GB": "UK", "GBR": "UK", "USA": "US", "AUS": "AU", "NZL": "NZ", "CAN": "CA"}.get(
        str(code or "").upper(), str(code or "").upper()[:3]
    )


def clean_ids(ids):
    return {
        k: str(v) for k, v in ids.items() if v and re.fullmatch(r"tt\d{7,9}" if k == "imdb" else r"\d{1,9}", str(v))
    }


class Source:
    name = ""
    address = ""
    kinds = ("movie", "show")
    needs_key = False
    key_url = ""
    download = ""
    credit = ""
    pause = 0

    def data(self):
        return

    def login(self, key):
        return {}, {}

    def check(self, key):
        pass

    def search(self, ask, kind, title, year=None):
        raise NotImplementedError

    def by_id(self, ask, kind, scheme, value):
        return

    def ids(self, ask, kind, match):
        return match.ids

    def titles(self, ask, kind, match):
        return ()

    def episodes(self, ask, match, season):
        raise NotImplementedError
