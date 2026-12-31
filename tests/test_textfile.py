"""Reading and encoding: what was not edited stays the same, byte for byte."""

import os
import random
import unittest

import sandbox  # noqa: F401  (first: it sets up the paths)
from sandbox import folder

import textfile
from textfile import MIXED, ReadError, decode, encode

GERMAN = "# Größe für Köln\nStraße = \"Übung\"\n"


def same(content):
    return encode(content.text, content.format, content)


class RoundTripTests(unittest.TestCase):
    def check(self, data, encoding, ending="\n", bom=b"", text=None):
        content = decode(data)
        self.assertEqual((content.format.encoding, content.format.ending, content.format.bom, content.locked), (encoding, ending, bom, ""))
        self.assertEqual(same(content), data)
        if text is not None:
            self.assertEqual(content.text, text)
        return content

    def test_encodings(self):
        self.check(b"", "utf-8", text="")
        self.check(b"a", "utf-8", text="a")
        self.check(GERMAN.encode(), "utf-8", text=GERMAN)
        self.check(GERMAN.encode("latin-1"), "cp1252", text=GERMAN)
        self.check("Preis: 5 € – „gut“".encode("cp1252"), "cp1252", text="Preis: 5 € – „gut“")
        self.check("Le café est fermé à Noël, où êtes-vous ?".encode("cp1252"), "cp1252")
        self.check("name = Müller\n".encode("cp1252"), "cp1252")
        self.check(("Привет, как дела? Это обычный текст.\n" * 3).encode("cp1251"), "cp1251")
        self.check(("これは日本語のテキストです。設定ファイル。\n" * 3).encode("cp932"), "cp932")

    def test_byte_order_marks(self):
        for bom, encoding in textfile.BOMS:
            self.check(bom + GERMAN.encode(encoding), encoding, bom=bom, text=GERMAN)
            self.check(bom, encoding, bom=bom, text="")

    def test_utf16_without_a_mark(self):
        for encoding in ("utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be"):
            self.check(GERMAN.encode(encoding), encoding, text=GERMAN)

    def test_line_endings(self):
        for ending in ("\n", "\r\n", "\r", "\u2029"):
            for encoding in ("utf-8", "utf-16-le"):
                data = textfile.codecs.BOM_UTF16_LE if encoding == "utf-16-le" else b""
                data += f"a{ending}{ending}b {ending}".encode(encoding)
                self.assertEqual(decode(data).format.ending, ending)
                self.assertEqual(decode(data).text, "a\n\nb \n")
                self.assertEqual(same(decode(data)), data)

    def test_spaces_and_the_last_line_stay(self):
        for data in (b"a  \t\n\n\n", b"\tkey\t= 1  ", b"\n", b"\r\n", b"\r", b" ", "a\u00a0b\u2028c\x0c\x1b[0m\ufeff\n".encode()):
            self.assertEqual(same(decode(data)), data)

    def test_random_mixed_files(self):
        rng = random.Random(5)
        for _ in range(500):
            data = "".join(rng.choice(["a", "ä", " ", "\t", "\n", "\r\n", "\r", "\u2029", "x = 1", "😀"]) for _ in range(rng.randrange(1, 40))).encode()
            content = decode(data)
            self.assertEqual((same(content), content.locked), (data, ""))

    def test_edits_keep_the_other_mixed_endings(self):
        content = decode(b"one\r\ntwo\nthree\rfour\nfive\r\nsix")
        self.assertEqual(content.format.ending, MIXED)

        def edited(text):
            return encode(text, content.format, content)
        self.assertEqual(edited("one\ntwo\nTHREE\nfour\nfive\nsix"), b"one\r\ntwo\nTHREE\rfour\nfive\r\nsix")
        self.assertEqual(edited("one\ntwo\nfour\nfive\nsix"), b"one\r\ntwo\nfour\nfive\r\nsix")
        self.assertEqual(edited("one\nnew\ntwo\nthree\nfour\nfive\nsix"), b"one\r\nnew\r\ntwo\nthree\rfour\nfive\r\nsix")
        self.assertEqual(edited("one\ntwo\nthree\nfour\nfive\nsix\n"), b"one\r\ntwo\nthree\rfour\nfive\r\nsix\r\n")
        self.assertEqual(edited(""), b"")
        self.assertEqual(edited("one\ntwo\nx\ny\nfive\nsix"), b"one\r\ntwo\nx\ry\nfive\r\nsix")
        self.assertEqual(edited("a\none\ntwo\nq\nfour\nz\nfive\nsix"), b"a\r\none\r\ntwo\nq\nfour\nz\nfive\r\nsix")

    def test_random_edits_never_lose_text(self):
        rng = random.Random(6)
        for _ in range(500):
            parts = [rng.choice("abc") + rng.choice(["\n", "\r\n", "\r"]) for _ in range(rng.randrange(2, 15))]
            content = decode("".join(parts).encode())
            lines = content.text.split("\n")
            for _ in range(rng.randrange(1, 4)):
                place = rng.randrange(len(lines) + 1)
                lines[place:place + rng.randrange(3)] = [rng.choice("abcxyz") for _ in range(rng.randrange(3))]
            text = "\n".join(lines)
            self.assertEqual(decode(encode(text, content.format, content), "utf-8").text, text)


class RefusedTests(unittest.TestCase):
    def test_damaged_text_is_read_only(self):
        content = decode("Zeile äöü\nkaputt: ".encode() + b"\xff\xfe\x80" + " und weiter ß\n".encode())
        self.assertEqual((content.format.encoding, content.locked), ("utf-8", "locked.encoding"))
        self.assertIn("\ufffd", content.text)

    def test_several_ways_to_write_the_same(self):
        data = b"\x1b$B\x1b(B" + "日本".encode("iso2022_jp")
        self.assertEqual(decode(data, "iso2022_jp").locked, "locked.encoding")
        self.assertEqual(decode(b"+AGE-", "utf-7").locked, "locked.encoding")

    def test_characters_that_qt_cant_keep(self):
        self.assertEqual(decode("a\ufdd0b".encode()).locked, "locked.characters")

    def test_the_chosen_encoding(self):
        self.assertEqual(decode("ä".encode(), "cp1252").text, "Ã¤")
        self.assertEqual(decode(b"\xe4", "utf-8").locked, "locked.encoding")
        self.assertEqual(decode(b"\xe4", "iso8859-1").text, "ä")

    def test_binary(self):
        for data in (b"\x7fELF\x02\x01\x01\0\0\0", bytes(range(256)) * 20, b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR", b"abc\0def", random.Random(1).randbytes(5000)):
            with self.assertRaises(ReadError) as caught:
                decode(data)
            self.assertEqual(caught.exception.key, "error.binary")

    def test_what_is_no_file(self):
        here = folder("read")
        os.mkfifo(here / "pipe")
        (here / "secret").write_text("x")
        (here / "secret").chmod(0)
        for path, key in ((here, "error.folder"), (here / "pipe", "error.special"), ("/dev/zero", "error.special"),
                          (here / "none", "error.missing"), (here / "secret", "error.permission")):
            with self.assertRaises(ReadError) as caught:
                textfile.read(path)
            self.assertEqual(caught.exception.key, key)

    def test_huge(self):
        path = folder("read") / "huge"
        with open(path, "wb") as out:
            out.truncate(textfile.MAX_SIZE + 1)
        with self.assertRaises(ReadError) as caught:
            textfile.read(path)
        self.assertEqual(caught.exception.key, "error.large")

    def test_files_that_say_zero(self):
        self.assertIn("MemTotal", textfile.read("/proc/meminfo").text)

    def test_long_lines_are_cut_and_read_only(self):
        limit = textfile.LONG_LINE
        self.assertFalse(textfile.cut_long_lines(decode(b"x" * limit + b"\n" + b"y" * limit)).cut)
        content = textfile.cut_long_lines(decode(b"a\n" + b"x" * (limit + 1) + b"\nb"))
        self.assertEqual((content.cut, content.locked), (True, "locked.long"))
        self.assertLessEqual(max(map(len, content.text.split("\n"))), textfile.CUT)
        self.assertEqual(content.text.replace("\n", ""), "a" + "x" * (limit + 1) + "b")


class IndentationTests(unittest.TestCase):
    def test_indentation(self):
        self.assertEqual(textfile.indentation("a:\n  b:\n    c\n  d\n"), ("space", 2))
        self.assertEqual(textfile.indentation("a:\n    b:\n        c\n"), ("space", 4))
        self.assertEqual(textfile.indentation("a:\n\tb\n\t\tc\n"), ("tab", 4))
        self.assertIsNone(textfile.indentation("a\nb\n"))
        self.assertIsNone(textfile.indentation("/*\n * x\n */\n"))


if __name__ == "__main__":
    unittest.main()
