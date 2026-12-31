"""What the tests of the window share: a window off the screen, files to open, and answers to its questions."""

import shutil
import unittest

import sandbox
from sandbox import HOME, STATE

import driver
import main
from strings import t

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton

app = main.create_app()
DARK = {"primary": "#f5e6a3", "on_primary": "#2c2a14", "surface": "#16162c", "on_surface": "#f3edf7", "surface_container": "#20213d", "error": "#fd4663"}
LIGHT = {"primary": "#5a4a00", "on_primary": "#ffffff", "surface": "#fff9ee", "on_surface": "#1e1b13", "surface_container": "#f4eddf", "error": "#ba1a1a"}


def set_palette(roles):
    """What Noctalia's template writes when the colors change."""
    path = HOME / "config/noctalia-editor/noctalia-palette.conf"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"{name}={color}\n" for name, color in roles.items()))


class WindowCase(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(STATE, ignore_errors=True)
        shutil.rmtree(HOME / "data", ignore_errors=True)
        self.dir = sandbox.folder(self.id().split(".")[-1])
        self.window = None

    def tearDown(self):
        if self.window:
            driver.close(self.window)

    def file(self, name, data=b""):
        path = self.dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data.encode() if isinstance(data, str) else data)
        return path

    def open(self, *paths):
        """Start a window with these files, or give them to the one that runs."""
        wanted = main.places([str(path) for path in paths])
        if self.window is None:
            self.window = main.create_window(app)
            self.window.start(wanted)
            self.window.show()
        else:
            self.window.open_all(wanted)
        driver.quiet(self.window)
        return self.window.tab

    def restart(self):
        """End it like a logout does, and start again."""
        window, self.window = self.window, None
        window.ending = True
        window.keep_everything()
        window.disk.wait(20)
        window._stop()
        window.close()
        window.deleteLater()
        return self.open()

    def type(self, text):
        QTest.keyClicks(self.window.tab.editor, text)

    def key(self, key, modifiers=Qt.KeyboardModifier.NoModifier):
        QTest.keyClick(self.window.tab.editor, key, modifiers)

    def save(self):
        self.window.act("save")
        driver.quiet(self.window)

    def asked(self):
        """The title of the question that is open, or None."""
        return self.window.question.title.text() if self.window.question.isVisible() else None

    def answer(self, key):
        question = self.window.question
        self.assertTrue(question.isVisible(), "no question")
        button = next(button for button in question.findChildren(QPushButton) if button.isVisible() and button.text() == t(key))
        button.click()
        driver.quiet(self.window)

    def pick(self, start, wanted):
        """Open a list with `start`, and choose the entry whose value is `wanted`."""
        start()
        picker = self.window.picker
        driver.wait(picker.isVisible)
        for row in range(picker.list.count()):
            if picker.list.item(row).data(Qt.ItemDataRole.UserRole) == wanted:
                picker._pick(picker.list.item(row))
                driver.quiet(self.window)
                return
        self.fail(f"{wanted} is not in the list")

    def wait_banner(self, key):
        driver.wait(lambda: self.window.tab.banner.key == key and self.window.tab.banner.isVisible())
