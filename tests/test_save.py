"""Saving: links, owner, permissions, ACLs, other writers, and a kill at every single step.

`Killed` runs a save in a process of its own that dies with the real signal before or after its n-th system call, for every n.
"""

import concurrent.futures
import os
import shutil
import signal
import stat
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import sandbox
from sandbox import STATE, folder

import save

OLD, NEW = b"old text\r\n" * 500, b"new text\n" * 300


def rev(data):
    return save.hashlib.sha256(data).hexdigest()


def leftovers(path):
    """Files that a save should have removed."""
    found = [name for name in os.listdir(path) if save.TEMPORARY.fullmatch(name)]
    return found + (os.listdir(STATE / "saving") if (STATE / "saving").exists() else [])


class SaveCase(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(STATE, ignore_errors=True)
        self.dir = folder(self.id().split(".")[-1])
        shutil.rmtree(self.dir)
        self.dir.mkdir()
        self.file = self.dir / "a file.conf"
        self.file.write_bytes(OLD)

    def refused(self, kind, key, *arguments, **options):
        before = {path: path.read_bytes() for path in self.dir.iterdir() if path.is_file() and os.access(path, os.R_OK)}
        with self.assertRaises(kind) as caught:
            save.save(*arguments, **options)
        self.assertEqual(caught.exception.key, key)
        for path, data in before.items():
            self.assertEqual(path.read_bytes(), data)
        self.assertEqual(leftovers(self.dir), [])
        return caught.exception


class SaveTests(SaveCase):
    def test_replace(self):
        self.file.chmod(0o640)
        os.setxattr(self.file, "user.note", b"hello")
        self.assertEqual(save.save(self.file, NEW, rev(OLD)), rev(NEW))
        self.assertEqual(self.file.read_bytes(), NEW)
        self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), 0o640)
        self.assertEqual(os.getxattr(self.file, "user.note"), b"hello")
        self.assertEqual(leftovers(self.dir), [])

    def test_special_permissions(self):
        for mode in (0o600, 0o755, 0o4755, 0o2750, 0o666):
            self.file.chmod(mode)
            save.save(self.file, NEW, save.file_revision(self.file))
            self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), mode)

    @unittest.skipUnless(shutil.which("setfacl"), "setfacl is not installed")
    def test_acl(self):
        subprocess.run(["setfacl", "-m", "u:1:rw,g:2:r", self.file], check=True)
        before = save.attributes(self.file)
        self.assertIn("system.posix_acl_access", before)
        save.save(self.file, NEW, rev(OLD))
        self.assertEqual(save.attributes(self.file), before)
        # a folder that gives an ACL to new files must not add one here
        plain = self.dir / "plain"
        plain.write_bytes(OLD)
        subprocess.run(["setfacl", "-d", "-m", "u:1:rw", self.dir], check=True)
        save.save(plain, NEW, rev(OLD))
        self.assertEqual(save.attributes(plain), {})

    def test_a_link_stays_a_link(self):
        real = folder("dotfiles") / "real.conf"
        real.write_bytes(OLD)
        for number, target in enumerate((real, os.path.relpath(real, self.dir))):
            link = self.dir / f"link{number}"
            link.symlink_to(target)
            save.save(link, NEW, save.file_revision(real))
            self.assertTrue(link.is_symlink())
            self.assertEqual(os.readlink(link), str(target))
            self.assertEqual(real.read_bytes(), NEW)
        nowhere = self.dir / "nowhere"
        nowhere.symlink_to(folder("dotfiles") / "new.conf")
        save.save(nowhere, NEW, save.MISSING)
        self.assertTrue(nowhere.is_symlink())
        self.assertEqual((folder("dotfiles") / "new.conf").read_bytes(), NEW)

    def test_new_files(self):
        path = self.dir / "new"
        save.save(path, NEW, save.MISSING)
        self.assertEqual((path.read_bytes(), stat.S_IMODE(path.stat().st_mode), path.stat().st_nlink), (NEW, 0o666 & ~save.UMASK, 1))
        self.refused(save.Changed, "save.changed", path, OLD, save.MISSING)
        self.refused(save.SaveError, "save.no_folder", self.dir / "none" / "x", NEW, save.MISSING)
        with mock.patch("os.link", side_effect=PermissionError(1, "no")):  # vfat
            save.save(self.dir / "other", NEW, save.MISSING)
        self.assertEqual((self.dir / "other").read_bytes(), NEW)
        self.assertEqual(leftovers(self.dir), [])

    def test_changed_by_another_program(self):
        self.assertEqual(self.refused(save.Changed, "save.changed", self.file, NEW, rev(b"other")).revision, rev(OLD))
        self.file.unlink()
        self.assertEqual(self.refused(save.Changed, "save.changed", self.file, NEW, rev(OLD)).revision, save.MISSING)

    def test_changed_at_the_last_moment(self):
        copy = save._copy_metadata

        def slow(*arguments):
            copy(*arguments)
            self.file.write_bytes(b"other")
        with mock.patch("save._copy_metadata", slow), self.assertRaises(save.Changed):
            save.save(self.file, NEW, rev(OLD))
        self.assertEqual((self.file.read_bytes(), leftovers(self.dir)), (b"other", []))
        make = save._temporary_beside

        def beside(path, data):
            made = make(path, data)
            (self.dir / "fresh").write_bytes(b"other")
            return made
        with mock.patch("save._temporary_beside", beside), self.assertRaises(save.Changed):
            save.save(self.dir / "fresh", NEW, save.MISSING)
        self.assertEqual((self.dir / "fresh").read_bytes(), b"other")

    def test_hard_links(self):
        twin = self.dir / "twin"
        os.link(self.file, twin)
        self.assertEqual(self.refused(save.NeedsInPlace, "inplace.links", self.file, NEW, rev(OLD)).values, {"count": 2})
        save.save(self.file, NEW, rev(OLD), in_place=True)
        self.assertEqual((twin.read_bytes(), twin.stat().st_nlink), (NEW, 2))
        self.assertEqual(Path(save.backups(self.file)[0]).read_bytes(), OLD)
        save.save(self.file, b"short", rev(NEW), in_place=True)
        self.assertEqual(twin.read_bytes(), b"short")
        self.assertEqual(leftovers(self.dir), [])

    def test_a_folder_without_write_permission(self):
        self.dir.chmod(0o555)
        self.addCleanup(self.dir.chmod, 0o755)
        self.refused(save.NeedsInPlace, "inplace.folder", self.file, NEW, rev(OLD))
        self.refused(save.SaveError, "save.permission", self.dir / "new", NEW, save.MISSING)
        save.save(self.file, NEW, rev(OLD), in_place=True)
        self.assertEqual(self.file.read_bytes(), NEW)

    def test_attributes_or_an_owner_that_cant_be_kept(self):
        os.setxattr(self.file, "user.note", b"hello")
        with mock.patch("os.setxattr", side_effect=OSError(1, "no")):
            self.refused(save.NeedsInPlace, "inplace.attributes", self.file, NEW, rev(OLD))
        real = os.stat

        def foreign(path, *arguments, **options):
            info = real(path, *arguments, **options)
            if str(path) == str(self.file):
                info = os.stat_result([*info[:4], 0, *info[5:]])
            return info
        with mock.patch("os.stat", foreign):
            self.refused(save.NeedsInPlace, "inplace.owner", self.file, NEW, rev(OLD))

    def test_protected_files(self):
        self.file.chmod(0o444)
        self.refused(save.Protected, "save.protected", self.file, NEW, rev(OLD))
        save.save(self.file, NEW, rev(OLD), force=True)
        self.assertEqual((self.file.read_bytes(), stat.S_IMODE(self.file.stat().st_mode)), (NEW, 0o444))

    def test_files_of_root(self):
        self.refused(save.NeedsRoot, "root.file", "/etc/fstab", NEW, "x")
        self.refused(save.NeedsRoot, "root.folder", "/etc/noctalia-editor-test", NEW, save.MISSING)

    def test_what_is_no_file(self):
        os.mkfifo(self.dir / "pipe")
        self.refused(save.SaveError, "error.special", self.dir / "pipe", NEW, "x")
        self.refused(save.SaveError, "error.folder", self.dir, NEW, "x")
        self.assertRaises(save.SaveError, save.save, "/dev/null", NEW, "x")

    def test_one_writer_at_a_time(self):
        with save.write_lock(), self.assertRaises(save.SaveError) as caught, save.write_lock(timeout=0.1):
            pass
        self.assertEqual(caught.exception.key, "save.busy")
        results = []

        def writer(text):
            try:
                results.append(save.save(self.file, text, rev(OLD)))
            except save.Changed:
                results.append(None)
        threads = [threading.Thread(target=writer, args=(bytes([65 + n]) * 9999,)) for n in range(6)]
        [thread.start() for thread in threads]
        [thread.join() for thread in threads]
        self.assertEqual([result for result in results if result], [save.file_revision(self.file)])

    def test_backups(self):
        for number in range(15):
            save.save(self.file, b"%d" % number, save.file_revision(self.file))
        kept = save.backups(self.file)
        self.assertEqual([Path(path).read_bytes() for path in kept], [b"%d" % n for n in range(13, 3, -1)])
        self.assertTrue(all(stat.S_IMODE(os.stat(path).st_mode) == 0o600 for path in kept))
        for path in (STATE, STATE / "backups", STATE / "saving", os.path.dirname(kept[0])):
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o700)
        save.backup_time(kept[0])
        os.utime(kept[-1], (1, 1))
        save.remove_old_backups()
        self.assertEqual(save.backups(self.file), kept[:-1])

    def test_no_room_for_the_backup_does_not_stop_a_safe_save(self):
        with mock.patch("save.make_backup", side_effect=OSError(28, "full")):
            save.save(self.file, NEW, rev(OLD))
            self.refused(save.SaveError, "save.full", self.file, OLD, rev(NEW), in_place=True)


CHILD = """
import os, signal, sys
sys.path[:0] = [{app!r}, {app!r} + "/host"]
import save
how, when, count, path, old, new = sys.argv[1], sys.argv[2], int(sys.argv[3]), *sys.argv[4:7]
calls = [0]
def stop():
    if how == "full":
        raise OSError(28, "No space left on device")
    os.kill(os.getpid(), signal.SIGKILL if how == "kill" else signal.SIGTERM)
def patch(module, name):
    real = getattr(module, name)
    def step(*arguments, **options):
        calls[0] += 1
        if calls[0] != count:
            return real(*arguments, **options)
        if name == "write" and when == "half":
            real(arguments[0], arguments[1][:len(arguments[1]) // 2])
        elif when == "after":
            real(*arguments, **options)
        stop()
        return real(*arguments, **options)
    setattr(module, name, step)
for name in ("write", "fsync", "replace", "link", "unlink", "chmod", "ftruncate", "mkdir", "open", "setxattr"):
    patch(os, name)
patch(save.tempfile, "mkstemp")
data = open(new, "rb").read()
calls[0] = 0
try:
    save.save(path, data, old, in_place={in_place})
except save.SaveError as error:
    print("error", error.key)
    sys.exit(3)
sys.exit(9 if calls[0] < count else 0)
"""


class Killed(SaveCase):
    """After a kill at any step: the file is the old or the new one, or it is reported together with a good backup."""

    def run_all(self, how, when, in_place=False, missing=False):
        """Every kill point in a home of its own, several at the same time."""
        script, source = self.dir / "child.py", folder("source") / "new"
        script.write_text(CHILD.format(app=str(sandbox.APP), in_place=in_place))
        source.write_bytes(NEW)

        def die(count):
            home = self.dir / f"{how}-{when}-{count}"
            (home / "files").mkdir(parents=True)
            file = home / "files" / "a file.conf"
            if not missing:
                file.write_bytes(OLD)
                file.chmod(0o640)
                os.setxattr(file, "user.note", b"hello")
            return file, subprocess.run(
                [sys.executable, "-I", script, how, when, str(count), file, save.MISSING if missing else rev(OLD), source],
                capture_output=True, text=True, env={**os.environ, "XDG_STATE_HOME": str(home)}, timeout=60)
        outcomes, count = [], 1
        with concurrent.futures.ThreadPoolExecutor(min(8, os.cpu_count() or 1)) as pool:
            while True:
                self.assertLess(count, 200)
                for number, (file, result) in enumerate(pool.map(die, range(count, count + 16)), count):
                    if result.returncode == 9:  # finished before its turn to die came
                        self.assertGreater(number, 10)
                        return outcomes
                    self.assertIn(result.returncode, (0, 3, -signal.SIGKILL, -signal.SIGTERM), result.stderr)
                    message = f"{how} {when} call {number}: {result.stdout}{result.stderr}"
                    with mock.patch.dict(os.environ, {"XDG_STATE_HOME": str(file.parents[1])}):
                        outcomes.append(self.check(file, how, in_place, missing, message))
                count += 16

    def check(self, file, how, in_place, missing, message):
        now = file.read_bytes() if file.exists() else None
        damaged = save.unfinished()
        self.assertEqual(leftovers(file.parent), [], message)
        journal = file.parents[1] / "noctalia-editor" / "saving"
        if now in (OLD, NEW) or missing and now is None:
            self.assertEqual((damaged, os.listdir(journal) if journal.exists() else []), ([], []), message)
            if not missing:
                self.assertEqual((stat.S_IMODE(file.stat().st_mode), os.getxattr(file, "user.note")), (0o640, b"hello"), message)
            return "old" if now != NEW else "new"
        self.assertTrue(in_place and how != "full", message)
        self.assertEqual([entry["path"] for entry in damaged], [str(file)], message)
        with open(damaged[0]["backup"], "rb") as handle:
            self.assertEqual(handle.read(), OLD, message)
        save.save(file, NEW, damaged[0]["now"], in_place=True)  # saving again repairs it
        self.assertEqual((save.unfinished(), file.read_bytes()), ([], NEW), message)
        return "reported"

    def test_replacing(self):
        for how, when in (("kill", "before"), ("kill", "after"), ("kill", "half"), ("term", "after"), ("full", "before"), ("full", "half")):
            self.assertEqual(set(self.run_all(how, when)), {"old", "new"})

    def test_a_new_file(self):
        for how, when in (("kill", "before"), ("kill", "after"), ("full", "before")):
            self.assertEqual(set(self.run_all(how, when, missing=True)), {"old", "new"})

    def test_writing_in_place(self):
        self.assertIn("reported", self.run_all("kill", "half", in_place=True))
        self.assertIn("reported", self.run_all("kill", "after", in_place=True))
        self.assertIn("reported", self.run_all("term", "before", in_place=True))
        self.assertNotIn("reported", self.run_all("full", "half", in_place=True))


@unittest.skipUnless(subprocess.run(["unshare", "-r", "true"], capture_output=True).returncode == 0, "no user namespaces")
class RootTests(SaveCase):
    """root-save.sh in a user namespace, where this user looks like root. pkexec itself needs a person with a password."""

    def setUp(self):
        super().setUp()
        self.bin = folder("bin")
        (self.bin / "pkexec").write_text('#!/bin/sh\n[ -z "$REFUSE" ] || exit "$REFUSE"\nexec unshare -r "$@"\n')
        (self.bin / "pkexec").chmod(0o755)
        self.enterContext(mock.patch.dict(os.environ, {"PATH": f"{self.bin}:{os.environ['PATH']}"}))

    def test_save(self):
        self.file.chmod(0o640)
        os.setxattr(self.file, "user.note", b"hello")
        self.assertEqual(save.save_as_root(self.file, NEW, rev(OLD)), rev(NEW))
        self.assertEqual((self.file.read_bytes(), stat.S_IMODE(self.file.stat().st_mode)), (NEW, 0o640))
        self.assertEqual(os.getxattr(self.file, "user.note"), b"hello")
        self.assertEqual(Path(save.backups(self.file)[0]).read_bytes(), OLD)
        name = self.dir / "-n $(touch evil) 'new\" file"
        save.save_as_root(name, NEW, save.MISSING)
        self.assertEqual((name.read_bytes(), stat.S_IMODE(name.stat().st_mode)), (NEW, 0o644))
        self.assertEqual(sorted(os.listdir(self.dir)), sorted([name.name, self.file.name]))

    def test_refused(self):
        def refuse(kind, key, *arguments):
            with self.assertRaises(kind) as caught:
                save.save_as_root(*arguments)
            self.assertEqual(caught.exception.key, key)
            self.assertEqual((self.file.read_bytes(), leftovers(self.dir)), (OLD, []))
            return caught.exception
        refuse(save.Changed, "save.changed", self.file, NEW, rev(b"other"))
        refuse(save.Changed, "save.changed", self.file, NEW, save.MISSING)
        os.link(self.file, self.dir / "twin")
        self.assertIn("hard links", refuse(save.SaveError, "save.failed", self.file, NEW, rev(OLD)).values["reason"])
        (self.dir / "twin").unlink()
        self.dir.chmod(0o777)
        self.assertIn("everybody", refuse(save.SaveError, "save.failed", self.file, NEW, rev(OLD)).values["reason"])
        self.dir.chmod(0o755)
        for code in ("126", "127"):
            with mock.patch.dict(os.environ, {"REFUSE": code}):
                refuse(save.SaveError, "root.refused", self.file, NEW, rev(OLD))
        (self.bin / "pkexec").unlink()
        with mock.patch.dict(os.environ, {"PATH": str(self.bin)}):
            refuse(save.SaveError, "root.no_pkexec", self.file, NEW, rev(OLD))

    def test_the_text_does_not_arrive_completely(self):
        script = Path(save.ROOT_SCRIPT).read_text(encoding="utf-8")
        command = ["unshare", "-r", "/bin/sh", "-c", script, "noctalia-editor", self.file, rev(OLD), rev(NEW), str(len(NEW))]
        result = subprocess.run(command, input=NEW[:100], capture_output=True)
        self.assertEqual((result.returncode, self.file.read_bytes(), leftovers(self.dir)), (13, OLD, []))
        for number in (signal.SIGTERM, signal.SIGKILL):
            running = subprocess.Popen(["setsid", *command], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
            running.stdin.write(NEW[:100])
            running.stdin.flush()
            end = time.monotonic() + 10
            while not leftovers(self.dir) and time.monotonic() < end:
                time.sleep(0.01)
            self.assertTrue(leftovers(self.dir))
            os.killpg(running.pid, number)
            running.wait()
            running.stdin.close()
            self.assertEqual(self.file.read_bytes(), OLD)
        for name in leftovers(self.dir):  # only SIGKILL leaves one; the next save removes it when it is old
            os.utime(self.dir / name, (1, 1))
        save.save_as_root(self.file, NEW, rev(OLD))
        self.assertEqual((self.file.read_bytes(), leftovers(self.dir)), (NEW, []))


if __name__ == "__main__":
    unittest.main()
