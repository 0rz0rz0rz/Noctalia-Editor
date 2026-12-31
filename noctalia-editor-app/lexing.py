"""Colors for a text that is being edited. Used by the worker process only.

Pygments reads a text from its start. For most languages, though, all it knows at the start of a line is its stack of states. This
module remembers that stack every few lines ("checkpoint"), starts again at the last one before an edit, and stops as soon as it
meets a checkpoint behind the edit with the same stack: from there on, nothing can have changed. The loop in `tokens` does what
RegexLexer.get_tokens_unprocessed of Pygments does, but can begin in the middle.

The result for a line is a bytes object with three unsigned 16 bit numbers per colored piece: start, length (both in the UTF-16
units that Qt counts in) and kind.
"""

import bisect
from array import array

from pygments.lexer import RegexLexer
from pygments.token import Comment, Error, Generic, Keyword, Literal, Name, Number, Operator, Punctuation, String, Text, Whitespace, _TokenType

from textfile import common_end, common_start, line_starts

KINDS = ("", "comment", "string", "number", "keyword", "type", "function", "constant", "attribute", "tag", "operator", "heading",
         "emphasis", "strong", "inserted", "deleted", "error", "special", "escape", "link")
KIND = {name: number for number, name in enumerate(KINDS)}
PARTS = {
    Text: "", Whitespace: "", Punctuation: "", Error: "", Name: "", Operator: "operator", Operator.Word: "keyword",
    Comment: "comment", Comment.Preproc: "special", Comment.PreprocFile: "string", Comment.Hashbang: "comment",
    String: "string", String.Escape: "escape", String.Interpol: "escape", String.Regex: "escape", String.Symbol: "constant", String.Other: "link",
    Number: "number", Literal: "number", Literal.Date: "number", Keyword: "keyword", Keyword.Type: "type", Keyword.Constant: "constant", Keyword.Namespace: "special",
    Name.Function: "function", Name.Builtin: "function", Name.Builtin.Pseudo: "constant", Name.Class: "type", Name.Namespace: "type", Name.Exception: "type",
    Name.Constant: "constant", Name.Attribute: "attribute", Name.Property: "attribute", Name.Tag: "tag", Name.Decorator: "special",
    Name.Entity: "escape", Name.Label: "link", Name.Variable: "attribute", Name.Variable.Magic: "constant",
    Generic.Heading: "heading", Generic.Subheading: "heading", Generic.Emph: "emphasis", Generic.Strong: "strong", Generic.EmphStrong: "strong",
    Generic.Inserted: "inserted", Generic.Deleted: "deleted", Generic.Error: "deleted", Generic.Traceback: "deleted", Generic.Prompt: "special",
}
STEP = 40           # lines between two checkpoints
LONGEST = 5_000     # characters; longer lines stay without colors, they would make Qt slow
_kinds = {}


def kind_of(token):
    number = _kinds.get(token)
    if number is None:
        part = token
        while part not in PARTS and part.parent is not None:
            part = part.parent
        number = _kinds[token] = KIND[PARTS.get(part, "")]
    return number


def tokens(lexer, text, position, stack, checkpoint):
    """Like RegexLexer.get_tokens_unprocessed, from `position` with `stack`. Calls checkpoint(position, stack) at the start of
    lines, and ends when it returns True."""
    rules = lexer._tokens
    stack = list(stack)
    current = rules[stack[-1]]
    length = len(text)
    while position < length:
        if (not position or text[position - 1] == "\n") and checkpoint(position, stack):
            return
        for match_here, action, new_state in current:
            match = match_here(text, position)
            if match:
                if action is not None:
                    if type(action) is _TokenType:
                        yield position, action, match.group()
                    else:
                        yield from action(lexer, match)
                position = match.end()
                if new_state is not None:
                    if isinstance(new_state, tuple):
                        for state in new_state:
                            if state == "#pop":
                                if len(stack) > 1:
                                    stack.pop()
                            elif state == "#push":
                                stack.append(stack[-1])
                            else:
                                stack.append(state)
                    elif isinstance(new_state, int):
                        if abs(new_state) >= len(stack):
                            del stack[1:]
                        else:
                            del stack[new_state:]
                    elif new_state == "#push":
                        stack.append(stack[-1])
                    current = rules[stack[-1]]
                break
        else:
            if text[position] == "\n":
                stack = ["root"]
                current = rules["root"]
                yield position, Whitespace, "\n"
            else:
                yield position, Error, text[position]
            position += 1


class Document:
    """The text of one tab with its checkpoints."""

    def __init__(self, lexer, step=STEP):
        self.lexer, self.step = lexer, step
        self.text, self.starts = "", array("q", [0])
        self.points = []    # [(position, stack)] in order
        self.complete = True
        self.resumable = type(lexer).get_tokens_unprocessed is RegexLexer.get_tokens_unprocessed

    def update(self, text, head=1 << 40, tail=1 << 40):
        """Take a new text; yields (first line, [bytes per line]) for the lines whose colors may have changed, in order. The
        caller may stop asking and call `stopped`; then the next update starts there.

        `head`, `tail`: how many lines at the start and the end the caller still has colors for. The texts alone don't tell:
        after pasting a copy of a line above it, either of the two could be the new one."""
        old, points = self.text, self.points
        self.text, self.starts = text, line_starts(text)
        count = len(self.starts)
        same = min(common_start(old, text), self.starts[min(head, count - 1)])
        rest = common_end(old, text, same)
        if tail < count:
            rest = min(rest, len(text) - self.starts[count - tail] if tail else 0)
        if not self.resumable:
            self.points = []
            return self._lines(self.lexer.get_tokens_unprocessed(text), 0)
        # One line of margin: rules may look at what follows. What looks further is put right by `everything`.
        before = text.rfind("\n", 0, same)
        safe = text.rfind("\n", 0, before) + 1 if before > 0 else 0
        keep = bisect.bisect_right(points, safe, key=lambda point: point[0])
        moved = len(text) - len(old)
        after = {position + moved: stack for position, stack in points[keep:] if position > len(old) - rest}
        if not self.complete:  # then lines behind the last point have no colors yet
            after = {}
        self.points, self.complete = points[:keep], True
        return self._resume(after)

    def everything(self):
        """All lines, without the shortcuts: a comment that was closed just now may have been opened far above."""
        if not self.resumable:
            return self._lines(self.lexer.get_tokens_unprocessed(self.text), 0)
        self.points, self.complete = [], True
        return self._resume({})

    def stopped(self, line):
        """The caller stopped asking and has the colors up to `line` only."""
        if line < len(self.starts):
            self.complete = False
            self.points = [point for point in self.points if point[0] <= self.starts[line]]

    def _resume(self, after):
        position, stack = self.points.pop() if self.points else (0, ("root",))
        line = bisect.bisect_right(self.starts, position) - 1
        last = [line - self.step]
        ends = [None]

        def checkpoint(position, stack):
            line = bisect.bisect_right(self.starts, position) - 1
            state = tuple(stack)
            if after.get(position) == state:
                self.points += [(place, one) for place, one in after.items() if place >= position]
                ends[0] = line
                return True
            if line - last[0] >= self.step:
                last[0] = line
                self.points.append((position, state))
            return False
        return self._lines(tokens(self.lexer, self.text, position, stack, checkpoint), line, ends)

    def _lines(self, found, first, ends=None):
        """Sort tokens into lines. Pieces of 200 lines, so that the visible ones don't wait for the rest."""
        text, starts = self.text, self.starts
        wide = not text.isascii() and max(text, default="") > "\uffff"
        line, done = first, []
        current = array("H")
        count = len(starts)
        limit = starts[line + 1] if line + 1 < count else len(text) + 1
        for position, token, value in found:
            kind = kind_of(token)
            end = position + len(value)
            while position >= limit:
                done.append(self._finish(current, line, wide))
                current = array("H")
                line += 1
                limit = starts[line + 1] if line + 1 < count else len(text) + 1
                if len(done) >= 200:
                    yield line - len(done), done
                    done = []
            while kind and position < end:
                stop = min(end, limit - 1)
                begin = position - starts[line]
                if stop > position and stop - starts[line] <= LONGEST and begin >= 0:
                    if current and current[-1] == kind and current[-3] + current[-2] == begin:
                        current[-2] += stop - position
                    else:
                        current.extend((begin, stop - position, kind))
                if end < limit:
                    break
                position = limit
                done.append(self._finish(current, line, wide))
                current = array("H")
                line += 1
                limit = starts[line + 1] if line + 1 < count else len(text) + 1
                if len(done) >= 200:
                    yield line - len(done), done
                    done = []
        stop = ends[0] if ends and ends[0] is not None else count
        while line < stop:
            done.append(self._finish(current, line, wide))
            current = array("H")
            line += 1
        if done:
            yield line - len(done), done

    def _finish(self, current, line, wide):
        if wide and current:
            start = self.starts[line]
            body = self.text[start:start + LONGEST]
            if max(body.split("\n", 1)[0], default="") > "\uffff":
                units = array("I", [0])
                for char in body:
                    units.append(units[-1] + (2 if char > "\uffff" else 1))
                for place in range(0, len(current), 3):
                    begin, stop = current[place], current[place] + current[place + 1]
                    current[place], current[place + 1] = units[begin], units[stop] - units[begin]
        return current.tobytes()
