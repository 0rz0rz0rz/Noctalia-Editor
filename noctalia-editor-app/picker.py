"""A card with a field and a list below it: choose a language or an encoding, or type a line number."""

from PySide6.QtCore import QEvent, QPoint, Qt, Signal
from PySide6.QtWidgets import QAbstractItemView, QLineEdit, QListWidget, QListWidgetItem, QWidget

from controls import Card, label

WIDTH, ROW, ROWS = 340, 32, 10


class Picker(QWidget):
    """Covers the window without darkening it; a click beside the card closes it."""

    closed = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.card = Card(self, vertical=True, margin=8, gap=6)
        self.card.setFixedWidth(WIDTH)
        self.field, self.list, self.note = QLineEdit(), QListWidget(), label(look="muted", wrap=True)
        self.note.setContentsMargins(6, 0, 6, 0)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.setUniformItemSizes(True)
        self.card.add(self.field, self.note, self.list)
        self.field.textChanged.connect(self._filter)
        self.field.installEventFilter(self)
        self.list.itemClicked.connect(self._pick)
        self.choose, self.above, self.items = None, None, []
        self.hide()

    def ask(self, hint, choose, items=(), current=None, anchor=None, note=""):
        """items: [(text, value)]; `choose` gets the value, or the typed text when there is no list. `anchor`: a widget below the card."""
        self.choose, self.above = choose, anchor
        self.field.clear()
        self.field.setPlaceholderText(hint)
        self.note.setText(note)
        self.note.setVisible(bool(note))
        self.items = list(items)
        self._fill(self.items, current)
        self.list.setVisible(bool(items))
        self.list.setFixedHeight(ROW * min(ROWS, len(items)) + 4)
        self.show()
        self.raise_()
        self.arrange()
        if self.list.currentItem():
            self.list.scrollToItem(self.list.currentItem(), QAbstractItemView.ScrollHint.PositionAtCenter)
        self.field.setFocus()

    def arrange(self):
        self.setGeometry(self.parentWidget().rect())
        self.card.adjustSize()
        if self.above is not None:
            place = self.above.mapTo(self.parentWidget(), QPoint(self.above.width(), 0))
            x, y = place.x() - self.card.width(), place.y() - self.card.height() - 6
        else:
            x, y = (self.width() - self.card.width()) // 2, 64
        self.card.move(max(12, min(x, self.width() - self.card.width() - 12)), max(12, y))

    def _fill(self, items, current=None):
        self.list.clear()
        for text, value in items:
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, value)
            self.list.addItem(item)
            if value == current and current is not None:
                self.list.setCurrentItem(item)

    def _filter(self, typed):
        """The best match first: the whole name, then names that start with it, then words that do, then the rest."""
        typed = typed.lower().strip()
        found = []
        for text, value in self.items:
            names = (text.lower(), str(value).lower())
            if all(any(word in name for name in names) for word in typed.split()):
                rank = (0 if typed in names else 1 if names[0].startswith(typed) else 2 if names[1].startswith(typed) or f" {typed}" in names[0] else 3)
                found.append((rank, len(text) if rank == 1 else 0, (text, value)))
        self._fill([item for _, _, item in sorted(found, key=lambda one: one[:2])] if typed else self.items)
        if typed and found:
            self.list.setCurrentRow(0)

    def _pick(self, item):
        self.close_with(item.data(Qt.ItemDataRole.UserRole))

    def close_with(self, value=None):
        if self.isVisible():
            self.hide()
            self.closed.emit()
            if value is not None:
                self.choose(value)

    def _move(self, steps):
        if self.list.count():
            self.list.setCurrentRow(max(0, min(self.list.count() - 1, self.list.currentRow() + steps)))

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if key == Qt.Key.Key_Escape:
                self.close_with()
            elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                item = self.list.currentItem()
                if self.list.isHidden():
                    self.close_with(self.field.text())
                elif item:
                    self._pick(item)
            elif key in (Qt.Key.Key_Down, Qt.Key.Key_Up, Qt.Key.Key_PageDown, Qt.Key.Key_PageUp):
                self._move({Qt.Key.Key_Down: 1, Qt.Key.Key_Up: -1, Qt.Key.Key_PageDown: ROWS, Qt.Key.Key_PageUp: -ROWS}[key])
            elif key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
                pass
            else:
                return False
            return True
        return False

    def mousePressEvent(self, event):
        self.close_with()
