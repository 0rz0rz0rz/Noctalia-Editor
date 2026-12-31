"""The preview in the window: pictures, links, scrolling, and nothing from the internet."""

import http.server
import threading
import time
import unittest
from unittest import mock

import sandbox
from windows import WindowCase

import driver
import previewpane

from PySide6.QtGui import QColor, QDesktopServices, QImage


def blocks(document):
    block = document.begin()
    while block.isValid():
        yield block
        block = block.next()


class PreviewTests(WindowCase):
    def page(self, text, name="a.md", mode="both"):
        tab = self.open(self.file(name, text))
        driver.wait(lambda: tab.preview_kind)
        self.window.resize(1000, 700)
        self.window._set_mode(tab, mode)
        if mode != "text":
            self.shown(tab)
        return tab

    def shown(self, tab):
        driver.wait(lambda: getattr(tab, "previewed", (None,))[0] == tab.editor.document().revision() and not self.window.preview_timer.isActive())
        driver.pause(0.05)

    def picture(self, name, width=40, height=20):
        image = QImage(width, height, QImage.Format.Format_RGB32)
        image.fill(QColor("#ff0000"))
        (self.dir / name).parent.mkdir(exist_ok=True)
        image.save(str(self.dir / name))

    def test_nothing_comes_from_the_internet(self):
        asked = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                asked.append(self.path)
                self.send_response(404)
                self.end_headers()

            def log_message(self, *_):
                pass
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        web = f"http://127.0.0.1:{server.server_port}"
        bare = web.removeprefix("http:")
        tab = self.page(f"""# Title

![one]({web}/1.png) ![two]({bare}/2.png) [![three]({web}/3.png)]({web}/3)

<img src="{web}/4.png"><img src="{bare}/5.png" srcset="{web}/6.png 2x"><img src='&#104;ttp://127.0.0.1:{server.server_port}/7.png'>
<p style="background-image: url({web}/8.png)" background="{web}/9.png">text</p>
<table background="{web}/10.png"><tr><td background="{web}/11.png">cell</td></tr></table>
<style>body {{ background: url({web}/12.png) }} @import "{web}/13.css";</style><link rel="stylesheet" href="{web}/14.css">
<script src="{web}/15.js"></script><iframe src="{web}/16"></iframe><object data="{web}/17"></object><video src="{web}/18" poster="{web}/19"></video>
<picture><source srcset="{web}/20.png"><img src="{web}/21.png"></picture><body background="{web}/22.png">
<svg><image href="{web}/23.png"/></svg>

![svg](outside.svg)
""")
        self.file("outside.svg", f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:x="http://www.w3.org/1999/xlink" width="20" height="20"><image x:href="{web}/24.png" width="20" height="20"/><style>@import "{web}/25.css";</style></svg>')
        tab.editor.insertPlainText("x")
        self.shown(tab)
        self.window.grab()
        driver.pause(0.5)
        self.assertEqual(asked, [])
        self.assertIn("cell", tab.preview.toPlainText())
        with self.assertRaises(Exception):      # the server does answer, so the test would notice
            import urllib.request
            urllib.request.urlopen(web + "/check", timeout=5)
        self.assertEqual(asked, ["/check"])

    def test_local_pictures(self):
        self.picture("pictures/a b.png")
        tab = self.page('# Title\n\n![x](pictures/a%20b.png) <img src="pictures/a b.png" width="200"> ![gone](no.png)\n')
        image = tab.preview.grab().toImage()
        red = sum(image.pixelColor(x, y) == QColor("#ff0000") for x in range(0, image.width(), 4) for y in range(0, image.height(), 4))
        self.assertAlmostEqual(red, (40 * 20 + 200 * 100) / 16, delta=120)

    def test_large_pictures_side_by_side(self):
        """In a table they share the width of the page, also after the window changed its size."""
        self.picture("a.png", 1600, 400)
        self.picture("b.png", 800, 400)
        tab = self.page("| A | B |\n| --- | --- |\n| ![a](a.png) | ![b](b.png) |\n\n![a](a.png)\n")
        for width in (1100, 700, 1000):
            self.window.resize(width, 700)
            driver.pause(0.05)
            document = tab.preview.document()
            self.assertLessEqual(document.size().width(), tab.preview.viewport().width() + 1)
            widths = [fragment.charFormat().toImageFormat().width() for block in blocks(document)
                      for fragment in previewpane._fragments(block) if fragment.charFormat().isImageFormat()]
            self.assertAlmostEqual(widths[0], 2 * widths[1], delta=2)
            self.assertGreater(widths[0] + widths[1], tab.preview.viewport().width() * 0.7)
            self.assertGreater(widths[2], widths[0])

    def test_links(self):
        self.file("b.md", "# B\n\n" + "text\n\n" * 80 + "## Far down\n\ntext\n")
        self.file("run.sh", "#!/bin/sh\necho no\n")
        tab = self.page("# A\n\n[x](#the-end)\n\n" + "text\n\n" * 80 + "## The end\n")
        with mock.patch.object(QDesktopServices, "openUrl") as opened:
            tab.preview.link.emit("#the-end")
            self.assertGreater(tab.preview.verticalScrollBar().value(), 500)
            tab.preview.link.emit("https://example.com/a")
            self.assertEqual(opened.call_args.args[0].toString(), "https://example.com/a")
            opened.reset_mock()
            for address in ("javascript:alert(1)", "file:///etc/passwd", "no.txt", "run://x", "smb://x/y"):
                tab.preview.link.emit(address)
            opened.assert_not_called()
            self.assertEqual(self.window.tab, tab)
            tab.preview.link.emit("run.sh")     # shown as a text, never started
            opened.assert_not_called()
            self.assertEqual(self.window.tab.name, "run.sh")
            self.window.select(tab)
            tab.preview.link.emit("b.md#far-down")
        self.assertEqual(self.window.tab.name, "b.md")

    def test_both_sides_scroll_together(self):
        tab = self.page("# A\n\n" + "".join(f"## Part {number}\n\ntext {number}\n\n" + "- a\n" * 5 + "\n" for number in range(60)))
        text, page = tab.editor.verticalScrollBar(), tab.preview.verticalScrollBar()
        for line in (100, 300, 50):
            text.setValue(line)
            self.assertAlmostEqual(tab.preview.top_line(), line, delta=4)
        page.setValue(page.maximum() // 2)
        self.assertAlmostEqual(tab.editor.firstVisibleBlock().blockNumber(), tab.preview.top_line(), delta=3)
        text.setValue(text.maximum())
        self.assertEqual(page.value(), page.maximum())
        text.setValue(0)
        self.assertEqual(page.value(), 0)

    def test_it_follows_the_text(self):
        tab = self.page("# A\n")
        self.type("new ")
        self.shown(tab)
        self.assertIn("new # A", tab.preview.toPlainText())

    def test_the_button_switches(self):
        tab = self.page("# A\n", mode="text")
        seen = []
        for _ in range(3):
            self.window.act("preview")
            seen.append((tab.mode, tab.editor.isVisible(), tab.preview.isVisible()))
        self.assertEqual(seen, [("both", True, True), ("preview", False, True), ("text", True, False)])
        self.open(self.file("a.txt", "a\n"))
        self.assertFalse(self.window.buttons["preview"].isEnabled())

    def test_a_long_text_does_not_block_typing(self):
        tab = self.page("# A\n\n" + "Some *text* with `code` and [a link](b.md).\n\n" * 3000)
        worst = 0
        for _ in range(20):
            start = time.monotonic()
            self.type("x")
            worst = max(worst, time.monotonic() - start)
        self.assertLess(worst, 0.1)


if __name__ == "__main__":
    sandbox.run()
