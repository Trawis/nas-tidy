import errno
import json
import os
import shutil
import subprocess
import sys
import unicodedata

import core
import plans
import pytest
import queries
import storage
from conftest import D, scan, tree, write  # noqa: F401
from storage import local, paths


def ops(pid):
    con = core.db()
    rows = [dict(r) for r in con.execute("SELECT * FROM ops WHERE plan_id=? ORDER BY seq", (pid,))]
    con.close()
    return rows


def status(pid):
    con = core.db()
    st = con.execute("SELECT status FROM plans WHERE id=?", (pid,)).fetchone()[0]
    con.close()
    return st


def standalone(monkeypatch, **shares):
    monkeypatch.setattr(paths, "STANDALONE", True)
    for name, folder in shares.items():
        monkeypatch.setitem(paths.SHARES, name, folder)


def files():
    return sorted(os.path.relpath(os.path.join(r, f), D).replace(os.sep, "/") for r, _, fs in os.walk(D) for f in fs)


def crash_after_first_move(pid):
    o = ops(pid)[0]
    os.makedirs(os.path.dirname(os.path.join(D, o["dst"])), exist_ok=True)
    os.rename(os.path.join(D, o["src"]), os.path.join(D, o["dst"]))
    con = core.db()
    con.execute("UPDATE plans SET status='applying' WHERE id=?", (pid,))
    con.commit()
    con.close()
    return o


def test_crash_between_move_and_record_is_recovered_and_undoable(tree):
    for n in "abc":
        write(f"s/{n}_copy.txt", n.encode())
    scan()
    before = files()
    res = plans.plan_rename("s", "{name}")
    o = crash_after_first_move(res["plan_id"])
    plans.recover_interrupted()
    assert status(res["plan_id"]) == "applied" and ops(res["plan_id"])[0]["status"] == "done"
    plans.undo_plan(dict(core.JOB), res["plan_id"])
    assert files() == before
    con = core.db()
    assert con.execute("SELECT COUNT(*) FROM files WHERE path=?", (o["src"],)).fetchone()[0] == 1
    con.close()


def test_half_copied_temp_file_is_removed_on_restart(tree):
    write("s/big.mp4", b"x" * 1000)
    scan()
    res = plans.plan_organize("s", "s", "video -> Video")
    o = ops(res["plan_id"])[0]
    part = local._partial(os.path.join(D, o["dst"]), o["id"])
    os.makedirs(os.path.dirname(part))
    open(part, "wb").write(b"x" * 300)
    con = core.db()
    con.execute("UPDATE plans SET status='applying' WHERE id=?", (res["plan_id"],))
    con.commit()
    con.close()
    plans.recover_interrupted()
    assert not os.path.exists(part) and os.path.getsize(os.path.join(D, "s/big.mp4")) == 1000
    assert ops(res["plan_id"])[0]["status"] == "skipped"


def test_moves_between_file_systems_never_show_a_partial_file(tree, monkeypatch):
    write("a/f.bin", b"data")
    write("b/.keep")
    real = os.rename

    def cross_device(s, d):
        if os.path.basename(str(s)) == "f.bin" and "/b/" in str(d):
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        return real(s, d)

    monkeypatch.setattr(local, "_rename", cross_device)
    local._move_file(os.path.join(D, "a/f.bin"), os.path.join(D, "b/f.bin"), 1)
    assert open(os.path.join(D, "b/f.bin"), "rb").read() == b"data"
    assert not os.path.exists(os.path.join(D, "a/f.bin"))
    assert not [f for f in os.listdir(os.path.join(D, "b")) if f.endswith(".part")]
    write("a/g.bin", b"new")
    write("b/g.bin", b"appeared meanwhile")
    monkeypatch.setattr(local, "_rename", lambda s, d: (_ for _ in ()).throw(OSError(errno.EXDEV, "x")))
    with pytest.raises(FileExistsError):
        local._move_file(os.path.join(D, "a/g.bin"), os.path.join(D, "b/g.bin"), 2)
    assert open(os.path.join(D, "b/g.bin"), "rb").read() == b"appeared meanwhile"
    assert os.path.exists(os.path.join(D, "a/g.bin"))


def test_crash_during_undo_can_be_resumed(tree):
    for n in "abc":
        write(f"s/{n}_copy.txt", n.encode())
    scan()
    before = files()
    res = plans.plan_rename("s", "{name}")
    plans.apply_plan(dict(core.JOB), res["plan_id"])
    o = ops(res["plan_id"])[0]
    os.rename(os.path.join(D, o["dst"]), os.path.join(D, o["src"]))
    con = core.db()
    con.execute("UPDATE plans SET status='undoing' WHERE id=?", (res["plan_id"],))
    con.commit()
    con.close()
    plans.recover_interrupted()
    assert status(res["plan_id"]) == "applied"
    plans.undo_plan(dict(core.JOB), res["plan_id"])
    assert files() == before and status(res["plan_id"]) == "undone"


@pytest.mark.parametrize(
    "dst",
    [
        "x.pdf",
        "nowhere/x.pdf",
        "s/#recycle/x.pdf",
        "s/@eaDir/x.pdf",
        "s/.hidden/x.pdf",
        "s/Bills./x.pdf",
    ],
)
def test_destinations_must_be_safe(tree, dst):
    write("s/x.pdf")
    b = plans.Builder()
    assert not b.move("s/x.pdf", dst)


def test_quarantine_goes_to_the_users_own_home():
    assert plans.quarantine_dst("homes/anna/Drive/x.pdf").startswith("homes/anna/_to_delete/")
    assert plans.quarantine_dst("photo/a/x.jpg").startswith("photo/_to_delete/")


def test_partial_undo_can_be_finished_later(tree):
    write("s/report.pdf", b"a")
    scan()
    res = plans.plan_quarantine(["s/report.pdf"], "q")
    plans.apply_plan(dict(core.JOB), res["plan_id"])
    write("s/Report.pdf", b"added later")
    plans.undo_plan(dict(core.JOB), res["plan_id"])
    assert status(res["plan_id"]) == "applied"
    os.remove(os.path.join(D, "s/Report.pdf"))
    plans.undo_plan(dict(core.JOB), res["plan_id"])
    assert status(res["plan_id"]) == "undone" and os.path.exists(os.path.join(D, "s/report.pdf"))


def test_apply_skips_files_that_changed_or_vanished(tree):
    write("s/a_copy.txt", b"a")
    write("s/b_copy.txt", b"b")
    scan()
    res = plans.plan_rename("s", "{name}")
    os.remove(os.path.join(D, "s/a_copy.txt"))
    write("s/b_copy.txt", b"edited, longer now")
    job = dict(core.JOB)
    plans.apply_plan(job, res["plan_id"])
    assert all(o["error"] for o in ops(res["plan_id"]))


@pytest.mark.parametrize("rel", ["../etc/passwd", "s/../../x", "s/link/passwd"])
def test_paths_cannot_leave_the_data_folder(tree, rel):
    os.makedirs(os.path.join(D, "s"))
    if sys.platform != "win32":
        os.symlink("/etc", os.path.join(D, "s/link"))
    elif "link" in rel:
        pytest.skip("links need extra rights on Windows")
    with pytest.raises(ValueError):
        local.abspath(rel)


def test_every_copy_of_a_duplicate_cannot_be_removed(tree):
    for n in ("a/picture.jpg", "Old laptop/picture.jpg", "a/picture (1).jpg"):
        write(n, b"same" * 50)
    write("a/other.txt")
    scan()
    core.find_dupes(dict(core.JOB))
    assert queries.dupe_groups()["groups"][0]["keep"] == "a/picture.jpg"
    r = plans.plan_quarantine([*files()], "x")
    assert "a/picture.jpg" in r["summary"]["notes"][0]
    assert sorted(o["src"] for o in ops(r["plan_id"])) == ["Old laptop/picture.jpg", "a/other.txt", "a/picture (1).jpg"]


def test_retry_never_removes_a_copy_that_has_changed(tree):
    write("a/x.txt", b"same" * 9)
    write("b/x.txt", b"same" * 9)
    scan()
    core.find_dupes(dict(core.JOB))
    pid = plans.plan_quarantine(["b/x.txt"], "x")["plan_id"]
    write("b/x.txt", b"now something else")
    plans.apply_plan(dict(core.JOB), pid)
    scan()
    with pytest.raises(ValueError):
        plans.retry_plan(pid)


def _dupes(*rels):
    for r in rels:
        write(r, b"same content")
    scan()
    core.find_dupes(dict(core.JOB))


def _apply(res):
    plans.apply_plan(dict(core.JOB), res["plan_id"])
    return [o["error"] for o in ops(res["plan_id"])]


def test_last_copy_stays_whatever_happened_since_planning(tree):
    _dupes("s/a.pdf", "s/b.pdf", "s/c.pdf")
    rest = plans.plan_quarantine(["s/b.pdf", "s/c.pdf"], "keep a")
    kept = plans.plan_quarantine(["s/a.pdf"], "large files")
    assert _apply(kept) == [None]
    assert [bool(e) for e in sorted(_apply(rest), key=str)].count(True) == 1


@pytest.mark.parametrize("broken", ["fsync", "unlink"])
def test_failed_copy_between_shares_leaves_only_the_original(tree, monkeypatch, broken):
    write("s/a.bin", b"data")
    os.makedirs(os.path.join(D, "t"))
    s, d = os.path.join(D, "s/a.bin"), os.path.join(D, "t/a.bin")
    real = os.unlink

    def fail(x, *a):
        if broken == "unlink" and x != s:
            return real(x, *a)
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(local, "_rename", lambda *a: (_ for _ in ()).throw(OSError(errno.EXDEV, "x")))
    monkeypatch.setattr(os, broken, fail)
    with pytest.raises(OSError):
        local._move_file(s, d, 1)
    assert os.path.exists(s) and os.listdir(os.path.join(D, "t")) == []


def test_offline_share_keeps_its_index(tree, monkeypatch):
    write("s/a.pdf")
    write("t/b.pdf")
    scan()
    real = os.scandir
    monkeypatch.setattr(
        os, "scandir", lambda d: (_ for _ in ()).throw(OSError("offline")) if str(d).endswith("t") else real(d)
    )
    job = dict(core.JOB)
    core.scan(job)
    assert queries.summary()["files"] == 2


def test_undo_out_of_order_does_not_break_the_newer_plan(tree):
    write("s/a.pdf")
    os.makedirs(os.path.join(D, "s/x"))
    os.makedirs(os.path.join(D, "s/y"))
    made = []
    for src, dst in (("s/a.pdf", "s/x"), ("s/x/a.pdf", "s/y"), ("s/y/a.pdf", "s/x")):
        scan()
        b = plans.Builder()
        b.move(src, dst + "/a.pdf", 1)
        made.append(b.save("organize", "to " + dst)["plan_id"])
        plans.apply_plan(dict(core.JOB), made[-1])
    plans.undo_plan(dict(core.JOB), made[0])
    assert ops(made[0])[-1]["error"]
    for pid in reversed(made):
        plans.undo_plan(dict(core.JOB), pid)
    assert os.path.exists(os.path.join(D, "s/a.pdf"))


needs_rights = pytest.mark.skipif(
    sys.platform == "win32" or os.geteuid() == 0, reason="root and Windows ignore these rights"
)


@pytest.fixture
def rights(tree):
    changed = []

    def set_mode(rel, mode):
        changed.append(os.path.join(D, rel))
        os.chmod(changed[-1], mode)

    yield set_mode
    for p in changed:
        os.chmod(p, 0o755)


@needs_rights
def test_read_only_folders_can_be_planned_but_not_changed(rights):
    write("s/a.pdf")
    write("ro/sub/b.pdf")
    rights("ro/sub", 0o555)
    rights("ro", 0o555)
    scan()
    assert queries.status()["readonly"] == ["ro"]
    assert [bool(a["problem"]) for a in storage.check_access()] == [True, False]
    res = plans.plan_quarantine(["s/a.pdf", "ro/sub/b.pdf"], "x")
    plans.apply_plan(dict(core.JOB), res["plan_id"])
    assert [(o["src"], o["status"]) for o in ops(res["plan_id"])] == [
        ("s/a.pdf", "done"),
        ("ro/sub/b.pdf", "skipped"),
    ]
    assert "ro/sub/b.pdf" in files()
    os.chmod(os.path.join(D, "ro/sub"), 0o755)
    os.chmod(os.path.join(D, "ro"), 0o755)
    pid = plans.retry_plan(res["plan_id"])["plan_id"]
    plans.apply_plan(dict(core.JOB), pid)
    assert ops(pid)[0]["status"] == "done" and "ro/sub/b.pdf" not in files()


def test_damaged_database_is_replaced_by_the_last_backup(tree):
    write("s/a.pdf")
    scan()
    core.set_setting("llm_api_key", "secret-key")
    pid = plans.plan_quarantine(["s/a.pdf"], "x")["plan_id"]
    plans.run(plans.apply_plan, dict(core.JOB), pid)
    with open(core.backups()[-1], "rb") as f:
        assert b"secret-key" not in f.read()
    for ext in ("-wal", "-shm"):
        if os.path.exists(core.DBPATH + ext):
            os.remove(core.DBPATH + ext)
    with open(core.DBPATH, "wb") as f:
        f.write(b"garbage" * 1000)
    core.init_db()
    assert queries.status()["notice"] and queries.status()["last_scan"] is None
    plans.undo_plan(dict(core.JOB), pid)
    scan()
    assert not queries.status()["notice"] and queries.summary()["files"] == 1


def test_hard_links_are_not_duplicates(tree):
    write("s/film.mkv", b"film")
    os.link(os.path.join(D, "s/film.mkv"), os.path.join(D, "s/same film.mkv"))
    write("s/copy.mkv", b"film")
    scan()
    for _ in range(2):
        core.find_dupes(dict(core.JOB))
        d = queries.dupe_groups()
        assert d["groups_total"] == 1 and d["groups"][0]["count"] == 2


NFC, NFD = "Reçus", unicodedata.normalize("NFD", "Reçus")


@pytest.mark.skipif(core.CASELESS, reason="needs a disk that keeps both names")
def test_folders_that_look_the_same_never_overwrite_each_other(tree):
    write(f"s/{NFC}/scan.pdf", b"from a PC")
    write(f"s/{NFD}/scan.pdf", b"from a Mac")
    write(f"s/{NFD}/a_1.pdf", b"other")
    scan()
    before = files()
    pid = plans.plan_organize("s", "", "document -> Reçus")["plan_id"]
    plans.apply_plan(dict(core.JOB), pid)
    found = {open(os.path.join(r, f), "rb").read() for r, _, fs in os.walk(D) for f in fs}
    assert found == {b"from a PC", b"from a Mac", b"other"}
    plans.undo_plan(dict(core.JOB), pid)
    assert files() == before
    pid = plans.plan_rename("s", "{name} x")["plan_id"]
    assert all(os.path.dirname(o["src"]) == os.path.dirname(o["dst"]) for o in ops(pid))


@pytest.mark.skipif(sys.platform != "linux", reason="Linux call")
def test_rename_never_replaces(tree):
    a, b = (os.path.join(D, write(f"s/{n}", n.encode())) for n in "ab")
    with pytest.raises(OSError):
        local._rename(a, b)
    assert open(b, "rb").read() == b"b" and os.path.exists(a)


def other_disk(monkeypatch):
    monkeypatch.setattr(local, "_rename", lambda *a: (_ for _ in ()).throw(OSError(errno.EXDEV, "x")))


def test_file_edited_during_the_copy_stays(tree, monkeypatch):
    s, d = os.path.join(D, write("s/a.txt", b"old")), os.path.join(D, "s/b.txt")
    other_disk(monkeypatch)
    real = local._copy_meta

    def edit(a, b):
        real(a, b)
        with open(s, "wb") as f:
            f.write(b"newer text")

    monkeypatch.setattr(local, "_copy_meta", edit)
    with pytest.raises(OSError):
        local._move_file(s, d, 1)
    assert files() == ["s/a.txt"] and open(s, "rb").read() == b"newer text"


def test_lost_answer_after_removing_the_original_keeps_the_copy(tree, monkeypatch):
    s, d = os.path.join(D, write("s/a.txt", b"data")), os.path.join(D, "s/b.txt")
    other_disk(monkeypatch)
    real = os.unlink

    def unlink(p):
        real(p)
        if p == s:
            raise OSError(errno.ETIMEDOUT, "timed out")

    monkeypatch.setattr(os, "unlink", unlink)
    local._move_file(s, d, 1)
    assert open(d, "rb").read() == b"data"


def test_disk_that_goes_away_during_a_plan(tree):
    for i in range(3):
        write(f"a/{i}_copy.txt", str(i).encode())
    write("usb/keep.txt")
    scan()
    pid = plans.plan_organize("a", "usb", "* -> x")["plan_id"]
    os.rename(os.path.join(D, "usb"), os.path.join(D, "../away"))
    os.mkdir(os.path.join(D, "usb"))
    plans.apply_plan(dict(core.JOB), pid)
    assert files() == [f"a/{i}_copy.txt" for i in range(3)]
    assert ops(pid)[0]["error"]
    job = dict(core.JOB)
    core.scan(job)
    assert queries.summary()["files"] == 4
    os.rmdir(os.path.join(D, "usb"))
    os.rename(os.path.join(D, "../away"), os.path.join(D, "usb"))


def test_folder_that_is_not_open_is_refused(tree, monkeypatch):
    standalone(monkeypatch, Docs=os.path.join(D, "docs"))
    write("docs/a.txt")
    with pytest.raises(ValueError):
        local.abspath("USB/a.txt")
    monkeypatch.setitem(paths.SHARES, "USB", os.path.join(D, "unplugged"))
    with pytest.raises(OSError):
        storage.makedirs("USB/new")
    assert storage.typed_path(os.path.join(D, "docs", "sub")) == "Docs/sub" == storage.typed_path("docs/sub")


def test_chosen_backup_is_restored(tree):
    write("s/a.pdf")
    scan()
    core.set_setting("exclude", "one")
    os.replace(core.backup(), os.path.join(core.CONFIG, "restore.db"))
    core.set_setting("exclude", "two")
    core.init_db()
    assert core.get_setting("exclude") == "one"


def test_two_plans_can_not_remove_every_copy(tree):
    write("s/a.pdf", b"same")
    write("s/b.pdf", b"same")
    scan()
    core.find_dupes(dict(core.JOB))
    first = plans.plan_quarantine(["s/a.pdf"], "large files")["plan_id"]
    second = plans.plan_quarantine(["s/b.pdf"], "duplicates")["plan_id"]
    plans.apply_plan(dict(core.JOB), first)
    plans.apply_plan(dict(core.JOB), second)
    assert "s/b.pdf" in files()
    last = plans.plan_quarantine(["s/b.pdf"], "x")["plan_id"]
    assert ops(last)[0]["note"]


def test_undo_never_overwrites(tree):
    write("s/a.pdf", b"old")
    scan()
    pid = plans.plan_quarantine(["s/a.pdf"], "x")["plan_id"]
    plans.apply_plan(dict(core.JOB), pid)
    write("s/a.pdf", b"new")
    plans.undo_plan(dict(core.JOB), pid)
    assert open(os.path.join(D, "s/a.pdf"), "rb").read() == b"new" and status(pid) == "applied"


def test_a_hard_link_is_not_another_copy(tree):
    write("s/a.pdf", b"same")
    write("s/b.pdf", b"same")
    scan()
    core.find_dupes(dict(core.JOB))
    pid = plans.plan_quarantine(["s/a.pdf"], "x")["plan_id"]
    b = os.path.join(D, "s/b.pdf")
    os.remove(b)
    os.link(os.path.join(D, "s/a.pdf"), b)
    con = core.db()
    con.execute("UPDATE files SET mtime=?", (os.stat(b).st_mtime,))
    con.commit()
    con.close()
    plans.apply_plan(dict(core.JOB), pid)
    assert ops(pid)[0]["error"]


def test_projects_and_the_program_itself_are_left_alone(tree, monkeypatch):
    write("s/web/package.json", b"{}")
    write("s/web/node_modules/x/index.js", b"code")
    write("s/web/node_modules/y/index.js", b"code")
    write("s/nas-tidy/requirements.txt")
    monkeypatch.setattr(paths, "OWN", {os.path.join(D, "s", "nas-tidy")})
    scan()
    core.find_dupes(dict(core.JOB))
    assert not queries.dupe_groups()["groups"]
    assert not [f for f in queries.large() if "nas-tidy" in f["path"]]


def test_stopped_plan_can_be_undone(tree):
    for i in range(5):
        write(f"s/{i}_copy.txt", str(i).encode())
    scan()
    before = files()
    pid = plans.plan_rename("s", "{name}")["plan_id"]

    class Job(dict):
        def __setitem__(self, k, v):
            super().__setitem__(k, v)
            if k == "done" and v == 2:
                self["cancel"] = True

    job = Job(core.JOB)
    plans.apply_plan(job, pid)
    assert [o["status"] for o in ops(pid)] == ["done"] * 2 + ["skipped"] * 3
    plans.undo_plan(dict(core.JOB), pid)
    assert files() == before


def test_second_app_on_the_same_config_folder_is_refused():
    r = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; sys.path.insert(0, sys.argv[1]); import core; core.lock_config()",
            os.path.dirname(core.__file__),
        ],
        capture_output=True,
        text=True,
        env={**os.environ, "CONFIG_DIR": core.CONFIG},
    )
    assert r.returncode


@pytest.mark.skipif(sys.platform == "win32", reason="links need special rights there")
def test_links_are_left_alone(tree):
    os.makedirs(os.path.join(D, "s/album"))
    os.makedirs(os.path.join(D, "s/empty"))
    write("s/Letter.pdf")
    for name, target in (("s/broken", "broken"), ("s/album/link", os.path.join(D, "s/empty")), ("s/out", "/usr")):
        os.symlink(target, os.path.join(D, name))
    assert plans.empty_dirs("s") == ["s/empty"]
    assert storage.entry_like("s/letter.pdf") == "Letter.pdf"


def test_excluded_folders_are_left_alone(tree):
    write("s/a/scan_1x.pdf")
    write("s/b/scan_2x.pdf")
    scan()
    draft = plans.plan_rename("s", "{parent} {name}")
    core.set_setting("exclude", "s/a")
    again = plans.plan_organize("s", "", "* -> c")
    assert again["summary"]["moves"] == 1
    assert _apply(draft) == [plans.excluded_text(), None]
    assert files() == ["s/a/scan_1x.pdf", "s/b/b scan 2x.pdf"]


def test_the_rest_of_a_plan_can_be_tried_again(tree, monkeypatch):
    for n in "abc":
        write(f"s/in/{n}.txt", n.encode())
    scan()
    before, real = files(), storage.LOCAL.move

    def move(src, dst, op_id):
        if src.endswith("b.txt"):
            raise PermissionError(errno.EACCES, "x")
        real(src, dst, op_id)

    first = plans.plan_organize("s/in", "s", "* -> out/new")
    monkeypatch.setattr(storage.LOCAL, "move", move)
    assert [bool(e) for e in _apply(first)] == [False, True, False]
    monkeypatch.setattr(storage.LOCAL, "move", real)
    rest = plans.retry_plan(first["plan_id"])
    assert _apply(rest) == [None]
    for res in (rest, first):
        plans.undo_plan(dict(core.JOB), res["plan_id"])
    assert files() == before and not os.path.exists(os.path.join(D, "s/out"))


def applying(pid):
    con = core.db()
    con.execute("UPDATE plans SET status='applying' WHERE id=?", (pid,))
    con.commit()
    con.close()


def other_disk(monkeypatch):

    def rename(s, d):
        raise OSError(errno.EXDEV, "other disk")

    monkeypatch.setattr(local, "_rename", rename)


def test_change_that_puts_size_and_date_back_is_noticed(tree):
    write("a/safe.hc", b"A" * 5000)
    write("b/safe.hc", b"A" * 5000)
    scan()
    core.find_dupes(dict(core.JOB))
    pid = plans.plan_quarantine(["a/safe.hc"], "x")["plan_id"]
    p = os.path.join(D, "a/safe.hc")
    old = os.stat(p)
    write("a/safe.hc", b"B" * 5000)
    os.utime(p, ns=(old.st_atime_ns, old.st_mtime_ns))
    plans.apply_plan(dict(core.JOB), pid)
    assert ops(pid)[0]["error"]
    scan()
    core.find_dupes(dict(core.JOB))
    assert not queries.dupe_groups()["groups"] and files() == ["a/safe.hc", "b/safe.hc"]


def test_copy_that_was_cut_off_is_finished_by_trying_again(tree, monkeypatch):
    write("a/x_1.bin", b"A" * 5000)
    scan()
    before = files()
    pid = plans.plan_rename("a", "{name}")["plan_id"]
    shutil.copy2(os.path.join(D, "a/x_1.bin"), os.path.join(D, "a/x 1.bin"))
    applying(pid)
    plans.recover_interrupted()
    assert ops(pid)[0]["error"].startswith(storage.CUT_OFF)
    again = plans.retry_plan(pid)["plan_id"]
    plans.apply_plan(dict(core.JOB), again)
    assert files() == ["a/x 1.bin"] and ops(again)[0]["status"] == "done"
    plans.undo_plan(dict(core.JOB), again)
    assert files() == before


def test_disk_that_goes_away_while_the_original_is_removed(tree, monkeypatch):
    write("usb/x_1.bin", b"A" * 5000)
    write("a/keep.txt")
    scan()
    other_disk(monkeypatch)
    real = local._unlink

    def pulled_out(p):
        if p.endswith("x_1.bin"):
            os.rename(os.path.join(D, "usb"), os.path.join(D, "../usb-away"))
            raise OSError(errno.EIO, "gone")
        real(p)

    monkeypatch.setattr(local, "_unlink", pulled_out)
    pid = plans.plan_organize("usb", "a", "* -> x")["plan_id"]
    plans.apply_plan(dict(core.JOB), pid)
    os.rename(os.path.join(D, "../usb-away"), os.path.join(D, "usb"))
    monkeypatch.setattr(local, "_unlink", real)
    assert ops(pid)[0]["error"].startswith(storage.CUT_OFF)
    plans.apply_plan(dict(core.JOB), plans.retry_plan(pid)["plan_id"])
    assert files() == ["a/keep.txt", "a/x/x_1.bin"]


def test_nobody_loses_a_file_to_the_home_of_someone_else(tree):
    for p in (
        "homes/anna/recipe.pdf",
        "homes/anna/copies/recipe.pdf",
        "homes/mark/recipe.pdf",
        "homes/anna/song.mp3",
        "music/album/song (1).mp3",
    ):
        write(p, p.rpartition("/")[2][:4].encode() * 100)
    scan()
    core.find_dupes(dict(core.JOB))
    sets = {g["keep"]: g["stay"] for g in queries.dupe_groups()["groups"]}
    assert sets == {"homes/anna/recipe.pdf": ["homes/mark/recipe.pdf"], "music/album/song (1).mp3": []}
    assert sorted(plans.auto_dupe_selection()) == ["homes/anna/copies/recipe.pdf", "homes/anna/song.mp3"]


def test_organize_leaves_everyone_their_files(tree):
    for p in ("homes/anna/Desktop/a.docx", "homes/mark/a.docx"):
        write(p, p.encode())
    scan()
    pid = plans.plan_organize("homes", "", "document -> Documents")["plan_id"]
    assert [o["dst"] for o in ops(pid)] == ["homes/anna/Documents/a.docx", "homes/mark/Documents/a.docx"]


def test_sets_left_out_stay_out(tree):
    for p in ("s/x.pdf", "s/old/x.pdf", "s/one.txt", "s/two.txt"):
        write(p, b"same" if "x" in p.rpartition("/")[2][0] else b"text!")
    scan()
    core.find_dupes(dict(core.JOB))
    text = next(g for g in queries.dupe_groups()["groups"] if g["keep"].endswith(".txt"))
    core.set_setting("dupes_skip", json.dumps([text["hash"]]))
    core.find_dupes(dict(core.JOB))
    d = queries.dupe_groups()
    assert plans.auto_dupe_selection() == ["s/old/x.pdf"]
    assert (d["groups_total"], d["chosen"], d["wasted_total"]) == (2, 1, 4)


def test_the_config_folder_inside_a_shared_folder_is_left_alone(tree, monkeypatch):
    write("homes/anna/nas-tidy/docker-compose.yml")
    write("homes/anna/nas-tidy/config/tidy.db")
    write("homes/anna/nas-tidy/README.md")
    write("homes/anna/letter.txt")
    monkeypatch.setattr(paths, "CONFIG", "/config")
    monkeypatch.setattr(paths, "_config", lambda: os.stat(os.path.join(D, "homes/anna/nas-tidy/config")))
    scan()
    con = core.db()
    assert [r[0] for r in con.execute("SELECT path FROM files")] == ["homes/anna/letter.txt"]
    con.close()


def test_a_cut_off_copy_that_differs_stays(tree):
    write("a/x_1.bin", b"A" * 5000)
    scan()
    pid = plans.plan_rename("a", "{name}")["plan_id"]
    write("a/x 1.bin", b"B" * 5000)
    con = core.db()
    con.execute("UPDATE ops SET note=? WHERE plan_id=?", (f"{storage.CUT_OFF} at a/x 1.bin", pid))
    con.commit()
    con.close()
    plans.apply_plan(dict(core.JOB), pid)
    assert files() == ["a/x 1.bin", "a/x_1.bin"] and ops(pid)[0]["error"]


def test_undo_goes_on_after_the_disk_was_pulled_out(tree, monkeypatch):
    write("a/IMG_1.jpg", b"A" * 5000)
    write("a/IMG_1.xmp", b"places")
    write("usb/keep.txt")
    scan()
    before = files()
    other_disk(monkeypatch)
    pid = plans.plan_organize("a", "usb", "image -> Pics")["plan_id"]
    plans.apply_plan(dict(core.JOB), pid)
    real = local._unlink

    def pulled_out(p):
        if p.endswith("Pics/IMG_1.jpg".replace("/", os.sep)):
            os.rename(os.path.join(D, "usb"), os.path.join(D, "../usb-away"))
            raise OSError(errno.EIO, "gone")
        real(p)

    monkeypatch.setattr(local, "_unlink", pulled_out)
    plans.undo_plan(dict(core.JOB), pid)
    os.rename(os.path.join(D, "../usb-away"), os.path.join(D, "usb"))
    monkeypatch.setattr(local, "_unlink", real)
    assert "usb/Pics/IMG_1.jpg" in files() and "a/IMG_1.jpg" in files() and storage.CUT_OFF in ops(pid)[0]["error"]
    plans.undo_plan(dict(core.JOB), pid)
    assert files() == before and status(pid) == "undone" and not os.path.exists(os.path.join(D, "usb/Pics"))


def test_left_out_files_are_not_in_the_total(tree):
    write("s/a_1.txt", b"12345")
    write("s/b_1.txt", b"123")
    scan()
    pid = plans.plan_rename("s", "{name}")["plan_id"]
    assert (queries.plan_detail(pid)["summary"]["moves"], queries.plan_detail(pid)["summary"]["bytes"]) == (2, 8)
    plans.choose_steps(pid, [next(o["seq"] for o in queries.plan_detail(pid)["ops"] if o["src"] == "s/a_1.txt")], False)
    for summary in (queries.plan_detail(pid)["summary"], queries.plans()[0]["summary"]):
        assert (summary["moves"], summary["bytes"]) == (1, 3)


RULES = "image -> Photos/{yyyy}\ndocument -> Documents"


def organize(subfolders, target=""):
    scan()
    return plans.plan_organize("s", target, RULES, subfolders)


def results(pid):
    return {o["src"]: o["dst"] for o in ops(pid) if o["op"] == "move"}


def test_organize_leaves_moves_keeps_or_splits_subfolders(tree):
    trip = [write("s/Trip/Day 1/a.jpg"), write("s/Trip/b.jpg"), write("s/Trip/plan.txt"), write("s/Trip/c.jpg")]
    half = [write("s/Flat/x.pdf"), write("s/Flat/x.jpg")]
    done = write("s/Documents/Bank/old.pdf")
    loose = write("s/loose.pdf")
    assert results(organize("leave")["plan_id"]) == {loose: "s/Documents/loose.pdf"}

    r = organize("whole")
    assert results(r["plan_id"]) == {
        loose: "s/Documents/loose.pdf",
        **{f: f.replace("s/", "s/Photos/", 1) for f in trip},
    }

    kept = results(organize("path")["plan_id"])
    assert kept[trip[0]] == "s/Photos/Trip/Day 1/a.jpg" and kept[trip[2]] == "s/Documents/Trip/plan.txt"
    assert kept[half[0]] == "s/Documents/Flat/x.pdf" and done not in kept

    r = organize("split")
    assert results(r["plan_id"])[trip[2]] == "s/Documents/plan.txt" and r["summary"]["split"] == 4


def test_whole_folder_moves_with_everything_and_comes_back(tree):
    for f in ("a.jpg", "Day 1/b.jpg", "Day 1/Thumbs.db", "c.jpg", "note.xyz"):
        write("s/Trip/" + f, f.encode())
    write("s/Photos/Trip/other.jpg", b"other")
    before = files()
    pid = organize("whole")["plan_id"]
    plans.apply_plan(dict(core.JOB), pid)
    assert not os.path.exists(os.path.join(D, "s/Trip"))
    assert open(os.path.join(D, "s/Photos/Trip (2)/Day 1/b.jpg")).read() == "Day 1/b.jpg"
    assert os.listdir(os.path.join(D, "s/Photos/Trip")) == ["other.jpg"]
    plans.undo_plan(dict(core.JOB), pid)
    assert files() == before and not os.path.exists(os.path.join(D, "s/Photos/Trip (2)"))


@pytest.mark.parametrize("extra", ["package.json", "code/.git/config", "secret/x.pdf"])
def test_folder_that_cant_move_whole_stays_whole(tree, extra):
    for f in ("a.pdf", "b.pdf", "c.pdf", "d.pdf", extra):
        write("s/Thing/" + f)
    write("s/loose.pdf")
    core.set_setting("exclude", "s/Thing/secret")
    r = organize("whole")
    assert list(results(r["plan_id"])) == ["s/loose.pdf"] and r["summary"]["skipped"] == 1


def test_johnny_decimal_moves_whole_folders(tree):
    outline = "10-19 Home\n  11 Flat\n    11.01 Papers | contract\n    11.02 Bills"
    for f in ("Kitchen/plan.pdf", "Kitchen/old/contract.pdf", "Power/1.pdf", "Rest/contract.pdf", "contract.pdf"):
        write("s/" + f)
    write("s/10-19 Home/11 Flat/11.04 Garden/x.pdf")
    scan()
    assert {f["name"]: f["to"] for f in plans.jd_folders("s", "s", outline)} == {"Kitchen": "", "Power": "", "Rest": ""}
    pid = plans.plan_jd_file("s", "s", outline, False, {"s/Kitchen": "11", "s/Power": "11.02"})["plan_id"]
    assert results(pid) == {
        "s/Kitchen/plan.pdf": "s/10-19 Home/11 Flat/11.05 Kitchen/plan.pdf",
        "s/Kitchen/old/contract.pdf": "s/10-19 Home/11 Flat/11.05 Kitchen/old/contract.pdf",
        "s/Power/1.pdf": "s/10-19 Home/11 Flat/11.02 Bills/Power/1.pdf",
        "s/contract.pdf": "s/10-19 Home/11 Flat/11.01 Papers/contract.pdf",
    }


def test_deleted_plan_still_protects_the_last_copy(tree):
    write("s/a.txt", b"same")
    write("s/b.txt", b"same")
    scan()
    core.find_dupes(dict(core.JOB))
    first = plans.plan_quarantine(["s/b.txt"], "first")["plan_id"]
    plans.apply_plan(dict(core.JOB), first)
    plans.delete_plan(first, "applied")
    assert not queries.plans()
    assert ops(plans.plan_quarantine(["s/a.txt"], "last")["plan_id"])[0]["note"]
    with pytest.raises(RuntimeError):
        plans.undo_plan(dict(core.JOB), first)


def test_undo_never_takes_a_file_of_a_deleted_newer_plan(tree):
    write("s/one.txt", b"one")
    write("s/two.txt", b"two")
    scan()
    pids = []
    for src, dst in (("s/one.txt", "s/x.txt"), ("s/x.txt", "s/y.txt"), ("s/two.txt", "s/x.txt")):
        b = plans.Builder()
        b.move(src, dst)
        pids.append(b.save("ai", src)["plan_id"])
        plans.apply_plan(dict(core.JOB), pids[-1])
    for pid in pids[1:]:
        plans.delete_plan(pid, "applied")
    before = files()
    plans.undo_plan(dict(core.JOB), pids[0])
    assert files() == before and status(pids[0]) == "applied"


def test_plan_applied_in_another_window_isnt_deleted(tree):
    write("s/a.pdf")
    pid = organize("leave")["plan_id"]
    plans.apply_plan(dict(core.JOB), pid)
    with pytest.raises(ValueError):
        plans.delete_plan(pid, "draft")
    assert status(pid) == "applied"


def test_chosen_copy_stays_and_the_freed_size_is_right(tree):
    places = ["s/new", "s/Old backup", "s/Best", "homes/anna", "homes/mark", "homes/mark/Best"]
    for n in range(1, 64):
        for i, place in enumerate(places):
            if n >> i & 1:
                write(f"{place}/{n}.bin", b"%03d" % n)
                os.utime(os.path.join(D, f"{place}/{n}.bin"), (10**9 + i * 1000 * (-1) ** n,) * 2)
    scan()
    core.find_dupes(dict(core.JOB))
    age = lambda p: os.stat(os.path.join(D, p)).st_mtime
    for prefer, prefer_in in (("", []), ("oldest", []), ("newest", []), ("folder", ["s/Best", "homes/mark/Best"])):
        rule = {"prefer": prefer, "prefer_in": prefer_in}
        d = queries.dupe_groups(100, **rule)
        gone = plans.auto_dupe_selection(**rule)
        assert d["wasted_total"] == 3 * len(gone) == sum(g["wasted"] for g in d["groups"])
        for g in d["groups"]:
            paths = [f["path"] for f in g["files"]]
            shared = [p for p in paths if p.startswith("s/")]
            assert g["keep"] not in gone and len(set(paths) - set(gone)) >= 1
            if prefer in ("oldest", "newest"):
                assert g["keep"] == (min if prefer == "oldest" else max)(shared or paths, key=age)
            elif prefer:
                assert "/Best/" in g["keep"] or not any("/Best/" in p for p in paths)
