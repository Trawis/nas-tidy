import functools
import re
from typing import NamedTuple

from i18n import tr
from names import CAMERA, find_date

VIDEO = set("mkv mp4 avi m4v mov wmv mpg mpeg ts m2ts mts webm divx ogm vob flv rmvb rm asf 3gp m2v f4v iso".split())
SUBTITLE = set("srt sub idx ass ssa vtt sup smi".split())
EXTRA_DIRS = {
    "extras",
    "extra",
    "featurettes",
    "behind the scenes",
    "deleted scenes",
    "interviews",
    "scenes",
    "shorts",
    "trailers",
    "trailer",
    "other",
    "bonus",
    "sample",
    "samples",
}
EXTRA = re.compile(
    r"-(?:trailer|teaser|featurette|behindthescenes|deleted|interview|scene|short|sample|other)$"
    r"|(?:^|[. _])(?:trailer|teaser|sample)$|^sample[-. _]"
    r"|^(?:deleted scenes?|behind the scenes|(?:the )?making of|featurettes?|bloopers?|gag reel|interviews?|extras?)$",
    re.I,
)
DISC_DIRS = {"bdmv", "video_ts", "certificate", "audio_ts"}
DISC_FILE = re.compile(r"(?:video_ts|vts_\d\d_\d)\.(?:vob|ifo|bup)", re.I)
RELEASE = re.compile(
    r"(?<![^\W_])(?:\d{3,4}[pi]|[xh][ .]?26[45]|hevc|xvid|divx|hdtv|pdtv|dsr|web(?:[ .-]?(?:dl|rip))?|b[dr]rip|"
    r"blu-?ray|dvd(?:rip|scr)?|hdrip|remux|uhd|repack|proper)(?![^\W_])",
    re.I,
)
SCENE = re.compile(r"(?:xvid|divx|[xh][ .]?26[45]|hevc|dvdr|bluray|aac|ac3)-\w+", re.I)
_DUBBED = re.compile(
    r"(?<=\w)[ ._(\[-]+(?:sin[hk]ro(?:ni[zs]\w+)?|titlovano|sa? prevodom|(?:ceo|cijeli|doma[cć]i) film)"
    r"(?:[ ._]+na[ ._]+\w+sk\w+)?(?![^\W_])[)\]]?",
    re.I,
)

_SEASON = r"(?:sezona|sezone|sezon|sez|season|сезона|сезон|staffel|saison|temporada|stagione|seizoen|säsong|évad)"
_EPISODE = r"(?:epizoda|epizode|epiz|епизода|nastavak|наставак)"
_ABROAD = r"(?:episod(?:e|io|ul)?|folge|cap[ií]tulo|cap|afl(?:evering)?|avsnitt|odcinek|odc|серия|серии|эпизод|b[oö]l[uü]m|rész)"
_ORDINAL = r"(?:\.|st|nd|rd|th|-?(?:ва|ра|та|ма|й|я|го))"
_NTH = {
    w: i % 10 + 1
    for i, w in enumerate(
        "prva druga treca cetvrta peta sesta sedma osma deveta deseta "
        "prvi drugi treci cetvrti peti sesti sedmi osmi deveti deseti "
        "прва друга трећа четврта пета шеста седма осма девета десета "
        "прв втора трета четврти петта шести седми осми деветта десетта "
        "first second third fourth fifth sixth seventh eighth ninth tenth "
        "one two three four five six seven eight nine ten i ii iii iv v vi vii viii ix x".split()
    )
}
_NTH.update(
    {
        "treća": 3,
        "treći": 3,
        "tretja": 3,
        "tretji": 3,
        "četvrta": 4,
        "četvrti": 4,
        "četrta": 4,
        "četrti": 4,
        "šesta": 6,
        "šesti": 6,
    }
)
_NTH_WORD = "|".join(sorted(_NTH, key=len, reverse=True))
_B, _E = r"(?<![^\W_])", r"(?![^\W_])"
_SEP = r"[ ._#№-]*(?:(?:br|broj|бр|број|no|nr)[. ]*)?"
_HALF = r"(?:dio|deo|del|дел|део)"
_OURS = r"(?:sezon[ae]|сезона)"

_NTH_EPISODE = re.compile(_B + "(" + _NTH_WORD + r")[ ._-]+(" + _EPISODE + "|" + _HALF + ")" + _E, re.I)
_COUNT = re.compile(r"\((?:[^()]*[ ,])?\d{1,3} (?:" + _EPISODE + r"|episodes|delov\w*|nastavaka)\)", re.I)
_FIRST_WORDS = [
    (re.compile(p, re.I), r)
    for p, r in (
        (
            _B + _SEASON + r"[ ._]*-?(\d{1,3})[ .,_-]{1,3}" + _EPISODE + _SEP + r"(\d{1,4})(?!\d)",
            r"S\1E\2",
        ),
        (
            _B + r"(\d{1,2})[. _-]*" + _OURS + r"[ ,._-]*(\d{1,3})[. _-]*" + _EPISODE + _E + r"(?![ ._-]*\d)",
            r"S\1E\2",
        ),
        (
            _B + r"(\d{1,2})[. _]*" + _OURS + r"[ ._-]+(\d{1,3})(?![\d.]|[ ._]*" + _EPISODE + ")",
            r"S\1E\2",
        ),
        (
            _B + r"(\d{1,3})\.?[ _]*(?:i|и|and|[&+-])[ _]*(\d{1,3})\.?[ _]*" + _EPISODE + _E,
            r"E\1E\2",
        ),
        (_B + r"(\d{1,3})\.[ _]*" + _EPISODE + _E, r"E\1"),
    )
]
_WORDS = [
    (re.compile(p, re.I), r)
    for p, r in (
        (_B + r"(\d{1,2})" + _ORDINAL + r"[ _.-]*" + _SEASON + _E, r"S\1"),
        (_B + _SEASON + r"[ ._#№]*-?(\d{1,3})(?!\d)", r"S\1"),
        (_B + r"(\d{1,2})[ _-]*" + _SEASON + _E, r"S\1"),
        (_B + r"cap[. ]*(\d{1,2})(\d\d)(?!\d)", r"S\1E\2"),
        (
            _B + r"(?:" + _EPISODE + "|" + _ABROAD + ")" + _SEP + r"(?!(?:19|20)\d\d(?!\d))(\d{1,4})(?!\d)",
            r"E\1",
        ),
        (
            _B
            + r"(\d{1,3})"
            + _ORDINAL
            + r"?[ _]*(?:"
            + _EPISODE
            + r"|серия|эпизод|b[oö]l[uü]m|rész|folge|odcinek)"
            + _E,
            r"E\1",
        ),
        (_B + r"(\d{1,3})[ ._]{0,2}(?:of|od|од|из)[ ._]?\d{1,3}(?!\d)", r"E\1"),
    )
]
_MORE = r"((?:[ ._]*(?:[-+&][ ._]*)?(?:s\d{1,4}[ ._]*)?(?:e|ep)\.?\d{1,5}(?!\d)|[-+_]\d{1,3}(?![^\W_]))*)"
_MORE_X = r"((?:[ ._]*(?:-[ ._]*)?(?:\d{1,4})?x\d{1,3}(?!\d)|[-+_]e?\d{2,3}(?![^\W_]))*)"
_SPLIT = r"(?:[ _.]-[ _.]|[ _.]*[\[(]|[ _]*$)"
_POINT = re.compile(r"(?<=[ _\[(-])(\d{1,2})\.(\d{2})(?=[ _.\])-]|$)()")
_DASH = re.compile(r"()[ _.]-[ _.]+#?(?!(?:19|20)\d\d(?!\d))(\d{1,4})(?:v\d)?(?=(\.5)?" + _SPLIT + ")")
_PART = re.compile(_B + r"()(?:part|pt)[ ._-]?(\d{1,4})(?!\d)" + _MORE, re.I)
_SURE = [
    *(
        re.compile(p, re.I)
        for p in (
            r"(?:"
            + _B
            + r"(?:se?\.?|t)|(?<=[a-z])s)(\d{1,3}|(?:19|20)\d\d)[ ._-]{0,3}\]?[ ._-]*\[?(?:x?e(?:p(?:isode)?)?|x)[ ._-]?(\d{1,5})(?!\d)"
            + _MORE,
            r"(?:"
            + _B
            + r"|(?<=[a-z])(?=\d{1,2}x\d\d(?!\d)))(\d{1,2}|(?:19|20)\d\d)(?:x| x )(\d{1,3})(?!\d)"
            + _MORE_X,
            _B + r"s(\d{1,2})(?:[._ ]| - |_-_)(\d{2,3})(?![\dpi]|[ .]?bit)()",
            _B + r"s(?!(?:19|20)\d\d)(\d\d)(\d\d)(?!\d)()",
            r"[ _]-[ _](\d{1,2})[ _]-[ _](\d\d)(?=[ _]-[ _]|$)()",
            _B + r"()(?:eps?|e)[ ._-]{0,2}\(?(\d{1,4})(?!\d)" + _MORE,
        )
    ),
    _POINT,
    _DASH,
    _PART,
]
_SIZE = re.compile(
    r"(?<!\d)(?!(?:19[5-9]|20[0-3])\dx\d{3}(?!\d))\d{3,4} ?x ?\d{3,4}(?!\d)|[\[(](?:480|540|576|720|1080)[\])]|1080[ .]hi10p?|"
    + _B
    + r"(?-i:(?=[A-F]*\d)(?=\d*[A-F])[\dA-F]{8})"
    + _E
    + "|"
    + _B
    + r"(?:[xh][ .]?26[45]|(?:dd|aac|ac3|dts|ddp)[ .]?\d[ .]\d|\d[ .]\d(?= ?ch)|10[ -]?bit)",
    re.I,
)
_FIRST = re.compile(r"[ \[(_-]*#?(\d{1,4})(?:v\d)?(?![^\W_]|[ ._](?:19|20)\d\d(?!\d))")
_BARE = re.compile(r"[ ._\[(#-]+(?!(?:19|20)\d\d(?!\d))(\d{1,4})(?:v\d)?(?=[ ._\])(\[-]|$)")
_FROM_TO = re.compile(
    r"(?<=[ ._(#\[-])(?!(?:19|20)\d\d-)(\d{1,4})(?:v\d)?(?:-\d{1,4})*?([-+]| ?~ ?)(\d{1,4})(?:v\d)?(?=[ ._\[()\]]|$)"
)
_GROUP = re.compile(r"^(?:\[(?!(?:ep?|s)[ ._]?\d)(?:[^\[\]]*[^\W\d_]{2}[^\[\]]*|\d{3,4}p)\][ ._-]*)+(?=[^\W_])", re.I)

_RANGE = re.compile(r"\(?\b((?:19|20)\d\d)[ ]?[-–][ ]?(?:(?:19|20)\d\d|present|danas|\))\)?", re.I)
_PACK = re.compile(
    _B
    + r"(?:s|"
    + _SEASON[3:-1]
    + r"|seasons|series)"
    + _SEP
    + r"\d{1,2}[ ._]*[-–][ ._]*(?:s|season)?[ ._]*\d{1,2}(?!\d)",
    re.I,
)
_SEASON_NTH = re.compile(
    _B + r"(?:(" + _NTH_WORD + r")[ ._-]+" + _SEASON + r"|" + _SEASON + r"[ ._-]+(" + _NTH_WORD + r"))" + _E, re.I
)
_SEASON_ONLY = re.compile(_B + r"s(\d{1,2}|(?:19|20)\d\d)" + _E, re.I)
_SPECIALS = re.compile(r"(?:specials?|specijali|специјали)", re.I)
_SITE = re.compile(
    r"^www[ .,][\w-]+[ .,]\w{2,12} - |^[\[({ ]*(?:www\.)?[\w-]+\.(?:com|org|net|to|cc|info|me|tv|rs|hr|ba|si|mk)(?:[\])} ]+[ ._-]*|[ ]*-[ ]*)",
    re.I,
)
_ID = re.compile(r"[\[{(]?\b(tmdb|imdb|tvdb)(?:id)?[-= ]?(tt\d{7,9}|\d+)\b[\]})]?|[\[{(]?\b(tt\d{7,8})\b[\]})]?", re.I)
_EDITION = re.compile(r"\{edition-([^{}]+)\}", re.I)
_3D = re.compile(_B + r"3d" + _E + r"(?:[ ._-]*(h-?sbs|f-?sbs|sbs|h-?ou|h-?tab|f-?tab|htab|tab|mvc)" + _E + ")?", re.I)
_YOUTUBE = re.compile(r" ?\[(?=[^\]]*[a-z])(?=[^\]]*[A-Z])[\w-]{11}\]$")
_QUALITY = re.compile(r" ?\((?=[^()]*(?:\d{3,4}p|blu-?ray|web-?dl|webrip|hdtv|dvd|[xh]\.?26[45]))[^()]*\)?$", re.I)
_SERIES = re.compile(_B + r"series[ ._]?(\d{1,2})(?=\W+(?:e|ep|episode)[ ._]?\d)", re.I)
_CD = re.compile(
    r"(?:18|19|20)\d\d\b.*?"
    + _B
    + r"(?:(?:part|pt|cd|disc|"
    + _HALF
    + r")[ ._-]?(?P<a>\d|i{1,3})|(?P<b>\d|"
    + _NTH_WORD
    + r")[ ._]*"
    + _HALF
    + r"|(?P<c>\d)[ ._]?(?:od|of|од)[ ._]?\d)"
    + _E,
    re.I,
)
COUNTRIES = {"US", "UK", "AU", "NZ", "CA"}


class Info(NamedTuple):
    title: str = ""
    year: int | None = None
    season: int | None = None
    episodes: tuple = ()
    cd: int | None = None
    size: str = ""
    edition: str = ""
    ids: dict = {}
    tags: str = ""
    bare: bool = False
    pair: tuple = ()
    name: str = ""


OPTIONS = {
    "allowed_languages": ["en", "de", "fr", "it", "es", "hr", "sr", "bs", "sl", "mk", "mul", "und"],
    "pristine": ["allowed_languages"],
    "no_user_config": True,
    "advanced": True,
}


def _all(x):
    return x if isinstance(x, list) else [] if x is None else [x]


def _number(x):
    v = next((m.value for m in _all(x)), None)
    return v if isinstance(v, int) else None


def _text(s):
    if s.islower() and s.count("-") > 1 and not re.search(r"[ ._]", s.strip(" ._-")):
        s = re.sub(r"(?<!\d)-|-(?!\d)", " ", s)
    if " " not in s.strip():
        s = re.sub(r"(?<![^\W_])(?:[^\W\d_]\.){3,}", lambda m: m[0].replace(".", "\0"), s)
        s = re.sub(r"[._]+", " ", s).replace("\0", ".")
    s = s.replace("_", " ")
    s = re.sub(r"\s+", " ", s).strip(" -([{,.")
    s = re.sub(r"^(.+), (the|an?)$", r"\2 \1", s, flags=re.I)
    return s + ")" if s.count("(") > s.count(")") else s


def _tags(name):
    ids, tags = {}, []

    def take(m):
        ids[(m[1] or "imdb").lower()] = m[2] or m[3]
        if m[0][0] in "[{(":
            tags.append(m[0])
        return " " if m.end() < len(m.string) and m.string[m.end()] not in ". " else ""

    name = _ID.sub(take, name)
    return name, ids, " ".join(tags)


def read(name, show=False):
    name, ids, tags = _tags(name)
    edition = _EDITION.search(name)
    if edition:
        name = _EDITION.sub("", name)
    name = _RANGE.sub(r"(\1)", _DUBBED.sub("", _YOUTUBE.sub("", _SITE.sub("", name))))
    if not show:
        name = re.sub(r"^(?:\d{1,2} - |0\d\. ?|\d{1,2}\) ?)(?=[^\W\d_].*(?:18|19|20)\d\d)", "", name)
    import guessit

    g = guessit.guessit(
        name,
        {
            **OPTIONS,
            "type": "episode" if show else "movie",
            "excludes": [
                "release_group",
                "part",
                "volume",
                "episode",
                "season",
                "absolute_episode",
                *(["country"] if show else []),
            ],
        },
    )
    if any(name[m.start : m.end].lower() == "se" for m in _all(g.get("edition"))):
        g["edition"] = [m for m in _all(g["edition"]) if name[m.start : m.end].lower() != "se"]
    year, title = _number(g.get("year")), next((m for m in _all(g.get("title"))), None)
    text = str(title.value) if title else ""
    if title:
        text = _whole_title(name, title, text, g, show)
        front = _GROUP.sub("", name[: title.start])
        if re.fullmatch(r"[A-Za-zÀ-žЀ-ӿ]{2,}(?:[ ._]+[A-Za-zÀ-žЀ-ӿ]+)*[ ._]*", front) and not RELEASE.search(front):
            text = f"{_text(front)} {text}"
    if not year and (m := re.search(r"\((18[89]\d)\)", name)):
        year = int(m[1])
    if title and (y := next(iter(_all(g.get("year"))), None)) and title.start >= y.end:
        if re.search(r"[^\W\d_]", name[: y.start]):
            text = _text(name[: y.start])
        elif not y.start and RELEASE.search(name[y.end : title.start]):
            text = ""
    if not text and year:
        text, year = str(year), None
    flat = _3D.search(name)
    kind = ".".join(["3D", *([flat[1].replace("-", "").upper()] if flat[1] else [])]) if flat else ""
    named = edition[0] if edition else " ".join(str(m.value) for m in _all(g.get("edition")))
    if not named and (
        m := re.search(
            r"\b(final[ ._]cut|director'?s[ ._]cut|extended|unrated|theatrical)\b",
            name[title.end if title else 0 :],
            re.I,
        )
    ):
        named = re.sub(r"[._]", " ", m[1]).title()
    half = _CD.search(name)
    half = half and next(x for x in half.group("a", "b", "c") if x).lower()
    return Info(
        text,
        year,
        cd=(_NTH.get(half) or int(half)) if half else _number(g.get("cd")),
        size=_size(name),
        ids=ids,
        tags=tags,
        edition=" - ".join(filter(None, (named, kind))),
    )


def _size(name):
    m = re.search(_B + r"(\d{3,4}[pi])" + _E, name, re.I)
    return m[1].lower() if m else ""


def _whole_title(name, title, text, g, show):
    ends = [m.start for k in ("year", "season", "episode", "date") for m in _all(g.get(k)) if m.start > title.start]
    known = [
        m for k in g if k not in ("title", "alternative_title", "type", "mimetype", "container") for m in _all(g[k])
    ]
    if show and not ends:
        ends = [m.start for m in known if m.start >= title.end and m.name not in ("country", "language")] or [len(name)]
    if not ends:
        second = next(
            (m for k in ("alternative_title", "episode_title") for m in _all(g.get(k)) if m.start >= title.end), None
        )
        if not second or not re.fullmatch(r"[ ._]*[-–][ ._]*", name[title.end : second.start]):
            return text
        rest = RELEASE.split(name[second.start : second.end])[0]
        return _text(name[title.start : second.start] + rest) if re.search(r"[^\W\d_]", rest) else text
    end = min(ends)
    release = False
    while word := next(
        (m for m in known if title.start < m.start < m.end <= end and not name[m.end : end].strip(" ._-[]()")), None
    ):
        if word.name == "country" and show:
            break
        if not (
            release
            or name[word.start : word.end].isupper()
            or word.name in ("source", "screen_size", "edition", "other")
        ):
            break
        end, release = word.start, True
    whole = _text(name[title.start : end])
    whole = re.sub(r"(?<=\w) \([^()]*\)$", lambda m: f" {m[0][2:-1]}" if m[0][2:-1] in COUNTRIES else "", whole) or text
    whole = re.sub(
        r"(?i)(?<=\w)[ ,-]+(?:extended|unrated|uncut|special|anniversary|director'?s)(?: (?:edition|cut|version))+$",
        "",
        whole,
    )
    number = re.match(r"\(\d{1,3}\)[ ._]+", name)
    return f"{number[0].strip(' ._')} {whole}" if number and abs(title.start - number.end()) < 2 else whole


@functools.lru_cache(4096)
def show_title(text):
    text = re.sub(
        r"(?i)[ ._(-]+(?:(?:the )?complete(?: (?:tv )?(?:series|collection|show))?|(?:kompletna|cijela|cela|cijeli) (?:serija|serijal))\b\)?.*$",
        "",
        re.sub(r"^\[[^\[\]]{2,30}\][ ._]*(?=[^\W_])", "", text),
    )
    if not re.search(r"[^\W_]", _tags(text)[0]):
        return Info(ids=_tags(text)[1])
    i = read(text, show=True)
    title = i.title or _text(_RANGE.sub("", RELEASE.split(_tags(text)[0])[0]))
    return i._replace(
        title=re.sub(r"[ .-]+(?:tv ?serija|serija|season|sezona|part|pt|ep|episode|dio|del)$", "", title, flags=re.I),
        size="",
        edition="",
        cd=None,
    )


def _numbers(first, more, season=None):
    out = [int(first)]
    for part in re.finditer(
        r"([ ._]*)([-+&_]?)[ ._]*(?:s?(\d{1,4})[ ._]*(?=[ex]))?(ep?|x)?\.?(\d{1,5})(?!\d)", more, re.I
    ):
        n, most = int(part[5]), 1 if "_" in part[1] + part[2] and not part[4] else 12 if " " in part[1] else 60
        if not 0 < n - out[-1] <= most or (part[3] and season and int(part[3]) != season):
            break
        out += range(out[-1] + 1, n + 1) if part[2] == "-" else [n]
    return tuple(out)


def _is_bare(number):
    return len(number) > 3 or (len(number) == 3 and number[0] != "0")


def _season_words(text):
    return _SEASON_NTH.sub(lambda m: f"S{_NTH[(m[1] or m[2]).lower()]}", text)


def episode(name):
    stem = name.rpartition(".")[0] if re.search(r"\.\w{2,4}$", name) else name
    stem, ids, _ = _tags(_YOUTUBE.sub("", _SITE.sub("", stem)))
    size = _size(stem)
    stem = re.sub(r"(?<=\d)[×хХ](?=\d)", "x", stem.replace("–", "-").replace("—", "-"))
    text = _SIZE.sub(lambda m: "\0" * len(m[0]), _GROUP.sub("", stem))
    text = _season_words(_SERIES.sub(r"S\1", text))
    if re.search(r"\d", without := _COUNT.sub(" ", text)):
        text = without
    text = _NTH_EPISODE.sub(lambda m: f"{_NTH[m[1].lower()]}. {m[2]}", text)
    for pattern, new in (*_FIRST_WORDS, *_WORDS):
        text = pattern.sub(new, text)
    if not re.search(_B + r"(?:s\d+)?e\d", text, re.I):
        text = re.sub(_B + r"(\d{1,3})\.[ _]*" + _HALF + _E, r"E\1", text, flags=re.I)
    text = re.sub(
        r"(s\d{1,3}e\d{1,3}) (?:i|и) (\d\d)(?!\d)",
        r"\1E\2",
        re.sub(_B + r"(S\d{1,2}) - (\d)(?![\d.])", r"\1E\2", text),
        flags=re.I,
    )
    first = _FIRST.match(text)
    for pattern in _SURE:
        m = pattern.search(text)
        if (
            not m
            or (pattern is _POINT and " " not in text)
            or (pattern is _DASH and first and text[0] != "[" and not _GROUP.match(stem))
        ):
            continue
        if not m[1] and first and pattern is not _DASH and re.match(r"[ ._]*-", text[first.end() :]):
            break
        season, before, after = int(m[1]) if m[1] else None, text[: m.start()], text[m.end() :]
        episodes = _numbers(m[2], m[3] or "", season) if pattern is not _DASH else () if m[3] else (int(m[2]),)
        if s := _SEASON_ONLY.search(before) or (season is None and _SEASON_ONLY.search(after)):
            season = int(s[1]) if season is None else season
            before = before[: s.start()] if s.string is before and s.start() else before
        if season is not None and episodes:
            before = re.sub(rf"(?<=[^\W_])[ _]-[ _]0*{episodes[0]}[ _(\[-]*$", "", before)
        before = before.replace("\0", " ")
        tidy = re.fullmatch(r" - ([^\[\]{}]+?)(?: - \d{3,4}p)?(?: ?[\[{].*)?", after)
        t = show_title(before.lstrip(" ._-").rstrip(" ,._-[("))
        return t._replace(
            season=season,
            episodes=episodes,
            size=size,
            ids={**t.ids, **ids},
            bare=pattern is _DASH and _is_bare(m[2]),
            name=_QUALITY.sub("", tidy[1]) if tidy and pattern not in (_DASH, _PART) else "",
        )
    head = RELEASE.split(text)[0].partition("\0")[0]
    if (m := _FROM_TO.search(" " + head)) and int(m[1]) < int(m[3]):
        t = show_title(head[: max(m.start() - 1, 0)].strip(" ._-[(#")) if m.start() > 1 else Info()
        a, b = int(m[1]), int(m[3])
        many = (len(m[1]) > 2 or m[2] != "-") and b - a < 60
        return t._replace(
            episodes=tuple(range(a, b + 1)) if many else (b,),
            size=size,
            ids={**t.ids, **ids},
            bare=many and _is_bare(m[1]),
            pair=() if many else (a, b),
        )
    if first:
        return Info(episodes=(int(first[1]),), size=size, ids=ids, bare=_is_bare(first[1]))
    found = list(_BARE.finditer(head))
    if len(found) > 1 and re.search(r"\(\d$", found[-1][0]):
        found.pop()
    if found:
        m = found[-1]
        s = _SEASON_ONLY.search(head)
        t = show_title(head[: s.start() if s and s.start() < m.start() else m.start()].lstrip(" ._-").rstrip(" ._-[("))
        if t.title.lower() in ("the", "a", "an"):
            return Info(title=show_title(head.strip(" ._-[(")).title, size=size, ids=ids)
        return t._replace(
            episodes=(int(m[1]),), season=int(s[1]) if s else None, size=size, ids={**t.ids, **ids}, bare=_is_bare(m[1])
        )
    return Info(title=show_title(head.strip(" ._-[(")).title, size=size, ids=ids)


_MOVIE = re.compile(_B + r"(?:movie|film)" + _E, re.I)
_EXTRA_EPISODE = re.compile(_B + r"(?:ova|oad|sp|specials?)[ ._-]*(\d{1,2})?" + _E, re.I)
_IN_BRACKETS = re.compile(r"\[[^\[\]]+\]\[([^\[\]]*[^\W\d_]{2}[^\[\]]*)\]\[(\d{1,4})(?:v\d|[ _]?(?:end|完))?\]", re.I)


def anime(name):
    if m := _IN_BRACKETS.match(name):
        return show_title(m[1])._replace(episodes=(int(m[2]),), size=_size(name))
    info, head = episode(name), RELEASE.split(_GROUP.sub("", _tags(name.rpartition(".")[0])[0]))[0]
    if _MOVIE.search(head) and info.season is None:
        return Info(title=info.title)
    if info.pair:
        return info._replace(episodes=tuple(range(info.pair[0], info.pair[1] + 1)), pair=())
    m = _EXTRA_EPISODE.search(head) if info.season is None else None
    if m and m.start() and not _DASH.search(head[: m.start() + 1]):
        return show_title(head[: m.start()].lstrip(" ._-").rstrip(" ._-[("))._replace(
            season=0, episodes=(int(m[1] or 1),), size=info.size
        )
    return info


@functools.lru_cache(4096)
def season(name):
    name, ids, tags = _tags(_SITE.sub("", name))
    if _SPECIALS.fullmatch(name.strip()):
        return 0, Info()
    if m := _PACK.search(name):
        return None, show_title(name[: m.start()].strip(" ._-[("))._replace(ids=ids, tags=tags)
    if m := _SEASON_NTH.search(name):
        number = _NTH[(m[1] or m[2]).lower()]
    else:
        text = name
        for pattern, new in (*_WORDS[:3], (re.compile(_B + r"series[ ._]*(\d{1,2})" + _E, re.I), r"S\1")):
            text = pattern.sub(new, text)
        m = _SEASON_ONLY.search(text)
        if not m:
            return None, show_title(name)._replace(ids=ids, tags=tags)
        name, number = text, int(m[1])
    return number, show_title(name[: m.start()].strip(" ._-[("))._replace(ids=ids, tags=tags)


def is_episode(name):
    stem = name.rpartition(".")[0]
    return bool(
        re.search(
            _B + r"s\d{1,4}[ ._-]{0,3}e\d{1,5}|" + _B + r"\d{1,2}x\d{2}(?!\d)|(?:epizoda|епизода|nastavak|наставак)",
            stem,
            re.I,
        )
    ) and not re.search(r"\d{3,4}x\d{3,4}", stem)


def is_extra(path):
    *dirs, name = path.split("/")
    return any(
        d.lower() in EXTRA_DIRS and not (is_episode(name) and name.lower().startswith(d.lower())) for d in dirs
    ) or bool(EXTRA.search(name.rpartition(".")[0]))


def why_private(name):
    stem, _, ext = name.rpartition(".")
    if CAMERA.match(stem) or (ext.lower() in ("mts", "m2ts") and re.fullmatch(r"\d{4,5}", stem)):
        return tr("movies.looks_like_home_video")
    if find_date(stem) and not is_episode(name):
        return tr("movies.date_name_may_home")
    return None
