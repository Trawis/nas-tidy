import ast
import html
import os
import re
import textwrap

from markdown_it import MarkdownIt

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
GITHUB = "https://github.com/Trawis/nas-tidy/blob/main/"
PAGES = {"manual.md": "manual", "algorithms.md": "algorithms"}
WIDTH, MAIN, SIDE_X, SIDE = 360, 214, 248, 112


def read(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as f:
        return f.read()


def text(x, y, lines, style="", step=17):
    top = y - (len(lines) - 1) * step / 2 + 5
    return "".join(
        f'<text x="{x:g}" y="{top + i * step:g}" text-anchor="middle" class="{style}">{html.escape(line)}</text>'
        for i, line in enumerate(lines)
    )


def chart(source, name):
    kinds, words, down, side = {}, {}, {}, {}
    for line in source.strip().split("\n")[1:]:
        line = line.strip().replace("#quot;", '"')
        if m := re.fullmatch(r'(\w+)(\(\[|\{\{|\[)"(.+)"(?:\]\)|\}\}|\])', line):
            kinds[m[1]], words[m[1]] = {"([": "end", "{{": "ask", "[": "step"}[m[2]], m[3]
        elif m := re.fullmatch(r'(\w+) -->(?:\|(\w+)\|)? \w+\["(.+)"\]', line):
            side[m[1]] = m[3], m[2] or ""
        elif m := re.fullmatch(r"(\w+) -->(?:\|(\w+)\|)? \w+", line):
            down[m[1]] = m[2] or ""
        else:
            raise ValueError(f"Chart: {line}")
    y, out, before = 2, [], None
    for key, kind in kinds.items():
        lines = textwrap.wrap(words[key], 25)
        beside, answer = side.get(key, ("", ""))
        beside = textwrap.wrap(beside, 15)
        height = max(len(lines) * 17 + 20, len(beside) * 16 + 14 if beside else 0, 38)
        middle = y + height / 2
        if before:
            out.append(f'<path class="line" d="M{MAIN / 2} {y - 28}V{y - 3}" marker-end="url(#{name})"/>')
            out.append(f'<text x="{MAIN / 2 + 11}" y="{y - 11}" class="small">{down[before]}</text>')
        if kind == "ask":
            out.append(
                f'<path class="ask" d="M13 {y}H{MAIN - 13}L{MAIN} {middle}L{MAIN - 13} {y + height}H13L0 {middle}Z"/>'
            )
        else:
            out.append(f'<rect class="{kind}" x="0" y="{y}" width="{MAIN}" height="{height}" rx="8"/>')
        out.append(text(MAIN / 2, middle, lines, "on" if kind == "end" else ""))
        if beside:
            out.append(f'<path class="line" d="M{MAIN} {middle}H{SIDE_X - 3}" marker-end="url(#{name})"/>')
            out.append(text((MAIN + SIDE_X) / 2 - 3, middle - 13, [answer], "small"))
            out.append(f'<rect class="side" x="{SIDE_X}" y="{y}" width="{SIDE}" height="{height}" rx="8"/>')
            out.append(text(SIDE_X + SIDE / 2, middle, beside, "small", 16))
        before, y = key, y + height + 28
    arrow = (
        f'<defs><marker id="{name}" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="10" markerHeight="10" '
        'markerUnits="userSpaceOnUse" orient="auto"><path class="head" d="M0 0L8 4L0 8Z"/></marker></defs>'
    )
    label = html.escape(". ".join(words.values()))
    return f'<figure><svg viewBox="-1 0 {WIDTH + 2} {y - 26:g}" role="img" aria-label="{label}">{arrow}{"".join(out)}</svg></figure>'


def code(links):
    out = []
    for name, path in re.findall(r"\[`(\w+)`\]\(\.\./([\w/.]+)\)", links):
        source = read(path)
        node = next(n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.FunctionDef) and n.name == name)
        lines = textwrap.dedent("\n".join(source.split("\n")[node.lineno - 1 : node.end_lineno]))
        out.append(
            f"<details><summary><code>{name}</code> <span>{path}</span></summary>"
            f'<pre tabindex="0"><code>{html.escape(lines)}</code></pre>'
            f'<a href="{GITHUB}{path}#L{node.lineno}" target="_blank" rel="noopener">GitHub</a></details>'
        )
    return "".join(out)


def link(token):
    href = token.attrs["href"]
    if href == "https://trawis.github.io/nas-tidy/":
        href = "#demo"
    elif href.startswith(("http", "#")):
        pass
    elif href.partition("#")[0] in PAGES:
        page, _, place = href.partition("#")
        href = "#" + PAGES[page] + (f"-{place}" if place else "")
    else:
        href = GITHUB + os.path.normpath(os.path.join("docs", href))
    token.attrs["href"] = href
    if not href.startswith("#"):
        token.attrs |= {"target": "_blank", "rel": "noopener"}


def page(file):
    name, md = PAGES[file], MarkdownIt().enable("table")
    tokens, out, contents, aside = md.parse(read("docs/" + file)), [], [], False
    raw = lambda content: out.append(md.parse("<br>")[0].copy(type="html_block", content=content))
    for i, t in enumerate(tokens):
        if t.type == "heading_open" and t.tag == "h2":
            title = tokens[i + 1].content
            t.attrs["id"] = f"{name}-{re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')}"
            raw(("</div>" if aside else "") + ("</section>" if contents else "") + "<section>")
            contents.append((t.attrs["id"], title))
            aside = False
        elif t.type == "fence" and t.info == "mermaid":
            raw(chart(t.content, f"{name}{i}") + '<div class="beside">')
            aside = True
            continue
        elif t.type == "table_open":
            raw('<div class="scroll">')
        elif t.type == "inline" and t.content.startswith("Code: "):
            out.pop()
            raw(code(t.content))
            tokens[i + 1].hidden = True
            continue
        for child in t.children or []:
            if child.type == "link_open":
                link(child)
        out.append(t)
        if t.type == "table_close":
            raw("</div>")
    raw(("</div>" if aside else "") + ("</section>" if contents else ""))
    side = "".join(f'<a href="#{i}">{html.escape(title)}</a>' for i, title in contents)
    return f'<nav aria-label="Contents">{side}</nav><article>{md.renderer.render(out, md.options, {})}</article>'


def main():
    style = read("app/static/style.css")
    icon = re.search(r'<link rel="icon"[^>]*>', read("app/static/index.html"))[0]
    out = read("demo/pages.html")
    for key, value in {
        "colors": style[: style.index("* {")],
        "icon": icon,
        "version": re.search(r'"(.*?)"', read("app/version.py"))[1],
        "manual": page("manual.md"),
        "algorithms": page("algorithms.md"),
    }.items():
        assert out.count("{{" + key + "}}") == 1, key
        out = out.replace("{{" + key + "}}", value)
    with open(os.path.join(ROOT, "dist", "demo", "index.html"), "w", encoding="utf-8") as f:
        f.write(out)


main()
