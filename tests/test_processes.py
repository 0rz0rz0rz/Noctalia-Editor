"""The real app as a process: killed while typing and saving, ended by a logout, started twice."""

import ast
import concurrent.futures
import os
import random
import shutil
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path

import sandbox
from sandbox import HOME, STATE

import recovery
import save

REMOTE = str(Path(__file__).with_name("remote.py"))
RECOVERY = STATE / "recovery"


class App:
    def __init__(self, *files, home=HOME):
        environment = {**os.environ, "XDG_RUNTIME_DIR": str(home), "XDG_STATE_HOME": str(home / "state"), "XDG_DATA_HOME": str(home / "data")}
        Path(home).mkdir(exist_ok=True)
        self.process = subprocess.Popen([sys.executable, REMOTE, *map(str, files)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1, env=environment)

    def ask(self, expression):
        self.process.stdin.write(expression + "\n")
        line = self.process.stdout.readline()
        if not line:
            raise EOFError
        return ast.literal_eval(line)

    def until(self, expression, wanted, seconds=15):
        end = time.monotonic() + seconds
        while (found := self.ask(expression)) != wanted:
            if time.monotonic() > end:
                raise AssertionError(f"{expression} is {found!r}, not {wanted!r}")
            time.sleep(0.02)

    def end(self, number=signal.SIGTERM):
        self.process.send_signal(number)
        code = self.process.wait(20)
        self.process.stdin.close()
        self.process.stdout.close()
        return code


TEXTS = "[tab.editor.text() for tab in w.ordered_tabs()]"
NAMES = "[tab.name for tab in w.ordered_tabs()]"


class AppCase(unittest.TestCase):
    def setUp(self):
        self.home = sandbox.folder(self.id().split(".")[-1])
        self.dir = self.home / "files"
        self.dir.mkdir()
        self.apps = []

    def tearDown(self):
        for app in self.apps:
            if app.process.poll() is None:
                app.end(signal.SIGKILL)
        for name in ("state", "data"):
            shutil.rmtree(self.home / name, ignore_errors=True)

    def start(self, *files):
        app = App(*files, home=self.home)
        self.apps.append(app)
        return app

    def file(self, name, data):
        path = self.dir / name
        path.write_bytes(data)
        return path

    def unsaved(self):
        return sorted((self.home / "state/noctalia-editor/recovery").glob("*/*.unsaved"))


class CrashTests(AppCase):
    def test_killed_while_typing(self):
        path = self.file("a.conf", b"old\r\n")
        app = self.start(path)
        app.ask("w.do_new()")
        app.ask("QTest.keyClicks(w.tab.editor, 'a note without a file')")
        app.ask("w.select(w.ordered_tabs()[0])")
        app.ask("QTest.keyClicks(w.tab.editor, 'new ')")
        time.sleep(1.5)
        app.end(signal.SIGKILL)
        self.assertEqual(path.read_bytes(), b"old\r\n")
        files = self.unsaved()
        self.assertEqual(len(files), 2)
        for file in files:
            self.assertEqual((file.stat().st_mode & 0o777, file.parent.stat().st_mode & 0o777, file.parent.parent.stat().st_mode & 0o777), (0o600, 0o700, 0o700))

        app = self.start()
        app.until(TEXTS, ["new old\n", "a note without a file"])
        self.assertEqual(app.ask("[tab.unsaved for tab in w.ordered_tabs()]"), [True, True])
        app.ask("w.select(w.ordered_tabs()[0])")
        app.ask("w.act('save')")
        app.until("w.tab.unsaved", False)
        self.assertEqual(path.read_bytes(), b"new old\r\n")
        app.until("len(w.keeper.running)", 0)
        self.assertEqual(len(self.unsaved()), 1)        # the copy of the saved file is gone
        app.ask("w.tab.editor.undo()")
        self.assertEqual(app.ask("w.tab.editor.text()"), "old\n")

    def test_the_same_file_is_asked_for_again(self):
        path, other = self.file("a.txt", b"old\n"), self.file("b.txt", b"b\n")
        app = self.start(path)
        app.ask("QTest.keyClicks(w.tab.editor, 'new ')")
        app.end()
        app = self.start(other, path)
        app.until(f"sorted({TEXTS})", ["b\n", "new old\n"])
        self.assertEqual(app.ask("w.tab.name"), "a.txt")

    def test_logout_right_after_a_key(self):
        """No time passes between the last key and the signal."""
        for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            with self.subTest(number):
                path = self.file(f"{number}.txt", b"old\n")
                app = self.start(path)
                app.ask("QTest.keyClicks(w.tab.editor, 'new ')")
                self.assertEqual(app.end(number), 0)
                self.assertEqual(path.read_bytes(), b"old\n")
                app = self.start()
                app.until(TEXTS, ["new old\n"])
                app.ask("w._close_now()")
                app.process.wait(10)
                self.assertEqual(self.unsaved(), [])

    def test_nothing_unsaved_leaves_nothing_behind(self):
        app = self.start(self.file("a.txt", b"a\n"))
        app.until(TEXTS, ["a\n"])
        self.assertEqual(app.end(), 0)
        self.assertEqual(list((self.home / "state/noctalia-editor/recovery").iterdir()), [])
        self.assertEqual(self.start().ask(NAMES), [])

    def test_killed_again_right_after_the_text_came_back(self):
        app = self.start()
        app.ask("w.do_new()")
        app.ask("QTest.keyClicks(w.tab.editor, 'precious')")
        app.end()
        for wait in (0, 0.05, 0.3):
            app = self.start()
            time.sleep(wait)
            app.end(signal.SIGKILL)
        self.start().until(TEXTS, ["precious"])

    def test_killed_in_the_middle_of_writing_into_a_file(self):
        """A file with two names is written in place, so a kill can leave half of it. Text and file must both be repaired."""
        half = "[exec(\"import os, save\\ndef half(path, data):\\n    handle = os.open(path, os.O_WRONLY)\\n    os.write(handle, data[:3])\\n    os.kill(os.getpid(), 9)\\nsave._overwrite = half\")]"
        for keep in (True, False):
            with self.subTest(recovery=keep):
                path = self.file(f"{keep}.txt", b"old text\n")
                os.link(path, self.dir / f"{keep} other")
                app = self.start(path)
                app.ask("QTest.keyClicks(w.tab.editor, 'new ')")
                app.ask("w.tab.ways.update(in_place=True)")
                self.assertEqual(app.ask(half), [None])
                app.ask("w.act('save')")
                app.process.wait(10)
                self.assertEqual(path.read_bytes(), b"new text\n")      # "new" over "old", not the whole text
                if not keep:
                    for file in self.unsaved():
                        file.unlink()
                app = self.start()
                app.until("w.tab and w.tab.banner.key", "damaged")
                app.until(TEXTS, ["new old text\n" if keep else "old text\n"])
                app.ask("QTest.keyClicks(w.tab.editor, 'z')")
                app.ask("w.act('save')")
                app.until("w.tab.unsaved", False)
                self.assertEqual((path.read_bytes(), path.stat().st_nlink), (app.ask("w.tab.editor.text()").encode(), 2))
                app.end()
                app = self.start()
                time.sleep(0.4)
                self.assertEqual(app.ask(NAMES), [])
                app.end()

    def test_two_apps_do_not_take_each_others_text(self):
        """The folder of an app that runs is locked. Without a display server two can run, such as in two sessions."""
        app = self.start()
        app.ask("w.do_new()")
        app.ask("QTest.keyClicks(w.tab.editor, 'mine')")
        app.ask("w.keep_everything()")
        old = os.environ["XDG_STATE_HOME"]
        os.environ["XDG_STATE_HOME"] = str(self.home / "state")
        try:
            store = recovery.Store()
            self.assertEqual(store.adopt(), [])
            app.end(signal.SIGKILL)
            self.assertEqual([text for _, _, text in store.adopt()], ["mine"])
            store.close()
        finally:
            os.environ["XDG_STATE_HOME"] = old

    def test_the_file_changed_while_the_app_was_gone(self):
        path = self.file("a.txt", b"old\n")
        app = self.start(path)
        app.ask("QTest.keyClicks(w.tab.editor, 'mine ')")
        app.end()
        path.write_bytes(b"theirs\n")
        app = self.start()
        app.until(TEXTS, ["mine old\n"])
        self.assertEqual(app.ask("w.tab.banner.key"), "changed")
        app.ask("w.act('save')")
        app.until("w.question.isVisible()", True)
        self.assertEqual(path.read_bytes(), b"theirs\n")

    def test_the_file_is_gone(self):
        path = self.file("a.txt", b"old\n")
        app = self.start(path)
        app.ask("QTest.keyClicks(w.tab.editor, 'mine ')")
        app.end()
        path.unlink()
        self.start().until(TEXTS, ["mine old\n"])


class RandomKillTests(AppCase):
    def test_killed_while_typing_and_saving(self):
        """Types numbers and saves all the time, until it is killed at a random moment. The file must be one of the saved texts, and
        file and recovery together must have everything that was typed more than two seconds before."""
        def play(turn):
            dice = random.Random(turn)
            path = self.file(f"{turn}.txt", b"")
            in_place = turn % 3 == 2
            if in_place:
                os.link(path, self.dir / f"{turn} other name")
            home = sandbox.folder(f"random {turn}")
            app = App(path, home=home)
            self.apps.append(app)
            if in_place:
                app.ask("w.tab.ways.update(in_place=True)")
            typed, end = [], time.monotonic() + 2.2 + dice.random() * 0.8
            number = 0
            while time.monotonic() < end:
                app.ask(f"QTest.keyClicks(w.tab.editor, '{number} ')")
                typed.append((time.monotonic(), number))
                number += 1
                if number % 5 == 0:
                    app.ask("w.act('save')")
            killed = time.monotonic()
            app.end(signal.SIGKILL)
            sure = max((number for when, number in typed if when < killed - 2), default=-1)
            everything = "".join(f"{number} " for _, number in typed)
            on_disk = path.read_text()
            if not in_place:
                self.assertTrue(everything.startswith(on_disk) and (not on_disk or on_disk.endswith(" ")), on_disk)
            app = App(path, home=home)
            self.apps.append(app)
            text = app.ask("w.tab.editor.text()")
            time.sleep(0.3)     # a damaged file is found in a thread
            text = app.ask("w.tab.editor.text()")
            self.assertTrue(everything.startswith(text), (text, everything))
            self.assertGreaterEqual(len(text.split()), sure + 1)
            app.end(signal.SIGKILL)
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            list(pool.map(play, range(12)))


class SecondStartTests(AppCase):
    def test_the_first_window_gets_the_files(self):
        a, b = self.file("a.txt", b"a\n"), self.file("b.txt", b"1\n2\n3\n")
        app = self.start(a)
        app.until(TEXTS, ["a\n"])
        second = self.start(f"{b}:3")
        self.assertEqual(second.process.wait(10), 0)
        app.until(NAMES, ["a.txt", "b.txt"])
        self.assertEqual(app.ask("w.tab.editor.textCursor().blockNumber()"), 2)

    def test_many_at_once_open_one_window(self):
        paths = [self.file(f"{number}.txt", b"x\n") for number in range(6)]
        apps = [self.start(path) for path in paths]
        end = time.monotonic() + 20
        while sum(app.process.poll() is None for app in apps) > 1 and time.monotonic() < end:
            time.sleep(0.05)
        running, = [app for app in apps if app.process.poll() is None]
        running.until(f"sorted({NAMES})", [path.name for path in paths])

    def test_after_a_crash_the_next_start_opens(self):
        app = self.start()
        app.ask("1")
        app.end(signal.SIGKILL)
        self.assertEqual(self.start(self.file("a.txt", b"a\n")).ask(TEXTS), ["a\n"])


if __name__ == "__main__":
    sandbox.run()
