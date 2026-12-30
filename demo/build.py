import ast
import base64
import json
import os
import re
import sys

import segno

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import i18n

HERE = os.path.dirname(os.path.abspath(__file__))
A = os.path.join(HERE, "..", "app", "")
OUT = os.path.join(HERE, "..", "dist", "demo", "index.html")
src = open(A + "defaults.py", encoding="utf-8").read()
grab = lambda n: re.search(n + r' = """(.*?)"""', src, re.S)[1]
kinds = ast.literal_eval(re.search(r"KIND_EXT = (\{.*?\n\})", open(A + "core.py", encoding="utf-8").read(), re.S)[1])
ver = re.search(r'"(.*?)"', open(A + "version.py").read())[1]
html = i18n.page("index.html")
css, server = (open(p, encoding="utf-8").read() for p in (A + "static/style.css", os.path.join(HERE, "server.js")))
js, done = "", []


def add(name):
    global js
    if name in done:
        return
    done.append(name)
    text = open(f"{A}static/js/{name}.js", encoding="utf-8").read()
    for other in re.findall(r'^import .*?"\./(\w+)\.js";$', text, re.M | re.S):
        add(other)
    js += re.sub(r'^export |^import .*?"\./\w+\.js";\n', "", text, flags=re.M | re.S)


add("app")


def rep(s, a, b, n=1):
    assert s.count(a) == n, (s.count(a), a)
    return s.replace(a, b)


m = re.search(r"@media \(prefers-color-scheme: dark\) \{\n  :root \{(.*?)\n  \}\n\}", css, re.S)
css = css.replace(
    m[0],
    ":root{color-scheme:light}@media (prefers-color-scheme:dark){:root:not([data-theme=light]){color-scheme:dark;"
    + m[1]
    + "}}\n:root[data-theme=dark]{color-scheme:dark;"
    + m[1]
    + "}",
)
css += """
.demo{display:flex;flex-wrap:wrap;gap:4px 12px;align-items:center;margin:0 0 16px;font-size:13px;color:var(--muted)}.demo button{min-height:28px;padding:2px 10px;font-size:12.5px}
a.button[href^="/api/"],.foot a,#ai>details.panel:not(#aiSetup),#aiSetup,.panel:has(>a[href="/api/backup"]){display:none!important}
"""
js = rep(js, "await fetch(path, o)", "await demo(path, o)")
js, n = re.subn(r"const fileUrl = .*?;\n", "const fileUrl = demoPhoto;\n", js)
assert n == 1
js, n = re.subn(r"const thumbUrl = .*?;\n", "const thumbUrl = demoPhoto;\n", js)
assert n == 1
js = js.replace("location.origin", '"http://192.168.1.10:8765"')
js = rep(
    js, """if (location.hash !== "#" + h) history[replace ? "replaceState" : "pushState"](null, "", "#" + h);""", ""
)
js = rep(js, 's.setup ? show("setup", true) : route(true);', 'show("setup", true);')
js = rep(js, 'window.addEventListener("hashchange", () => route());', "")
extra = """
document.addEventListener("click", e => { const a = e.target.closest('a[href^="#"]'); if (!a || a.classList.contains("skip")) return; if (!e.defaultPrevented && loaders[a.hash.slice(1)]) show(a.hash.slice(1)); e.preventDefault(); });
for (const [i, v] of [["orgScope", "Unsorted"], ["renScope", "Unsorted"], ["jdScope", "Documents"], ["aiScope", "Documents"]]) $("#" + i).value = "homes/anna/Drive/" + v;
$("#mdScope").value = "video/Movies"; document.querySelectorAll("[name=mdKind]").forEach(r => r.addEventListener("change", () => $("#mdScope").value = r.value === "movie" ? "video/Movies" : r.value === "show" ? "video/TV Shows" : "video/Anime"));
$("#demoReset").onclick = () => location.reload();
"""
html = rep(html, '<link rel="stylesheet" href="/static/style.css">', "<style>\n" + css + "</style>")
html = re.sub(r'<link rel="icon".*?>\n', "", html)
logo = "data:image/svg+xml;base64," + base64.b64encode(open(A + "static/tmdb.svg", "rb").read()).decode()
html = html.replace("/static/tmdb.svg", logo)
html = rep(
    html,
    "<title>NAS Tidy</title>",
    '<title>NAS Tidy demo</title>\n<meta name="claude:search" content="Clickable demo of NAS Tidy, an app that finds duplicate files, shows what takes space, sorts and renames files, and names movies and shows for media servers, on a NAS, computer or cloud. Uses made-up files: scan, find duplicates, make a plan, apply it and undo it. Similar to a duplicate finder and disk space analyzer with a sidebar and light and dark looks.">',
)
html = rep(
    html,
    '<main id="main" tabindex="-1">',
    '<main id="main" tabindex="-1">\n<div class="demo"><span>Demo · made-up files, simulated AI</span><button id="demoReset">Start over</button></div>',
)
secret = "NASTIDYDEMO2NASTIDYDEMO2NASTIDY2"
qr = segno.make(f"otpauth://totp/NAS%20Tidy:demo?secret={secret}&issuer=NAS%20Tidy%20demo", error="m").svg_data_uri(
    scale=5, dark="#000", light="#fff"
)
data = f"const DEMO_SECRET = {json.dumps(secret)}, DEMO_QR = {json.dumps(qr)};\n"
data += f"const KIND_EXT = {json.dumps(kinds, ensure_ascii=False)};\nconst DEMO_VERSION = {json.dumps(ver)}, DEMO_RULES = {json.dumps(grab('DEFAULT_RULES'), ensure_ascii=False)}, DEMO_OUTLINE = {json.dumps(grab('DEFAULT_OUTLINE'), ensure_ascii=False)};\n"
body = data + server + js + extra
assert "</script" not in body
html = rep(html, '<script type="module" src="/static/js/app.js"></script>', "<script>\n" + body + "</script>")
os.makedirs(os.path.dirname(OUT), exist_ok=True)
with open(OUT, "w", encoding="utf-8") as f:
    f.write(html)
print(OUT)
