"""The window: tabs, and everything that connects the text with the disk, the worker processes and the controls."""

import contextlib
import functools
import json
import os
from array import array
from dataclasses import replace

from PySide6.QtCore import QEvent, QFileSystemWatcher, QPoint, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import QApplication, QFileDialog, QFrame, QHBoxLayout, QMenu, QScrollArea, QStackedWidget, QTabBar, QVBoxLayout, QWidget

import recent
import recovery
import save
import style
import syntax
import textfile
import work
from controls import Button, Card, FileRow, Message, Question, Toast, label
from editor import FONT_SIZES
from findbar import FindBar
from jobs import Jobs
from paths import app_data_dir, watch_with_parents
from picker import Picker
from strings import date, file_size, number, readable, t
from tab import ENCODINGS, Tab, encoding_name, stamp
from textfile import MIXED, ReadError

MARGIN = 12
START_SIZE = (1080, 760)
KEEP_AFTER = 800            # ms from an edit until the unsaved text is on the disk
DIRECT = 1 << 20            # bytes; a larger file is read in a thread
AUTO_RELOAD = 5 << 20       # characters; a larger text is only loaded again when the user says so
MOST_FILES = 50             # opened at once
RECENT = 10                 # on the start page
IMAGES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".avif", ".bmp")
SHORTCUTS = {
    "new": ("Ctrl+N", "Ctrl+T"), "open": ("Ctrl+O",), "save": ("Ctrl+S",), "save_as": ("Ctrl+Shift+S",), "save_all": ("Ctrl+Alt+S",), "close_tab": ("Ctrl+W",),
    "reopen": ("Ctrl+Shift+T",), "next_tab": ("Ctrl+Tab", "Ctrl+PgDown"), "previous_tab": ("Ctrl+Shift+Tab", "Ctrl+PgUp"),
    "find": ("Ctrl+F",), "replace": ("Ctrl+H",), "find_next": ("F3",), "find_previous": ("Shift+F3",), "go_to_line": ("Ctrl+G",),
    "wrap": ("Alt+Z",), "zoom_in": ("Ctrl++", "Ctrl+="), "zoom_out": ("Ctrl+-",), "zoom_reset": ("Ctrl+0",), "preview": ("Ctrl+Shift+V",), "quit": ("Ctrl+Q",),
    "redo": ("Ctrl+Shift+Z", "Ctrl+Y"), "undo": ("Ctrl+Z",), "cut": ("Ctrl+X",), "copy": ("Ctrl+C",), "paste": ("Ctrl+V",), "select_all": ("Ctrl+A",),
}
OF_THE_TEXT = {"undo", "redo", "cut", "copy", "paste", "select_all"}  # the text widget knows these keys itself
ENDINGS = {"\n": "lf", "\r\n": "crlf", "\r": "cr", "\u2029": "ps", MIXED: "mixed"}


def hint(name):
    return f"{t('action.' + name)}  ({SHORTCUTS[name][0]})" if name in SHORTCUTS else t("action." + name)


class Settings:
    """state.json: a few switches."""

    DEFAULTS = {"wrap": True, "size": 11, "remember": True}

    def __init__(self):
        self.path = os.path.join(app_data_dir(), "state.json")
        self.values = dict(self.DEFAULTS)
        with contextlib.suppress(OSError, ValueError):
            with open(self.path, encoding="utf-8") as handle:
                stored = json.load(handle)
            for name, value in self.DEFAULTS.items():
                if isinstance(stored, dict) and type(stored.get(name)) is type(value):
                    self.values[name] = stored[name]
        self.values["size"] = min(max(self.values["size"], FONT_SIZES[0]), FONT_SIZES[1])

    def set(self, name, value):
        if self.values[name] != value:
            self.values[name] = value
            with contextlib.suppress(OSError):
                save.write_private(self.path, json.dumps(self.values, indent=1).encode(), sync=False)


def start_size(screens):
    """Smaller where a screen has no room for START_SIZE, a bar included. Wayland doesn't tell beforehand which screen
    the window will open on, so it has to fit on each."""
    return QSize(min([START_SIZE[0]] + [screen.width() * 85 // 100 for screen in screens]),
                 min([START_SIZE[1]] + [screen.height() * 85 // 100 for screen in screens]))


class EditorWindow(QWidget):
    def __init__(self, theme, colorer=None):
        super().__init__()
        self.theme, self.settings = theme, Settings()
        self.disk, self.keeper = Jobs(self), Jobs(self, threads=1)  # the keeper has one thread, so its writes stay in order
        self.store = recovery.Store()
        self.colorer = work.Worker("color", self, colorer)
        self.searcher, self.previewer = work.Worker("search", self), work.Worker("preview", self)
        self.colorer.answered.connect(self._colors_came)
        self.searcher.answered.connect(self._search_came)
        self.previewer.answered.connect(self._preview_came)
        self.coloring = None        # {"id", "tab", "edits", "settle"}: the text the worker is reading now
        self.color_later = {}       # tab: True when only the settled colors are missing
        self.found = None           # {"tab", "edit", "id"}: what the matches belong to
        self.search_then, self.replacing, self.showing = None, None, None
        self.search_from = 0
        self.languages = []
        self.closed_tabs, self.untitled, self.ending = [], 0, False
        self.icon_family = style.load_icon_font()

        self.setWindowTitle(t("app.name"))
        self.setAcceptDrops(True)
        self.setAutoFillBackground(True)
        self.setMinimumSize(480, 320)
        self.resize(start_size([screen.availableSize() for screen in QApplication.screens()]))
        self._build()

        def timer(then, interval):
            made = QTimer(self, singleShot=True, interval=interval)
            made.timeout.connect(then)
            return made
        self.color_timer = timer(self._send_colors, 12)
        self.settle_timer = timer(self._settle, 700)
        self.keep_timer = timer(self.keep, KEEP_AFTER)
        self.search_timer = timer(self._search, 60)
        self.preview_timer = timer(self._send_preview, 120)
        self.toast_timer = timer(self.toast.hide, 3000)
        self.watch_timer = timer(self._look_at_files, 250)
        self.watcher = QFileSystemWatcher(self)
        self.watcher.fileChanged.connect(self.watch_timer.start)
        self.watcher.directoryChanged.connect(self.watch_timer.start)
        for name, keys in SHORTCUTS.items():
            if name not in OF_THE_TEXT:
                for key in keys:
                    QShortcut(QKeySequence(key), self, lambda name=name: self.act(name))
        QShortcut(QKeySequence("Ctrl+Y"), self, lambda: self.act("redo"))
        for place in range(1, 10):
            QShortcut(QKeySequence(f"Alt+{place}"), self, lambda place=place: self.tabs.setCurrentIndex(min(place, self.tabs.count()) - 1))
        self.theme.changed.connect(self.apply_theme)
        self.apply_theme()
        # Only now: without the style sheet, Qt would look for the icon in every font of the system, which takes 50 ms.
        self.message.show_message("file-text", t("empty.title"), t("empty.text"), buttons=True)
        self._refresh()

    # -- building ------------------------------------------------------------------------------------------------------
    def _icon(self, icon, action):
        button = Button(icon, "icon", hint(action), lambda: self.act(action), checkable=action in ("find", "preview"))
        self.buttons[action] = button
        return button

    def _build(self):
        self.buttons = {}
        self.tabs = QTabBar()
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        self.tabs.setMovable(True)
        self.tabs.setElideMode(Qt.TextElideMode.ElideMiddle)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.tabs.setDocumentMode(True)
        self.tabs.currentChanged.connect(self._tab_changed)
        self.tabs.installEventFilter(self)
        self.tab_card, self.tool_card = Card(self), Card(self)
        self.tab_card.box.addWidget(self.tabs, 1)
        self.tab_card.add(self._icon("plus", "new"))
        self.more = Button("dots", "icon", t("action.more"), lambda: self.show_menu(None))
        self.tool_card.add(self._icon("device-floppy", "save"), self._icon("search", "find"), self._icon("columns-2", "preview"), self.more)
        self.top = QWidget()
        row = QHBoxLayout(self.top)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(MARGIN)
        row.addWidget(self.tab_card, 1)
        row.addWidget(self.tool_card)

        self.text_card = Card(self, vertical=True, margin=0, gap=0)
        self.text_card.setProperty("look", "text card")
        self.pages = QStackedWidget()
        self.empty = QScrollArea()          # the recent files need more room than a low window has
        self.empty.setFrameShape(QFrame.Shape.NoFrame)
        self.empty.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.empty.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.empty.setWidgetResizable(True)
        start = QWidget()
        box = QVBoxLayout(start)
        box.setContentsMargins(0, 8, 0, 8)
        box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message = Message(start)
        self.message.setFixedWidth(420)
        self.message.row.addWidget(Button(t("empty.open"), "primary", clicked=lambda: self.act("open")))
        self.message.row.addWidget(Button(t("empty.new"), "outline", clicked=lambda: self.act("new")))
        box.addWidget(self.message)
        self.recent = QWidget()
        self.recent.setFixedWidth(FileRow.WIDTH)     # or the page would no longer be in the middle
        self.recent_rows = QVBoxLayout(self.recent)
        self.recent_rows.setContentsMargins(0, 0, 0, 0)
        self.recent_rows.setSpacing(2)
        self.recent.hide()
        box.addWidget(self.recent)
        self.empty.setWidget(start)
        for widget in (start, self.empty.viewport()):
            widget.setAutoFillBackground(False)
        self.pages.addWidget(self.empty)
        self.text_card.box.addWidget(self.pages, 1)

        self.status = QWidget()
        row = QHBoxLayout(self.status)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(2)
        self.parts = {}
        for name, act in (("position", self.do_go_to_line), ("locked", None), ("encoding", self.pick_encoding), ("ending", self.pick_ending),
                          ("indent", self.pick_indentation), ("language", self.pick_language)):
            button = Button("", "status", t(f"status.{name}.tip") if act else "", act)
            self.parts[name] = button
            row.addWidget(button)
            if name == "position":
                row.addStretch(1)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(MARGIN, MARGIN, MARGIN, 6)
        outer.setSpacing(MARGIN // 2)
        outer.addWidget(self.top)
        outer.addSpacing(MARGIN // 2)
        outer.addWidget(self.text_card, 1)
        outer.addWidget(self.status)
        self.toast, self.picker, self.question = Toast(self), Picker(self), Question(self)
        self.toast.hide()
        self.picker.closed.connect(self._focus_text)
        self.question.closed.connect(self._focus_text)

    @functools.cached_property
    def find_bar(self):
        """Made when it is needed first: a start without it is a good deal shorter."""
        bar = FindBar(self.text_card)
        bar.changed.connect(self._query_changed)
        bar.move.connect(self._move_match)
        bar.replace.connect(self._replace)
        bar.closed.connect(self._close_find)
        self.text_card.box.insertWidget(0, bar)
        return bar

    @property
    def finding(self):
        return "find_bar" in vars(self) and self.find_bar.isVisibleTo(self)

    def apply_theme(self):
        roles = self.theme.roles
        app = QApplication.instance()
        app.setFont(style.app_font(self.theme.style))
        app.setStyleSheet(style.sheet(roles, self.theme.style, self.icon_family))
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor(roles["surface"]))
        self.setPalette(palette)
        edge = style.corner(self.theme.style)
        self.text_card.box.setContentsMargins(edge, edge, edge, edge)
        self.colors = syntax.colors(roles)
        self.formats = syntax.formats(self.colors)
        for tab in self.all_tabs():
            self._dress(tab)
        self._want_preview()
        for row in self.recent.findChildren(FileRow):
            row.fit()

    def _dress(self, tab):
        tab.editor.set_font_size(self.settings.values["size"])      # a style sheet for the app puts the font of the app back
        tab.editor.set_look(self.theme.roles, self.colors, self.formats)
        if tab.preview:
            tab.preview.set_look(self.theme.roles, style.app_font(self.theme.style), self.theme.style.get("radius_scale", 1.0))

    # -- small helpers -------------------------------------------------------------------------------------------------
    def all_tabs(self):
        return [self.pages.widget(place) for place in range(self.pages.count()) if isinstance(self.pages.widget(place), Tab)]

    def ordered_tabs(self):
        return [self.tabs.tabData(place) for place in range(self.tabs.count())]

    @property
    def tab(self):
        return self.tabs.tabData(self.tabs.currentIndex()) if self.tabs.count() else None

    def act(self, name):
        if not self.question.isVisible() and not self.picker.isVisible():
            getattr(self, "do_" + name)()

    def tell(self, text, action="", then=None, seconds=4):
        self.toast.tell(text, action, then)
        self._place_toast()
        self.toast_timer.start(seconds * 1000)

    def _place_toast(self):
        self.toast.move((self.width() - self.toast.width()) // 2, self.height() - self.status.height() - self.toast.height() - 24)

    def _focus_text(self):
        tab = self.tab
        if tab:
            (tab.preview if tab.mode == "preview" and tab.preview else tab.editor).setFocus()

    def _refresh(self):
        """Bring every control in line with the state."""
        tab = self.tab
        for place, one in enumerate(self.ordered_tabs()):
            text = ("● " if one.unsaved else "") + one.name.replace("&", "&&")
            if self.tabs.tabText(place) != text:
                self.tabs.setTabText(place, text)
            tip = readable(one.path)
            if self.tabs.tabToolTip(place) != tip:
                self.tabs.setTabToolTip(place, tip)
        self.setWindowTitle(t("title", name=("● " if tab.unsaved else "") + tab.name) if tab else t("app.name"))
        text = bool(tab) and not tab.error
        self.buttons["save"].setEnabled(text and tab.usable and (tab.unsaved or not tab.path) and not tab.saving)
        self.buttons["find"].setEnabled(text)
        self.buttons["find"].setChecked(self.finding)
        self.buttons["preview"].setEnabled(text and bool(tab.preview_kind or tab.mode != "text"))
        self.buttons["preview"].setChecked(text and tab.mode != "text")
        for name, button in self.parts.items():
            button.setVisible(text and (name != "locked" or tab.editor.locked))
        if text:
            self.parts["locked"].setText(t("status.locked"))
            self.parts["encoding"].setText(encoding_name(tab.format))
            self.parts["ending"].setText(t("ending." + ENDINGS[tab.format.ending]))
            self.parts["indent"].setText(t("status.tabs" if tab.editor.tabs else "status.spaces", width=tab.editor.unit))
            self.parts["language"].setText(tab.language_name or "…")
            self.parts["language"].setToolTip(t("status.language.tip") if tab.colored else t("language.slow" if tab.colorless else "language.off"))
            self._show_position()

    def _show_position(self):
        tab = self.tab
        if tab:
            cursor = tab.editor.textCursor()
            values = {"line": number(cursor.blockNumber() + 1), "column": number(cursor.positionInBlock() + 1)}
            count = cursor.selectionEnd() - cursor.selectionStart()
            self.parts["position"].setText(t("status.selected", count=number(count), **values) if count else t("status.position", **values))

    def _look_for_recent(self):
        """Bring the list on the start page up to date, when that is what the window shows."""
        if not self.tab and not self.ending:
            self.disk.run(lambda: recent.existing(RECENT), self._show_recent)

    def _show_recent(self, paths):
        if isinstance(paths, Exception) or paths == [row.path for row in self.recent.findChildren(FileRow)]:
            return
        while self.recent_rows.count():
            old = self.recent_rows.takeAt(0).widget()
            old.hide()
            old.setParent(None)
            old.deleteLater()
        if paths:
            title = label(t("empty.recent"), look="muted")
            title.setContentsMargins(12, 0, 0, 4)
            self.recent_rows.addWidget(title)
        for path in paths:
            row = FileRow(path, lambda path=path: self.open(path))
            self.recent_rows.addWidget(row)
            row.fit()
        self.recent.setVisible(bool(paths))

    # -- opening -------------------------------------------------------------------------------------------------------
    def start(self, wanted):
        """The files from the command line first; then what was not saved the last time comes back."""
        self.open_all(wanted)
        before = self.tab
        restored = [self._restore(*entry) for entry in self.store.adopt()]
        if any(restored):
            self.tell(t("toast.recovered"), seconds=8)
        if before in self.ordered_tabs():
            self.select(before)
        elif before is not None:            # its unsaved text came back in a tab of its own; `open` finds that one
            path, line, column = wanted[:MOST_FILES][-1]
            self.open(path, line, column)
        self._look_for_recent()
        self.disk.run(save.unfinished, self._report_damaged)
        QTimer.singleShot(5000, lambda: self.disk.run(save.remove_old_backups))

    def open_all(self, wanted):
        """wanted: [[path, line, column]]"""
        for path, line, column in wanted[:MOST_FILES]:
            self.open(path, line, column)
        if len(wanted) > MOST_FILES:
            self.tell(t("toast.many", count=MOST_FILES))

    def open(self, path, line=0, column=1):
        path = os.path.abspath(path)
        real = os.path.realpath(path)
        for tab in self.ordered_tabs():
            if tab.path and os.path.realpath(tab.path) == real:
                self.select(tab)
                if tab.error:
                    self._load(tab, line=line, column=column)
                elif line:
                    tab.editor.go_to(line, column)
                return tab
        used = self.tab if self.tab and self.tab.empty and not self.tab.unsaved else None
        tab = self._add_tab(Tab(path))
        if used:
            self._drop(used)
        tab.chosen_language = recent.language(path)
        self._load(tab, line=line, column=column)
        return tab

    def _add_tab(self, tab):
        editor = tab.editor
        editor.set_wrap(self.settings.values["wrap"])
        editor.edited.connect(lambda: self._edited(tab))
        editor.document().modificationChanged.connect(lambda *_: self._refresh())
        editor.cursorPositionChanged.connect(self._show_position)
        editor.selectionChanged.connect(self._show_position)
        editor.zoom_wanted.connect(lambda way: self.act("zoom_in" if way > 0 else "zoom_out"))
        editor.menu_wanted.connect(self.show_text_menu)
        editor.loaded.connect(lambda: self._loaded(tab))
        editor.verticalScrollBar().valueChanged.connect(lambda *_: self._follow_text(tab))
        self.pages.addWidget(tab)
        self._dress(tab)
        self.tabs.blockSignals(True)    # until the tab has its data
        place = self.tabs.addTab(tab.name)
        self.tabs.setTabData(place, tab)
        close = Button("x", "close", hint("close_tab"), lambda: self.close_tab(tab))
        self.tabs.setTabButton(place, QTabBar.ButtonPosition.RightSide, close)
        self.tabs.setCurrentIndex(place)
        self.tabs.blockSignals(False)
        self._tab_changed()
        return tab

    def _load(self, tab, encoding=None, line=0, column=1):
        """Read the file into the tab. Small ones at once, so that the window opens with the text in it."""
        tab.opening, tab.stamp = True, stamp(tab.path)
        self._watch()

        def show(result):
            if tab not in self.all_tabs():
                return
            tab.opening = False
            if isinstance(result, ReadError) and result.key == "error.missing" and tab.revision == save.MISSING and tab.content is None:
                result = textfile.Content("", textfile.Format(), save.MISSING)  # a new file, named on the command line
                tab.banner.tell("info-circle", t("notice.new"), key="new")
            if isinstance(result, Exception):
                if not isinstance(result, ReadError):
                    result = ReadError("error.read", reason=str(result))
                tab.show_error(result, {name: file_size(value) if name == "size" else value for name, value in result.values.items()})
                self._refresh()
                return
            tab.place = (line, column)
            if tab.banner.key == "":
                tab.banner.hide()
            tab.show_content(result)
            if self.settings.values["remember"] and result.revision != save.MISSING:
                recent.add(tab.path)
            if not result.locked and result.revision != save.MISSING:
                self._tell_rights(tab)
            self._refresh()

        def read():
            return textfile.read(tab.path, encoding)
        if tab.stamp is None or tab.stamp[1] <= DIRECT:
            try:
                show(read())
            except Exception as error:
                show(error)
        else:
            self.disk.run(read, show)

    def _tell_rights(self, tab):
        try:
            save.check(os.path.realpath(tab.path))
        except save.NeedsRoot:
            tab.banner.tell("lock", t("notice.root"), key="rights")
        except save.Protected:
            tab.banner.tell("lock", t("notice.protected"), key="rights")
        except (save.SaveError, OSError):
            pass

    def _loaded(self, tab):
        """The whole text is in the widget."""
        line, column = getattr(tab, "place", (0, 1))
        tab.place = (0, 1)
        if line:
            tab.editor.go_to(line, column)
        self._want_colors(tab)
        self._refresh()
        if tab is self.tab and self.finding:
            self.search_timer.start()

    def _restore(self, name, details, text):
        """A tab with unsaved text from the last time. Returns whether there was anything to bring back."""
        def value(key, kind, default):
            return details[key] if isinstance(details.get(key), kind) else default
        path = value("path", str, "")
        form = textfile.Format()
        with contextlib.suppress(LookupError, ValueError):
            "".encode(value("encoding", str, "utf-8"))
            form = textfile.Format(value("encoding", str, "utf-8"), bytes.fromhex(value("bom", str, "")), value("ending", str, "\n"))
            if form.ending not in ENDINGS:
                form = replace(form, ending="\n")
        base = value("revision", str, save.MISSING)
        content = None
        if path:
            with contextlib.suppress(ReadError):
                content = textfile.read(path)
            if content and content.revision != base:
                try:
                    if textfile.revision_of(textfile.encode(text, form)) == content.revision:
                        self.store.remove(name)  # it was saved, and only the copy stayed behind
                        return False
                except UnicodeError:
                    pass
            same = next((tab for tab in self.ordered_tabs() if tab.path and os.path.realpath(tab.path) == os.path.realpath(path)), None)
            if same:
                self._drop(same)
        elif not text:
            self.store.remove(name)
            return False
        if not path:
            self.untitled += 1
        tab = Tab(path, self.untitled)
        tab.keep_name, tab.chosen_language = name, value("language", str, None)
        self._add_tab(tab)
        fits = content is not None and content.revision == base and not content.locked
        start = content if fits else textfile.Content("", form, base)
        tab.show_content(replace(start, locked=""))
        tab.editor.stop_loading()
        if fits and len(text) < AUTO_RELOAD:
            if tab.editor.text() != content.text:
                tab.editor.set_text(content.text)
                tab.editor.stop_loading()
            tab.editor.replace_text(text)       # so that undo leads back to the file
        else:
            tab.editor.setPlainText(text)
        tab.editor.document().setModified(True)
        tab.find_indentation(text)
        tab.format = form
        tab.stamp = stamp(path) if path else None
        tab.kept = False                    # a copy from before may be there
        self._watch()
        if path and not fits:
            if content is None and not os.path.lexists(path):
                self._set_gone(tab, base != save.MISSING)
            else:
                tab.on_disk = content.revision if content else ""
                self._tell_changed(tab)
        line = details.get("line")
        tab.editor.go_to(line if isinstance(line, int) else 1)
        self._loaded(tab)
        return True

    def _report_damaged(self, damaged):
        """Files whose last save was killed in the middle of writing. The text is in the recovery folder or in the backup."""
        for entry in damaged if isinstance(damaged, list) else []:
            tab = next((tab for tab in self.ordered_tabs() if tab.path and os.path.realpath(tab.path) == entry["path"] and tab.unsaved), None)
            if tab is None:
                try:
                    content = textfile.read(entry["backup"])
                except ReadError:
                    continue
                for old in self.ordered_tabs():
                    if old.path and os.path.realpath(old.path) == entry["path"]:
                        self._drop(old)
                tab = self._add_tab(Tab(entry["path"]))
                tab.show_content(content)
                tab.editor.document().setModified(True)
            tab.revision, tab.on_disk, tab.stamp = entry["now"] or save.MISSING, None, stamp(tab.path)
            tab.ways["in_place"] = True
            tab.banner.tell("alert-triangle", t("notice.damaged"), key="damaged")
            self._refresh()

    def do_new(self):
        self.untitled += 1
        tab = self._add_tab(Tab(untitled=self.untitled))
        tab.show_content(textfile.Content("", textfile.Format(), save.MISSING))
        self._refresh()
        self._focus_text()

    def do_open(self):
        folder = os.path.dirname(self.tab.path) if self.tab and self.tab.path else os.path.expanduser("~")
        paths, _ = QFileDialog.getOpenFileNames(self, t("open.file"), folder)
        self.open_all([[path, 0, 1] for path in paths])
        self._focus_text()

    # -- tabs ----------------------------------------------------------------------------------------------------------
    def select(self, tab):
        self.tabs.setCurrentIndex(self.ordered_tabs().index(tab))
        self._focus_text()

    def _tab_changed(self, *_):
        tab = self.tab
        self.pages.setCurrentWidget(tab or self.empty)
        if tab is None:
            self._close_find()
            self._look_for_recent()
        elif self.finding:
            self._query_changed()
        self._refresh()
        if tab:
            self._focus_text()
            if tab in self.color_later:
                self.color_timer.start()
            self._want_preview()
            self.watch_timer.start()

    def do_next_tab(self):
        if self.tabs.count():
            self.tabs.setCurrentIndex((self.tabs.currentIndex() + 1) % self.tabs.count())

    def do_previous_tab(self):
        if self.tabs.count():
            self.tabs.setCurrentIndex((self.tabs.currentIndex() - 1) % self.tabs.count())

    def do_close_tab(self):
        if self.tab:
            self.close_tab(self.tab)
        else:
            self.close()

    def close_tab(self, tab):
        if tab.saving or self.question.isVisible():
            return
        if tab.unsaved:
            self.select(tab)
            self._ask_to_save([tab], lambda: self._forget(tab))
        else:
            self._forget(tab)

    def _forget(self, tab):
        """Close it, for good: nothing of it is unsaved, or the user does not want it."""
        if tab.path and not tab.error:
            self.closed_tabs = [*self.closed_tabs, (tab.path, tab.editor.textCursor().blockNumber() + 1)][-20:]
        self._keep_job(lambda name=tab.keep_name: self.store.remove(name))
        self._drop(tab)

    def _drop(self, tab):
        place = self.ordered_tabs().index(tab)
        tab.editor.stop_loading()
        self.color_later.pop(tab, None)
        if self.coloring and self.coloring["tab"] is tab:
            self.coloring["tab"] = None
        if self.found and self.found["tab"] is tab:
            self.found = None
        self.colorer.send("close", doc=tab.number)
        self.tabs.removeTab(place)
        self.pages.removeWidget(tab)
        tab.deleteLater()
        self._tab_changed()
        self._watch()

    def do_reopen(self):
        while self.closed_tabs:
            path, line = self.closed_tabs.pop()
            if os.path.exists(path):
                self.open(path, line)
                return

    def _ask_to_save(self, tabs, then):
        """Cancel, throw away or save; `then` runs unless the user cancels."""
        def store():
            rest = [tab for tab in tabs if tab.unsaved]
            if rest:
                self.save_tab(rest[0], then=lambda: store())
            else:
                then()
        text = t("unsaved.one", name=tabs[0].name) if len(tabs) == 1 else \
            t("unsaved.many", count=len(tabs), names=", ".join(tab.name for tab in tabs[:6]) + (" …" if len(tabs) > 6 else ""))
        self.question.ask(t("unsaved.title"), text, [(t("cancel"), "outline", None), (t("unsaved.discard"), "destructive", then),
                                                     (t("unsaved.save" if len(tabs) == 1 else "unsaved.save_all"), "primary", store)])

    # -- edits ---------------------------------------------------------------------------------------------------------
    def _edited(self, tab):
        if tab.editor.loading or tab.opening:
            return
        self._want_colors(tab)
        if not self.keep_timer.isActive():
            # A huge text takes a moment to copy, so it is copied less often.
            self.keep_timer.start(KEEP_AFTER + min(10_000, tab.editor.document().characterCount() // 4000))
        if tab is self.tab:
            if self.finding:
                self.search_timer.start(60 if tab.editor.document().characterCount() < DIRECT else 500)
            self._want_preview()

    def _keep_job(self, work, then=None):
        return self.keeper.run(work, then)

    def _details(self, tab):
        form = tab.format
        return {"path": tab.path, "encoding": form.encoding, "bom": form.bom.hex(), "ending": form.ending, "revision": tab.revision,
                "language": tab.chosen_language, "line": tab.editor.textCursor().blockNumber() + 1, "order": self.ordered_tabs().index(tab)}

    def keep(self):
        """Put the unsaved text of every tab on the disk, and remove copies that are not needed any more."""
        for tab in self.all_tabs():
            self._keep(tab)

    def _keep(self, tab):
        """Returns the job that writes the text as it is now, perhaps an earlier one, or None when nothing is unsaved."""
        if tab.unsaved:
            edit = (tab.editor.document().revision(), tab.format, tab.path)
            if tab.kept != edit:
                tab.kept = edit
                details, text, name = self._details(tab), tab.editor.text(), tab.keep_name

                def told(result):
                    if isinstance(result, Exception):
                        tab.kept = False    # an earlier copy may be there
                        self.tell(t("toast.not_kept", reason=getattr(result, "strerror", None) or str(result)), seconds=10)
                tab.keep_job = self._keep_job(lambda: self.store.write(name, details, text), told)
            return tab.keep_job
        elif tab.kept is not None and tab.usable:
            tab.kept = None
            self._keep_job(lambda name=tab.keep_name: self.store.remove(name))
        return None

    def keep_everything(self):
        """Before the app is ended from outside. Waits until the texts are on the disk."""
        self.keep()
        self.keeper.wait(20)

    def end_now(self):
        """SIGTERM, for example at logout: no questions, the unsaved text comes back at the next start."""
        self.ending = True
        self.keep_everything()
        self.disk.wait(20)      # a save that is running
        self._stop()
        QApplication.quit()

    def _stop(self):
        self.keep_timer.stop()
        for worker in (self.colorer, self.searcher, self.previewer):
            worker.stop()
        self.store.close()

    # -- saving --------------------------------------------------------------------------------------------------------
    def do_save(self):
        tab = self.tab
        if tab and tab.usable and (tab.unsaved or not tab.path or tab.revision == save.MISSING):
            self.save_tab(tab)

    def do_save_as(self):
        if self.tab and self.tab.usable:
            self.save_as(self.tab)

    def do_save_all(self):
        tabs = [tab for tab in self.ordered_tabs() if tab.unsaved]
        if tabs:
            self.save_tab(tabs[0], then=self.do_save_all)

    def save_as(self, tab, then=None):
        start = tab.path or os.path.join(os.path.expanduser("~"), tab.name + ".txt")
        path, _ = QFileDialog.getSaveFileName(self, t("save.file"), start)
        if path:
            path = os.path.abspath(path)
            other = next((one for one in self.ordered_tabs() if one is not tab and one.path and os.path.realpath(one.path) == os.path.realpath(path)), None)
            if other:
                if other.unsaved:
                    self.select(other)
                    return
                self._drop(other)
            self.save_tab(tab, then, path=path)

    def save_tab(self, tab, then=None, path=None, expected=None):
        """Write the text of the tab. `path`: another file than its own. `expected`: the revision that may be overwritten."""
        if tab.saving or not tab.usable:
            return
        if not path and not tab.path:
            self.save_as(tab, then)
            return
        text, form, edit = tab.editor.text(), tab.format, tab.editor.document().revision()
        try:
            data = tab.data(text)
        except UnicodeError:
            self._ask_about_characters(tab, text, then, path)
            return
        target, ways, base = path or tab.path, {} if path else dict(tab.ways), tab.revision
        kept = self._keep(tab)      # the text is safe before the file is touched
        tab.saving = True
        self._refresh()
        if ways.get("root"):
            self.tell(t("root.waiting"), seconds=60)

        def write():
            if kept:
                kept.result()
            wanted = expected
            if wanted is None:
                wanted = save.file_revision(target) if path else base     # the dialog has asked about overwriting already
            if ways.get("root"):
                return save.save_as_root(target, data, wanted)
            return save.save(target, data, wanted, in_place=ways.get("in_place", False), force=ways.get("force", False))

        def done(result):
            tab.saving = False
            if ways.get("root"):
                self.toast.hide()
            if isinstance(result, Exception):
                self._refresh()
                self._save_failed(tab, result, then, path)
                return
            renamed = path and path != tab.path
            if renamed:
                tab.path, tab.ways = path, {}
                if tab.chosen_language:
                    recent.set_language(path, tab.chosen_language)
            tab.saved(text, data, form, result)
            if tab.editor.document().revision() == edit:
                tab.editor.document().setModified(False)
            if tab.banner.key:
                tab.banner.hide()
            if renamed:
                self._tell_rights(tab)
                tab.editor.forget_colors()
                self._want_colors(tab)
            self.keep()
            self._watch()
            if self.settings.values["remember"]:
                recent.add(tab.path)
            self._refresh()
            if then:
                then()
            else:
                self.tell(t("toast.saved"), seconds=1)
        self.disk.run(write, done)

    def _ask_about_characters(self, tab, text, then, path):
        def as_utf8():
            tab.format = replace(tab.format, encoding="utf-8", bom=b"")
            self.save_tab(tab, then, path)
        characters = " ".join(f"{char} (U+{ord(char):04X})" if char.isprintable() else f"U+{ord(char):04X}" for char in textfile.missing_characters(text, tab.format.encoding))
        answers = [(t("cancel"), "outline", None)]
        if tab.format.encoding != "utf-8":
            answers.append((t("characters.utf8"), "primary", as_utf8))
        self.question.ask(t("characters.title"), t("characters.text", encoding=encoding_name(tab.format), characters=characters), answers)

    def _save_failed(self, tab, error, then, path):
        self.select(tab)
        name = readable(os.path.basename(path or tab.path))

        def again(**ways):
            def go():
                if path:
                    tab.path, tab.revision, tab.ways = path, save.MISSING, {}
                    with contextlib.suppress(OSError, save.SaveError):
                        tab.revision = save.file_revision(path)
                tab.ways.update(ways)
                self.save_tab(tab, then)
            return go
        cancel, elsewhere = (t("cancel"), "outline", None), (t("save.as_copy"), "outline", lambda: self.save_as(tab, then))
        if isinstance(error, save.Changed):
            gone = error.revision == save.MISSING
            if not gone:
                tab.on_disk = error.revision
            self.question.ask(t("save.gone.title" if gone else "save.changed.title"), t("save.gone" if gone else "save.changed", name=name),
                              [cancel, elsewhere, (t("save.write_again" if gone else "save.overwrite"), "primary" if gone else "destructive",
                                                   lambda: self.save_tab(tab, then, path, expected=error.revision))])
        elif isinstance(error, save.NeedsInPlace):
            self.question.ask(t("save.in_place.title"), t(error.key, name=name, **error.values), [cancel, elsewhere, (t("save.in_place"), "primary", again(in_place=True))])
        elif isinstance(error, save.Protected):
            self.question.ask(t("save.protected.title"), t(error.key, name=name), [cancel, elsewhere, (t("save.overwrite"), "destructive", again(force=True))])
        elif isinstance(error, save.NeedsRoot):
            self.question.ask(t("root.title"), t(error.key, name=name), [cancel, elsewhere, (t("root.save"), "primary", again(root=True))])
        else:
            if tab.ways.get("root"):
                tab.ways.pop("root")
            text = t(error.key, **error.values) if isinstance(error, save.SaveError) else t("save.failed", reason=str(error))
            self.question.ask(t("save.title"), text, [elsewhere, (t("ok"), "primary", None)])

    # -- changes from outside ------------------------------------------------------------------------------------------
    def _watch(self):
        files = {path for tab in self.all_tabs() if tab.path for path in (tab.path, os.path.realpath(tab.path))}
        watch_with_parents(self.watcher, sorted(files), prune=True)

    def _look_at_files(self):
        for tab in self.all_tabs():
            if tab.path and not tab.saving and not tab.opening and not tab.editor.loading:
                now = stamp(tab.path)
                if now != tab.stamp:
                    self._file_changed(tab, now)
        self._watch()

    def _file_changed(self, tab, now):
        tab.stamp = now
        if tab.error:
            if now:
                self._load(tab)
            return
        if now is None:
            if tab.revision != save.MISSING:  # programs often delete a file just to write it again
                QTimer.singleShot(1000, lambda: tab in self.all_tabs() and stamp(tab.path) is None and not tab.saving and self._set_gone(tab, True))
            return

        def read():
            return textfile.read(tab.path, None if tab.format.encoding == "utf-8" else tab.format.encoding)

        def came(result):
            if tab not in self.all_tabs() or tab.saving:
                tab.stamp = None    # look again after the save
                return
            if isinstance(result, Exception):
                if not (isinstance(result, ReadError) and result.key == "error.missing") and tab.usable:
                    tab.gone = True
                    tab.banner.tell("alert-triangle", t("notice.unreadable"), key="gone")
                    self._refresh()
                return
            tab.gone = False
            if tab.banner.key in ("gone", "new"):
                tab.banner.hide()
            if result.revision == tab.revision:
                tab.on_disk = None
                if tab.banner.key == "changed":
                    tab.banner.hide()
            elif tab.unsaved or len(result.text) > AUTO_RELOAD:
                if tab.on_disk != result.revision:
                    tab.on_disk = result.revision
                    self._tell_changed(tab)
            else:
                self._take(tab, result)
            self._refresh()
        self.disk.run(read, came)

    def _take(self, tab, content):
        """Show the file as it is now. The old text is one undo away."""
        if content.locked or tab.editor.locked or len(content.text) > AUTO_RELOAD:
            tab.banner.hide()
            tab.show_content(content)
        else:
            tab.editor.replace_text(content.text)
            tab.content, tab.format, tab.saved_format, tab.revision = content, content.format, content.format, content.revision
            tab.editor.document().setModified(False)
            if tab is self.tab:
                self.tell(t("toast.reloaded", name=tab.name), t("action.undo"), tab.editor.undo, seconds=6)
        tab.on_disk, tab.gone, tab.stamp = None, False, stamp(tab.path)
        self.keep()
        self._refresh()

    def _tell_changed(self, tab):
        def load():
            def came(result):
                if tab in self.all_tabs():
                    if isinstance(result, Exception):
                        tab.banner.tell("alert-triangle", t("notice.unreadable"), key="gone")
                    else:
                        self._take(tab, result)
            self.disk.run(lambda: textfile.read(tab.path), came)
        # "Keep" does not allow to overwrite: saving still asks, because the revision is an old one.
        tab.banner.tell("alert-triangle", t("notice.changed" if tab.unsaved else "notice.changed.large"),
                        [(t("notice.load"), "outline", load), (t("notice.keep"), "primary", lambda: None)], key="changed")

    def _set_gone(self, tab, told):
        tab.gone, tab.stamp = True, None
        if told and not tab.error:
            tab.banner.tell("alert-triangle", t("notice.gone"), key="gone")
        self.keep()
        self._refresh()

    # -- colors --------------------------------------------------------------------------------------------------------
    def _want_colors(self, tab, settle=False):
        if tab.error or tab.editor.loading:
            return
        if not tab.colored:
            tab.editor.forget_colors()
            if not tab.language_name:
                self._name_language(tab)
            return
        self.color_later[tab] = settle and self.color_later.get(tab, True)
        if self.coloring is None and not self.color_timer.isActive():
            self.color_timer.start()
        if not settle:
            self.settle_timer.start()

    def _name_language(self, tab):
        """A large text has no colors, but its language still has a name."""
        self.colorer.send("color", doc=-tab.number, language=tab.chosen_language, path=tab.path, text=tab.editor.document().begin().text()[:2000],
                          head=0, tail=0, bottom=0, settle=False)
        self.name_wanted = (self.colorer.number, tab)

    def _send_colors(self):
        """One text at a time; what was typed meanwhile follows right after the answer. The visible tab comes first."""
        if self.coloring is not None or not self.color_later:
            return
        tab = self.tab if self.tab in self.color_later else next(iter(self.color_later))
        settle = self.color_later.pop(tab)
        editor = tab.editor
        text, head, tail = editor.take_text()
        job = self.colorer.send("color", doc=tab.number, language=tab.chosen_language, path=tab.path, text=text, head=head, tail=tail,
                                bottom=editor.visible_lines()[1] + 20, settle=settle)
        self.coloring = {"id": job, "tab": tab, "lines": editor.blockCount(), "settle": settle}

    def _settle(self):
        if self.coloring or self.color_later:
            self.settle_timer.start()
        elif self.tab and not self.tab.error:
            self._want_colors(self.tab, settle=True)

    def _colors_came(self, answer):
        wanted = getattr(self, "name_wanted", None)
        if wanted and answer["id"] == wanted[0] and "name" in answer:
            wanted[1].language_name, wanted[1].language = answer["name"], answer["language"]
            self._refresh()
            return
        if not self.coloring or answer["id"] != self.coloring["id"]:
            return
        tab = self.coloring["tab"]
        if "name" in answer:
            if tab:
                if answer["language"] != tab.language or answer["name"] != tab.language_name:
                    tab.language, tab.language_name = answer["language"], answer["name"]
                    tab.editor.forget_colors()
                    self._refresh()
                    self._want_preview()
            return
        if "lines" in answer:
            if tab:
                self._put_colors(tab, answer["line"], answer["lines"])
            return
        self.coloring = None
        if tab and ("died" in answer or "failed" in answer):
            tab.colorless = True
            tab.editor.forget_colors()
            tab.language_name = tab.language_name or "?"
            self._refresh()
        if "died" in answer:  # the new process knows none of the texts
            for one in self.all_tabs():
                one.editor.head = one.editor.tail = 0
        if self.color_later:
            self._send_colors()

    def _put_colors(self, tab, first, lines):
        """The answer is about the text that was sent. Lines edited since then keep what they have; later ones have moved."""
        editor = tab.editor
        head, tail, total, sent = editor.head, editor.tail, editor.blockCount(), self.coloring["lines"]
        if head > total and total == sent:
            editor.set_colors(first, lines)
            return
        upper = lines[:max(0, head - first)]
        if upper:
            editor.set_colors(first, upper)
        behind = max(first, sent - tail)
        if behind < first + len(lines):
            editor.set_colors(behind + total - sent, lines[behind - first:])

    # -- finding -------------------------------------------------------------------------------------------------------
    def _open_find(self, replacing):
        tab = self.tab
        if not tab or tab.error:
            return
        if tab.mode == "preview":
            self._set_mode(tab, "both")
        cursor = tab.editor.textCursor()
        text = cursor.selectedText()
        self.search_from = cursor.selectionStart()
        self.find_bar.open(replacing and tab.usable, text if text and "\u2029" not in text and len(text) < 200 and not self.find_bar.regex.isChecked() else "")
        self._refresh()

    def do_find(self):
        if self.finding and self.sender() is self.buttons["find"]:
            self._close_find()
        else:
            self._open_find(False)

    def do_replace(self):
        self._open_find(True)

    def _close_find(self):
        self.search_timer.stop()
        if self.finding:
            self.find_bar.hide()
        self.found, self.search_then = None, None
        for tab in self.all_tabs():
            if tab.editor.matches:
                tab.editor.set_matches(array("I"))
        self._refresh()
        self._focus_text()

    def _query_changed(self):
        tab = self.tab
        if tab and self.finding:
            if self.found is None or self.found["tab"] is not tab:
                self.search_from = tab.editor.textCursor().selectionStart()
            self.search_then = "nearest"
            self.search_timer.start(60 if tab.editor.document().characterCount() < DIRECT else 300)

    def _search(self):
        tab, query = self.tab, self.find_bar.query()
        if not tab or tab.error or not self.finding:
            return
        if self.found and not self.found["ready"]:
            self.searcher.stop()        # it is busy with something nobody waits for any more
        if not query["pattern"]:
            self.found = None
            tab.editor.set_matches(array("I"))
            self.find_bar.tell("", found=False)
            return
        job = self.searcher.send("search", text=tab.editor.text(), **query)
        self.found = {"id": job, "tab": tab, "edit": tab.editor.document().revision(), "ready": False}

    def _search_came(self, answer):
        if self.replacing and answer["id"] == self.replacing["id"]:
            self._replaced(answer)
            return
        if not self.found or answer["id"] != self.found["id"]:
            return
        tab, then, self.search_then = self.found["tab"], self.search_then, None
        self.found["ready"] = True
        if "found" not in answer:
            tab.editor.set_matches(array("I"))
            self.find_bar.tell(t("find.slow") if "died" in answer else t("find.wrong", reason=answer.get("error") or answer.get("failed", "")), wrong=True, found=False)
            return
        if self.found["edit"] != tab.editor.document().revision():
            self.search_then = then
            self.search_timer.start()
            return
        matches = array("I")
        matches.frombytes(answer["found"])
        self.found["more"] = answer["more"]
        tab.editor.set_matches(matches)
        if then == "nearest":
            self._show_match(self._at(self.search_from), focus=False)
        elif isinstance(then, int):
            self._move_match(then)
        else:
            self._show_match(self._selected(), select=False)

    def _at(self, position):
        """The first match at or behind `position`, else the first one of all."""
        editor = self.found["tab"].editor
        count = len(editor.matches) // 2
        return editor._match_from(position) % count if count else -1

    def _selected(self):
        """The match that is selected now, or -1."""
        editor = self.found["tab"].editor
        cursor, at = editor.textCursor(), self._at(editor.textCursor().selectionStart())
        return at if at >= 0 and (editor.matches[2 * at], editor.matches[2 * at + 1]) == (cursor.selectionStart(), cursor.selectionEnd()) else -1

    def _show_match(self, at, select=True, focus=False):
        editor = self.found["tab"].editor
        count = len(editor.matches) // 2
        if at >= 0 and select:
            editor.select(editor.matches[2 * at], editor.matches[2 * at + 1])
        editor.set_matches(editor.matches, at)
        if not count:
            self.find_bar.tell(t("find.none"), wrong=True, found=False)
        else:
            self.find_bar.tell(t("find.many" if self.found.get("more") else "find.count", index=number(at + 1) if at >= 0 else "–", count=number(count)))

    def _move_match(self, way):
        tab = self.tab
        if not tab or not self.finding:
            return
        if not self.found or not self.found["ready"] or self.found["edit"] != tab.editor.document().revision() or self.search_timer.isActive():
            self.search_then = way
            self.search_timer.start(0)
            return
        editor = tab.editor
        count, cursor = len(editor.matches) // 2, editor.textCursor()
        if not count:
            return
        if way > 0:
            at = editor._match_from(cursor.selectionStart())
            if at < count and (editor.matches[2 * at], editor.matches[2 * at + 1]) == (cursor.selectionStart(), cursor.selectionEnd()):
                at += 1
            at %= count
        else:
            at = (editor._match_from(cursor.selectionStart()) - 1) % count
        self.search_from = editor.matches[2 * at]
        self._show_match(at)

    def do_find_next(self):
        self._find_again(1)

    def do_find_previous(self):
        self._find_again(-1)

    def _find_again(self, way):
        if not self.finding:
            if not self.find_bar.field.text():
                self._open_find(False)
                return
            self.find_bar.show()
            self._refresh()
        self._move_match(way)

    def _replace(self, everything):
        tab = self.tab
        if not tab or not tab.usable or not self.find_bar.field.text() or self.replacing:
            return
        only = None
        if not everything:
            if not self.found or not self.found["ready"] or self.found["edit"] != tab.editor.document().revision() or self._selected() < 0:
                self._move_match(1)     # the first press shows what would be replaced
                return
            only = tab.editor.textCursor().selectionStart()
        job = self.searcher.send("replace", text=tab.editor.text(), only=only, **{"with": self.find_bar.other.text()}, **self.find_bar.query())
        self.replacing = {"id": job, "tab": tab, "edit": tab.editor.document().revision(), "all": everything}

    def _replaced(self, answer):
        job, self.replacing = self.replacing, None
        tab = job["tab"]
        if "count" not in answer:
            self.find_bar.tell(t("find.slow") if "died" in answer else t("find.wrong", reason=answer.get("error") or answer.get("failed", "")), wrong=True)
            return
        if tab not in self.all_tabs() or tab.editor.document().revision() != job["edit"] or not tab.usable:
            return
        editor = tab.editor
        if answer["count"]:
            editor.replace_range(answer["start"], answer["end"], answer["text"])
            cursor = editor.textCursor()
            cursor.setPosition(answer["start"] + len(answer["text"].encode("utf-16-le", "surrogatepass")) // 2)
            editor.setTextCursor(cursor)
        if job["all"]:
            self.tell(t("replace.done", count=number(answer["count"])))
            self.search_then = None
        else:
            self.search_then = 1
        self.search_timer.start(0)

    # -- preview -------------------------------------------------------------------------------------------------------
    def do_preview(self):
        """Text → both → preview → text"""
        tab = self.tab
        if tab and (tab.preview_kind or tab.mode != "text"):
            self._set_mode(tab, {"text": "both", "both": "preview", "preview": "text"}[tab.mode] if tab.preview_kind else "text")
        elif tab and not tab.error:
            self.tell(t("preview.none"))

    def _set_mode(self, tab, mode):
        line = tab.preview.top_line() if tab.mode == "preview" and tab.preview else None
        tab.set_mode(mode)
        if tab.preview and not getattr(tab, "preview_connected", False):
            tab.preview_connected = True
            tab.preview.link.connect(lambda address: self._follow_link(tab, address))
            tab.preview.scrolled.connect(lambda: self._follow_preview(tab))
            self._dress(tab)
        if line is not None and mode != "preview":
            tab.editor.verticalScrollBar().setValue(round(line))
        self._refresh()
        self._focus_text()
        self._want_preview()

    def _want_preview(self):
        tab = self.tab
        if tab and tab.mode != "text" and tab.preview_kind and not self.preview_timer.isActive():
            self.preview_timer.start(120 if tab.editor.document().characterCount() < 200_000 else 1000)

    def _send_preview(self):
        tab = self.tab
        if not tab or tab.mode == "text" or not tab.preview_kind or tab.editor.loading:
            return
        if self.showing:
            self.showing["again"] = True
            return
        edit = (tab.editor.document().revision(), tab.path, self.theme.roles["surface"], self.theme.roles["primary"], tab.preview_kind)
        if getattr(tab, "previewed", None) == edit:
            return
        job = self.previewer.send("preview", kind=tab.preview_kind, text=tab.editor.text(), colors=self.colors, texts={"picture": t("preview.picture")})
        self.showing = {"id": job, "tab": tab, "edit": edit, "again": False}

    def _preview_came(self, answer):
        job, self.showing = self.showing, None
        if not job or answer["id"] != job["id"]:
            return
        tab = job["tab"]
        if tab in self.all_tabs() and tab.preview:
            tab.previewed = job["edit"]
            if "html" in answer:
                tab.preview.show_page(answer["html"], os.path.dirname(os.path.realpath(tab.path)) if tab.path else "")
                self._follow_text(tab)
            else:
                self.tell(t("preview.slow"))
        if job["again"]:
            self._send_preview()

    def _follow_text(self, tab):
        if tab.mode == "both" and tab.preview and not getattr(self, "scrolling", False):
            self.scrolling = True
            bar, editor = tab.editor.verticalScrollBar(), tab.editor
            block = editor.firstVisibleBlock()
            height = editor.blockBoundingRect(block).height()
            inside = -editor.blockBoundingGeometry(block).translated(editor.contentOffset()).top() / height if height else 0
            tab.preview.follow(block.blockNumber() + max(0, inside), at_end=bar.maximum() > 0 and bar.value() == bar.maximum())
            self.scrolling = False

    def _follow_preview(self, tab):
        if tab.mode == "both" and not getattr(self, "scrolling", False):
            line = tab.preview.top_line()
            if line is not None:
                self.scrolling = True
                block = tab.editor.document().findBlockByNumber(int(line))
                tab.editor.verticalScrollBar().setValue(block.firstLineNumber() + round((line % 1) * max(1, block.lineCount())))
                self.scrolling = False

    def _follow_link(self, tab, address):
        """A heading, another text, or the web. Nothing is ever started from here."""
        if address.startswith("#"):
            tab.preview.go_to(address[1:])
            return
        url = QUrl(address)
        if url.scheme() in ("http", "https", "mailto"):
            QDesktopServices.openUrl(url)
            return
        path = tab.preview.local(address)
        if path is None:
            return
        if os.path.isdir(path) or path.lower().endswith(IMAGES) and os.path.isfile(path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
        elif os.path.isfile(path):
            opened = self.open(path)
            if url.fragment() and opened.preview:
                opened.preview.go_to(url.fragment())

    # -- status bar ----------------------------------------------------------------------------------------------------
    def do_go_to_line(self):
        tab = self.tab
        if not tab or tab.error:
            return

        def go(text):
            parts = text.replace(",", ":").split(":")
            with contextlib.suppress(ValueError):
                tab.editor.go_to(int(parts[0]), int(parts[1]) if len(parts) > 1 and parts[1].strip() else 1)
        self.picker.ask(t("line.hint"), go, note=t("line.note", count=number(tab.editor.blockCount())))

    def _encodings(self, tab):
        return list(ENCODINGS) if any((encoding, bom) == (tab.format.encoding, tab.format.bom) for _, encoding, bom in ENCODINGS) \
            else [(encoding_name(tab.format), tab.format.encoding, tab.format.bom), *ENCODINGS]

    def pick_encoding(self):
        """Read the file again as something else, or save it as something else."""
        tab = self.tab
        known = self._encodings(tab)
        items = []
        if tab.path and not tab.unsaved and tab.revision != save.MISSING:
            items += [(t("encoding.read", name=name), ("read", encoding, bom)) for name, encoding, bom in known if not bom]
        if tab.usable:
            items += [(t("encoding.write", name=name), ("write", encoding, bom)) for name, encoding, bom in known]

        def choose(choice):
            way, encoding, bom = choice
            if way == "read":
                tab.banner.hide()
                self._load(tab, encoding=encoding)
            else:
                tab.format = replace(tab.format, encoding=encoding, bom=bom)
                self._edited(tab)
            self._refresh()
        self.picker.ask(t("encoding.hint"), choose, items, ("write", tab.format.encoding, tab.format.bom), self.parts["encoding"])

    def pick_ending(self):
        tab = self.tab
        if not tab.usable:
            return
        items = [(t(f"ending.{name}.long"), ending) for ending, name in ENDINGS.items() if name in ("lf", "crlf", "cr")]
        if tab.content and tab.content.format.ending == MIXED:
            items.insert(0, (t("ending.keep"), MIXED))

        def choose(ending):
            tab.format = replace(tab.format, ending=ending)
            self._edited(tab)
            self._refresh()
        self.picker.ask(t("status.ending.tip"), choose, items, tab.format.ending, self.parts["ending"])

    def pick_indentation(self):
        tab = self.tab
        items = [(t("status.spaces", width=width), (False, width)) for width in (2, 3, 4, 8)] + [(t("status.tabs", width=width), (True, width)) for width in (2, 4, 8)]

        def choose(choice):
            tab.editor.set_indentation(*choice)
            self._refresh()
        self.picker.ask(t("status.indent.tip"), choose, items, (tab.editor.tabs, tab.editor.unit), self.parts["indent"])

    def pick_language(self):
        tab = self.tab
        if not self.languages:      # the worker knows them
            asker = work.Worker("languages", self)

            def came(answer):
                asker.stop()
                asker.deleteLater()
                if "languages" in answer:
                    self.languages = [(name, alias) for name, alias in answer["languages"]]
                    if self.tab is tab and not self.question.isVisible():
                        self.pick_language()
            asker.answered.connect(came)
            asker.send("languages")
            return

        def choose(alias):
            tab.chosen_language, tab.colorless = alias or None, False
            if tab.path:
                recent.set_language(tab.path, alias or None)
            tab.language = tab.language_name = ""
            tab.editor.forget_colors()
            tab.editor.head = tab.editor.tail = 0
            self.colorer.send("close", doc=tab.number)
            self._want_colors(tab)
        self.picker.ask(t("language.hint"), choose, [(t("language.auto"), ""), *self.languages], tab.language, self.parts["language"])

    # -- view ----------------------------------------------------------------------------------------------------------
    def do_wrap(self):
        self.settings.set("wrap", not self.settings.values["wrap"])
        for tab in self.all_tabs():
            tab.editor.set_wrap(self.settings.values["wrap"])

    def _set_size(self, size):
        self.settings.set("size", min(max(size, FONT_SIZES[0]), FONT_SIZES[1]))
        for tab in self.all_tabs():
            tab.editor.set_font_size(self.settings.values["size"])

    def do_zoom_in(self):
        self._set_size(self.settings.values["size"] + 1)

    def do_zoom_out(self):
        self._set_size(self.settings.values["size"] - 1)

    def do_zoom_reset(self):
        self._set_size(Settings.DEFAULTS["size"])

    # -- menus ---------------------------------------------------------------------------------------------------------
    def _menu(self):
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)  # for the round corners
        return menu

    def _entry(self, menu, name, enabled=True, checked=None):
        entry = menu.addAction(f"{t('action.' + name)}\t{SHORTCUTS.get(name, ('',))[0]}", lambda: self.act(name))
        entry.setEnabled(bool(enabled))
        if checked is not None:
            entry.setCheckable(True)
            entry.setChecked(checked)
        return entry

    def _submenu(self, menu, title):
        inner = menu.addMenu(title)
        inner.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        return inner

    def show_menu(self, place):
        """At `place`, or below the button that opens it."""
        if self.question.isVisible():
            return
        menu, tab = self._menu(), self.tab
        text = bool(tab) and not tab.error
        self._entry(menu, "open")
        self._entry(menu, "save_as", text and tab.usable)
        self._entry(menu, "save_all", any(one.unsaved for one in self.all_tabs()))
        self._entry(menu, "reopen", self.closed_tabs)
        versions = save.backups(tab.path) if text and tab.path and tab.usable else []
        inner = self._submenu(menu, t("menu.backups"))
        inner.setEnabled(bool(versions))
        for version in versions:
            with contextlib.suppress(ValueError):
                when = date(save.backup_time(version))
                inner.addAction(when, lambda version=version, when=when: self._show_version(tab, version, when))
        menu.addSeparator()
        self._entry(menu, "replace", text and tab.usable)
        self._entry(menu, "go_to_line", text)
        menu.addSeparator()
        self._entry(menu, "wrap", checked=self.settings.values["wrap"])
        view = self._submenu(menu, t("action.preview"))
        view.setEnabled(bool(text and tab.preview_kind))
        for mode in ("text", "both", "preview"):
            entry = view.addAction(t("preview." + mode), lambda mode=mode: self._set_mode(tab, mode))
            entry.setCheckable(True)
            entry.setChecked(bool(tab) and tab.mode == mode)
        self._entry(menu, "zoom_in")
        self._entry(menu, "zoom_out")
        self._entry(menu, "zoom_reset")
        menu.addSeparator()
        self._entry(menu, "show_file", tab and tab.path)
        self._entry(menu, "copy_path", tab and tab.path)
        remember = menu.addAction(t("menu.recent"), self._toggle_remember)
        remember.setCheckable(True)
        remember.setChecked(self.settings.values["remember"])
        menu.addSeparator()
        self._entry(menu, "quit")
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(place or self.tool_card.mapToGlobal(self.tool_card.rect().bottomRight()) + QPoint(1 - menu.sizeHint().width(), 6))

    def show_text_menu(self, place):
        menu, editor, tab = self._menu(), self.tab.editor, self.tab
        selected, open_ = editor.textCursor().hasSelection(), tab.usable
        self._entry(menu, "undo", open_ and editor.document().isUndoAvailable())
        self._entry(menu, "redo", open_ and editor.document().isRedoAvailable())
        menu.addSeparator()
        self._entry(menu, "cut", open_ and selected)
        self._entry(menu, "copy", selected)
        self._entry(menu, "paste", open_ and editor.canPaste())
        menu.addSeparator()
        self._entry(menu, "select_all")
        self._entry(menu, "find")
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(place)

    def do_undo(self):
        self.tab and self.tab.usable and self.tab.editor.undo()

    def do_redo(self):
        self.tab and self.tab.usable and self.tab.editor.redo()

    def do_cut(self):
        self.tab.editor.cut()

    def do_copy(self):
        self.tab.editor.copy()

    def do_paste(self):
        self.tab.editor.paste()

    def do_select_all(self):
        self.tab.editor.selectAll()

    def _show_version(self, tab, version, when):
        """An older version replaces the text, but not the file: the user looks at it, saves it, or undoes it."""
        try:
            content = textfile.decode(textfile.read_bytes(version))
        except ReadError as error:
            self.tell(t(error.key, **error.values))
            return
        tab.editor.replace_text(content.text)
        self.tell(t("toast.version", date=when), t("action.undo"), tab.editor.undo, seconds=10)

    def do_copy_path(self):
        if self.tab and self.tab.path:
            QGuiApplication.clipboard().setText(self.tab.path)

    def _toggle_remember(self):
        self.settings.set("remember", not self.settings.values["remember"])
        if not self.settings.values["remember"]:
            recent.clear()
        self._look_for_recent()

    def do_show_file(self):
        if not self.tab or not self.tab.path:
            return
        from PySide6.QtDBus import QDBusConnection, QDBusMessage, QDBusPendingCallWatcher
        message = QDBusMessage.createMethodCall("org.freedesktop.FileManager1", "/org/freedesktop/FileManager1", "org.freedesktop.FileManager1", "ShowItems")
        message.setArguments([[QUrl.fromLocalFile(self.tab.path).toString(QUrl.ComponentFormattingOption.FullyEncoded)], ""])
        watcher = QDBusPendingCallWatcher(QDBusConnection.sessionBus().asyncCall(message), self)

        def answered(call):
            if call.isError():
                self.tell(t("toast.nothing_shown"))
            call.deleteLater()
        watcher.finished.connect(answered)

    # -- window --------------------------------------------------------------------------------------------------------
    def eventFilter(self, watched, event):
        if watched is self.tabs:
            if event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.MiddleButton:
                place = self.tabs.tabAt(event.position().toPoint())
                if place >= 0:
                    self.close_tab(self.tabs.tabData(place))
                return True
            if event.type() == QEvent.Type.MouseButtonDblClick and self.tabs.tabAt(event.position().toPoint()) < 0:
                self.act("new")
                return True
        return False

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.question.setGeometry(self.rect())
        if self.picker.isVisible():
            self.picker.arrange()
        self._place_toast()

    def changeEvent(self, event):
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            self.watch_timer.start()        # network folders don't tell when something changes
            self._look_for_recent()
        super().changeEvent(event)

    def dragEnterEvent(self, event):
        if any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if paths and not self.question.isVisible():
            event.setDropAction(Qt.DropAction.CopyAction)  # never let the source move its file away
            event.accept()
            self.open_all([[path, 0, 1] for path in paths])

    def do_quit(self):
        self.close()

    def closeEvent(self, event):
        if self.ending:
            event.accept()
            return
        event.ignore()
        if self.question.isVisible() or any(tab.saving for tab in self.all_tabs()):
            return
        unsaved = [tab for tab in self.ordered_tabs() if tab.unsaved]
        if unsaved:
            self.select(unsaved[0])
            self._ask_to_save(unsaved, self._close_now)
            return
        event.accept()
        self._close_now()

    def _close_now(self):
        """Everything is saved, or the user does not want it."""
        self.ending = True
        self.keep_timer.stop()
        for tab in self.all_tabs():
            self._keep_job(lambda name=tab.keep_name: self.store.remove(name))
        self.keeper.wait(10)
        self._stop()
        self.close()
