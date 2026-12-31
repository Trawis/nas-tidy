import time
from datetime import datetime

import core
import pytest
import schedule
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
