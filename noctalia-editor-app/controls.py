"""The small building blocks of the window: buttons, cards, a message, a question."""

import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from icons import ICONS
from strings import readable


class Button(QPushButton):
    """Takes the keyboard only with Tab, so that a click leaves it to the text."""

    def __init__(self, text, look, tooltip="", clicked=None, checkable=False):
        super().__init__(ICONS[text] if look in ("icon", "close") else text)
        self.setProperty("look", look)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCheckable(checkable)
        if tooltip:
            self.setToolTip(tooltip)
            self.setAccessibleName(tooltip.split("  ")[0])
        if clicked:
            self.clicked.connect(lambda *_: clicked())

    def set_icon(self, name):
        self.setText(ICONS[name])

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
            event.ignore()  # Qt would move the focus instead
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(event)


def label(text="", look="", wrap=False):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)  # file names are not markup
    widget.setWordWrap(wrap)
    if look:
        widget.setProperty("look", look)
    return widget


class ElidedLabel(QLabel):
    """One line that ends in … when there is no room."""

    def __init__(self, look="", mode=Qt.TextElideMode.ElideMiddle):
        super().__init__()
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setProperty("look", look)
        self.full, self.mode, self.limit = "", mode, 420
        self.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)

    def set_text(self, text, limit=None):
        self.full, self.limit = text, limit or self.limit
        self.ensurePolished()
        self.setText(self.fontMetrics().elidedText(text, self.mode, self.limit))
        self.adjustSize()


class FileRow(Button):
    """A file to open: its name, and its folder in a quieter color."""

    WIDTH, NAME = 420, 240

    def __init__(self, path, clicked):
        super().__init__("", "row", clicked=clicked)
        self.path = path
        folder, name = os.path.split(path)
        home = os.path.expanduser("~")
        if folder == home or folder.startswith(home + os.sep):
            folder = "~" + folder[len(home):]
        self.setToolTip(readable(path))
        self.setAccessibleName(readable(path))
        self.setFixedWidth(self.WIDTH)
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 0, 12, 0)
        row.setSpacing(10)
        self.name, self.folder = ElidedLabel(), ElidedLabel(look="muted")
        for widget in (self.name, self.folder):
            widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            row.addWidget(widget)
        row.addStretch(1)
        self.texts = readable(name), readable(folder)

    def fit(self):
        """Cut the texts to the room there is. Only when the row is in the window, because its font comes from there."""
        self.name.set_text(self.texts[0], self.NAME)
        self.folder.set_text(self.texts[1], self.WIDTH - 24 - 10 - 2 - self.name.sizeHint().width())


class Card(QFrame):
    """A surface with a border and round corners."""

    def __init__(self, parent, vertical=False, margin=6, gap=4):
        super().__init__(parent)
        self.setProperty("look", "card")
        self.setAttribute(Qt.WidgetAttribute.WA_NoMousePropagation)
        self.box = QVBoxLayout(self) if vertical else QHBoxLayout(self)
        self.box.setContentsMargins(margin, margin, margin, margin)
        self.box.setSpacing(gap)

    def add(self, *widgets):
        for widget in widgets:
            if isinstance(self.box, QHBoxLayout):
                self.box.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
            else:
                self.box.addWidget(widget)
        return self

    def line(self):
        widget = QFrame()
        widget.setProperty("look", "line")
        widget.setFixedSize(1, 18)
        self.box.addWidget(widget)


class Message(QWidget):
    """What stands in the middle when there is no text."""

    def __init__(self, parent):
        super().__init__(parent)
        box = QVBoxLayout(self)
        box.setSpacing(8)
        self.glyph, self.title, self.text = label(look="glyph"), label(look="heading", wrap=True), label(look="muted", wrap=True)
        for widget in (self.glyph, self.title, self.text):
            widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
            box.addWidget(widget)
        self.buttons = QWidget()
        self.row = QHBoxLayout(self.buttons)
        self.row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.addWidget(self.buttons)

    def show_message(self, glyph, title, text, buttons=False):
        self.glyph.setText(ICONS[glyph])
        self.title.setText(title)
        self.text.setText(text)
        self.buttons.setVisible(buttons)
        self.show()


class Toast(Card):
    def __init__(self, parent):
        super().__init__(parent)
        self.box.setContentsMargins(14, 6, 6, 6)
        self.text = label(wrap=False)
        self.action = Button("", "outline")
        self.action.clicked.connect(self._act)
        self.add(self.text, self.action)
        self.then = None

    def tell(self, text, action="", then=None):
        self.text.setText(text)
        self.action.setText(action)
        self.action.setVisible(bool(action))
        self.box.setContentsMargins(14, 6, 6 if action else 14, 6)
        self.setMinimumHeight(46)
        self.then = then
        self.adjustSize()
        self.show()
        self.raise_()

    def _act(self):
        self.hide()
        if self.then:
            self.then()


class Banner(QFrame):
    """A line above the text that stays until it is answered."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setProperty("look", "banner")
        box = QHBoxLayout(self)
        box.setContentsMargins(14, 6, 6, 6)
        box.setSpacing(8)
        self.glyph, self.text = label(look="small glyph"), label(wrap=True)
        self.row = QHBoxLayout()
        self.row.setSpacing(6)
        box.addWidget(self.glyph)
        box.addWidget(self.text, 1)
        box.addLayout(self.row)
        self.key = ""
        self.hide()

    def tell(self, glyph, text, answers=(), key=""):
        """answers: [(text, look, function)]; without one there is only a button to close it."""
        self.glyph.setText(ICONS[glyph])
        self.text.setText(text)
        self.key = key
        while self.row.count():
            button = self.row.takeAt(0).widget()
            button.hide()
            button.deleteLater()
        for name, look, then in answers:
            self.row.addWidget(Button(name, look, clicked=lambda then=then: self._answer(then)))
        if not answers:
            self.row.addWidget(Button("x", "icon", clicked=self.hide))
        self.show()

    def _answer(self, then):
        self.hide()
        then()


class Question(QWidget):
    """A card over the darkened window. Escape answers with `cancel`."""

    closed = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.setProperty("look", "shade")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_NoMousePropagation)
        outer = QVBoxLayout(self)
        outer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.card = Card(self, vertical=True, margin=20, gap=10)
        self.card.setFixedWidth(400)
        self.title, self.text = label(look="heading", wrap=True), label(wrap=True)
        self.row = QHBoxLayout()
        self.row.setSpacing(8)
        self.card.add(self.title, self.text)
        self.card.box.addSpacing(6)
        self.card.box.addLayout(self.row)
        outer.addWidget(self.card)
        self.answers = []
        self.hide()

    def ask(self, title, text, answers):
        """answers: [(text, look, function or None)]; the last one has the keyboard, the first one is Escape."""
        self.title.setText(title)
        self.text.setText(text)
        while self.row.count():
            item = self.row.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        self.answers = answers
        self.row.addStretch(1)
        for number, (name, look, _) in enumerate(answers):
            button = Button(name, look, clicked=lambda number=number: self.answer(number))
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self.row.addWidget(button)
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()
        button.setFocus()

    def answer(self, number):
        if self.isVisible():
            self.hide()
            self.closed.emit()
            if self.answers[number][2]:
                self.answers[number][2]()

    def focusNextPrevChild(self, forward):
        buttons = [self.row.itemAt(n).widget() for n in range(self.row.count()) if self.row.itemAt(n).widget()]
        at = next((n for n, button in enumerate(buttons) if button.hasFocus()), 0)
        buttons[(at + (1 if forward else -1)) % len(buttons)].setFocus(Qt.FocusReason.TabFocusReason)
        return True

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.answer(0)
        event.accept()  # nothing reaches the text behind it
