import media
import storage
from fastapi import APIRouter
from i18n import tr
from media import imdb, match

from routes.common import Body, job, planning

router = APIRouter()


class List(Body):
    list: str | None = None


class Read(Body):
    scopes: list[str] = []
    kind: str = ""


class Change(List):
    ids: list[int] = []
    use: bool = False
    title: str = ""
    year: str = ""
    path: str = ""
    s: str | int = ""
    e: str | int = ""


class Title(List):
    id: int
    text: str = ""
    match: str = ""


class Target(List):
    target: str = ""


class Source(Body):
    source: str = ""
    key: str = ""
    id: str = ""
    id_style: str = ""
    keep_names: bool = False


@router.get("/api/media")
def titles():
    return {**media.settings(), **media.rows()}


@router.put("/api/media/settings")
def settings(body: Source):
    return media.save_settings(body.given())


@router.post("/api/media/read")
def read(body: Read):
    return planning(
        media.read,
        [storage.typed_path(s) for s in body.scopes if s.strip()],
        body.kind,
        message=tr("movies.finding_titles"),
    )


@router.post("/api/media/lookup")
def lookup(body: List = List()):
    media.same_list(body.given())
    return job("lookup", match.lookup)


@router.post("/api/media/data")
def get_data():
    return job("data", imdb.build)


@router.delete("/api/media/data")
def remove_data():
    imdb.remove()
    return media.settings()


@router.get("/api/media/{rid}/files")
def files(rid: int):
    return media.episodes(rid)


@router.patch("/api/media")
def update(body: Change):
    media.same_list(body.given())
    return media.update(body.given())


@router.post("/api/media/search")
def search(body: Title):
    media.same_list(body.given())
    return match.search(body.id, body.text)


@router.post("/api/media/choose")
def choose(body: Title):
    media.same_list(body.given())
    return match.choose(body.id, body.match)


@router.post("/api/media/plan")
def plan(body: Target = Target()):
    media.same_list(body.given())
    return planning(media.make_plan, storage.typed_path(body.target))
