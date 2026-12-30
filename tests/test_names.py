import os
import sys
import unicodedata

import core
import plans
import pytest
import queries
from names import clean_stem, find_date, keyword_re, match_key, nfc


def NFD(s):
    return unicodedata.normalize("NFD", s)


@pytest.mark.parametrize(
    "stem, want",
    [
        ("Résumé - Copia", "Résumé"),
        ("Copia Contrato", "Copia Contrato"),
        ("Copia de pasaporte", "Copia de pasaporte"),
        ("Копия документа", "Копия документа"),
        ("Résumé - copia (2)", "Résumé"),
        ("Contract - Copy", "Contract"),
        ("Contract - Copy (3)", "Contract"),
        ("Contract copy", "Contract"),
        ("Contract copy 2", "Contract"),
        ("Contract copia 2", "Contract"),
        ("Contract (copia)", "Contract"),
        ("Contract (1)", "Contract"),
        ("Договор - Копия (2)", "Договор"),
        ("Vertrag - Kopie", "Vertrag"),
        ("report - Kopia", "report"),
        ("Bericht - Kopie (2)", "Bericht"),
        ("Rapport - Copie", "Rapport"),
        ("Informe (copia)", "Informe"),
        ("Relatório - Cópia", "Relatório"),
        ("Отчёт — копия", "Отчёт"),
        ("Copia de pasaporte", "Copia de pasaporte"),
        ("Hard copy", "Hard copy"),
        ("Report_copy", "Report"),
        ("Report_copy_2", "Report"),
        ("Report_-_Copy", "Report"),
        ("Certified copy", "Certified copy"),
        ("The Art of the Copy", "The Art of the Copy"),
        ("Hard copy - Copy", "Hard copy"),
        ("Copy of budget", "budget"),
        ("Copy editing notes", "Copy editing notes"),
        ("Copia", "Copia"),
        ("Report (2024)", "Report (2024)"),
        ("Счёт 15. 1. 2024", "Счёт 15. 1. 2024"),
        ("invalid 32.13.2024.", "invalid 32.13.2024"),
        ("Reçu 12.05.2023.", "Reçu 12.05.2023."),
        ("Reçu 12.05.2023. - Copia", "Reçu 12.05.2023."),
        ("Notes...", "Notes"),
        ("Version 2.", "Version 2"),
    ],
)
def test_copy_markers(stem, want):
    assert clean_stem(stem) == clean_stem(NFD(stem)) == want


@pytest.mark.parametrize(
    "name, want",
    [
        ("Reçu 12.05.2023.", "2023-05-12"),
        ("Scan 12. 5. 2023", "2023-05-12"),
        ("Statement 1.5.2023.pdf", "2023-05-01"),
        ("Statement 12-05-2023", "2023-05-12"),
        ("Statement 12_05_2023", "2023-05-12"),
        ("Invoice 05-25-2023", "2023-05-25"),
        ("IMG_20230512_101010", "2023-05-12"),
        ("2021-07-14 plage", "2021-07-14"),
        ("2023_05_12 meeting", "2023-05-12"),
        ("Scan 2023-05-12 of 01.02.2020.", "2023-05-12"),
        ("Reçu 31.02.2023.", None),
        ("version 1.2.3", None),
        ("tel 0123456789", None),
        ("PIT-37 2023", None),
        ("Reçu 13.05.2023..pdf", "2023-05-13"),
    ],
)
def test_find_date(name, want):
    assert find_date(name) == find_date(NFD(name)) == want


@pytest.mark.parametrize(
    "a, b",
    [
        ("reçu", NFD("reçu")),
        ("reçu", "recu"),
        ("moskva", "москва"),
        ("reçu", "REÇU"),
        ("Café_scan", "cafe scan"),
    ],
)
def test_match_key_agrees(a, b):
    assert match_key(a) == match_key(b)


@pytest.mark.parametrize(
    "kw, text, hit",
    [
        ("reçu", "Recu de loyer", True),
        ("moskva", "Москва 2023", True),
        ("reçu", NFD("REÇUS 2023"), True),
        ("reçu", "precu", False),
        ("cv", "CV Mark 2024", True),
        ("cv", "cvs list", False),
        ("vat", "VAT-return", True),
        ("vat", "vatx", False),
        ("tax", "tax_return_2023", True),
        ("tax", "taxi receipt", False),
        ("carte grise", "carte_grise_scan", True),
        ("bank statement", "Bank-Statement-May", False),
        ("bank statement", "Bank statement May", True),
        ("pit", "PIT-37 2023", True),
    ],
)
def test_keyword_re(kw, text, hit):
    assert bool(keyword_re(kw).search(match_key(text))) == hit


from conftest import D, tree  # noqa: F401
from conftest import scan as _scan
from conftest import write as _write


def _ops(res):
    con = core.db()
    rows = con.execute("SELECT op,src,dst FROM ops WHERE plan_id=? ORDER BY seq", (res["plan_id"],)).fetchall()
    con.close()
    return [tuple(r) for r in rows]


def test_rename_skips_collision_with_nfd_or_case_twin(tree):
    _write("s/" + NFD("Résumé.pdf"), b"original")
    _write("s/Résumé - Copia.pdf", b"copy")
    _write("s/contract.pdf")
    _write("s/Contract - Copy.pdf")
    _scan()
    res = plans.plan_rename("s", "{name}")
    assert res["plan_id"] is None and res["summary"]["skipped"] == 2


def test_builder_names_and_folders_are_nfc_aware(tree):
    _write("s/dst/" + NFD("Reçu.pdf"))
    os.makedirs(os.path.join(D, "s", NFD("Reçus")))
    b = plans.Builder()
    b.move("s/a/Reçu.pdf", "s/dst/Reçu.pdf")
    b.move("s/x.pdf", "s/Reçus/x.pdf")
    b.move("s/b.pdf", "s/New/" + "Reçu.pdf")
    b.move("s/c.pdf", "s/" + NFD("New") + "/" + NFD("Reçu.pdf"))
    assert [o[2] for o in b.ops][:2] == ["s/dst/Reçu (2).pdf", "s/" + NFD("Reçus") + "/x.pdf"]
    assert [nfc(o[2]) for o in b.ops][2:] == ["s/New/Reçu.pdf", "s/New/Reçu (2).pdf"]


def test_apply_skips_when_nfd_twin_appeared(tree):
    _write("s/Résumé - Copia.pdf")
    _scan()
    res = plans.plan_rename("s", "{name}")
    _write("s/" + NFD("Résumé.pdf"), b"appeared later")
    plans.apply_plan(dict(core.JOB), res["plan_id"])
    con = core.db()
    st = con.execute("SELECT status FROM ops WHERE plan_id=?", (res["plan_id"],)).fetchone()[0]
    con.close()
    assert st == "skipped"
    assert os.path.exists(os.path.join(D, "s/Résumé - Copia.pdf"))


def test_dupe_keep_ranking_prefers_originals(tree):
    import time

    for rel in ["d/Plan-DESKTOP-ABC1234.pdf", "d/Downloads/Plan.pdf", "d/Docs/Plan (1).pdf", "d/Docs/Plan.pdf"]:
        _write(rel, b"same plan" * 50)
    os.utime(os.path.join(D, "d/Docs/Plan.pdf"), (time.time() + 99, time.time() + 99))
    _scan()
    core.find_dupes(dict(core.JOB))
    assert queries.dupe_groups()["groups"][0]["keep"] == "d/Docs/Plan.pdf"


def test_dupe_keep_ranking_prefers_a_library_to_a_backup(tree):
    for rel in ["Backup old laptop/pictures/DSC1.JPG", "Photos/Misc/DSC1.JPG", "Downloads/DSC1 (1).JPG"]:
        _write("d/" + rel, b"same photo" * 100)
    os.utime(os.path.join(D, "d/Backup old laptop/pictures/DSC1.JPG"), (1, 1))
    _scan()
    core.find_dupes(dict(core.JOB))
    assert queries.dupe_groups()["groups"][0]["keep"] == "d/Photos/Misc/DSC1.JPG"


def test_empty_folders_plan_apply_undo(tree):
    for d in [
        "s/a/b/c",
        "s/a/d",
        "s/keep/@eaDir",
        "s/JD/12 Money/12.03 Invoices",
        "s/full",
        "homes/bob",
        "homes/anna/Photos",
    ]:
        os.makedirs(os.path.join(D, d))
    _write("s/full/x.txt")
    got = plans.empty_dirs("")
    assert set(got) == {"s/a/b/c", "s/a/b", "s/a/d", "s/a"}
    assert got.index("s/a/b/c") < got.index("s/a/b") < got.index("s/a")
    res = plans.plan_empty_dirs("s")
    plans.apply_plan(dict(core.JOB), res["plan_id"])
    assert not os.path.exists(os.path.join(D, "s/a"))
    assert os.path.isdir(os.path.join(D, "s/JD/12 Money/12.03 Invoices"))
    plans.undo_plan(dict(core.JOB), res["plan_id"])
    assert os.path.isdir(os.path.join(D, "s/a/b/c")) and os.path.isdir(os.path.join(D, "s/a/d"))


@pytest.mark.skipif(sys.platform != "linux", reason="only Linux allows such names")
def test_scan_skips_names_that_are_not_utf8(tree):
    os.makedirs(os.path.join(D, "s"))
    with open(os.path.join(D.encode(), "s/Счёт.pdf".encode("cp1251")), "wb") as f:
        f.write(b"x")
    _write("s/ok.pdf")
    job = dict(core.JOB)
    core.scan(job)
    con = core.db()
    assert [r[0] for r in con.execute("SELECT path FROM files")] == ["s/ok.pdf"]
    con.close()
    assert "probably: Счёт.pdf" in core.get_setting("bad_names")


def test_new_names_must_work_everywhere(tree):
    _write("s/.hidden.pdf")
    _write("s/con (1).txt")
    _write("s/" + "Ж" * 123 + ".txt")
    _scan()
    res = plans.plan_rename("s", "{name}")
    assert [d for _, _, d in _ops(res)] == ["s/con_.txt"]
    res = plans.plan_rename("s", "{date} {name}")
    names = [d.rsplit("/", 1)[1] for _, _, d in _ops(res)] if res["plan_id"] else []
    assert not any(n.startswith(".") or n.endswith(".hidden.pdf") for n in names)
    assert res["summary"]["skipped"]
    b = plans.Builder()
    assert not b.move("s/x.pdf", "s/New. /x.pdf")
    assert b.move("s/con (1).txt", "s/_to_delete/2026-01-01/con (1).txt")


def test_list_of_duplicates_follows_the_size_of_the_last_search(tree):
    from routes.files import dupes

    for name, size in (("small", 10), ("big", 5000)):
        _write(f"a/{name}.bin", b"x" * size)
        _write(f"a/{name} copy.bin", b"x" * size)
    _scan()
    for smallest, sets in ((1, 2), (1000, 1), (1, 2)):
        core.find_dupes(dict(core.JOB), smallest)
        assert dupes()["groups_total"] == sets


def test_the_name_with_fewer_copy_marks_stays(tree):
    for i, name in enumerate(["backup-router.tar(2).gz", "backup-router.tar(1).gz", "backup-router.tar.gz"]):
        _write(f"d/{name}", b"config" * 50)
        os.utime(os.path.join(D, "d", name), (i + 1, i + 1))
    _scan()
    core.find_dupes(dict(core.JOB))
    assert queries.dupe_groups()["groups"][0]["keep"] == "d/backup-router.tar.gz"


def test_duplicates_only_in_some_folders(tree):
    import plans

    for rel in ["a/docs/x.pdf", "a/docs/old/x.pdf", "a/docs 2/x.pdf", "b/x.pdf", "a/docs/y.pdf", "b/y.pdf"]:
        _write(rel, rel[-5:].encode() * 50)
    _scan()
    for folders, gone in [(["a/docs"], ["a/docs/old/x.pdf"]), (["a/docs/old", "b"], ["a/docs/old/x.pdf"]), (["b"], [])]:
        core.find_dupes(dict(core.JOB), 1, folders)
        assert queries.last_search()["folders"] == folders
        assert plans.auto_dupe_selection(**queries.last_search()) == gone
    core.find_dupes(dict(core.JOB))
    assert len(plans.auto_dupe_selection()) == 4


def test_duplicates_in_a_visual_studio_project_stay(tree):
    _write("s/work/App/App.sln", b"solution")
    for rel in ["s/work/App/packages/Lib.1.0/lib.dll", "s/work/App/App/bin/lib.dll", "s/work/x.pdf", "s/work/y.pdf"]:
        _write(rel, rel[-4:].encode() * 50)
    _scan()
    core.find_dupes(dict(core.JOB))
    assert [g["keep"] for g in queries.dupe_groups()["groups"]] == ["s/work/x.pdf"]
