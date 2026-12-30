#!/usr/bin/env python3

import os
import random
import shutil
import sqlite3
import sys
import tempfile
import time
import unicodedata

seed = int(sys.argv[1]) if len(sys.argv) > 1 else int(time.time())
rnd = random.Random(seed)
T = tempfile.mkdtemp(prefix="nas-tidy-random-")
os.environ.update(DATA_ROOT=T + "/d", CONFIG_DIR=T + "/c")
os.makedirs(T + "/d")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import core
import plans
import storage
from storage import cloud, local, paths

D = paths.DATA
if "cloud" in sys.argv:
    os.environ["RCLONE_CONFIG"] = T + "/rclone.conf"
    open(T + "/rclone.conf", "w").write(f"[b]\ntype = alias\nremote = {D}/B\n")
    storage.CLOUDS["B"] = cloud.Cloud("B", "b:")
core.init_db()
core.log.disabled = True
nfd = lambda s: unicodedata.normalize("NFD", s)
dirs = ["École", nfd("École"), "ecole", "École/Reçus", nfd("École/Reçus"), "x"]
names = [
    "résumé.pdf",
    nfd("résumé.pdf"),
    "Résumé.pdf",
    "résumé (1).pdf",
    "résumé - Kopie.pdf",
    "a_b.txt",
    "a b.txt",
    "IMG_20200101_101010.jpg",
    "~$x.doc",
]
n = 0
for sh in "AB":
    for d in dirs:
        os.makedirs(f"{D}/{sh}/{d}", exist_ok=True)
        for f in names:
            if rnd.random() < 0.7:
                n += 1
                open(f"{D}/{sh}/{d}/{f}", "w").write(f"c{n if rnd.random() < 0.7 else rnd.randint(1, 5)}")
for k, (r, _, fs) in enumerate(os.walk(D)):
    for q, x in enumerate(fs):
        os.utime(os.path.join(r, x), (1.6e9, 1.6e9 + k * 10000 + q * 10))


def state():
    return {
        os.path.relpath(os.path.join(r, f), D): open(os.path.join(r, f)).read() for r, _, fs in os.walk(D) for f in fs
    }


def contents():
    return sorted(state().values())


first, before = state(), contents()
J = lambda: dict(core.JOB)


class Cut(BaseException):
    pass


class CutJob(dict):
    def __setitem__(self, k, v):
        super().__setitem__(k, v)
        if k == "done" and v == self.at:
            raise Cut


if rnd.random() < 0.5:
    real = local._rename

    def other(a, b):
        if a.startswith(D + "/A") != b.startswith(D + "/A"):
            raise OSError(18, "x")
        real(a, b)

    local._rename = other
core.scan(J())
core.find_dupes(J())
done = []
SNAP = T + "/snap.db"


def snapshot():
    a, b = sqlite3.connect(core.DBPATH), sqlite3.connect(SNAP)
    a.backup(b)
    a.close()
    b.close()


real_set = plans.journal._set_status


def set_status(*a):
    ok = real_set(*a)
    snapshot()
    return ok


plans.journal._set_status = set_status


class PowerJob(dict):
    def __setitem__(self, k, v):
        super().__setitem__(k, v)
        if k == "done" and v == self.keep:
            snapshot()
        if k == "done" and v == self.at:
            raise Cut


cuts = [0]


def run(fn, pid):
    j = J()
    if rnd.random() < 0.4:
        j = PowerJob(j)
        j.keep, j.at = rnd.randint(1, 60), rnd.randint(1, 200)
        try:
            fn(j, pid)
        except Cut:
            pass
        except (ValueError, RuntimeError):
            return
        for x in ("-wal", "-shm"):
            if os.path.exists(core.DBPATH + x):
                os.remove(core.DBPATH + x)
        shutil.copy(SNAP, core.DBPATH)
        cuts[0] += 1
        plans.recover_interrupted()
        return
    if rnd.random() < 0.3:
        j = CutJob(j)
        j.at = rnd.randint(1, 20)
    try:
        fn(j, pid)
    except Cut:
        plans.recover_interrupted()


end = time.time() + 14
while time.time() < end and len(done) < 40:
    k = rnd.randint(0, 6)
    try:
        if k == 0:
            r = plans.plan_organize(
                rnd.choice("AB"),
                rnd.choice("AB"),
                "document -> " + rnd.choice(["{parent}", "École", "x"]) + "\n* -> y",
                rnd.choice(["leave", "whole", "path", "split"]),
            )
        elif k == 1:
            r = plans.plan_rename(rnd.choice("AB"), rnd.choice(["{name}", "{parent} {name}", "{date} {name}"]))
        elif k == 2:
            core.scan(J())
            core.find_dupes(J())
            r = plans.plan_quarantine(plans.auto_dupe_selection(folders=rnd.choice([(), ("A",)])), "d")
        elif k == 3:
            r = plans.plan_quarantine(rnd.sample([f for f in state() if "_to_delete" not in f], 5), "l")
        elif k == 4 and done:
            run(plans.undo_plan, rnd.choice(done))
            r = {}
        else:
            core.scan(J())
            r = {}
    except (ValueError, RuntimeError):
        r = {}
    if r.get("plan_id"):
        done.append(r["plan_id"])
        run(plans.apply_plan, r["plan_id"])
    assert contents() == before, (seed, "content changed")
for _ in range(4):
    con = core.db()
    open_ = [r[0] for r in con.execute("SELECT id FROM plans WHERE status='applied' ORDER BY applied DESC")]
    con.close()
    for p in open_:
        plans.undo_plan(J(), p)
con = core.db()
left = con.execute(
    "SELECT DISTINCT o.error FROM ops o JOIN plans p ON p.id=plan_id WHERE p.status='applied' AND o.status='done'"
).fetchall()
assert contents() == before
assert state() == first, (seed, "undo did not bring back every name", [r[0] for r in left])
print(f"seed {seed}: {len(done)} plans applied and undone, everything is back, {cuts[0]} power cuts")
shutil.rmtree(T)
