import errno
from typing import NamedTuple

from i18n import tr


class Stat(NamedTuple):
    size: int
    mtime: float
    appeared: float
    changed: int | None = None


class Folder(NamedTuple):
    rel: str
    files: tuple = ()
    bad: tuple = ()
    unreadable: bool = False
    readonly: str = ""


class Unclear(OSError):
    pass


CUT_OFF = "the move was interrupted, and a copy stayed"


class CopyStayed(OSError):
    pass


class Stopped(OSError):
    pass


class Storage:
    caseless = False
    keeps_dates = True
    has_folders = True

    def unplugged(self, top):
        raise NotImplementedError

    def disk(self, top):
        raise NotImplementedError

    def names(self, rel):
        raise NotImplementedError

    def isdir(self, rel):
        raise NotImplementedError

    def exists(self, rel):
        raise NotImplementedError

    def same(self, a, b):
        raise NotImplementedError

    def stat(self, rel):
        raise NotImplementedError

    def why_no_access(self, rel):
        raise NotImplementedError

    def locked(self, rel):
        return

    def name_max(self, rel):
        return 255

    def makedirs(self, rel):
        raise NotImplementedError

    def rmdir(self, rel):
        raise NotImplementedError

    def details(self, rel):
        return

    def set_details(self, rel, details):
        pass

    def move(self, src, dst, op_id):
        raise NotImplementedError

    def finish_move(self, src, dst):
        raise NotImplementedError

    def clean_up(self, src, dst, op_id):
        pass

    def walk(self, tops, skip):
        raise NotImplementedError

    def identity(self, rel):
        return

    def quick(self, rel, size):
        raise NotImplementedError

    def checksum(self, rel, job=None):
        raise NotImplementedError


def plain_error(e):
    if getattr(e, "winerror", None) in (32, 33):
        return tr("storage.file_open_another_program")
    code = getattr(e, "errno", None)
    if code in (errno.EACCES, errno.EPERM):
        return tr("storage.permission_denied")
    if code == errno.EROFS:
        return tr("storage.disk_read_only")
    if code in (errno.ENOSPC, getattr(errno, "EDQUOT", errno.ENOSPC)):
        return tr("storage.isnt_enough_space_disk")
    if code == errno.EEXIST:
        return tr("common.file_name_already")
    if "database or disk is full" in str(e):
        return tr("storage.disk_config_folder_full")
    return getattr(e, "strerror", None) or str(e)
