"""Unsaved text, kept on the disk until it is saved: it comes back after a crash, a logout or a power cut. No Qt.

Each running app has a folder of its own in recovery/, locked while it runs. At the start, the folders of apps that are gone are
taken over. Each unsaved tab is one file: a line of JSON, then the text. Only the user can read them.
"""

import contextlib
import fcntl
import json
import os
import uuid

from paths import app_state_dir
from save import private_dir, remove_temporary, sync_folder, write_private

SUFFIX = ".unsaved"


def base():
    return os.path.join(app_state_dir(), "recovery")


def _lock(folder):
    """An open handle that holds the folder, or None when another app has it."""
    handle = os.open(os.path.join(folder, "lock"), os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(handle)
        return None
    return handle


class Store:
    def __init__(self):
        self.folder = private_dir(os.path.join(base(), uuid.uuid4().hex))
        self.lock = _lock(self.folder)

    def path(self, name):
        return os.path.join(self.folder, name + SUFFIX)

    def write(self, name, details, text):
        """`details`: a dict for JSON. When this returns, the text is on the disk."""
        head = json.dumps(details, ensure_ascii=True).encode()
        write_private(self.path(name), head + b"\n" + text.encode("utf-8", "surrogatepass"))

    def remove(self, name):
        with contextlib.suppress(FileNotFoundError):
            os.unlink(self.path(name))

    def adopt(self):
        """[(name, details, text)] of all apps that are gone. Their files move here first, so nothing exists only in memory."""
        found = []
        for other in os.listdir(base()):
            folder = os.path.join(base(), other)
            if folder == self.folder or not os.path.isdir(folder) or os.path.islink(folder):
                continue
            try:
                lock = _lock(folder)
            except OSError:
                continue
            if lock is None:
                continue
            try:
                remove_temporary(folder)
                for file in os.listdir(folder):
                    if file.endswith(SUFFIX):
                        os.rename(os.path.join(folder, file), os.path.join(self.folder, file))
                sync_folder(self.folder)
                os.unlink(os.path.join(folder, "lock"))
                os.rmdir(folder)
            except OSError:
                pass  # what could not be moved is still there for the next start
            finally:
                os.close(lock)
        for file in sorted(os.listdir(self.folder)):
            if file.endswith(SUFFIX):
                entry = self._read(os.path.join(self.folder, file))
                if entry:
                    found.append((file[:-len(SUFFIX)], *entry))
        found.sort(key=lambda entry: entry[1].get("order", 0) if isinstance(entry[1].get("order", 0), (int, float)) else 0)
        return found

    @staticmethod
    def _read(path):
        try:
            with open(path, "rb") as handle:
                head, _, text = handle.read().partition(b"\n")
            details = json.loads(head)
            return (details, text.decode("utf-8", "surrogatepass")) if isinstance(details, dict) else None
        except (OSError, ValueError):
            return None  # the file stays

    def close(self):
        """Leave nothing behind when nothing is unsaved."""
        with contextlib.suppress(OSError):
            if os.listdir(self.folder) == ["lock"]:
                os.unlink(os.path.join(self.folder, "lock"))
                os.rmdir(self.folder)
        if self.lock is not None:
            os.close(self.lock)
            self.lock = None
