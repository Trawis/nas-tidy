import itertools
import threading
import time

import core
import plans
import storage
from fastapi import APIRouter
from i18n import tr
from pydantic import BaseModel, model_validator
from storage import paths

router = APIRouter()


class Body(BaseModel):
    @model_validator(mode="before")
    @classmethod
    def no_nulls(cls, data):
        return {k: v for k, v in data.items() if v is not None} if isinstance(data, dict) else data

    def given(self):
        return self.model_dump(exclude_unset=True)


def job(name, fn, *args):
    def run(j):
        plans.recover_interrupted()
        plans.forget_old_steps()
        fn(j, *args)

    core.start_job(name, run)
    return core.JOB


_planned = {}
_numbers = itertools.count(int(time.time()))


def planning(fn, *args, message=""):
    ready, answer, n = threading.Event(), {}, next(_numbers)

    def run(j):
        j["cancellable"], j["message"] = True, message or tr("plans.creating_plan")
        try:
            answer["ok"] = fn(*args)
            j["message"] = tr("common.done_2")
        except Exception as e:
            answer["error"] = e.with_traceback(None)
            if not isinstance(e, (ValueError, RuntimeError, OSError)):
                raise
            j["message"] = storage.plain_error(e)
        finally:
            ready.set()

    core.start_job("plan", run)
    _planned[n] = ready, answer
    while len(_planned) > 10:
        _planned.pop(next(iter(_planned)))
    return planned(n)


@router.get("/api/planned/{n}")
def planned(n: int):
    if n not in _planned:
        raise ValueError(tr("plans.nas_tidy_restarted_while"))
    ready, answer = _planned[n]
    if not ready.wait(2):
        return {"pending": n}
    while core.JOB["running"] and core.JOB["name"] == "plan":
        time.sleep(0.01)
    if "error" in answer:
        raise answer["error"]
    return answer["ok"]


def lenient_folder(text):
    try:
        return storage.typed_path(text)
    except ValueError:
        return paths.clean_rel(text)


def is_folder(rel):
    try:
        return storage.is_open(rel) and storage.isdir(storage.canon_path(rel + "/x").rpartition("/")[0])
    except OSError:
        return True
