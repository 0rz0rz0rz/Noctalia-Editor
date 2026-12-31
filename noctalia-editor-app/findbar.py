"""The row for finding and replacing. It only holds the fields; window.py does the searching."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLineEdit, QSizePolicy, QWidget

from controls import Button, label
from strings import t


class Field(QLineEdit):
    """Enter and Shift+Enter move on, Escape closes."""

    entered = Signal(bool)      # backwards?
    escaped = Signal()

    def __init__(self, hint):
        super().__init__()
        self.setPlaceholderText(hint)
        self.setAccessibleName(hint)
        self.setMinimumWidth(120)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.entered.emit(bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier))
        elif event.key() == Qt.Key.Key_Escape:
            self.escaped.emit()
        else:
            super().keyPressEvent(event)


class FindBar(QWidget):
    changed = Signal()              # what to look for
    move = Signal(int)              # 1 or -1
    replace = Signal(bool)          # all of them?
    closed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        grid = QGridLayout(self)
        grid.setContentsMargins(10, 8, 6, 8)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(0, 1)
        self.field, self.other = Field(t("find.hint")), Field(t("replace.hint"))
        self.case = Button("Aa", "outline", t("find.case"), self.changed.emit, checkable=True)
        self.word = Button("W", "outline", t("find.word"), self.changed.emit, checkable=True)
        self.regex = Button(".*", "outline", t("find.regex"), self.changed.emit, checkable=True)
        self.count = label(look="muted")
        self.count.setMinimumWidth(96)
        self.count.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        self.count.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tools = QHBoxLayout()
        tools.setSpacing(4)
        for button in (self.case, self.word, self.regex):
            button.setFixedWidth(40)
            tools.addWidget(button)
        tools.addWidget(self.count)
        self.up = Button("chevron-up", "icon", t("action.find_previous") + "  (Shift+F3)", lambda: self.move.emit(-1))
        self.down = Button("chevron-down", "icon", t("action.find_next") + "  (F3)", lambda: self.move.emit(1))
        for button in (self.up, self.down, Button("x", "icon", t("find.close") + "  (Escape)", self.closed.emit)):
            tools.addWidget(button)
        grid.addWidget(self.field, 0, 0)
        grid.addLayout(tools, 0, 1)
        self.one = Button(t("replace.one"), "outline", clicked=lambda: self.replace.emit(False))
        self.all = Button(t("replace.all"), "outline", clicked=lambda: self.replace.emit(True))
        self.row = QWidget()
        row = QHBoxLayout(self.row)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        row.addWidget(self.one)
        row.addWidget(self.all)
        row.addStretch(1)
        grid.addWidget(self.other, 1, 0)
        grid.addWidget(self.row, 1, 1)
        self.field.textChanged.connect(lambda *_: self.changed.emit())
        self.field.entered.connect(lambda back: self.move.emit(-1 if back else 1))
        self.other.entered.connect(lambda _: self.replace.emit(False))
        self.field.escaped.connect(self.closed)
        self.other.escaped.connect(self.closed)
        self.hide()

    def open(self, replacing, text=""):
        self.other.setVisible(replacing)
        self.row.setVisible(replacing)
        self.show()
        if text and text != self.field.text():
            self.field.setText(text)
        else:
            self.changed.emit()
        self.field.selectAll()
        self.field.setFocus()

    def query(self):
        return {"pattern": self.field.text(), "case": self.case.isChecked(), "word": self.word.isChecked(), "regex": self.regex.isChecked()}

    def tell(self, text, wrong=False, found=True):
        self.count.setText(text)
        self.count.setToolTip(text if wrong else "")
        self.field.setProperty("wrong", wrong)
        self.field.style().unpolish(self.field)
        self.field.style().polish(self.field)
        for button in (self.up, self.down, self.one, self.all):
            button.setEnabled(found)
