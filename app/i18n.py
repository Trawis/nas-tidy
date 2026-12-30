import functools
import json
import logging
import os
import re

STATIC = os.path.join(os.path.dirname(__file__), "static")
FOLDER = os.path.join(STATIC, "lang")
PLURALS = {}


def _read(code):
    with open(os.path.join(FOLDER, code + ".json"), encoding="utf-8") as f:
        return {f"{part}.{name}": text for part, texts in json.load(f).items() for name, text in texts.items()}


ENGLISH = _read("en")
_now = {"language": "en", "texts": ENGLISH}


def languages():
    return ["en", *sorted(f[:-5] for f in os.listdir(FOLDER) if f.endswith(".json") and f != "en.json")]


def language():
    return _now["language"]


def _values(text):
    text = " ".join(text.values()) if isinstance(text, dict) else text
    return set(re.findall(r"\{(\w+)\}", text.replace("{{", "").replace("}}", "")))


def _fits(new, english):
    return type(new) is type(english) and _values(new) == _values(english) and (type(new) is str or "other" in new)


def use(code):
    code = code if code in languages() else "en"
    texts = dict(ENGLISH)
    try:
        for name, text in _read(code).items():
            if text and name in ENGLISH and _fits(text, ENGLISH[name]):
                texts[name] = text
            elif text:
                logging.getLogger("nas-tidy").warning(
                    "%s.json: %s is not used, it doesn't match the English text", code, name
                )
    except (OSError, ValueError, AttributeError) as e:
        logging.getLogger("nas-tidy").error("%s.json can't be read: %s", code, e)
        code = "en"
    _now.update(language=code, texts=texts)
    page.cache_clear()


def num(n):
    return f"{n:,}"


def tr(name, /, **values):
    text = _now["texts"][name]
    if isinstance(text, dict):
        form = PLURALS.get(language(), lambda n: "one" if n == 1 else "other")(values["n"])
        text = text.get(form) or text["other"]
    for k in ("n", "total"):
        if isinstance(values.get(k), int):
            values[k] = num(values[k])
    return text.format(**values) if values else text


@functools.lru_cache
def page(file):
    with open(os.path.join(STATIC, file), encoding="utf-8") as f:
        html = f.read()
    texts = json.dumps(_now["texts"], ensure_ascii=False).replace("<", "\\u003c")
    more = {"language": language(), "texts": texts}
    return re.sub(r"\{\{([\w.]+)\}\}", lambda m: more.get(m[1]) or _now["texts"][m[1]], html)
