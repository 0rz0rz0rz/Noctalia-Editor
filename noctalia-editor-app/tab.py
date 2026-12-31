"""One open file: its text, how it is stored, and what is known about the file on the disk."""

import os
import uuid

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QSplitter, QStackedWidget, QVBoxLayout, QWidget

import save
import textfile
from controls import Banner, Message
from editor import MOST_COLORS, Editor
from previewpane import PreviewPane
from strings import readable, t

PREVIEWS = {"markdown": "markdown"}     # language: kind in preview.py


def stamp(path):
    """Changes whenever the file does; cheaper than reading it."""
    try:
        info = os.stat(path)
        return info.st_mtime_ns, info.st_size, info.st_ino
    except OSError:
        return None


class Tab(QWidget):
    numbers = 0

    def __init__(self, path="", untitled=0):
        super().__init__()
        Tab.numbers += 1
        self.number, self.path, self.untitled = Tab.numbers, path, untitled
        self.content, self.format, self.saved_format = None, textfile.Format(), textfile.Format()
        self.revision, self.stamp = save.MISSING, None
        self.chosen_language, self.language, self.language_name, self.colorless = None, "", "", False
        self.error, self.opening, self.saving = None, False, False
        self.on_disk = None             # another revision than ours that the user has not decided about
        self.gone = False               # the file was there and is not any more
        self.ways = {}                  # how the user allowed to save: in_place, force, root
        self.keep_name = uuid.uuid4().hex
        self.kept = None                # the edit whose text is in the recovery folder, or on its way there; False: not known
        self.keep_job = None            # what writes it
        self.mode = "text"

        self.editor = Editor()
        self.preview = None
        self.message = Message(self)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(1)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(self.editor)
        self.banner = Banner()
        self.stack = QStackedWidget()
        holder = QWidget()
        box = QVBoxLayout(holder)
        box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.addWidget(self.message)
        self.message.setFixedWidth(460)
        self.stack.addWidget(self.splitter)
        self.stack.addWidget(holder)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        box.addWidget(self.banner)
        box.addWidget(self.stack, 1)

    # -- state ---------------------------------------------------------------------------------------------------------
    @property
    def name(self):
        return readable(os.path.basename(self.path)) if self.path else t("untitled", number=self.untitled)

    @property
    def usable(self):
        """Is there a text that can be edited?"""
        return not (self.error or self.opening or self.editor.loading or self.editor.locked)

    @property
    def unsaved(self):
        if not self.usable:
            return False
        if self.editor.document().isModified() or self.format != self.saved_format or self.gone:
            return bool(self.path) or not self.editor.document().isEmpty()
        return False

    @property
    def empty(self):
        """A new tab that nobody has used."""
        return not self.path and self.usable and self.editor.document().isEmpty()

    @property
    def preview_kind(self):
        return PREVIEWS.get(self.language) if not self.error else None

    @property
    def colored(self):
        return not self.colorless and not self.error and self.editor.document().characterCount() <= MOST_COLORS

    # -- content -------------------------------------------------------------------------------------------------------
    def show_content(self, content):
        self.error, self.opening = None, False
        self.content, self.format, self.saved_format, self.revision = content, content.format, content.format, content.revision
        self.editor.lock(bool(content.locked))
        self.find_indentation(content.text)
        self.editor.set_text(content.text)
        self.stack.setCurrentIndex(0)
        if content.locked:
            self.banner.tell("lock", t(content.locked, encoding=encoding_name(content.format)))

    def find_indentation(self, text):
        kind, width = textfile.indentation(text) or ("space", 4)
        if self.path and os.path.basename(self.path) in ("Makefile", "makefile", "GNUmakefile"):
            kind = "tab"
        self.editor.set_indentation(kind == "tab", width)

    def show_error(self, error, values):
        self.error, self.opening = error, False
        self.message.show_message("file-off", t("error.title"), t(error.key, **values))
        self.stack.setCurrentIndex(1)

    def data(self, text):
        return textfile.encode(text, self.format, self.content)

    def saved(self, text, data, form, revision):
        """The file has this text now."""
        endings = self.content.endings if self.content else []
        if form.ending == textfile.MIXED:
            endings = textfile.split_endings(data[len(form.bom):].decode(form.encoding))[2]
            if not endings:  # the last odd line end was edited away
                form = textfile.Format(form.encoding, form.bom, textfile.split_endings(data[len(form.bom):].decode(form.encoding))[1])
                self.format = form
        self.content = textfile.Content(text, form, revision, endings, len(data))
        self.saved_format, self.revision, self.stamp = form, revision, stamp(self.path)
        self.gone, self.on_disk = False, None

    # -- preview -------------------------------------------------------------------------------------------------------
    def set_mode(self, mode):
        """"text", "both" or "preview" """
        self.mode = mode
        if mode != "text" and self.preview is None:
            self.preview = PreviewPane()
            self.splitter.addWidget(self.preview)
            self.splitter.setSizes([1000, 1000])
        self.editor.setVisible(mode != "preview")
        if self.preview:
            self.preview.setVisible(mode != "text")


ENCODINGS = (("UTF-8", "utf-8", b""), ("UTF-8 with BOM", "utf-8", b"\xef\xbb\xbf"), ("UTF-16 LE", "utf-16-le", b"\xff\xfe"), ("UTF-16 BE", "utf-16-be", b"\xfe\xff"),
             ("Western (Windows-1252)", "cp1252", b""), ("Western (ISO 8859-1)", "iso8859-1", b""), ("Western (ISO 8859-15)", "iso8859-15", b""),
             ("Central European (Windows-1250)", "cp1250", b""), ("Central European (ISO 8859-2)", "iso8859-2", b""), ("Cyrillic (Windows-1251)", "cp1251", b""),
             ("Cyrillic (KOI8-R)", "koi8-r", b""), ("Greek (Windows-1253)", "cp1253", b""), ("Turkish (Windows-1254)", "cp1254", b""),
             ("Hebrew (Windows-1255)", "cp1255", b""), ("Arabic (Windows-1256)", "cp1256", b""), ("Baltic (Windows-1257)", "cp1257", b""),
             ("Vietnamese (Windows-1258)", "cp1258", b""), ("Japanese (Shift JIS)", "cp932", b""), ("Japanese (EUC-JP)", "euc_jp", b""),
             ("Korean (EUC-KR)", "cp949", b""), ("Chinese (GB 18030)", "gb18030", b""), ("Chinese (Big5)", "big5", b""), ("DOS (CP 437)", "cp437", b""), ("DOS (CP 850)", "cp850", b""),
             ("ASCII", "ascii", b""))


def encoding_name(form):
    for name, encoding, bom in ENCODINGS:
        if (encoding, bom) == (form.encoding, form.bom):
            return name
    return form.encoding.upper() + (" with BOM" if form.bom else "")
