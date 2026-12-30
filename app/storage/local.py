import ctypes
import errno
import hashlib
import os
import shutil
import stat as st_mode
import struct
import sys
import threading

import platforms
from i18n import tr
from names import guess_decode, unsafe_name

from storage import paths
from storage.base import CUT_OFF, CopyStayed, Folder, Stat, Stopped, Storage, plain_error
from storage.paths import DATA, SHARES, bad_name, clean_rel, is_own, is_quarantine

CHUNK = 1 << 20
stop = {"cancel": False}
EDGE = 64 * 1024


def _link(e):
    return e.is_symlink() or getattr(e, "is_junction", bool)()


def _inside(p, root):
    return p == root or p.startswith(root.rstrip(os.sep) + os.sep)


def abspath(rel):
    rel = clean_rel(rel)
    top, _, rest = rel.partition("/")
    if paths.STANDALONE and top and top not in SHARES:
        raise ValueError(
            tr(
                "storage.isnt_open_nas_tidy",
                folder=top,
                folders=", ".join([*SHARES, *paths.CLOUDS]),
            )
        )
    root, sub = (SHARES[top], rest) if top in SHARES else (DATA, rel)
    p = os.path.realpath(os.path.join(root, sub))
    if not _inside(p, root):
        raise ValueError(tr("storage.path_outside_data_folder", path=rel))
    return p


def entrypath(rel):
    parent, _, name = clean_rel(rel).rpartition("/")
    return os.path.join(abspath(parent), name)


def in_share(p):
    for name, root in SHARES.items():
        if _inside(p, root):
            r = os.path.relpath(p, root).replace(os.sep, "/")
            return name if r == "." else f"{name}/{r}"


def relpath(p):
    if (rel := in_share(p)) is not None:
        return rel
    r = os.path.relpath(p, DATA).replace(os.sep, "/")
    return "" if r == "." else r


class Local(Storage):
    caseless = paths.CASELESS

    def unplugged(self, top):
        try:
            return not os.listdir(abspath(top))
        except FileNotFoundError:
            return True
        except OSError:
            return False

    def disk(self, top):
        return os.stat(abspath(top)).st_dev

    def names(self, rel):
        with os.scandir(abspath(rel)) as it:
            return [(e.name, e.is_dir(follow_symlinks=False) and not _link(e)) for e in it]

    def isdir(self, rel):
        return os.path.isdir(abspath(rel))

    def exists(self, rel):
        return os.path.lexists(entrypath(rel))

    def same(self, a, b):
        return os.path.samefile(entrypath(a), entrypath(b))

    def stat(self, rel):
        p = entrypath(rel)
        s = os.lstat(p)
        return Stat(s.st_size, s.st_mtime, s.st_ctime, _changed_at(p, s))

    def why_no_access(self, rel):
        d = abspath(rel)
        try:
            empty = not os.listdir(d)
        except OSError as e:
            return tr("storage.cant_read", why=plain_error(e))
        e = _try_change(d)
        if e and empty and not paths.STANDALONE:
            return tr("storage.folder_empty_belongs_someone")
        return tr("storage.cant_change_files", why=plain_error(e)) if e else None

    def locked(self, rel):
        d = abspath(rel)
        while not os.path.isdir(d) and d != os.path.dirname(d):
            d = os.path.dirname(d)
        return None if can_change(d) else tr("storage.no_write_access", folder=relpath(d) or "/")

    def name_max(self, rel):
        d = abspath(rel)
        while d and not os.path.isdir(d):
            d = os.path.dirname(d)
        try:
            return os.statvfs(d or DATA).f_namemax or 255
        except (OSError, AttributeError):
            return 255

    def makedirs(self, rel):
        missing = []
        d = abspath(rel)
        while not os.path.isdir(d):
            missing.append(d)
            nd = os.path.dirname(d)
            if nd == d:
                break
            d = nd
        created = []
        for m in reversed(missing):
            r = relpath(m)
            abspath(r)
            if "/" not in r and not is_quarantine(r):
                raise OSError(tr("common.not_connected", folder=r))
            os.mkdir(m)
            _like_parent(m)
            created.append(r)
        return created

    def rmdir(self, rel):
        os.rmdir(abspath(rel))

    def details(self, rel):
        p = abspath(rel)
        s = os.stat(p)
        return [_mode(p, s), s.st_uid, s.st_gid, s.st_mtime_ns]

    def set_details(self, rel, details):
        mode, uid, gid, mtime = details
        p = abspath(rel)
        s = os.stat(p)
        if sys.platform != "win32" and (s.st_uid, s.st_gid) != (uid, gid):
            try:
                os.chown(p, uid, gid)
            except OSError:
                pass
        if _mode(p, s) != mode:
            os.chmod(p, mode)
        os.utime(p, ns=(mtime, mtime))

    def move(self, src, dst, op_id):
        _move_file(entrypath(src), entrypath(dst), op_id)

    def finish_move(self, src, dst):
        s, d = entrypath(src), entrypath(dst)
        before = _state(s)
        if self.checksum(src) == self.checksum(dst) and _state(s) == before and not os.path.samefile(s, d):
            _unlink(s)

    def clean_up(self, src, dst, op_id):
        for rel in (dst, src):
            p = _partial(entrypath(rel), op_id)
            if os.path.lexists(p):
                os.unlink(p)

    def walk(self, tops, skip):
        visited, ro = set(), {}
        stack = [abspath(t) for t in tops]
        while stack:
            d = stack.pop()
            rel = relpath(d)
            try:
                s = os.stat(d)
                if s.st_ino and (s.st_dev, s.st_ino) in visited:
                    continue
                it = os.scandir(d)
                visited.add((s.st_dev, s.st_ino))
            except OSError:
                yield Folder(rel or "/", unreadable=True)
                continue
            if d != DATA and rel != platforms.USER_HOMES and not can_change(d):
                ro[d] = ro.get(os.path.dirname(d), rel)
            files, bad, blocked = [], [], False
            with it:
                for e in it:
                    try:
                        if _link(e):
                            continue
                        if (
                            sys.platform == "win32"
                            and ((why := unsafe_name(e.name, 1 << 20)) or ":" in e.name)
                            and not e.name.startswith(" ")
                        ):
                            bad.append(
                                (
                                    None,
                                    tr(
                                        "storage.cant_opened",
                                        folder=rel,
                                        file=e.name,
                                        why=why or tr("storage.name_colon"),
                                    ),
                                )
                            )
                        elif bad_name(e.name):
                            raw = os.fsencode(e.name)
                            guess, enc = guess_decode(raw)
                            bad.append((None, f"{rel}/{raw.decode('utf-8', 'replace')}  (probably: {guess}, {enc})"))
                        elif e.is_dir(follow_symlinks=False):
                            if not is_own(e.path) and not skip(relpath(e.path), e.name):
                                stack.append(e.path)
                        elif e.is_file(follow_symlinks=False):
                            s = e.stat(follow_symlinks=False)
                            files.append((relpath(e.path), s.st_size, s.st_mtime, None))
                    except PermissionError:
                        blocked = True
                    except (OSError, ValueError):
                        continue
            yield Folder(rel or "/", files, bad, blocked, ro.get(d, ""))

    def identity(self, rel):
        s = os.stat(abspath(rel))
        return (s.st_dev, s.st_ino) if s.st_ino else None

    def quick(self, rel, size):
        h = hashlib.blake2b(digest_size=16)
        h.update(str(size).encode())
        with open(abspath(rel), "rb") as f:
            h.update(f.read(EDGE))
            if size > 2 * EDGE:
                f.seek(-EDGE, os.SEEK_END)
                h.update(f.read(EDGE))
        return h.hexdigest()

    def checksum(self, rel, job=None):
        h = hashlib.blake2b(digest_size=20)
        with open(abspath(rel), "rb") as f:
            while b := f.read(CHUNK):
                h.update(b)
                if job is not None:
                    job["done"] += len(b)
                    if job["cancel"]:
                        return None
        return h.hexdigest()


def _like_parent(d):
    if sys.platform == "win32":
        return
    up, s = os.stat(os.path.dirname(d)), os.stat(d)
    try:
        if os.geteuid() == 0:
            os.chown(d, up.st_uid, up.st_gid)
        if (up.st_mode ^ s.st_mode) & 0o777:
            os.chmod(d, up.st_mode & 0o7777)
    except OSError:
        pass


_try_lock = threading.Lock()


def _try_change(abs_dir):
    test = os.path.join(abs_dir, ".nastidy-check")
    with _try_lock:
        try:
            if not os.path.isdir(test):
                os.mkdir(test)
            os.rmdir(test)
        except OSError as e:
            return e


def can_change(abs_dir):
    return os.access(abs_dir, os.W_OK | os.X_OK) or not _try_change(abs_dir)


def _partial(d, op_id):
    return os.path.join(os.path.dirname(d), f".nastidy-{op_id}.part")


def _rename(s, d):
    if sys.platform == "linux":
        try:
            r = ctypes.CDLL(None, use_errno=True).renameat2(-100, os.fsencode(s), -100, os.fsencode(d), 1)
        except AttributeError:
            r = -1
            ctypes.set_errno(errno.ENOSYS)
        code = ctypes.get_errno()
        if r == 0:
            return
        if code == errno.EXDEV:
            raise OSError(code, os.strerror(code))
    if os.path.lexists(d) and not (os.path.lexists(s) and os.path.samefile(s, d)):
        raise FileExistsError(tr("storage.another_file_appeared_destination"))
    os.rename(s, d)


class _Times(ctypes.Structure):
    _fields_ = [(n, ctypes.c_longlong) for n in ("made", "read", "written", "changed")] + [
        ("attributes", ctypes.c_ulong)
    ]


def _changed_at(p, s):
    if sys.platform != "win32":
        return s.st_ctime_ns
    k, t = ctypes.WinDLL("kernel32", use_last_error=True), _Times()
    k.CreateFileW.restype = ctypes.c_void_p
    h = ctypes.c_void_p(k.CreateFileW(ctypes.c_wchar_p(p), 0x80, 7, None, 3, 0x02200000, None))
    if h.value in (None, ctypes.c_void_p(-1).value):
        return None
    ok = k.GetFileInformationByHandleEx(h, 0, ctypes.byref(t), ctypes.sizeof(t))
    k.CloseHandle(h)
    return t.changed or None if ok else None


def _state(p):
    s = os.stat(p, follow_symlinks=False)
    return s.st_size, s.st_mtime_ns, s.st_ino, _changed_at(p, s)


def _move_file(s, d, op_id):
    try:
        _rename(s, d)
        return
    except OSError as e:
        if e.errno != errno.EXDEV:
            raise
    if shutil.disk_usage(os.path.dirname(d)).free < os.path.getsize(s) + (100 << 20):
        raise OSError(tr("storage.isnt_enough_space_disk_100_mb"))
    tmp = _partial(d, op_id)
    before = _state(s)
    try:
        with open(s, "rb") as i, open(tmp, "wb") as o:
            while part := i.read(CHUNK):
                if stop["cancel"]:
                    raise Stopped("stopped")
                o.write(part)
            o.flush()
            os.fsync(o.fileno())
        _copy_meta(s, tmp)
        if _state(s) != before:
            raise OSError(tr("storage.file_changed_during_copy"))
        linked = False
        if sys.platform != "win32":
            try:
                os.link(tmp, d)
                linked = True
            except FileExistsError:
                raise
            except OSError:
                pass
        if not linked:
            if os.path.lexists(d):
                raise FileExistsError
            os.rename(tmp, d)
    except FileExistsError:
        raise FileExistsError(tr("storage.another_file_appeared_destination_during_copy")) from None
    finally:
        if os.path.lexists(tmp):
            _unlink(tmp)
    _sync_dir(os.path.dirname(d))
    try:
        if _state(s) != before:
            raise OSError(tr("storage.file_changed_during_copy"))
        _unlink(s)
    except OSError:
        try:
            os.lstat(s)
        except OSError:
            if os.path.isdir(os.path.dirname(s)):
                return
            raise CopyStayed(f"{CUT_OFF} at {relpath(d)}") from None
        _unlink(d)
        raise


def _unlink(p):
    try:
        os.unlink(p)
    except PermissionError:
        mode = os.stat(p).st_mode
        if sys.platform != "win32" or mode & st_mode.S_IWRITE:
            raise
        os.chmod(p, st_mode.S_IWRITE)
        try:
            os.unlink(p)
        except OSError:
            os.chmod(p, mode)
            raise


def _copy_meta(s, d):
    a, b = os.stat(s), os.stat(d)
    if sys.platform != "win32" and (a.st_uid, a.st_gid) != (b.st_uid, b.st_gid):
        try:
            os.chown(d, a.st_uid, a.st_gid)
        except OSError:
            pass
    try:
        tags = os.listxattr(s) if hasattr(os, "listxattr") else ()
    except OSError:
        tags = ()
    for k in tags:
        if k.startswith("user."):
            try:
                os.setxattr(d, k, os.getxattr(s, k))
            except OSError:
                pass
    if sys.platform == "win32" and (hidden := a.st_file_attributes & 6):
        ctypes.WinDLL("kernel32").SetFileAttributesW(ctypes.c_wchar_p(d), hidden | b.st_file_attributes)
    os.utime(d, ns=(a.st_atime_ns, a.st_mtime_ns))
    if (mode := _mode(s, a)) != _mode(d, b):
        try:
            os.chmod(d, mode)
        except OSError:
            pass
    if ACL in tags:
        try:
            os.setxattr(d, ACL, os.getxattr(s, ACL))
        except OSError:
            pass


ACL = "system.posix_acl_access"


def _mode(p, s):
    mode = st_mode.S_IMODE(s.st_mode)
    try:
        acl = os.getxattr(p, ACL)
    except (OSError, AttributeError):
        return mode
    return (
        mode & ~0o070 | next((rights & 7 for tag, rights, _ in struct.iter_unpack("<HHI", acl[4:]) if tag == 4), 0) << 3
    )


def _sync_dir(path):
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)
