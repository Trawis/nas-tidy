import datetime
import functools
import re
import unicodedata

from i18n import tr

BAD_CHARS = re.compile('[<>:"\\\\|?*\\x00-\\x1f\\uf001-\\uf029]')
CAMERA = re.compile(
    r"^((IMG|VID|MVI|DSC|DSCF|DSCN|PXL|MVIMG|PANO|GOPR|GH|DJI|MOV|WhatsApp (Image|Video)|"
    r"Screenshot|Screen Shot|Snimka zaslona|Photo)[ _-]?\(?E?\d|P\d{7})",
    re.I,
)


def nfc(s):
    return unicodedata.normalize("NFC", s or "")


def visible(s):
    return re.sub("[\u200b\u200e\u200f\u202a-\u202e\u2060-\u2069\ufeff]", "", s)


def same_key(s):
    return nfc(s).casefold()


CYR = {
    "а": "a",
    "б": "b",
    "в": "v",
    "г": "g",
    "д": "d",
    "ђ": "đ",
    "е": "e",
    "ж": "ž",
    "з": "z",
    "и": "i",
    "ј": "j",
    "к": "k",
    "л": "l",
    "љ": "lj",
    "м": "m",
    "н": "n",
    "њ": "nj",
    "о": "o",
    "п": "p",
    "р": "r",
    "с": "s",
    "т": "t",
    "ћ": "ć",
    "у": "u",
    "ф": "f",
    "х": "h",
    "ц": "c",
    "ч": "č",
    "џ": "dž",
    "ш": "š",
    "ѓ": "gj",
    "ќ": "kj",
    "ѕ": "dz",
    "й": "j",
    "щ": "št",
    "ъ": "",
    "ы": "y",
    "ь": "",
    "э": "e",
    "ю": "ju",
    "я": "ja",
    "ё": "e",
    "є": "je",
    "і": "i",
    "ї": "ji",
    "ґ": "g",
}
FOLD = {"đ": "dj", "ł": "l", "ø": "o", "æ": "ae", "œ": "oe", "ß": "ss", "ı": "i"}


def match_key(s):
    s = nfc(s).casefold()
    s = "".join(CYR.get(ch, ch) for ch in s)
    s = "".join(FOLD.get(ch, ch) for ch in s)
    s = "".join(ch for ch in unicodedata.normalize("NFD", s) if not unicodedata.combining(ch))
    s = s.replace("_", " ")
    return re.sub(r"\s+", " ", s).strip()


_ENDINGS = "[aeiou]s?|s|[eoi]m|[eo]g|oj|ih|[eo]v[aeiu]?|[aio]ma|[eo]vima"


def keyword_re(keyword):
    k = match_key(keyword)
    if not k:
        return None
    *words, last = k.split(" ")
    vowel = len(last) >= 5 and last[-1] in "aeiou"
    parts = [re.escape(w[:-1]) + "[aeiou]?" if len(w) >= 5 and w[-1] in "aeiou" else re.escape(w) for w in words]
    if len("".join([*words, last])) < 4:
        return re.compile(rf"(?<![^\W_]){' '.join([*parts, re.escape(last)])}(?![^\W_])")
    ending = _ENDINGS if vowel else _ENDINGS + "|e[nr]"
    parts.append(re.escape(last[:-1] if vowel else last) + f"(?:{ending})?")
    return re.compile(rf"(?<![^\W_]){' '.join(parts)}(?![^\W\d_])")


def keyword_weight(keyword):
    return max(1, len(match_key(keyword).split()))


_COPY_WORDS = r"(?:copy|kopie|copie|copia|cópia|kopia|копия|kopija|копија)"
COPY_SUFFIX = re.compile(
    r"([\s_]*[-–—][\s_]*" + _COPY_WORDS + r"([\s_]*\(\d+\))?"
    r"|\s*\(\s*" + _COPY_WORDS + r"(\s+\d+)?\s*\)"
    r"|\s*\([1-9]\d?\)"
    r"|[\s_]+(copy|" + _COPY_WORDS + r"[\s_]+\d+))$",
    re.I,
)
COPY_PREFIX = re.compile(r"^(?:copy of|kopija od)[\s_-]+", re.I)
COPYISH = re.compile(
    r"\([1-9]\d?\)|(?<![^\W_])(copy|kopie|copie|copia|cópia|kopia|копия|kopija|копија|duplicate|duplikat|дупликат|"
    r"backup|old|stari|conflict|conflicted|konflikt)(?![^\W_])"
    r"|_conflict|synologydrive conflict",
    re.I,
)
ONEDRIVE_CONFLICT = re.compile(r"-(DESKTOP|LAPTOP)-[A-Z0-9]{5,}$")


NOT_A_COPY = re.compile(
    r"(?<![^\W_])((hard|carbon|certified|true|fair|signed|digital|paper|backup|spare|master|the|a)[\s_-]+copy"
    r"|(sigurnosna|rezervna|varnostna|ovjerena|overena|сигурносна|резервна|оверена)[\s_-]+(kopija|копија))$",
    re.I,
)


def copy_marks(name):
    stem = nfc(name).rsplit(".", 1)[0] if "." in name.lstrip(".") else nfc(name)
    return len(COPYISH.findall(stem)) + bool(ONEDRIVE_CONFLICT.search(stem))


_SPARE = (
    r"back-?ups?|bc?kps?|bc?kups?|copy|copies"
    r"|(sicherungs)?kopien?|sicherung(en)?|(reserve)?kopie(ën)?"
    r"|sauvegardes?|copies?|respaldos?|c[oó]pias?"
    r"|kopi[ae]|копи[яи]|kopij[ae]|bekap|копиј[ае]"
)
_OLD = "old|alte[rs]?|oude|ancien|vieux|viejo|antiguo|vecchio|antigo|stary|старый|stari|stara|staro|стари|стара|старо"
_THING = (
    "laptop|notebook|pc|computer|mac|phone|tablet|disk|drive|hdd|ssd|nas|server|files|stuff|rechner|handy|festplatte"
    "|ordinateur|ordenador|portátil|móvil|telefon|komputer|dysk|компьютер|диск|mobitel|računalo|kompjuter|рачунар"
)
SPARE_FOLDER = re.compile(
    rf"(?<![^\W_])({_SPARE}|({_OLD})[\s_-]+({_THING})|({_THING})[\s_-]+({_OLD}))(?![^\W_])|^({_OLD})$", re.I
)


@functools.lru_cache(20_000)
def is_spare(folder):
    return any(SPARE_FOLDER.search(p) for p in nfc(folder).split("/"))


def in_spare_folder(path):
    return is_spare(path.rpartition("/")[0])


DATE_DOTTED_END = re.compile(r"(?<![\d.])\d{1,2}\.\s*\d{1,2}\.\s*\d{4}$")


def clean_stem(stem):
    s = COPY_PREFIX.sub("", nfc(stem))
    prev = None
    while prev != s and not NOT_A_COPY.search(s):
        prev, s = s, COPY_SUFFIX.sub("", s)
    s = s.replace("_", " ")
    s = re.sub(r"\s+", " ", s).strip(" -")
    t = s.rstrip(". -")
    if s.endswith(".") and DATE_DOTTED_END.search(t) and find_date(t[-12:]):
        t += "."
    s = t
    return s or nfc(stem)


_Y = r"(19[7-9]\d|20[0-4]\d)"
DATE_ISO = re.compile(r"(?<!\d)" + _Y + r"[-_.]?(0[1-9]|1[0-2])[-_.]?(0[1-9]|[12]\d|3[01])(?!\d)")
DATE_TIME = re.compile(
    r"(?<!\d)" + _Y + r"(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?:[01]\d|2[0-3])[0-5]\d[0-5]\d\d{0,4}(?!\d)"
)
DATE_MS = re.compile(r"(?:FB_IMG_|mmexport)(1\d{12})(?!\d)")
DATE_DOTTED = re.compile(r"(?<![\d.])(\d{1,2})\.\s*(\d{1,2})\.\s*" + _Y + r"(?!\d)")
DATE_DASHED = re.compile(r"(?<![\d.])(\d{1,2})([-_])(\d{1,2})\2" + _Y + r"(?!\d)")


MONTH_YEAR = re.compile(
    r"(?<!\d)(?:" + _Y + r"[-_.](?:0[1-9]|1[0-2])|(?:0?[1-9]|1[0-2])"
    r"(?:[-_.]|\.\s)" + _Y + r")(?!\d)"
)


_MONTHS = (
    "jan|january|januar|janner|janvier|enero|gennaio|janeiro|januari|sijecanj|sijecnja|januara",
    "feb|february|februar|fevrier|febrero|febbraio|fevereiro|februari|veljaca|veljace|februara",
    "mar|march|marz|mars|marzo|marco|maart|ozujak|ozujka|mart|marta",
    "apr|april|avril|abril|aprile|travanj|travnja|aprila",
    "may|mai|mayo|maggio|maio|mei|svibanj|svibnja|maj",
    "jun|june|juni|juin|junio|giugno|junho|lipanj|lipnja|juna",
    "jul|july|juli|juillet|julio|luglio|julho|srpanj|srpnja|jula",
    "aug|august|aout|agosto|augustus|kolovoz|kolovoza|avgust|avgusta",
    "sep|sept|september|septembre|septiembre|settembre|setembro|rujan|rujna|septembar|septembra",
    "oct|okt|october|oktober|octobre|octubre|ottobre|outubro|oktobar|oktobra",
    "nov|november|novembre|noviembre|novembro|studeni|studenog|studenoga|novembar|novembra",
    "dec|dez|december|dezember|decembre|diciembre|dicembre|dezembro|prosinac|prosinca|decembar|decembra",
)
_WORDS = "|".join(f"(?P<m{i}>{words})" for i, words in enumerate(_MONTHS, 1))
MONTH_WORD = re.compile(
    r"(?<![a-z\d])(?:(?P<before>\d{1,2})(?:st|nd|rd|th)?[ .-]*(?:de )?)?(?<![a-z])(?:" + _WORDS + r")(?![a-z])"
    r"(?:[ .-]*(?P<after>\d{1,2})(?:st|nd|rd|th)?(?=[ ,]))?[ .,-]*(?:de )?(?P<year>19[7-9]\d|20[0-4]\d)(?!\d)"
)
SHORT_DATE = re.compile(r"(?<![\d.-])[0-3]\d([-._])[0-3]\d\1\d\d(?![\d.-]\d|\d)")


def _month_word(name):
    if not (m := MONTH_WORD.search(match_key(name))):
        return None
    return m["year"], next(i for i in range(1, 13) if m[f"m{i}"]), m["before"] or m["after"]


def is_dated(name):
    return bool(re.match(r"\d{4}-\d\d-\d\d", name) or find_date(name) or find_month(name) or SHORT_DATE.search(name))


def valid_date(y, m, d):
    try:
        return datetime.date(int(y), int(m), int(d)).isoformat()
    except ValueError:
        return None


def find_date(name):
    name = nfc(name)
    for m in (*DATE_ISO.finditer(name), *DATE_TIME.finditer(name)):
        if d := valid_date(m.group(1), m.group(2), m.group(3)):
            return d
    if m := DATE_MS.search(name):
        return datetime.date.fromtimestamp(int(m[1]) / 1000).isoformat()
    for m in DATE_DOTTED.finditer(name):
        if d := valid_date(m.group(3), m.group(2), m.group(1)):
            return d
    for m in DATE_DASHED.finditer(name):
        a, b, y = m.group(1), m.group(3), m.group(4)
        if d := valid_date(y, b, a) or valid_date(y, a, b):
            return d
    return valid_date(*word) if (word := _month_word(name)) and word[2] else None


def find_month(name):
    if m := MONTH_YEAR.search(nfc(name)):
        month, year = sorted(re.findall(r"\d+", m[0]), key=len)
        return valid_date(year, month, 1)
    return valid_date(word[0], word[1], 1) if (word := _month_word(name)) else None


def scripts(s):
    out = set()
    for ch in nfc(s):
        if ch.isalpha():
            n = unicodedata.name(ch, "")
            if n.startswith("CYRILLIC"):
                out.add("cyrillic")
            elif n.startswith("LATIN"):
                out.add("latin")
    return out


def lost_diacritics(original, suggestion):
    sug_words = {w.casefold() for w in re.findall(r"\w+", nfc(suggestion))}
    sug_keys = {match_key(w) for w in sug_words}
    lost = []
    for w in re.findall(r"\w+", nfc(original)):
        if (
            match_key(w) != w.casefold()
            and w.casefold() not in sug_words
            and match_key(w) in sug_keys
            and scripts(w) == {"latin"}
        ):
            lost.append(w)
    return lost


RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


def unsafe_name(name, max_bytes=255):
    if name.split(".", 1)[0].strip().casefold() in RESERVED:
        return tr("names.windows_doesnt_allow_name")
    if name != name.strip(" ") or name.endswith("."):
        return tr("names.name_starts_ends_space")
    if len(name.encode("utf-8")) > max_bytes:
        return tr("names.name_longer_than_bytes", n=max_bytes)
    return None


REMOTE = re.compile(r"([\w.+@][\w .+@-]*):(.*)", re.S)


def cloud_folder(text):
    m = REMOTE.fullmatch(text)
    path = m[2].strip("/") if m else ""
    if not m or ".." in path.split("/"):
        return None
    return f"{m[1]} {path.rpartition('/')[2]}".strip(), f"{m[1]}:{path}"


_LATIN_EXTRA = set("čćšžđČĆŠŽĐ")


def oddness(s):
    odd = sum(1 for c in s if ord(c) > 127 and c.isalpha() and c not in _LATIN_EXTRA and not "\u0400" <= c <= "\u04ff")
    for w in re.findall(r"[^\W\d_]{2,}", s):
        lat = any("a" <= c.lower() <= "z" or c in _LATIN_EXTRA for c in w)
        cyr = any("\u0400" <= c <= "\u04ff" for c in w)
        odd += 3 * (lat and cyr)
    return odd


def guess_decode(raw):
    cands = [(raw.decode(enc, errors="replace"), enc) for enc in ("cp1250", "cp1251")]
    return min(cands, key=lambda c: (oddness(c[0]), c[1] != "cp1250"))
