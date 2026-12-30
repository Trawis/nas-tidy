import atexit
import os
import shutil
import sys
import tempfile

_tmp = tempfile.mkdtemp(prefix="nas-tidy-test-")
atexit.register(shutil.rmtree, _tmp, True)
os.environ["DATA_ROOT"] = os.path.join(_tmp, "data")
os.environ["CONFIG_DIR"] = os.path.join(_tmp, "cfg")
os.makedirs(os.environ["DATA_ROOT"], exist_ok=True)
for _d in ("..", "../app"):
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), _d))


import core
import pytest
from storage import paths

D = paths.DATA


def write(rel, data=b"x"):
    p = os.path.join(D, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(data)
    return rel


def scan():
    core.scan(dict(core.JOB))


@pytest.fixture()
def tree():
    shutil.rmtree(D, ignore_errors=True)
    os.makedirs(D)
    for ext in ("", "-wal", "-shm"):
        if os.path.exists(core.DBPATH + ext):
            os.remove(core.DBPATH + ext)
    core.init_db()
    yield D
