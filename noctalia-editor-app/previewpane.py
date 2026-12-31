"""Shows the HTML that preview.py makes. Nothing is loaded from the internet, and only pictures are loaded at all."""

import bisect
import os
import re
from urllib.parse import unquote, urlsplit

from PySide6.QtCore import QMimeData, QSize, QUrl, Signal
from PySide6.QtGui import QColor, QImage, QImageReader, QPalette, QTextCursor, QTextDocument
from PySide6.QtWidgets import QTextBrowser

from style import translucent

LARGEST = 60_000_000        # pixels of a picture
MARGIN = 24


class PreviewPane(QTextBrowser):
    link = Signal(str)
    scrolled = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QTextBrowser.Shape.NoFrame)
        self.setOpenLinks(False)
        self.setOpenExternalLinks(False)
        self.document().setDocumentMargin(MARGIN)
        self.folder, self.pictures, self.asked = "", {}, []
        self.anchors, self.places = [], None      # [(source line, position)], and their heights
        self.following = False
        self.anchorClicked.connect(lambda url: self.link.emit(url.toString()))
        self.verticalScrollBar().valueChanged.connect(self._moved)

    def set_look(self, roles, font, radius):
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Link, QColor(roles["primary"]))
        self.setPalette(palette)
        self.document().setDefaultFont(font)
        self.document().setDefaultStyleSheet(f"""
            a {{ color: {roles['primary']}; text-decoration: none; }}
            code {{ font-family: monospace; background-color: {roles['surface_container_high']}; }}
            pre {{ font-family: monospace; margin: 0; }}
            table.code {{ background-color: {roles['surface_container']}; margin-top: 6px; margin-bottom: 10px; }}
            table.grid {{ border-color: {roles['outline_variant']}; border-collapse: collapse; margin-top: 6px; margin-bottom: 10px; }}
            table.quote {{ margin-top: 6px; margin-bottom: 6px; }}
            td.bar {{ background-color: {roles['primary']}; }}
            td.quoted {{ padding-left: 12px; color: {roles['on_surface_variant']}; }}
            th {{ background-color: {roles['surface_container_high']}; }}
            h1 {{ font-size: 26px; margin-top: 18px; margin-bottom: 8px; }}
            h2 {{ font-size: 21px; margin-top: 18px; margin-bottom: 6px; }}
            h3 {{ font-size: 17px; margin-top: 14px; margin-bottom: 4px; }}
            h4, h5, h6 {{ font-size: 14px; margin-top: 12px; margin-bottom: 4px; }}
            p, li {{ margin-top: 4px; margin-bottom: 6px; }}
            .missing {{ color: {roles['on_surface_variant']}; background-color: {translucent(roles['on_surface'], 0.08)}; }}
            """)

    def show_page(self, html, folder):
        bar = self.verticalScrollBar()
        before = bar.value()
        if folder != self.folder:
            self.pictures = {}
        self.folder, self.following = folder, True
        self.setHtml(html)
        self._fit_pictures()
        self.anchors, self.places = self._find_anchors(), None
        bar.setValue(before)
        self.following = False

    # -- pictures ------------------------------------------------------------------------------------------------------
    def loadResource(self, kind, name):
        """Qt asks here for everything a page wants. Only pictures from this computer are answered."""
        if kind != QTextDocument.ResourceType.ImageResource.value and kind != QTextDocument.ResourceType.ImageResource:
            return None
        path = self.local(name.toString() if isinstance(name, QUrl) else str(name))
        self.asked.append(path)
        if path is None:
            return QImage()
        if path not in self.pictures:
            self.pictures[path] = self._picture(path)
        return self.pictures[path]

    def local(self, address):
        """The full path of an address in the page, or None when it is not a file beside the text."""
        try:
            parts = urlsplit(address)
        except ValueError:
            return None
        if parts.scheme or parts.netloc or not parts.path or not self.folder:
            return None
        return os.path.normpath(os.path.join(self.folder, unquote(parts.path)))

    def _picture(self, path):
        if not os.path.isfile(path):  # not a pipe or a device, which would never end
            return QImage()
        reader = QImageReader(path)
        reader.setAutoTransform(True)
        size, ratio = reader.size(), self.devicePixelRatioF()
        if size.isValid():
            if size.width() * size.height() > LARGEST:
                return QImage()
            if bytes(reader.format().data()) in (b"svg", b"svgz"):  # sharp on every screen
                reader.setScaledSize(QSize(round(size.width() * ratio), round(size.height() * ratio)))
        image = reader.read()
        if not image.isNull() and bytes(reader.format().data()) in (b"svg", b"svgz"):
            image.setDevicePixelRatio(ratio)
        return image

    def _fit_pictures(self):
        """No picture is wider than the page."""
        room = max(80, self.viewport().width() - 2 * MARGIN - 4)
        block, changes = self.document().begin(), []
        while block.isValid():
            for fragment in _fragments(block):
                form = fragment.charFormat()
                if form.isImageFormat():
                    image = form.toImageFormat()
                    wanted = image.property(0x100000 + 1) or image.width() or self._natural_width(image.name())
                    if wanted and (min(wanted, room) != image.width() or image.height()):
                        image.setProperty(0x100000 + 1, wanted)
                        ratio = image.height() / image.width() if image.height() and image.width() else 0
                        image.setWidth(min(wanted, room))
                        image.clearProperty(image.Property.ImageHeight.value) if not ratio else image.setHeight(min(wanted, room) * ratio)
                        changes.append((fragment.position(), fragment.length(), image))
            block = block.next()
        for position, length, image in changes:
            cursor = QTextCursor(self.document())
            cursor.setPosition(position)
            cursor.setPosition(position + length, QTextCursor.MoveMode.KeepAnchor)
            cursor.setCharFormat(image)

    def _natural_width(self, name):
        image = self.pictures.get(self.local(name))
        return image.width() / image.devicePixelRatio() if image is not None and not image.isNull() else 0

    # -- following the text --------------------------------------------------------------------------------------------
    def _find_anchors(self):
        found, block = [], self.document().begin()
        while block.isValid():
            for fragment in _fragments(block):
                for name in fragment.charFormat().anchorNames():
                    match = re.fullmatch(r"line-(\d+)", name)
                    if match and (not found or int(match.group(1)) > found[-1][0]):
                        found.append((int(match.group(1)), block.position()))
            block = block.next()
        return found

    def _heights(self):
        if self.places is None:
            layout, document = self.document().documentLayout(), self.document()
            self.places = [layout.blockBoundingRect(document.findBlock(position)).top() for _, position in self.anchors]
        return self.places

    def follow(self, line, at_end=False):
        """Scroll so that what belongs to source `line` (may be a fraction) is at the top."""
        if self.following or not self.anchors:
            return
        bar, heights, lines = self.verticalScrollBar(), self._heights(), [line for line, _ in self.anchors]
        at = bisect.bisect_right(lines, line) - 1
        if at_end:
            height = bar.maximum()
        elif at < 0 or line <= 0:
            height = 0
        else:
            end_line, end = (lines[at + 1], heights[at + 1]) if at + 1 < len(lines) else (lines[at] + 20, self.document().size().height())
            height = heights[at] + (end - heights[at]) * min(1, (line - lines[at]) / max(1, end_line - lines[at])) - 8
        self.following = True
        bar.setValue(round(height))
        self.following = False

    def top_line(self):
        """The source line at the top, as a fraction, or None."""
        if not self.anchors:
            return None
        heights, height = self._heights(), self.verticalScrollBar().value() + 8
        at = bisect.bisect_right(heights, height) - 1
        if at < 0:
            return 0
        if at + 1 >= len(heights):
            return self.anchors[at][0]
        share = (height - heights[at]) / max(1, heights[at + 1] - heights[at])
        return self.anchors[at][0] + share * (self.anchors[at + 1][0] - self.anchors[at][0])

    def _moved(self):
        if not self.following:
            self.scrolled.emit()

    def go_to(self, name):
        name = unquote(name)
        self.following = False
        self.scrollToAnchor(name)
        if name != name.lower():
            self.scrollToAnchor(name.lower())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            self.following = True
            self._fit_pictures()
            self.places = None
            self.following = False

    def createMimeDataFromSelection(self):
        data = QMimeData()
        data.setText(self.textCursor().selection().toPlainText())
        return data

    def contextMenuEvent(self, event):
        event.ignore()


def _fragments(block):
    iterator = block.begin()
    while not iterator.atEnd():
        fragment = iterator.fragment()
        if fragment.isValid():
            yield fragment
        iterator += 1
