"""The window: tabs, saving with its questions, changes from outside, finding, the status bar and the look."""

import errno
import os
import time
import unittest
from unittest import mock

import sandbox
from sandbox import HOME, STATE
from windows import DARK, LIGHT, WindowCase, set_palette

import driver
import main
import recent
import save
import textfile
import window as window_module
from controls import FileRow
from strings import t

from PySide6.QtCore import QMimeData, QPoint, QPointF, QSize, Qt, QUrl
from PySide6.QtGui import QColor, QDropEvent, QFontInfo, QImage, QRegion, QTextCursor
from PySide6.QtWidgets import QFileDialog, QPushButton, QWidget

CTRL = Qt.KeyboardModifier.ControlModifier


def dialog(name, answer):
    return mock.patch.object(QFileDialog, name, lambda *_: answer)


class TabTests(WindowCase):
    def names(self):
        return [tab.name for tab in self.window.ordered_tabs()]

    def test_files_become_tabs_and_open_only_once(self):
        a, b = self.file("a.txt", "a\n"), self.file("b.txt", "b\n")
        self.open(a, b)
        self.assertEqual(self.names(), ["a.txt", "b.txt"])
        link = self.dir / "link"
        link.symlink_to(a)
        tab = self.open(link)
        self.assertEqual((self.names(), tab.name), (["a.txt", "b.txt"], "a.txt"))

    def test_line_and_column(self):
        path = self.file("a.txt", "one\ntwo\nthree\n")
        tab = self.open(f"{path}:3:2")
        self.assertEqual((tab.editor.textCursor().blockNumber(), tab.editor.textCursor().positionInBlock()), (2, 1))
        self.assertEqual(self.window.parts["position"].text(), t("status.position", line=3, column=2))
        self.open(f"{path}:2")
        self.assertEqual((len(self.names()), tab.editor.textCursor().blockNumber()), (1, 1))
        self.open(f"{path}:9999")
        self.assertEqual(tab.editor.textCursor().blockNumber(), 3)

    def test_places(self):
        odd = self.file("notes:12", "x\n")
        self.assertEqual(main.places([str(odd), "b:7", "file:///tmp/a%20b"], "/somewhere"),
                         [[str(odd), 0, 0], ["/somewhere/b", 7, 1], ["/tmp/a b", 0, 0]])

    def test_an_unused_new_tab_makes_room(self):
        self.open()
        self.window.act("new")
        self.open(self.file("a.txt", "a"))
        self.assertEqual(self.names(), ["a.txt"])
        self.window.act("new")
        self.type("x")
        self.open(self.file("b.txt", "b"))
        self.assertEqual(len(self.names()), 3)

    def test_drop(self):
        path = self.file("a file.txt", "a")
        self.open()
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(str(path))])
        event = QDropEvent(QPointF(50, 50), Qt.DropAction.MoveAction | Qt.DropAction.CopyAction, data, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        self.window.dropEvent(event)
        self.assertEqual((self.names(), event.dropAction()), (["a file.txt"], Qt.DropAction.CopyAction))

    def test_close_and_reopen(self):
        a, b = self.file("a.txt", "1\n2\n"), self.file("b.txt", "b\n")
        self.open(a, b)
        self.window.select(self.window.ordered_tabs()[0])
        self.window.tab.editor.go_to(2)
        self.window.act("close_tab")
        self.assertEqual(self.names(), ["b.txt"])
        self.window.act("reopen")
        self.assertEqual((self.window.tab.name, self.window.tab.editor.textCursor().blockNumber()), ("a.txt", 1))

    def rows(self, count):
        """The recent files that the start page shows, once there are so many."""
        def shown():
            return [row for row in self.window.recent.findChildren(FileRow) if row.isVisible()]
        driver.wait(lambda: len(shown()) == count)
        return shown()

    def test_recent_files_on_the_start_page(self):
        paths = [self.file(f"{number:02}.txt", "a\n") for number in range(12)]
        self.open()
        self.assertFalse(self.window.recent.isVisible())
        self.open(*paths)
        for _ in paths:
            self.window.act("close_tab")
        self.assertEqual([row.path for row in self.rows(10)], [str(path) for path in reversed(paths[2:])])
        page = self.window.empty.widget()
        for part in (self.window.message, self.window.recent):
            self.assertAlmostEqual(part.geometry().center().x(), page.rect().center().x(), delta=1)
        paths[11].unlink()          # a file that is gone makes room for the next one
        self.restart()
        self.assertEqual([row.path for row in self.rows(10)], [str(path) for path in reversed(paths[1:11])])
        self.rows(10)[1].click()
        driver.quiet(self.window)
        self.assertEqual(self.names(), ["09.txt"])
        self.window.act("close_tab")
        driver.wait(lambda: self.rows(10)[0].path == str(paths[9]))
        self.window._toggle_remember()
        self.rows(0)
        self.assertFalse(self.window.recent.isVisible())

    def test_long_recent_files_fit(self):
        self.open(self.file("a" * 90 + "/" + "b" * 90 + ".txt", "a"), self.file("c.txt", "c"))
        self.window.act("close_tab")
        self.window.act("close_tab")
        rows = self.rows(2)
        self.window.resize(self.window.minimumSize())
        driver.pause()
        for row in rows:
            self.assertLessEqual(row.folder.geometry().right(), row.width() - 10)
            self.assertGreaterEqual(row.name.width(), row.name.sizeHint().width())
            self.assertGreaterEqual(row.folder.width(), row.folder.sizeHint().width())
        self.assertLessEqual(rows[0].width(), self.window.empty.viewport().width())
        self.assertGreater(self.window.empty.verticalScrollBar().maximum(), 0)

    def test_closing_asks(self):
        path = self.file("a.txt", "a\n")
        self.open(path)
        self.type("x")
        for answer, tabs, data in (("cancel", 1, b"a\n"), ("unsaved.save", 0, b"xa\n")):
            self.window.act("close_tab")
            self.assertEqual(self.asked(), t("unsaved.title"))
            self.answer(answer)
            self.assertEqual((len(self.names()), path.read_bytes()), (tabs, data))
        self.open(path)
        self.type("y")
        self.window.act("close_tab")
        self.answer("unsaved.discard")
        self.assertEqual((self.names(), path.read_bytes()), ([], b"xa\n"))
        driver.wait(lambda: not self.window.keeper.running)
        self.assertEqual(os.listdir(self.window.store.folder), ["lock"])

    def test_closing_the_window_asks_about_all(self):
        a, b, c = self.file("a.txt", "a"), self.file("b.txt", "b"), self.file("c.txt", "c")
        self.open(a, b, c)
        for tab in self.window.ordered_tabs()[:2]:
            self.window.select(tab)
            self.type("x")
        self.window.close()
        self.assertTrue(self.window.isVisible())
        self.answer("cancel")
        self.assertTrue(self.window.isVisible())
        self.window.close()
        self.answer("unsaved.save_all")
        driver.wait(lambda: not self.window.isVisible())
        self.assertEqual([path.read_bytes() for path in (a, b, c)], [b"xa", b"xb", b"c"])


class SaveTests(WindowCase):
    def test_only_the_edit_changes_the_file(self):
        text = "Grüße\tan  \nalle — 5 €\n\n  Ende"
        cases = {"utf-8": text.encode(), "bom": b"\xef\xbb\xbf" + text.encode(), "utf-16": b"\xff\xfe" + text.encode("utf-16-le"),
                 "utf-16-be": b"\xfe\xff" + text.encode("utf-16-be"), "latin-1": text.replace("—", "-").replace("€", "E").encode("iso8859-1"),
                 "crlf": text.replace("\n", "\r\n").encode(), "mixed": "eins\r\nzwei\ndrei\r\n\r\nvier\n".encode()}
        for name, data in cases.items():
            with self.subTest(name):
                path = self.file(name + ".txt", data)
                tab = self.open(path)
                self.assertFalse(tab.editor.locked)
                before = path.stat()
                self.save()
                self.assertEqual((path.read_bytes(), path.stat().st_ino), (data, before.st_ino))  # nothing to do
                self.window.save_tab(tab)
                driver.quiet(self.window)
                self.assertEqual(path.read_bytes(), data)
                self.type("Q")
                self.save()
                start = len(tab.format.bom)
                self.assertEqual(path.read_bytes(), data[:start] + "Q".encode(tab.format.encoding) + data[start:])
                self.assertFalse(tab.unsaved)

    def test_a_link_stays_a_link(self):
        real, link = self.file("dotfiles/real.conf", "a\n"), self.dir / "app.conf"
        link.symlink_to("dotfiles/real.conf")
        real.chmod(0o600)
        self.open(link)
        self.type("x")
        self.save()
        self.assertEqual((os.readlink(link), real.read_bytes(), real.stat().st_mode & 0o777), ("dotfiles/real.conf", b"xa\n", 0o600))

    def test_a_new_file_from_the_command_line(self):
        path = self.dir / "new.txt"
        tab = self.open(path)
        self.assertEqual((tab.banner.key, path.exists()), ("new", False))
        self.type("hello")
        self.save()
        self.assertEqual(path.read_bytes(), b"hello")
        self.assertFalse(tab.banner.isVisible())

    def test_save_as(self):
        first, other = self.file("a.txt", "a\r\n"), self.file("b.py", "old\n")
        tab = self.open(first)
        self.type("x")
        with dialog("getSaveFileName", (str(other), "")):
            self.window.act("save_as")
        driver.quiet(self.window)
        self.assertEqual((first.read_bytes(), other.read_bytes(), tab.path, tab.unsaved), (b"a\r\n", b"xa\r\n", str(other), False))
        driver.wait(lambda: tab.language == "python")
        with dialog("getSaveFileName", ("", "")):
            self.window.act("save_as")
        self.assertEqual(tab.path, str(other))

    def test_an_untitled_text(self):
        self.open()
        self.window.act("new")
        self.type("note")
        path = self.dir / "note.txt"
        with dialog("getSaveFileName", (str(path), "")):
            self.save()
        self.assertEqual((path.read_bytes(), self.window.tab.name), (b"note", "note.txt"))

    def test_characters_that_do_not_fit(self):
        path = self.file("a.txt", "Gr\xfc\xdfe an alle\n".encode("iso8859-1"))
        tab = self.open(path)
        tab.editor.insertPlainText("日本")
        self.save()
        self.assertEqual(self.asked(), t("characters.title"))
        self.assertIn("日", self.window.question.text.text())
        self.answer("cancel")
        self.assertEqual(path.read_bytes(), "Gr\xfc\xdfe an alle\n".encode("iso8859-1"))
        self.save()
        self.answer("characters.utf8")
        self.assertEqual(path.read_bytes(), "日本Grüße an alle\n".encode())

    def test_hard_links_are_asked_about(self):
        path = self.file("a.txt", "a\n")
        os.link(path, self.dir / "other name")
        self.open(path)
        self.type("x")
        self.save()
        self.assertEqual(self.asked(), t("save.in_place.title"))
        self.answer("cancel")
        self.assertEqual(path.read_bytes(), b"a\n")
        self.save()
        self.answer("save.in_place")
        self.assertEqual(((self.dir / "other name").read_bytes(), len(save.backups(str(path)))), (b"xa\n", 1))

    def test_a_protected_file(self):
        path = self.file("a.txt", "a\n")
        path.chmod(0o444)
        tab = self.open(path)
        self.assertEqual(tab.banner.key, "rights")
        self.type("x")
        self.save()
        self.assertEqual((self.asked(), path.read_bytes()), (t("save.protected.title"), b"a\n"))
        self.answer("save.overwrite")
        self.assertEqual((path.read_bytes(), path.stat().st_mode & 0o777), (b"xa\n", 0o444))

    def test_a_folder_that_is_gone(self):
        path = self.file("sub/a.txt", "a\n")
        self.open(path)
        self.type("x")
        path.unlink()
        path.parent.rmdir()
        self.save()
        self.assertIsNotNone(self.asked())
        self.window.question.answer(0) if self.asked() == t("save.gone.title") else self.answer("ok")
        self.assertTrue(self.window.tab.unsaved)

    def test_earlier_versions(self):
        path = self.file("a.txt", "a\n")
        tab = self.open(path)
        self.type("x")
        self.save()
        version, = save.backups(str(path))
        self.window._show_version(tab, version, "")
        self.assertEqual((tab.editor.text(), path.read_bytes(), tab.unsaved), ("a\n", b"xa\n", True))
        tab.editor.undo()
        self.assertEqual((tab.editor.text(), tab.unsaved), ("xa\n", False))

    def test_typing_while_it_saves(self):
        path = self.file("a.txt", "a\n")
        tab = self.open(path)
        self.type("x")
        self.window.act("save")
        self.type("y")
        driver.quiet(self.window)
        self.assertEqual((path.read_bytes(), tab.editor.text(), tab.unsaved), (b"xa\n", "xya\n", True))
        self.save()
        self.assertEqual((path.read_bytes(), tab.unsaved), (b"xya\n", False))


class MessageTests(WindowCase):
    def test_files_that_can_not_be_shown(self):
        fifo, secret = self.dir / "fifo", self.file("secret", "x")
        os.mkfifo(fifo)
        secret.chmod(0)
        huge = self.dir / "huge.log"
        with open(huge, "wb") as handle:
            handle.truncate(5 << 30)
        for path, key in ((self.file("a.bin", bytes(range(256)) * 40), "error.binary"), (fifo, "error.special"), (secret, "error.permission"),
                          (self.dir, "error.folder"), (huge, "error.large")):
            with self.subTest(key):
                start = time.monotonic()
                tab = self.open(path)
                driver.wait(lambda: not tab.opening)
                self.assertEqual((tab.error.key, tab.stack.currentIndex()), (key, 1))
                self.assertFalse(tab.message.text.text().startswith("error."))
                self.assertFalse(self.window.buttons["save"].isEnabled())
                self.assertLess(time.monotonic() - start, 2)

    def test_empty(self):
        path = self.file("empty")
        tab = self.open(path)
        self.assertEqual((tab.error, tab.editor.text(), tab.usable), (None, "", True))
        self.type("x")
        self.save()
        self.assertEqual(path.read_bytes(), b"x")

    def test_no_room_for_the_copy_of_unsaved_text(self):
        """It is said, tried again at the next edit, and an earlier copy does not outlive the save."""
        path = self.file("a.txt", "old\n")
        tab = self.open(path)
        copies = lambda: list((STATE / "recovery").glob("*/*.unsaved"))
        self.type("1")
        self.window.keep_everything()
        self.assertEqual(len(copies()), 1)
        with mock.patch.object(self.window.store, "write", side_effect=OSError(errno.ENOSPC, "No space left on device")):
            self.type("2")
            self.window.keep_everything()
            driver.wait(lambda: self.window.toast.isVisible())
            self.assertIn("No space left", self.window.toast.text.text())
            self.assertIn(b"1old", copies()[0].read_bytes())
            self.assertEqual(tab.editor.text(), "12old\n")
            self.save()                 # the file is on a disk with room
            self.window.keep_everything()
        self.assertEqual((path.read_bytes(), copies()), (b"12old\n", []))
        self.type("3")
        self.window.keep_everything()
        self.assertIn(b"123old", copies()[0].read_bytes())

    def test_what_can_not_be_kept_is_locked(self):
        data = b"\xef\xbb\xbfgood\nbad \xff\xfe\n"
        path = self.file("a.txt", data)
        tab = self.open(path)
        self.assertTrue(tab.editor.locked and tab.banner.isVisible() and self.window.parts["locked"].isVisible())
        self.type("x")
        self.save()
        self.assertEqual((path.read_bytes(), tab.unsaved), (data, False))

    def test_an_error_goes_away_with_its_reason(self):
        path = self.file("a", b"\0\1\2" * 100)
        tab = self.open(path)
        self.assertIsNotNone(tab.error)
        path.write_text("text now\n")
        driver.wait(lambda: tab.error is None)
        self.assertEqual(tab.editor.text(), "text now\n")

    def test_a_large_file_keeps_the_window_alive(self):
        path = self.file("big.log", b"2026-12-31 12:00:00 INFO something happened here\n" * 600_000)  # 29 MB
        self.open()
        self.window.open(str(path))
        worst, last = 0, time.monotonic()
        tab = self.window.tab

        def look():
            nonlocal worst, last
            now = time.monotonic()
            worst, last = max(worst, now - last), now
            return tab.usable
        driver.wait(look, 60)
        self.assertEqual(tab.editor.blockCount(), 600_001)
        self.assertLess(worst, 0.6)
        self.type("x")
        self.save()
        with open(path, "rb") as handle:
            self.assertEqual(handle.read(6), b"x2026-")


class OutsideTests(WindowCase):
    def change(self, path, data):
        """The way most programs write: a new file in place of the old one."""
        new = path.with_name("temporary")
        new.write_bytes(data)
        os.replace(new, path)

    def test_without_an_edit_the_new_text_is_shown(self):
        path = self.file("a.txt", "one\ntwo\n")
        tab = self.open(path)
        for number, text in enumerate(("one\n2\n", "one\n3\n")):
            self.change(path, text.encode()) if number else path.write_text(text)
            driver.wait(lambda: tab.editor.text() == text)
            self.assertFalse(tab.unsaved)
        tab.editor.undo()
        self.assertEqual((tab.editor.text(), tab.unsaved), ("one\n2\n", True))
        self.save()
        self.assertEqual((self.asked(), path.read_bytes()), (None, b"one\n2\n"))

    def test_with_an_edit_it_asks(self):
        path = self.file("a.txt", "one\n")
        tab = self.open(path)
        self.type("mine ")
        self.change(path, b"theirs\n")
        self.wait_banner("changed")
        self.assertEqual(tab.editor.text(), "mine one\n")
        self.save()
        self.assertEqual((self.asked(), path.read_bytes()), (t("save.changed.title"), b"theirs\n"))
        self.answer("cancel")
        self.assertEqual(path.read_bytes(), b"theirs\n")
        self.save()
        self.answer("save.overwrite")
        self.assertEqual((path.read_bytes(), tab.unsaved, tab.banner.isVisible()), (b"mine one\n", False, False))
        self.assertIn(b"theirs\n", [open(name, "rb").read() for name in save.backups(str(path))])

    def test_a_change_right_before_saving(self):
        """The window has not noticed it yet."""
        path = self.file("a.txt", "one\n")
        self.open(path)
        self.type("mine ")
        path.write_text("theirs\n")
        self.save()
        self.assertEqual((self.asked(), path.read_bytes()), (t("save.changed.title"), b"theirs\n"))

    def test_load_the_other_text(self):
        path = self.file("a.txt", "one\n")
        tab = self.open(path)
        self.type("mine ")
        self.change(path, b"theirs\n")
        self.wait_banner("changed")
        button = tab.banner.row.itemAt(0).widget()
        self.assertEqual(button.text(), t("notice.load"))
        button.click()
        driver.wait(lambda: tab.editor.text() == "theirs\n")
        self.assertFalse(tab.unsaved)
        tab.editor.undo()
        self.assertEqual(tab.editor.text(), "mine one\n")

    def test_deleted(self):
        path = self.file("a.txt", "one\n")
        tab = self.open(path)
        path.unlink()
        self.wait_banner("gone")
        self.assertTrue(tab.unsaved)
        self.save()
        if self.asked():
            self.answer("save.write_again")
        self.assertEqual((path.read_bytes(), tab.unsaved), (b"one\n", False))

    def test_only_touched(self):
        path = self.file("a.txt", "one\n")
        tab = self.open(path)
        self.type("x")
        os.utime(path, (1, 1))
        driver.pause(0.8)
        self.assertEqual((tab.banner.isVisible(), tab.editor.text()), (False, "xone\n"))


class FindTests(WindowCase):
    def find(self, text, regex=False, case=False, word=False):
        bar = self.window.find_bar
        for button, wanted in ((bar.regex, regex), (bar.case, case), (bar.word, word)):
            button.setChecked(wanted)
        self.window.act("replace")
        bar.field.setText(text)
        bar.changed.emit()
        self.settled()

    def settled(self):
        driver.wait(lambda: not self.window.search_timer.isActive() and not self.window.replacing and (self.window.found is None or self.window.found["ready"]))

    def count(self):
        return self.window.find_bar.count.text()

    def test_find(self):
        tab = self.open(self.file("a.txt", "Tee tee 😀 Teer\nTEE\n"))
        self.find("tee")
        self.assertEqual((self.count(), tab.editor.textCursor().selectedText()), ("1 of 4", "Tee"))
        self.window.act("find_next")
        self.settled()
        self.window.act("find_next")
        self.settled()
        self.assertEqual((self.count(), tab.editor.textCursor().selectionStart()), ("3 of 4", 11))  # the emoji counts as two
        self.window.act("find_previous")
        self.window.act("find_previous")
        self.window.act("find_previous")
        self.settled()
        self.assertEqual(self.count(), "4 of 4")
        self.find("Tee", case=True, word=True)
        self.assertEqual(self.count(), "1 of 1")
        self.find("nothing")
        self.assertEqual(self.count(), t("find.none"))
        self.find("(", regex=True)
        self.assertTrue(self.window.find_bar.field.property("wrong"))

    def test_replace(self):
        path = self.file("a.txt", "a1 a2\r\na3\n")
        tab = self.open(path)
        self.find(r"a(\d)", regex=True)
        self.window.find_bar.other.setText(r"\1b")
        self.window._replace(False)
        self.settled()
        self.assertEqual(tab.editor.text(), "1b a2\na3\n")
        self.window._replace(True)
        self.settled()
        self.assertEqual(tab.editor.text(), "1b 2b\n3b\n")
        self.save()
        self.assertEqual(path.read_bytes(), b"1b 2b\r\n3b\n")
        tab.editor.undo()
        self.assertEqual(tab.editor.text(), "1b a2\na3\n")

    def test_an_endless_expression_does_not_freeze_the_window(self):
        self.open(self.file("a.txt", "a" * 60 + "!\n"))
        self.window.act("find")
        bar = self.window.find_bar
        bar.regex.setChecked(True)
        bar.field.setText("(a+)+$")
        worst, last = 0, time.monotonic()

        def look():
            nonlocal worst, last
            now = time.monotonic()
            worst, last = max(worst, now - last), now
            return bar.count.text() == t("find.slow")
        driver.wait(look, 10)
        self.assertLess(worst, 0.2)
        self.find("a!")
        self.assertEqual(self.count(), "1 of 1")


class StatusTests(WindowCase):
    def test_encoding_and_line_ends(self):
        path = self.file("a.txt", "ä\nb\n")
        tab = self.open(path)
        self.assertEqual([self.window.parts[name].text() for name in ("encoding", "ending", "indent")], ["UTF-8", "LF", "Spaces: 4"])
        self.pick(self.window.pick_encoding, ("write", "utf-16-le", b"\xff\xfe"))
        self.pick(self.window.pick_ending, "\r\n")
        self.assertTrue(tab.unsaved)
        self.save()
        self.assertEqual(path.read_bytes(), b"\xff\xfe" + "ä\r\nb\r\n".encode("utf-16-le"))

    def test_read_again_with_another_encoding(self):
        data = "Привет, мир".encode("koi8-r")
        path = self.file("a.txt", data)
        tab = self.open(path)
        self.pick(self.window.pick_encoding, ("read", "koi8-r", b""))
        self.assertEqual((tab.editor.text(), tab.unsaved), ("Привет, мир", False))
        self.type("x")
        self.save()
        self.assertEqual(path.read_bytes(), b"x" + data)

    def test_indentation(self):
        tab = self.open(self.file("a.txt", "a\n"))
        self.pick(self.window.pick_indentation, (True, 8))
        self.key(Qt.Key.Key_Tab)
        self.assertEqual(tab.editor.text(), "\ta\n")
        self.assertEqual(self.open(self.file("b.txt", "a:\n  b:\n    c\n  d:\n    e\n")).editor.unit, 2)

    def test_language(self):
        path = self.file("settings", "a = 1\n")
        tab = self.open(path)
        self.pick(self.window.pick_language, "python")
        driver.wait(lambda: tab.language == "python")
        self.window.close_tab(tab)
        tab = self.open(path)
        driver.wait(lambda: tab.language == "python")
        self.assertGreater(len(self.window.languages), 590)

    def test_the_search_for_a_language_shows_the_best_first(self):
        self.open(self.file("a.txt", "a\n"))
        self.window.pick_language()
        driver.wait(self.window.picker.isVisible)
        picker = self.window.picker
        for typed, first in (("py", "Python"), ("bash", "Bash"), ("json", "JSON"), ("c", "C"), ("yaml", "YAML"), ("kdl", "KDL")):
            picker.field.setText(typed)
            self.assertEqual(picker.list.currentItem().text(), first)
        picker.close_with()

    def test_go_to_line(self):
        tab = self.open(self.file("a.txt", "1\n2\n3\n"))
        self.window.act("go_to_line")
        self.window.picker.field.setText("2:1")
        self.window.picker.close_with("2:1")
        self.assertEqual(tab.editor.textCursor().blockNumber(), 1)

    def test_colors_arrive_and_follow(self):
        tab = self.open(self.file("a.py", "import os\n" * 200))
        self.assertTrue(all(tab.editor.doc_colors[:20]))
        tab.editor.go_to(5)
        self.type("def f(): pass  # note")
        self.key(Qt.Key.Key_Return)
        driver.quiet(self.window)
        self.assertEqual(len(tab.editor.doc_colors), 202)
        kinds = [tab.editor.doc_colors[4]]
        self.assertNotEqual(kinds[0], tab.editor.doc_colors[0])


class LookTests(WindowCase):
    def tearDown(self):
        super().tearDown()
        set_palette(DARK)

    def test_the_palette_can_change_while_it_is_open(self):
        set_palette(DARK)
        tab = self.open(self.file("a.md", "# Title\n\ntext\n"))
        self.window._set_mode(tab, "both")
        driver.wait(lambda: getattr(tab, "previewed", None))
        for roles in (LIGHT, DARK):
            set_palette(roles)
            driver.wait(lambda: self.window.theme.roles["surface"] == roles["surface"])
            driver.wait(lambda: tab.previewed[2] == roles["surface"])
            driver.pause(0.05)
            image, ratio = self.window.grab().toImage(), 1
            for widget in (tab.editor.viewport(), tab.preview.viewport(), tab.editor.numbers):
                place = widget.mapTo(self.window, QPoint(widget.width() - 4, widget.height() - 4)) * ratio
                self.assertEqual(image.pixelColor(place), QColor(roles["surface"]), type(widget))
            self.assertTrue(QFontInfo(tab.editor.font()).fixedPitch())
            self.assertEqual(tab.editor.font().pointSizeF(), 11)

    def test_the_roundest_corners_that_noctalia_allows(self):
        """Qt draws square corners when a radius is more than half of the height."""
        shell = HOME / "config/noctalia/noctalia-config.toml"
        shell.parent.mkdir(parents=True, exist_ok=True)
        self.addCleanup(shell.unlink)
        for scale in (2.0, 1.0):
            shell.write_text(f"[shell]\ncorner_radius_scale = {scale}\n")
            with self.subTest(scale):
                tab = self.open(self.file("a.txt", "text\n"))
                self.window.apply_theme()
                driver.wait(lambda: self.window.theme.style["radius_scale"] == scale)
                self.window.apply_theme()
                self.window.tell("text")
                driver.pause(0.05)
                window = self.window
                for card in (window.tab_card, window.tool_card, window.text_card, window.toast):
                    self.assert_round(card, "card")
                for look in ("", "icon", "outline", "primary", "status", "close"):
                    button = QPushButton("x", window)
                    button.setProperty("look", look)
                    button.setCheckable(True)
                    button.setChecked(True)     # filled, like under the pointer
                    button.show()
                    driver.pause(0.02)
                    self.assert_round(button, look)
                    button.deleteLater()
                menu = window._menu()
                entry = menu.addAction("Some entry")
                menu.ensurePolished()
                small = menu.font()
                small.setPointSize(8)       # a row is as high as its font
                menu.setFont(small)
                menu.resize(menu.sizeHint())
                menu.setActiveAction(entry)
                self.assert_round(menu, "menu")
                self.assert_round(menu, "menu row", menu.actionGeometry(entry))
                menu.deleteLater()
                self.assertTrue(tab.usable)
                driver.close(self.window)
                self.window = None

    def assert_round(self, widget, name, area=None):
        image = QImage(widget.size(), QImage.Format.Format_ARGB32)
        image.fill(QColor("#ff00ff"))
        widget.render(image, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
        area = area or widget.rect()
        outside = image.pixelColor(0, 0) if area == widget.rect() else image.pixelColor(area.left() - 2, area.center().y())
        self.assertEqual(outside == QColor("#ff00ff") or area != widget.rect(), True, f"{name}: a corner is painted")
        self.assertEqual(image.pixelColor(area.topLeft() + QPoint(1, 1)), outside, f"{name}: square corner")
        self.assertNotEqual(image.pixelColor(area.center().x(), area.top() + 1), outside, f"{name}: nothing is painted")

    def test_small_screens(self):
        self.assertEqual(window_module.start_size([QSize(2560, 1400), QSize(1280, 688)]), QSize(1080, 584))
        self.assertEqual(window_module.start_size([QSize(2560, 1400)]), QSize(1080, 760))

    def test_zoom_and_wrap_are_remembered(self):
        tab = self.open(self.file("a.txt", "a " * 500))
        self.window.act("zoom_in")
        self.window.act("wrap")
        self.assertEqual(tab.editor.font().pointSizeF(), 12)
        settings = window_module.Settings()
        self.assertEqual((settings.values["size"], settings.values["wrap"]), (12, False))

    def test_all_texts_exist(self):
        """Every text that the code asks for is in the translation, and none is there for nothing."""
        import json
        import re
        texts = json.loads((sandbox.APP / "translations/en.json").read_text())
        code = "".join(path.read_text() for path in sandbox.APP.glob("*.py"))
        asked = set(re.findall(r"""\bt\(\s*f?["']([a-z_.]+)["']""", code))
        asked = {name for name in asked if not name.endswith(".")}
        self.assertEqual(asked - set(texts), set())
        loose = {name for name in texts if f'"{name}"' not in code}
        families = ("action.", "ending.", "status.", "preview.")
        self.assertEqual({name for name in loose if not name.startswith(families)}, set())


class EditTests(WindowCase):
    def test_keys(self):
        tab = self.open(self.file("a.txt", "if x:\n    a\n\nb\n"))
        editor = tab.editor
        editor.go_to(2)
        editor.moveCursor(QTextCursor.MoveOperation.EndOfBlock)
        self.key(Qt.Key.Key_Return)
        self.type("c")
        self.assertEqual(editor.text(), "if x:\n    a\n    c\n\nb\n")
        editor.selectAll()
        self.key(Qt.Key.Key_Tab)
        self.assertEqual(editor.text(), "    if x:\n        a\n        c\n\n    b\n")
        self.key(Qt.Key.Key_Backtab)
        self.key(Qt.Key.Key_Backtab)
        self.assertEqual(editor.text(), "if x:\na\nc\n\nb\n")
        for _ in range(3):
            self.key(Qt.Key.Key_Z, CTRL)
        self.assertEqual(editor.text(), "if x:\n    a\n    c\n\nb\n")

    def test_brackets(self):
        editor = self.open(self.file("a.txt", "a(b[😀]c)d\n")).editor
        self.assertEqual(editor.bracket_pair(1), (1, 8))
        self.assertEqual(editor.bracket_pair(9), (8, 1))
        self.assertIsNone(editor.bracket_pair(0))

    def test_paste_keeps_the_text(self):
        path = self.file("a.txt", "x\r\n")
        tab = self.open(path)
        data = QMimeData()
        data.setText("a\u00a0b\r\nc\n")
        data.setHtml("<b>no</b>")
        tab.editor.insertFromMimeData(data)
        self.save()
        self.assertEqual(path.read_bytes(), "a\u00a0b\r\nc\r\nx\r\n".encode())


if __name__ == "__main__":
    sandbox.run()
