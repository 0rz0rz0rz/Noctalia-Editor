"""Bytes to text and back without losing one of them. No Qt, no writing: see save.py for that.

The editor works with "\\n" only. What the file used instead (encoding, byte order mark, line endings, also mixed ones) is kept
beside the text, and `encode` puts it back. Reading always checks that encoding the text again gives the same bytes; if it
does not, the file is opened read-only.
"""

import bisect
import codecs
import difflib
import hashlib
import os
import re
import stat
from array import array
from dataclasses import dataclass, field, replace

MAX_SIZE = 300 << 20        # larger files are not opened
MEMORY_PER_BYTE = 15        # what the text widget needs, measured with 50 MB
LONG_LINE = 50_000          # characters; Qt needs over 20 ms per key press for more
CUT = 2_000                 # where such lines are cut for looking at them
SAMPLE = 256 << 10
MIXED = "mixed"
ENDING = re.compile("\r\n|\n|\r|\u2029")  # Qt also ends a line at U+2029, so it counts as an ending here
BOMS = ((codecs.BOM_UTF8, "utf-8"), (codecs.BOM_UTF32_LE, "utf-32-le"), (codecs.BOM_UTF32_BE, "utf-32-be"),
        (codecs.BOM_UTF16_LE, "utf-16-le"), (codecs.BOM_UTF16_BE, "utf-16-be"))
UNTYPABLE = ("\ufdd0", "\ufdd1")  # Qt uses them for itself and would turn them into line ends
# What German, French, Spanish, Nordic … texts use beyond ASCII. Seen as Windows-1252, other encodings look like "¿ó³æ".
WESTERN = set("äöüÄÖÜßéèêëÉÈÊàâáãåÀÂÁÃÅæÆçÇîïíÎÏÍñÑôóõòøÔÓÕØœŒùûúÙÛÚ€„“”‚‘’–—…«»°§²³µ·©®™¡¿ºª£×±½¼¾†•‰\u00a0")


class ReadError(Exception):
    """`key` is a text in translations/en.json."""

    def __init__(self, key, **values):
        super().__init__(key)
        self.key, self.values = key, values


@dataclass(frozen=True)
class Format:
    """How the text is written into the file."""

    encoding: str = "utf-8"
    bom: bytes = b""
    ending: str = "\n"      # "\n", "\r\n", "\r", "\u2029" or MIXED


@dataclass
class Content:
    """A file as it was read."""

    text: str               # with "\n" only
    format: Format
    revision: str           # SHA-256 of the bytes, or "missing"
    endings: list = field(default_factory=list)  # one per line end, only for MIXED
    size: int = 0
    locked: str = ""        # why it is read-only: a text key, or ""
    cut: bool = False       # long lines were cut to show them


def revision_of(data):
    return hashlib.sha256(data).hexdigest()


def available_memory():
    try:
        with open("/proc/meminfo", encoding="ascii") as handle:
            return int(re.search(r"MemAvailable:\s+(\d+)", handle.read()).group(1)) << 10
    except (OSError, AttributeError, ValueError):
        return 1 << 62


def read_bytes(path):
    """The bytes of a regular file. Opening a pipe or a device could block for ever, so they are refused."""
    try:
        handle = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOCTTY | os.O_CLOEXEC)
    except FileNotFoundError:
        raise ReadError("error.missing") from None
    except PermissionError:
        raise ReadError("error.permission") from None
    except OSError as error:
        raise ReadError("error.read", reason=error.strerror or str(error)) from None
    info = os.fstat(handle)
    if not stat.S_ISREG(info.st_mode):
        os.close(handle)
        raise ReadError("error.folder" if stat.S_ISDIR(info.st_mode) else "error.special")
    with os.fdopen(handle, "rb") as source:
        limit = min(MAX_SIZE, available_memory() // MEMORY_PER_BYTE)
        if info.st_size > limit:
            raise ReadError("error.large", size=info.st_size)
        try:
            data = source.read(limit + 1)  # files in /proc say 0 and have content
        except (OSError, MemoryError) as error:
            raise ReadError("error.read", reason=getattr(error, "strerror", None) or str(error)) from None
    if len(data) > limit:
        raise ReadError("error.large", size=len(data))
    return data


def _binary(text):
    """Too many control characters for a text. Escape sequences in logs are fine."""
    sample = text[:SAMPLE]
    odd = sum(sample.count(chr(code)) for code in range(32) if code not in (8, 9, 10, 12, 13, 27))
    return "\0" in sample or odd * 100 > len(sample)


def _try(data, encoding):
    try:
        return data.decode(encoding)
    except (UnicodeError, LookupError):
        return None


def _wide(data):
    """UTF-16 or UTF-32 without a byte order mark: the zero bytes of Latin letters are all in the same places."""
    sample = data[:SAMPLE & ~3]
    if len(data) % 2:
        return None
    zeros = [sample[place::4].count(0) * 4 / max(1, len(sample)) for place in range(4)]
    if len(data) % 4 == 0 and min(zeros[1:]) > 0.7 and zeros[0] < 0.1:
        order = ("utf-32-le",)
    elif len(data) % 4 == 0 and min(zeros[:3]) > 0.7 and zeros[3] < 0.1:
        order = ("utf-32-be",)
    elif min(zeros[1], zeros[3]) > 0.4 and max(zeros[0], zeros[2]) < 0.1:
        order = ("utf-16-le",)
    elif min(zeros[0], zeros[2]) > 0.4 and max(zeros[1], zeros[3]) < 0.1:
        order = ("utf-16-be",)
    else:
        return None
    text = _try(data, order[0])
    return order[0] if text is not None and not _binary(text) else None


GUESSES = ["cp1250", "iso8859_2", "cp1251", "koi8_r", "cp1253", "cp1254", "cp1255", "cp1256", "cp1257", "cp1258", "cp932", "euc_jp", "cp949", "gb18030",
           "big5", "cp437", "cp850", "iso2022_jp", "cp866", "mac_cyrillic"]


def _guess(data):
    """The encoding of bytes that are not UTF-8."""
    sample = data[:SAMPLE]
    if b"\n" in sample and len(data) > SAMPLE:
        sample = sample[:sample.rindex(b"\n") + 1]
    western = _try(sample, "cp1252")
    if western is not None and {char for char in western if ord(char) > 127} <= WESTERN:
        return "cp1252"
    from charset_normalizer import from_bytes  # only here: importing it takes 30 ms
    best = from_bytes(sample, cp_isolation=GUESSES).best()
    if best is not None:
        name = codecs.lookup(best.encoding).name
        if name not in ("ascii", "utf-8"):
            return name
    return "cp1252" if western is not None else "iso8859-1"


def detect(data):
    """(encoding, byte order mark, lossless?) of `data`; ReadError when it is no text."""
    for bom, encoding in BOMS:
        if data.startswith(bom):
            text = _try(data[len(bom):], encoding)
            if text is not None and not _binary(text):
                return encoding, bom, True
            text = data[len(bom):][:SAMPLE].decode(encoding, "replace")
            if text.count("\ufffd") * 3 < len(text) and not _binary(text):
                return encoding, bom, False     # the mark is no accident, only a few places are broken
    if b"\0" in data:
        encoding = _wide(data)
        if encoding is None:
            raise ReadError("error.binary")
        return encoding, b"", True
    text = _try(data, "utf-8")
    if text is not None:
        if _binary(text):
            raise ReadError("error.binary")
        return "utf-8", b"", True
    if _binary(data[:SAMPLE].decode("latin-1")):
        raise ReadError("error.binary")
    # UTF-8 with a few broken places, or something else? Other encodings hardly ever form valid UTF-8 characters.
    sample = data[:SAMPLE].decode("utf-8", "replace")
    broken = sample.count("\ufffd")
    if sum(1 for char in sample if ord(char) > 127) - broken > broken or not broken:
        return "utf-8", b"", False
    return _guess(data), b"", True


def split_endings(text):
    """(text with "\\n" only, ending, list of endings if they are mixed)"""
    if "\r" not in text and "\u2029" not in text:
        return text, "\n", []
    pairs = text.count("\r\n")
    if "\u2029" not in text and pairs == text.count("\r") == text.count("\n"):
        return text.replace("\r\n", "\n"), "\r\n", []
    endings = ENDING.findall(text)
    plain = ENDING.sub("\n", text)
    if len(set(endings)) == 1:
        return plain, endings[0], []
    return plain, MIXED, endings


def decode(data, encoding=None):
    """A Content from bytes. `encoding`: chosen by the user instead of detected."""
    if encoding is None:
        encoding, bom, lossless = detect(data)
    else:
        bom = next((mark for mark, name in BOMS if data.startswith(mark) and name == encoding), b"")
        lossless = _try(data[len(bom):], encoding) is not None
    body = data[len(bom):]
    raw = _try(body, encoding) if lossless else None
    if raw is None:     # the guess was made with the start of the file
        raw, lossless = body.decode(encoding, "replace"), False
    text, ending, endings = split_endings(raw)
    content = Content(text, Format(encoding, bom, ending), revision_of(data), endings, len(data))
    if not lossless:
        content.locked = "locked.encoding"
    elif any(char in text for char in UNTYPABLE):
        content.locked = "locked.characters"
    elif encode(text, content.format, content) != data:
        content.locked = "locked.encoding"  # such as Japanese escape sequences that can be written in several ways
    return content


def cut_long_lines(content):
    """Qt lays out a whole line at every key press. A file with a huge one can only be looked at, with that line cut."""
    if longest_line(content.text) <= LONG_LINE:
        return content
    lines = []
    for line in content.text.split("\n"):
        if len(line) <= LONG_LINE:
            lines.append(line)
        else:
            lines += [line[at:at + CUT] for at in range(0, len(line), CUT)]
    return replace(content, text="\n".join(lines), locked=content.locked or "locked.long", cut=True)


def longest_line(text):
    longest, start = 0, 0
    # Jump from candidate to candidate: a line longer than LONG_LINE has no "\n" in that many characters.
    while start < len(text):
        end = text.rfind("\n", start, start + LONG_LINE + 1)
        if end < 0:
            stop = text.find("\n", start)
            stop = len(text) if stop < 0 else stop
            longest = max(longest, stop - start)
            start = stop + 1
        else:
            start = end + 1
    return longest


def read(path, encoding=None):
    return cut_long_lines(decode(read_bytes(path), encoding))


def _common(ending_list):
    return max(("\n", "\r\n", "\r", "\u2029"), key=ending_list.count)


def _aligned_endings(text, content):
    """The endings for an edited text with mixed ones: lines that are still there keep theirs, a new line takes that of the
    line above it."""
    old, new = content.text.split("\n"), text.split("\n")
    count, kept = len(new) - 1, content.endings
    head = 0
    while head < min(len(old), len(new)) and old[head] == new[head]:
        head += 1
    tail = 0
    while tail < min(len(old), len(new)) - head and old[-1 - tail] == new[-1 - tail]:
        tail += 1
    result = [None] * len(new)
    result[:head] = [*kept, None][:head]
    if tail:
        result[len(new) - tail:] = [*kept, None][len(old) - tail:]
    middle_old, middle_new = old[head:len(old) - tail], new[head:len(new) - tail]
    if middle_old and middle_new:
        if len(middle_old) == len(middle_new):
            result[head:head + len(middle_new)] = [*kept, None][head:head + len(middle_new)]
        elif len(middle_old) + len(middle_new) < 20_000:
            for one, two, size in difflib.SequenceMatcher(None, middle_old, middle_new, autojunk=False).get_matching_blocks():
                result[head + two:head + two + size] = [*kept, None][head + one:head + one + size]
    before = kept[0] if kept else "\n"
    for place in range(count):
        ending = result[place] or before
        if ending == "\n" and before == "\r" and place and not new[place]:
            ending = "\r"  # or the two would become one "\r\n", and the empty line between them would be gone
        before = result[place] = ending
    return result[:count]


def join_endings(text, form, content=None):
    """The text with the line endings of the file."""
    if form.ending != MIXED:
        return text if form.ending == "\n" else text.replace("\n", form.ending)
    if content is None or not content.endings:
        return text
    endings = content.endings if text == content.text else _aligned_endings(text, content)
    lines = text.split("\n")
    return "".join(part for pair in zip(lines, [*endings, ""], strict=True) for part in pair)


def encode(text, form, content=None):
    """The bytes for the file; UnicodeEncodeError when the encoding has no place for a character. `content` is what was read,
    for files with mixed line endings."""
    return form.bom + join_endings(text, form, content).encode(form.encoding)


def missing_characters(text, encoding):
    """Up to five characters that `encoding` can't write."""
    found = []
    for char in dict.fromkeys(text):
        try:
            char.encode(encoding)
        except UnicodeError:
            found.append(char)
            if len(found) == 5:
                break
    return found


def indentation(text):
    """("tab" or "space", width) as the text uses it, or None when it has no indented lines."""
    tabs, steps, before = 0, {}, 0
    for line in text[:200_000].split("\n")[:3000]:
        body = line.lstrip(" \t")
        if not body or body[0] in "*#":  # comments are often aligned by one space
            continue
        if line[0] == "\t":
            tabs += 1
            continue
        spaces = len(line) - len(line.lstrip(" "))
        if spaces - before in (2, 3, 4, 8):
            steps[spaces - before] = steps.get(spaces - before, 0) + 1
        before = spaces
    if tabs and tabs >= sum(steps.values()):
        return "tab", 4
    if steps:
        return "space", max(steps, key=steps.get)
    return None


def line_starts(text):
    starts, position = array("q", [0]), text.find("\n")
    while position >= 0:
        starts.append(position + 1)
        position = text.find("\n", position + 1)
    return starts


def common_start(one, two):
    """How many characters are the same at the start. Compares large pieces first."""
    size, position = min(len(one), len(two)), 0
    step = 1 << 16
    while step:
        while position + step <= size and one[position:position + step] == two[position:position + step]:
            position += step
        step //= 4
    return position


def common_end(one, two, taken):
    size, position = min(len(one), len(two)) - taken, 0
    step = 1 << 16
    while step:
        while position + step <= size and one[len(one) - position - step:len(one) - position] == two[len(two) - position - step:len(two) - position]:
            position += step
        step //= 4
    return position


def units(text):
    """A function from Python's positions to those of Qt, which counts characters beyond U+FFFF as two."""
    if text.isascii() or max(text, default="") <= "\uffff":
        return lambda position: position
    wide = [match.start() for match in re.finditer("[\U00010000-\U0010ffff]", text)]
    return lambda position: position + bisect.bisect_left(wide, position)
