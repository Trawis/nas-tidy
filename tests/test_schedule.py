import os
import time
from datetime import datetime

import core
import plans
import pytest
import queries
import schedule
import storage
from conftest import D, scan, tree, write  # noqa: F401


def stamp(*when):
    return datetime(*when).timestamp()


def turn_on(days, clock, now):
    core.set_setting("schedule", days)
    core.set_setting("schedule_at", clock)
    schedule.plan_next(now)


def test_a_run_starts_once_when_due(tree, monkeypatch):
    now = stamp(2026, 5, 4, 12)
    turn_on("0", "03:00", now)
    assert not schedule.due(now + 10**7)
    turn_on("1", "03:00", now)
    assert not schedule.due(stamp(2026, 5, 5, 2, 59))
    monkeypatch.setitem(core.JOB, "running", True)
    assert not schedule.due(stamp(2026, 5, 5, 3))
    monkeypatch.setitem(core.JOB, "running", False)
    assert schedule.due(stamp(2026, 5, 5, 3)) and not schedule.due(stamp(2026, 5, 5, 3, 1))


def test_a_missed_run_starts_once_and_keeps_the_day(tree):
    turn_on("7", "03:00", stamp(2026, 5, 4, 12))
    back = stamp(2026, 5, 27, 9)
    assert schedule.due(back) and not schedule.due(back + 60)
    assert schedule.status()["next"] == stamp(2026, 6, 2, 3)


def test_a_run_finds_duplicates_and_changes_no_file(tree):
    write("s/a.txt", b"same")
    write("s/b.txt", b"same")
    write("s/c.txt", b"other")
    schedule.run(dict(core.JOB))
    last = schedule.status()["last"]
    assert (last["files"], last["sets"], last["error"]) == (3, 1, "") and last["time"] <= time.time()
    assert not core.db().execute("SELECT 1 FROM plans").fetchone()


@pytest.mark.parametrize("clock", ["24:00", "3:00", "03:60", ""])
def test_wrong_times_are_refused(clock):
    with pytest.raises(ValueError):
        schedule.check("1", clock)


def drafts():
    return [p for p in queries.plans() if p["status"] == "draft"]


def settle():
    old = time.time() - 3600
    for d, _, names in os.walk(D):
        for n in names:
            os.utime(os.path.join(d, n), (old, old))


def test_new_files_wait_in_one_plan_per_folder(tree, monkeypatch):
    write("s/In/a.pdf")
    write("s/In/copying.pdf")
    write("s/In/Trip/b.pdf")
    write("s/Other/c.pdf")
    settle()
    core.set_setting("schedule_folders", '["s/In", "s/Gone"]')
    core.set_setting("rules", "document -> Documents")
    real = storage.stat
    now = {"s/In/copying.pdf": time.time()}
    monkeypatch.setattr(storage, "stat", lambda p: real(p)._replace(appeared=now.get(p, 0)))
    for _ in range(2):
        schedule.run(dict(core.JOB))
        (plan,) = drafts()
        assert [o["src"] for o in queries.plan_detail(plan["id"])["ops"]] == ["s/In/a.pdf"]
        assert "s/Gone" in schedule.status()["last"]["error"]
    assert os.path.exists(os.path.join(D, "s/In/a.pdf"))
    plans.choose_steps(plan["id"], [0], False)
    schedule.run(dict(core.JOB))
    assert [p["id"] for p in drafts()] == [plan["id"]]


def test_a_plan_made_by_hand_is_kept(tree, monkeypatch):
    monkeypatch.setattr(schedule, "STILL_COPYING", 0)
    write("s/In/a.pdf")
    settle()
    core.scan(dict(core.JOB))
    mine = plans.plan_organize("s/In", "", "document -> Mine", "leave")["plan_id"]
    core.set_setting("schedule_folders", '["s/In"]')
    core.set_setting("rules", "document -> Documents")
    schedule.sort_new()
    assert len(drafts()) == 2 and mine in [p["id"] for p in drafts()]
