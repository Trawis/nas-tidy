import re

from babelfish import LANGUAGE_MATRIX
from names import BAD_CHARS, CYR, match_key, nfc, scripts, visible

from media.parse import SUBTITLE, VIDEO

_CODES = set(
    """en eng hr hrv sr srp bs bos sl slv mk mkd de ger deu fr fre fra it ita es spa pt por ru rus hu hun ro rum ron bg bul
    sq alb el gre ell tr tur pl pol cs cze ces sk slk nl dut nld sv swe da dan no nor nb fi fin ja jpn ko kor zh chi zho ar ara he heb uk ukr
    et lv lt is vi th id hi fa""".split()
)
_LANGUAGES = {lang.name.lower(): lang.alpha2 for lang in LANGUAGE_MATRIX if lang.alpha2} | {
    "deutsch": "de",
    "espanol": "es",
    "francais": "fr",
    "greek": "el",
    "italiano": "it",
    "magyar": "hu",
    "polski": "pl",
}
_FLAGS = {"forced", "sdh", "cc", "default", "full"}
_NO_TITLE = re.compile(
    r"(?:tba|(?:episode|epizoda|epizod|epizode|епизода|folge)\W*[\d.]*|[\d.]*\W*(?:episode|epizoda|епизода)|[\d.]+)",
    re.I,
)


def key(title):
    return re.sub(r"[\W_]+", " ", match_key(title.replace("&", " and "))).strip()


def clean(title):
    t = visible(nfc(title))
    t = re.sub(r"(?<=\d)[:/](?=\d)", "-", t)
    t = re.sub(r"\s*:\s*|\s+[|/]\s+", " - ", t).replace("/", "-").replace('"', "'")
    t = BAD_CHARS.sub("", t)
    return re.sub(r"\s+", " ", t).strip(" .-")[:150].strip(" .-")


def latin(text):
    out = []
    for c in text:
        new = CYR.get(c.lower())
        out.append(c if new is None else new if c.islower() else new[:1].upper() + new[1:])
    return "".join(out)


def pick_title(mine, original, english):
    if re.search(r"[^\W\d_]", original) and not scripts(original):
        original = english or original
    if "cyrillic" in scripts(original) and "cyrillic" not in scripts(mine):
        return latin(original)
    if key(mine) == key(original) and (
        ("cyrillic" in scripts(mine) and "cyrillic" not in scripts(original))
        or (original.isascii() and not mine.isascii())
    ):
        return mine
    return original


def folder(title, year, id_tag=""):
    return clean(title) + (f" ({year})" if year else "") + (f" {id_tag}" if id_tag else "")


def episode(show, season, episodes, title=""):
    number = f"S{season:02}E{episodes[0]:02}" + (f"-E{episodes[-1]:02}" if len(episodes) > 1 else "")
    title = "" if _NO_TITLE.fullmatch(title.strip()) else clean(title)
    name = f"{show} - {number}"
    return f"{name} - {title}" if title and len(f"{name} - {title}".encode()) <= 200 else name


def language(text):
    out = []
    for word in reversed(re.split(r"[ ._()\[\]]+|-(?!(?:(?i:latn|cyrl)|[A-Z]{2}|br)\b)", text)):
        low = match_key(word)
        code = (
            low
            if low in _FLAGS
            else _LANGUAGES.get(low)
            or (
                word
                if word in (low, low.upper()) and low in _CODES or re.fullmatch(r"[a-z]{2}-(?:latn|cyrl|[a-z]{2})", low)
                else None
            )
        )
        if code and code not in out:
            out.insert(0, code)
        elif word and low not in ("latinica", "cirilica", "titlovi", "titl", "sub", "subs"):
            break
    return "".join(f".{x.lower() if x.isupper() else x}" for x in out)


def side_name(name, stem, new):
    rest = name[len(stem) :]
    if not name.startswith(stem) or rest[:1] not in (".", "-", "_", " "):
        return None
    base, _, ext = rest.rpartition(".")
    if ext.lower() in SUBTITLE and base:
        words = language(base)
        return f"{new}{words if set(words.split('.')[1:]) - _FLAGS else base}.{ext}"
    extra = re.fullmatch(r"[ ._-]+(trailer|teaser|featurette|interview|sample)", base, re.I)
    if ext.lower() in VIDEO and not extra:
        return None
    return f"{new}-{extra[1].lower()}.{ext}" if extra else new + rest


def tag(ids, order, style):
    scheme = next((x for x in order if ids.get(x)), None)
    return "" if not scheme else f"[{scheme}id-{ids[scheme]}]" if style == "jellyfin" else f"{{{scheme}-{ids[scheme]}}}"
