# Based on paths.py, session.py and backups.py of Umbriel-Settings (MIT).
"""Everything that writes a file of the user. No Qt.

A save goes through these steps, and the program may be killed between any two of them:

    lock → compare with what was read → backup → journal → new file beside the old one → fsync → same owner, permissions, ACLs
    and attributes → compare again → replace → fsync the folder → remove the journal → unlock

Where a file can't be replaced (several hard links, somebody else's file, a folder without write permission) the save stops with
NeedsInPlace, and the user is asked. Writing into the existing file is not safe against a crash, so the backup is on the disk and
named in the journal before the first byte changes; `unfinished` finds such files at the next start.
"""

import contextlib
import datetime
import errno
import fcntl
import hashlib
import json
import os
import re
import stat
import subprocess
import tempfile
import time

from paths import app_state_dir

MAX_BACKUPS = 10
MAX_BACKUP_SIZE = 20 << 20      # a larger file is replaced without a backup; writing in place always makes one
BACKUP_DAYS = 90
STAMP = "%Y%m%d-%H%M%S-%f"
TEMPORARY = re.compile(r"\.noctalia-editor\.[A-Za-z0-9_]{8}\.tmp")
MISSING = "missing"
UMASK = os.umask(0o077)  # can only be read by setting it; done here, before there are threads
os.umask(UMASK)
ROOT_SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "root-save.sh")


class SaveError(Exception):
    """`key` is a text in translations/en.json."""

    def __init__(self, key, **values):
        super().__init__(key)
        self.key, self.values = key, values


class Changed(SaveError):
    """The file on the disk is not the one that was read."""

    def __init__(self, revision):
        super().__init__("save.changed")
        self.revision = revision


class Protected(SaveError):
    """The user's own file, without write permission."""


class NeedsInPlace(SaveError):
    """A new file would lose something that only writing into the old one keeps."""


class NeedsRoot(SaveError):
    """Only the administrator may write this file."""


# -- private files of the app ------------------------------------------------------------------------------------------
def private_dir(path):
    """Create `path` and what is missing above it, for the user only."""
    path = os.path.abspath(path)
    if not os.path.isdir(path):
        parent = os.path.dirname(path)
        if parent != path:
            private_dir_parents(parent)
        with contextlib.suppress(FileExistsError):
            os.mkdir(path, 0o700)
    with contextlib.suppress(OSError):
        info = os.lstat(path)
        if stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and info.st_mode & 0o077:
            os.chmod(path, 0o700)
    return path


def private_dir_parents(path):
    if os.path.isdir(path):
        return
    parent = os.path.dirname(path)
    if parent != path:
        private_dir_parents(parent)
    with contextlib.suppress(FileExistsError):
        os.mkdir(path, 0o700)


def sync_folder(path):
    """Without this, a power cut may bring back the old name of a file that was just replaced."""
    with contextlib.suppress(OSError):  # some network file systems can't do it
        handle = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        try:
            os.fsync(handle)
        finally:
            os.close(handle)


def write_all(handle, data):
    view = memoryview(data)
    while view:
        view = view[os.write(handle, view[:16 << 20]):]


def write_private(path, data, sync=True):
    """Replace one of the app's own files; only the user can read it."""
    folder = private_dir(os.path.dirname(path))
    handle, temporary = tempfile.mkstemp(dir=folder, prefix=".noctalia-editor.", suffix=".tmp")  # mode 600
    try:
        try:
            write_all(handle, data)
            if sync:
                os.fsync(handle)
        finally:
            os.close(handle)
        os.replace(temporary, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(temporary)
        raise
    if sync:
        sync_folder(folder)


def remove_temporary(folder):
    """Remove what a killed writer left in `folder`: only files of this user with exactly the names used here."""
    with contextlib.suppress(OSError):
        for name in os.listdir(folder):
            path = os.path.join(folder, name)
            if TEMPORARY.fullmatch(name):
                with contextlib.suppress(OSError):
                    if os.lstat(path).st_uid == os.getuid():
                        os.unlink(path)


@contextlib.contextmanager
def write_lock(timeout=15.0):
    """One writer at a time, also between two running copies of the app."""
    folder = private_dir(app_state_dir())
    handle = os.open(os.path.join(folder, "write.lock"), os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    try:
        deadline = time.monotonic() + timeout
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise SaveError("save.busy") from None
                time.sleep(0.02)
        yield
    finally:
        os.close(handle)  # also releases the lock


# -- the file on the disk ----------------------------------------------------------------------------------------------
def file_revision(path):
    """SHA-256 of a regular file, or MISSING."""
    try:
        handle = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
    except FileNotFoundError:
        return MISSING
    if not stat.S_ISREG(os.fstat(handle).st_mode):
        os.close(handle)
        raise SaveError("error.special")
    with os.fdopen(handle, "rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def attributes(path):
    """Extended attributes, ACLs included."""
    try:
        return {name: os.getxattr(path, name) for name in os.listxattr(path)}
    except OSError as error:
        if error.errno in (errno.ENOTSUP, errno.ENOSYS):
            return {}
        raise


def _copy_metadata(old, info, temporary):
    """Give the new file the owner, group, attributes, ACLs and permissions of the old one, or raise NeedsInPlace."""
    new = os.stat(temporary)
    if new.st_uid != info.st_uid or new.st_gid != info.st_gid:
        try:
            os.chown(temporary, info.st_uid if new.st_uid != info.st_uid else -1, info.st_gid)
        except OSError:
            raise NeedsInPlace("inplace.owner") from None
    wanted, present = attributes(old), attributes(temporary)
    for name in present.keys() - wanted.keys():  # such as an ACL that the folder gives to new files
        with contextlib.suppress(OSError):
            os.removexattr(temporary, name)
    for name, value in wanted.items():
        if present.get(name) != value:
            with contextlib.suppress(OSError):
                os.setxattr(temporary, name, value)
    os.chmod(temporary, stat.S_IMODE(info.st_mode))  # last: chown takes the set-user-id bit away
    after = os.stat(temporary)
    if (after.st_uid, after.st_gid, after.st_mode) != (info.st_uid, info.st_gid, info.st_mode):
        raise NeedsInPlace("inplace.owner")
    if attributes(temporary) != wanted:
        raise NeedsInPlace("inplace.attributes")


def writable_folder(path):
    return os.access(os.path.dirname(path) or ".", os.W_OK | os.X_OK)


def check(path, force=False):
    """Refuse early what can't work. Returns the state of the file, or None when there is none yet."""
    folder = os.path.dirname(path)
    try:
        info = os.stat(path)
    except FileNotFoundError:
        if not os.path.isdir(folder):
            raise SaveError("save.no_folder") from None
        if not writable_folder(path):
            raise NeedsRoot("root.folder") if os.stat(folder).st_uid == 0 else SaveError("save.permission") from None
        return None
    except OSError as error:
        raise SaveError("save.failed", reason=error.strerror) from None
    if not stat.S_ISREG(info.st_mode):
        raise SaveError("error.folder" if stat.S_ISDIR(info.st_mode) else "error.special")
    if os.statvfs(path).f_flag & os.ST_RDONLY:
        raise SaveError("save.read_only_disk")
    if not os.access(path, os.W_OK):
        if info.st_uid != os.getuid():
            raise NeedsRoot("root.file")
        if not force:
            raise Protected("save.protected")
        if not writable_folder(path):
            raise SaveError("save.permission")
    return info


def save(path, data, expected, in_place=False, force=False, backup=True):
    """Write `data` to `path` if the file there still has the revision `expected`. Returns the new revision.

    A symbolic link stays one: its target is written. `force`: also a file that the user has protected against writing.
    """
    path = os.path.realpath(path)
    new = hashlib.sha256(data).hexdigest()
    try:
        with write_lock():
            info = check(path, force)
            found = file_revision(path) if info else MISSING
            if found != expected:
                raise Changed(found)
            if info is None:
                _create(path, data)
            elif in_place:
                _write_into(path, data, found, new)
            else:
                if info.st_nlink > 1:
                    raise NeedsInPlace("inplace.links", count=info.st_nlink)
                if not writable_folder(path):
                    raise NeedsInPlace("inplace.folder")
                if backup and info.st_size <= MAX_BACKUP_SIZE:
                    with contextlib.suppress(OSError):  # replacing is safe without it
                        make_backup(path)
                _replace(path, data, found, info)
            _repaired(path)
    except OSError as error:
        raise SaveError("save.full" if error.errno in (errno.ENOSPC, errno.EDQUOT) else "save.failed", reason=error.strerror or str(error)) from error
    return new


def _temporary_beside(path, data):
    """A new file beside `path` that is completely on the disk. The journal names its folder first, so that the next start
    can remove it if this process is killed."""
    folder = os.path.dirname(path)
    journal = _journal({"kind": "replace", "folder": folder})
    temporary = None
    try:
        handle, temporary = tempfile.mkstemp(dir=folder, prefix=".noctalia-editor.", suffix=".tmp")
        try:
            write_all(handle, data)
            os.fsync(handle)
        finally:
            os.close(handle)
        return temporary, journal
    except BaseException:
        _forget(temporary, journal)
        raise


def _forget(temporary, journal):
    if temporary:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temporary)
    with contextlib.suppress(FileNotFoundError):
        os.unlink(journal)


def _replace(path, data, found, info):
    temporary, journal = _temporary_beside(path, data)
    try:
        _copy_metadata(path, info, temporary)
        # again, right before the write: other programs save without our lock
        now = file_revision(path)
        if now != found:
            raise Changed(now)
        os.replace(temporary, path)
        sync_folder(os.path.dirname(path))
    finally:
        _forget(temporary, journal)


def _create(path, data):
    temporary, journal = _temporary_beside(path, data)
    try:
        os.chmod(temporary, 0o666 & ~UMASK)
        try:
            os.link(temporary, path)  # unlike a rename, this never replaces a file that appeared in the meantime
        except FileExistsError:
            raise Changed(file_revision(path)) from None
        except OSError:  # a file system without hard links
            if os.path.lexists(path):
                raise Changed(file_revision(path)) from None
            os.replace(temporary, path)
        sync_folder(os.path.dirname(path))
    finally:
        _forget(temporary, journal)


def _write_into(path, data, old, new):
    backup = make_backup(path)
    if file_revision(backup) != old:
        raise Changed(file_revision(path))
    journal = _journal({"kind": "in place", "path": path, "backup": backup, "old": old, "new": new})
    try:
        _overwrite(path, data)
    except OSError:
        with open(backup, "rb") as handle:
            before = handle.read()
        with contextlib.suppress(OSError):
            _overwrite(path, before)
        if file_revision(path) == old:
            os.unlink(journal)
        raise  # the journal stays if the file is damaged, so that `unfinished` finds it
    os.unlink(journal)


def _overwrite(path, data):
    handle = os.open(path, os.O_WRONLY | os.O_CLOEXEC)
    try:
        write_all(handle, data)
        os.ftruncate(handle, len(data))
        os.fsync(handle)
    finally:
        os.close(handle)


# -- the journal: what a killed save leaves behind ---------------------------------------------------------------------
def _journal_folder():
    return os.path.join(app_state_dir(), "saving")


def _journal(entry):
    folder = private_dir(_journal_folder())
    path = os.path.join(folder, f"{os.getpid()}-{time.time_ns()}.json")
    write_private(path, json.dumps(entry).encode())
    return path


def _journal_entries():
    folder = _journal_folder()
    with contextlib.suppress(OSError):
        for name in sorted(os.listdir(folder)):
            if name.endswith(".json"):
                path = os.path.join(folder, name)
                try:
                    with open(path, encoding="utf-8") as handle:
                        entry = json.load(handle)
                except (OSError, ValueError):
                    continue
                if isinstance(entry, dict):
                    yield path, entry


def _repaired(path):
    """The file is whole again, so an older save that was killed does not matter any more."""
    for journal, entry in list(_journal_entries()):
        if entry.get("kind") == "in place" and entry.get("path") == path:
            with contextlib.suppress(OSError):
                os.unlink(journal)


def unfinished():
    """Clean up after a save that was killed. Returns [{"path", "backup", …}] of files that may be half written."""
    damaged = []
    with write_lock():  # so no save is running
        remove_temporary(_journal_folder())
        for journal, entry in list(_journal_entries()):
            if entry.get("kind") == "replace":
                remove_temporary(entry["folder"])
                os.unlink(journal)
                continue
            try:
                now = file_revision(entry["path"])
            except (OSError, SaveError):
                now = None
            if now in (entry["old"], entry["new"]) or not os.path.exists(entry["backup"]):
                os.unlink(journal)
            else:
                damaged.append({**entry, "now": now, "journal": journal})
    return damaged


# -- backups -----------------------------------------------------------------------------------------------------------
def backup_folder(path):
    identity = hashlib.sha256(os.fsencode(os.path.realpath(path))).hexdigest()[:20]
    return os.path.join(app_state_dir(), "backups", identity)


def backups(path):
    """The saved older versions of a file, the newest first."""
    folder = backup_folder(path)
    try:
        return [os.path.join(folder, name) for name in sorted(os.listdir(folder), reverse=True) if name.endswith(".bak")]
    except OSError:
        return []


def backup_time(path):
    return datetime.datetime.strptime(os.path.basename(path)[:-4], STAMP)


def make_backup(path):
    """Copy the file for the user only, and keep the newest MAX_BACKUPS. Returns the copy."""
    with open(path, "rb") as handle:
        data = handle.read()
    kept = backups(path)
    if kept and file_revision(kept[0]) == hashlib.sha256(data).hexdigest():
        return kept[0]
    copy = os.path.join(backup_folder(path), datetime.datetime.now().strftime(STAMP) + ".bak")
    write_private(copy, data)
    needed = {entry.get("backup") for _, entry in _journal_entries()}
    for old in kept[MAX_BACKUPS - 1:]:
        if old not in needed:
            os.unlink(old)
    return copy


def remove_old_backups():
    """Copies of private texts must not stay for ever."""
    base = os.path.join(app_state_dir(), "backups")
    needed = {entry.get("backup") for _, entry in _journal_entries()}
    limit = time.time() - BACKUP_DAYS * 86400
    with contextlib.suppress(OSError):
        for name in os.listdir(base):
            folder = os.path.join(base, name)
            remove_temporary(folder)
            for file in os.listdir(folder):
                path = os.path.join(folder, file)
                if file.endswith(".bak") and path not in needed and os.lstat(path).st_mtime < limit:
                    os.unlink(path)
            with contextlib.suppress(OSError):
                os.rmdir(folder)  # only when it is empty


# -- files of the administrator ----------------------------------------------------------------------------------------
def save_as_root(path, data, expected):
    """Let the system's password dialog start root-save.sh as root. The app itself never runs as root, and the script is given to
    the shell as text: root could not read it inside an AppImage, and nobody can exchange it in between."""
    path = os.path.realpath(path)
    new = hashlib.sha256(data).hexdigest()
    with open(ROOT_SCRIPT, encoding="utf-8") as handle:
        script = handle.read()
    try:
        with write_lock():
            if os.path.exists(path) and os.access(path, os.R_OK):
                with contextlib.suppress(OSError):
                    make_backup(path)
            result = subprocess.run(["pkexec", "/bin/sh", "-c", script, "noctalia-editor", path, expected, new, str(len(data))],
                                    input=data, capture_output=True)
    except FileNotFoundError:
        raise SaveError("root.no_pkexec") from None
    except OSError as error:
        raise SaveError("save.failed", reason=error.strerror or str(error)) from error
    if result.returncode in (126, 127):
        raise SaveError("root.refused")
    if result.returncode == 10:
        raise Changed(file_revision(path))
    if result.returncode:
        lines = result.stderr.decode("utf-8", "replace").strip().splitlines()
        raise SaveError("save.failed", reason=lines[-1][:200] if lines else str(result.returncode))
    return new
