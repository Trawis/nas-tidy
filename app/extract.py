import codecs
import html
import logging
import re
import subprocess
import sys
import time
import zipfile

import storage
from names import guess_decode
from storage.local import abspath

logging.getLogger("pypdf").setLevel(logging.ERROR)

TEXT_EXT = {
    "txt",
    "md",
    "csv",
    "tsv",
    "log",
    "json",
    "xml",
    "html",
    "htm",
    "yml",
    "yaml",
    "ini",
    "srt",
    "rtf",
    "eml",
    "vcf",
}
ZIP_DOCS = {
    "docx": ["word/document.xml"],
    "docm": ["word/document.xml"],
    "odt": ["content.xml"],
    "ods": ["content.xml"],
    "odp": ["content.xml"],
    "pptx": [f"ppt/slides/slide{i}.xml" for i in range(1, 6)],
    "xlsx": ["xl/sharedStrings.xml", *(f"xl/worksheets/sheet{i}.xml" for i in range(1, 6))],
}
MAX_PDF_BYTES = 30 << 20
PDF_TIMEOUT = 20
MAX_ZIP_MEMBER = 4 << 20
MAX_TEXT_BYTES = 64 << 10
PDF_PAGES = 2


def _clean(text, chars):
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", text)
    lines = (" ".join(x.split()) for x in text.splitlines())
    return "\n".join(x for x in lines if x)[:chars]


def decode_text(b):
    for bom, enc in ((codecs.BOM_UTF8, "utf-8-sig"), (codecs.BOM_UTF16_LE, "utf-16"), (codecs.BOM_UTF16_BE, "utf-16")):
        if b.startswith(bom):
            return b.decode(enc, errors="replace")
    try:
        return codecs.getincrementaldecoder("utf-8")().decode(b, final=False)
    except UnicodeDecodeError:
        pass
    return guess_decode(b)[0]


def _xml_text(xml):
    xml = re.sub(r"</(w:p|text:p|text:h|a:p|si|is)>|<w:br/>|<text:line-break/>", "\n", xml)
    xml = re.sub(r"<w:tab/>|<text:tab/>", " ", xml)
    return html.unescape(re.sub(r"<[^<>]+>", "", xml))


def _from_zip(path, members, chars):
    out = []
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        for m in members:
            if m in names:
                with z.open(m) as f:
                    xml = f.read(MAX_ZIP_MEMBER).decode("utf-8", "replace")
                    if m.startswith("xl/worksheets"):
                        xml = "".join(p.partition("</is>")[0] + "</is>" for p in xml.split("<is>")[1:])
                    out.append(_xml_text(xml))
            if sum(map(len, out)) > chars * 2:
                break
    return "\n".join(out)


_PDF_CHILD = """
import logging, sys
logging.disable(logging.CRITICAL)
from pypdf import PdfReader
r = PdfReader(sys.argv[1], strict=False)
if r.is_encrypted and not r.decrypt(""):
    sys.exit(3)
text = "\\n".join((p.extract_text() or "") for p in r.pages[:int(sys.argv[2])])
sys.stdout.buffer.write(text.encode("utf-8", "replace"))
"""


def _from_pdf(path, size):
    if size > MAX_PDF_BYTES:
        return "pdf-too-big", ""
    try:
        child = (
            [sys.executable, "--pdf-text"]
            if getattr(sys, "frozen", False)
            else [sys.executable, "-I", "-c", _PDF_CHILD]
        )
        r = subprocess.run(
            [*child, path, str(PDF_PAGES)],
            capture_output=True,
            timeout=PDF_TIMEOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired:
        return "pdf-timeout", ""
    if r.returncode == 3:
        return "pdf-encrypted", ""
    if r.returncode != 0:
        return "pdf-error", ""
    text = r.stdout.decode("utf-8", "replace")
    return ("pdf" if text.strip() else "pdf-no-text"), text


def extract(rel, ext, size, chars):
    if storage.of(rel) is not storage.LOCAL:
        return "cloud", ""
    try:
        p = abspath(rel)
        if ext == "pdf":
            method, text = _from_pdf(p, size)
        elif ext in ZIP_DOCS:
            method, text = ext, _from_zip(p, ZIP_DOCS[ext], chars)
        elif ext in TEXT_EXT:
            with open(p, "rb") as f:
                method, text = "text", decode_text(f.read(MAX_TEXT_BYTES))
            if ext in ("html", "htm", "xml"):
                text = html.unescape(re.sub(r"<[^<>]+>", " ", text))
        else:
            return "none", ""
        return method, _clean(text, chars)
    except Exception as e:
        return f"error: {type(e).__name__}", ""


def snippet(con, row, chars):
    r = con.execute("SELECT * FROM snippets WHERE path=?", (row["path"],)).fetchone()
    if (
        r
        and r["size"] == row["size"]
        and r["mtime"] == row["mtime"]
        and ((r["chars"] or 0) >= chars or len(r["text"]) < (r["chars"] or 0))
    ):
        return r["method"], r["text"][:chars]
    method, text = extract(row["path"], row["ext"], row["size"], chars)
    con.execute(
        "INSERT OR REPLACE INTO snippets(path,size,mtime,method,text,chars,created) VALUES(?,?,?,?,?,?,?)",
        (row["path"], row["size"], row["mtime"], method, text, chars, time.time()),
    )
    return method, text
