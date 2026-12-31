"""The text of one tab: Qt's plain text widget with line numbers, colors, brackets and indentation.

`doc_colors` holds the colors of every line as the worker sent them (see lexing.py). An edit moves them along with the text at
once; the worker's answer replaces them a moment later. Only lines on the screen get their colors handed to Qt.
"""

import bisect
import re
import zlib
from array import array

from PySide6.QtCore import QMimeData, QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontInfo, QFontMetricsF, QPainter, QPalette, QTextCharFormat, QTextCursor, QTextFormat, QTextLayout, QTextOption
from PySide6.QtWidgets import QPlainTextEdit, QTextEdit, QWidget

from textfile import common_end, common_start, units

PIECE = 1 << 20             # characters that are put into the widget at once
MOST_COLORS = 3 << 20       # characters; larger texts have no colors
BRACKETS = {"(": ")", "[": "]", "{": "}"}
CLOSING = {close: open_ for open_, close in BRACKETS.items()}
FAR = 100_000               # how far to look for the other bracket
FONT_SIZES = (8, 40)
K, M = Qt.Key, Qt.KeyboardModifier


def shifted(data, column, removed, added):
    """The colors of a line after `removed` units at `column` became `added` new ones."""
    values, result = memoryview(data).cast("H"), array("H")
    for at in range(0, len(values), 3):
        start, length, kind = values[at], values[at + 1], values[at + 2]
        end = start + length
        if end >= column + removed and start <= column:     # typed inside a piece, or at its end: the piece grows
            end += added - removed
        else:
            if start >= column + removed:
                start += added - removed
            elif start > column:
                start = column + added
            if end >= column + removed:
                end += added - removed
            elif end > column:
                end = column
        if 0 <= start < end <= 0xFFFF:
            result.extend((start, end - start, kind))
    return result.tobytes()


class Numbers(QWidget):
    """Line numbers. A click selects the line."""

    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor

    def paintEvent(self, event):
        self.editor.paint_numbers(event)

    def mousePressEvent(self, event):
        self.editor.select_lines(event.position().toPoint().y(), bool(event.modifiers() & M.ShiftModifier))

    def mouseMoveEvent(self, event):
        self.editor.select_lines(event.position().toPoint().y(), True)

    def wheelEvent(self, event):
        self.editor.wheelEvent(event)


class Editor(QPlainTextEdit):
    zoom_wanted = Signal(int)
    menu_wanted = Signal(QPoint)
    edited = Signal()               # the text changed, by anybody
    loaded = Signal()               # a large text is completely there

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QPlainTextEdit.Shape.NoFrame)
        self.setCursorWidth(2)
        self.setCenterOnScroll(False)
        self.setAcceptDrops(True)
        self.colors = None          # {role: color} from the theme
        self.formats, self.generation = [], 0
        self.doc_colors, self.lines = [], 1
        self.head = self.tail = 1 << 40     # lines at the start and the end that did not change since the last `take_text`
        self.matches, self.current_match = array("I"), -1
        self.unit, self.tabs, self.locked = 4, False, False
        self.loading = None
        self.numbers = Numbers(self)
        self.blockCountChanged.connect(self._fit_numbers)
        self.updateRequest.connect(self._scrolled)
        self.cursorPositionChanged.connect(self.mark)
        self.verticalScrollBar().valueChanged.connect(self.mark)
        self.document().contentsChange.connect(self._contents_changed)

    # -- text ----------------------------------------------------------------------------------------------------------
    def set_text(self, text):
        """Show a new text without a step to undo. A large one arrives in pieces, so that the window stays alive."""
        self.stop_loading()
        document = self.document()
        if len(text) <= 2 * PIECE:
            self.setPlainText(text)
            document.setModified(False)
            self.loaded.emit()
            return
        document.setUndoRedoEnabled(False)
        super().setReadOnly(True)
        cut = text.rfind("\n", 0, PIECE) + 1 or PIECE
        self.setPlainText(text[:cut])
        self.loading = (text, cut)
        QTimer.singleShot(0, self._load_more)

    def _load_more(self):
        if self.loading is None:
            return
        text, at = self.loading
        cut = at + PIECE
        if cut < len(text):
            cut = text.rfind("\n", at, cut) + 1 or cut
        cursor = QTextCursor(self.document())
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(text[at:cut])
        if cut < len(text):
            self.loading = (text, cut)
            QTimer.singleShot(0, self._load_more)
        else:
            self.stop_loading()
            self.document().setModified(False)
            self.loaded.emit()

    def stop_loading(self):
        if self.loading is not None:
            self.loading = None
            self.document().setUndoRedoEnabled(True)
            super().setReadOnly(self.locked)

    def text(self):
        """toPlainText() would turn no-break spaces into plain ones."""
        return self.document().toRawText().replace("\u2029", "\n")

    def take_text(self):
        """(text, unchanged lines at the start, at the end) since the last call."""
        head, tail, self.head, self.tail = self.head, self.tail, 1 << 40, 1 << 40
        return self.text(), head, tail

    def replace_text(self, new):
        """Change the text to `new` in one step to undo. Only what differs is touched, so the cursor and the view stay."""
        old = self.text()
        start = common_start(old, new)
        end = common_end(old, new, start)
        if start + end < max(len(old), len(new)):
            unit = units(old)
            self.replace_range(unit(start), unit(len(old) - end), new[start:len(new) - end])

    def replace_range(self, start, end, text):
        cursor = QTextCursor(self.document())
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(text)

    def lock(self, locked):
        self.locked = locked
        super().setReadOnly(locked or self.loading is not None)
        flags = Qt.TextInteractionFlag
        self.setTextInteractionFlags(flags.TextSelectableByMouse | flags.TextSelectableByKeyboard if locked else flags.TextEditorInteraction)

    def go_to(self, line, column=1):
        """Counted from 1. The line is shown in the middle."""
        block = self.document().findBlockByNumber(min(max(line, 1), self.blockCount()) - 1)
        cursor = self.textCursor()
        cursor.setPosition(block.position() + min(max(column, 1) - 1, block.length() - 1))
        self.setTextCursor(cursor)
        self.centerCursor()

    def select(self, start, end):
        cursor = self.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(cursor)
        if not self.viewport().rect().adjusted(0, 0, 0, -2 * self.fontMetrics().height()).contains(self.cursorRect()):
            self.centerCursor()

    # The clipboard gets exactly the text, without markup and with its no-break spaces.
    def createMimeDataFromSelection(self):
        data = QMimeData()
        data.setText(self.textCursor().selectedText().replace("\u2029", "\n"))
        return data

    def canInsertFromMimeData(self, source):
        return source.hasText() and not source.hasUrls()

    def insertFromMimeData(self, source):
        if source.hasText():
            self.insertPlainText(source.text().replace("\r\n", "\n").replace("\0", ""))
            self.ensureCursorVisible()

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.ignore()  # files go to the window
        else:
            super().dragEnterEvent(event)

    # -- look ----------------------------------------------------------------------------------------------------------
    def set_look(self, roles, colors, formats):
        self.colors, self.formats, self.generation = {**roles, **{f"syntax_{name}": color for name, color in colors.items()}}, formats, self.generation + 1
        self.mark()
        self.viewport().update()
        self.numbers.update()

    def set_font_size(self, size):
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        if not QFontInfo(font).fixedPitch():        # without a platform theme Qt may answer with the normal font
            font = QFont("monospace")
            font.setStyleHint(QFont.StyleHint.Monospace)
        font.setPointSizeF(size)
        self.setFont(font)
        self.numbers.setFont(font)
        self.set_indentation(self.tabs, self.unit)
        self._fit_numbers()

    def set_indentation(self, tabs, unit):
        self.tabs, self.unit = tabs, unit
        self.setTabStopDistance(QFontMetricsF(self.font()).horizontalAdvance(" ") * unit)

    def set_wrap(self, wrap):
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth if wrap else QPlainTextEdit.LineWrapMode.NoWrap)
        self.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)

    # -- line numbers --------------------------------------------------------------------------------------------------
    def _number_width(self):
        return round(self.fontMetrics().horizontalAdvance("9") * max(3, len(str(self.blockCount())))) + 26

    def _fit_numbers(self, *_):
        self.setViewportMargins(self._number_width(), 0, 0, 0)
        self._place_numbers()

    def _place_numbers(self):
        area = self.contentsRect()
        self.numbers.setGeometry(QRect(area.left(), area.top(), self._number_width(), area.height()))

    def _scrolled(self, area, moved):
        if moved:
            self.numbers.scroll(0, moved)
        else:
            self.numbers.update(0, area.y(), self.numbers.width(), area.height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_numbers()
        self.mark()

    def paint_numbers(self, event):
        painter = QPainter(self.numbers)
        painter.fillRect(event.rect(), QColor(self.colors["surface"]))
        current, quiet = QColor(self.colors["on_surface"]), QColor(self.colors["on_surface_variant"])
        quiet.setAlphaF(0.6)
        here, width, height = self.textCursor().blockNumber(), self.numbers.width() - 16, self.fontMetrics().height()
        block = self.firstVisibleBlock()
        top = self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        while block.isValid() and top <= event.rect().bottom():
            size = self.blockBoundingRect(block).height()
            if top + size >= event.rect().top():
                painter.setPen(current if block.blockNumber() == here else quiet)
                painter.drawText(QRectF(0, top, width, height), Qt.AlignmentFlag.AlignRight, str(block.blockNumber() + 1))
            top += size
            block = block.next()

    def select_lines(self, y, extend):
        block = self.cursorForPosition(QPoint(0, y)).block()
        cursor = self.textCursor()
        start = cursor.anchor() if extend else block.position()
        cursor.setPosition(start)
        end = block.next().position() if block.next().isValid() else block.position() + block.length() - 1
        cursor.setPosition(end if start <= block.position() else block.position(), QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(cursor)

    # -- colors --------------------------------------------------------------------------------------------------------
    def _contents_changed(self, position, removed, added):
        document = self.document()
        first = document.findBlock(position)
        count, line = document.blockCount(), first.blockNumber()
        # Qt reports the line end after the last line, too, when the whole text changes
        last = document.findBlock(min(position + added, document.characterCount() - 1)).blockNumber()
        new = last - line + 1
        old = max(1, new - (count - self.lines))
        self.head, self.tail = min(self.head, line), min(self.tail, count - 1 - last)
        self.lines = count
        if self.doc_colors:
            column, kept = position - first.position(), self.doc_colors[line] if line < len(self.doc_colors) else None
            if new == 1 and old == 1:
                moved = [shifted(kept, column, removed, added) if kept else kept]
            else:
                moved = [None] * new
                if kept:
                    moved[0] = shifted(kept, column, 1 << 30, 0)
                    if old == 1:
                        rest = position + added - document.findBlockByNumber(last).position()
                        moved[-1] = shifted(shifted(kept, 0, min(column + removed, 0xFFFF), 0), 0, 0, rest)
            self.doc_colors[line:line + old] = moved
        self.edited.emit()

    def forget_colors(self):
        self.doc_colors = []
        self.generation += 1
        self.viewport().update()

    def set_colors(self, first, lines):
        """From the worker, for the text as it is now."""
        if not self.doc_colors:
            self.doc_colors = [None] * self.blockCount()
        if first + len(lines) <= len(self.doc_colors):
            self.doc_colors[first:first + len(lines)] = lines
            top, bottom = self.visible_lines()
            if first <= bottom and first + len(lines) >= top:
                self.viewport().update()

    def visible_lines(self):
        first = self.firstVisibleBlock().blockNumber()
        return first, first + self.viewport().height() // max(1, self.fontMetrics().height()) + 1

    def paintEvent(self, event):
        """Give the visible lines their colors first. The state of a line remembers which ones it has."""
        block, colors = self.firstVisibleBlock(), self.doc_colors
        top, bottom = self.visible_lines()
        number, seed, empty = top, self.generation, zlib.crc32(b"", self.generation) & 0x7FFFFFFF
        while block.isValid() and number <= bottom:
            data = colors[number] if number < len(colors) else None
            state = zlib.crc32(data, seed) & 0x7FFFFFFF if data else empty
            if block.userState() != state and (data or block.userState() != -1):
                self._color(block, data)
                block.setUserState(state)
            block = block.next()
            number += 1
        super().paintEvent(event)

    def _color(self, block, data):
        ranges = []
        if data:
            values = memoryview(data).cast("H")
            for at in range(0, len(values), 3):
                span = QTextLayout.FormatRange()
                span.start, span.length, span.format = values[at], values[at + 1], self.formats[values[at + 2]]
                ranges.append(span)
        block.layout().setFormats(ranges)
        self.document().markContentsDirty(block.position(), block.length())

    # -- current line, brackets, matches -------------------------------------------------------------------------------
    def _selection(self, start, end, form):
        selection = QTextEdit.ExtraSelection()
        selection.cursor = QTextCursor(self.document())
        selection.cursor.setPosition(start)
        selection.cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        selection.format = form
        return selection

    def mark(self, *_):
        if not self.colors:
            return
        cursor, marks = self.textCursor(), []
        if not cursor.hasSelection() and not self.locked:
            line = QTextCharFormat()
            color = QColor(self.colors["surface_container"])
            line.setBackground(color)
            line.setProperty(QTextFormat.Property.FullWidthSelection, True)
            marks.append(self._selection(cursor.position(), cursor.position(), line))
        if self.matches:
            marks += self._visible_matches()
        pair = self.bracket_pair(cursor.position()) if not cursor.hasSelection() else None
        if pair:
            form = QTextCharFormat()
            form.setBackground(QColor(self.colors["secondary_container"]))
            form.setForeground(QColor(self.colors["on_secondary_container"]))
            marks += [self._selection(place, place + 1, form) for place in pair]
        self.setExtraSelections(marks)
        self.numbers.update()

    def _visible_matches(self):
        top, bottom = self.visible_lines()
        document = self.document()
        first, last = document.findBlockByNumber(top).position(), document.findBlockByNumber(min(bottom, self.blockCount() - 1))
        end, found = last.position() + last.length(), []
        starts = self.matches[::2] if len(self.matches) < 2000 else None
        at = bisect.bisect_left(starts, first) if starts is not None else self._match_from(first)
        plain, current = QTextCharFormat(), QTextCharFormat()
        color = QColor(self.colors["tertiary"])
        color.setAlphaF(0.3)
        plain.setBackground(color)
        current.setBackground(QColor(self.colors["tertiary"]))
        current.setForeground(QColor(self.colors["on_tertiary"]))
        for number in range(max(0, at - 1), len(self.matches) // 2):
            start, stop = self.matches[2 * number], self.matches[2 * number + 1]
            if start > end or len(found) > 2000:
                break
            found.append(self._selection(start, min(stop, document.characterCount() - 1), current if number == self.current_match else plain))
        return found

    def _match_from(self, position):
        """The number of the first match at or behind `position`."""
        low, high = 0, len(self.matches) // 2
        while low < high:
            middle = (low + high) // 2
            if self.matches[2 * middle] < position:
                low = middle + 1
            else:
                high = middle
        return low

    def set_matches(self, matches, current=-1):
        self.matches, self.current_match = matches, current
        self.mark()

    def bracket_pair(self, position):
        """The positions of the bracket at the cursor and of its partner. The one before the cursor counts first."""
        document = self.document()
        for place in (position - 1, position):
            char = document.characterAt(place) if place >= 0 else ""
            if char in BRACKETS or char in CLOSING:
                forward = char in BRACKETS
                other, step, depth = BRACKETS[char] if forward else CLOSING[char], 1 if forward else -1, 0
                block = document.findBlock(place)
                text, at, seen = block.text(), place - block.position(), 0
                if not text.isascii():  # Python and Qt may count differently
                    text = text.encode("utf-16-le", "surrogatepass")
                    text = "".join(chr(code) for code in memoryview(text).cast("H"))
                while seen < FAR:
                    while 0 <= at < len(text):
                        depth += (text[at] == char) - (text[at] == other)
                        if not depth:
                            return place, block.position() + at
                        at += step
                    seen += len(text) + 1
                    block = block.next() if forward else block.previous()
                    if not block.isValid():
                        break
                    text = block.text()
                    if not text.isascii():
                        text = "".join(chr(code) for code in memoryview(text.encode("utf-16-le", "surrogatepass")).cast("H"))
                    at = 0 if forward else len(text) - 1
        return None

    # -- keys ----------------------------------------------------------------------------------------------------------
    def keyPressEvent(self, event):
        key, modifiers = event.key(), event.modifiers() & ~M.KeypadModifier
        if self.isReadOnly():
            super().keyPressEvent(event)
        elif key == K.Key_Tab and modifiers == M.NoModifier:
            self.indent()
        elif key == K.Key_Backtab:
            self.unindent()
        elif key in (K.Key_Return, K.Key_Enter) and modifiers in (M.NoModifier, M.ShiftModifier):
            cursor = self.textCursor()  # Shift+Enter would insert another kind of line end
            block = self.document().findBlock(cursor.selectionStart())
            before = block.text()[:cursor.selectionStart() - block.position()]
            cursor.insertText("\n" + re.match(r"[ \t]*", before).group())
            self.setTextCursor(cursor)
            self.ensureCursorVisible()
        elif key == K.Key_Backspace and modifiers == M.NoModifier and self._back_to_stop():
            pass
        else:
            super().keyPressEvent(event)

    def _column(self, text):
        """How wide `text` at the start of a line is."""
        column = 0
        for char in text:
            column = (column // self.unit + 1) * self.unit if char == "\t" else column + 1
        return column

    def _back_to_stop(self):
        cursor = self.textCursor()
        before = cursor.block().text()[:cursor.positionInBlock()]
        if cursor.hasSelection() or not before or before.strip(" "):
            return False
        for _ in range((len(before) - 1) % self.unit + 1):
            cursor.deletePreviousChar()
        return True

    def _selected_blocks(self):
        cursor, document = self.textCursor(), self.document()
        first, last = document.findBlock(cursor.selectionStart()), document.findBlock(cursor.selectionEnd())
        if last != first and cursor.selectionEnd() == last.position():
            last = last.previous()
        return first, last

    def _change_lines(self, change):
        """Change the start of every selected line: `change(text)` gives (characters to remove, text to insert). One step to undo."""
        first, last = self._selected_blocks()
        start, end, lines = first.position(), last.position() + last.length() - 1, []
        block = first
        while block.isValid() and block.position() <= last.position():
            text = block.text()
            remove, insert = change(text)
            lines.append(insert + text[remove:])
            block = block.next()
        new, many = "\n".join(lines), last != first or self.textCursor().hasSelection()
        behind = end - self.textCursor().position()
        self.replace_range(start, end, new)
        cursor = self.textCursor()
        end = start + len(new.encode("utf-16-le", "surrogatepass")) // 2
        if many:
            cursor.setPosition(start)
            cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        else:
            cursor.setPosition(max(start, end - behind))
        self.setTextCursor(cursor)

    def indent(self):
        cursor = self.textCursor()
        first, last = self._selected_blocks()
        whole = cursor.hasSelection() and cursor.selectionEnd() - cursor.selectionStart() >= first.length() - 1 > 0
        if first == last and not whole:
            column = self._column(self.document().findBlock(cursor.selectionStart()).text()[:cursor.selectionStart() - first.position()])
            cursor.insertText("\t" if self.tabs else " " * (self.unit - column % self.unit))
            self.setTextCursor(cursor)
            self.ensureCursorVisible()
        else:
            step = "\t" if self.tabs else " " * self.unit
            self._change_lines(lambda text: (0, step if text.strip() else ""))

    def unindent(self):
        def change(text):
            if text.startswith("\t"):
                return 1, ""
            return min(self.unit, len(text) - len(text.lstrip(" "))), ""
        self._change_lines(change)

    def wheelEvent(self, event):
        if event.modifiers() & M.ControlModifier:
            if event.angleDelta().y():
                self.zoom_wanted.emit(1 if event.angleDelta().y() > 0 else -1)
            event.accept()
        else:
            super().wheelEvent(event)

    def contextMenuEvent(self, event):
        if event.reason() == event.Reason.Mouse and not self.textCursor().hasSelection():
            self.setTextCursor(self.cursorForPosition(event.pos()))
        self.menu_wanted.emit(event.globalPos() if event.reason() == event.Reason.Mouse else self.viewport().mapToGlobal(self.cursorRect().bottomLeft()))
