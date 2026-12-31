"""The worker process: languages, colors, searching and the preview. Without a window."""

import random
import re
import signal
import subprocess
import sys
import time
import unittest

import sandbox  # noqa: F401
from sandbox import APP, ROOT

import languages
import lexers
import lexing
import preview
import worker
from pygments.lexer import RegexLexer

SAMPLES = {
    "python": 'import os\n\n\ndef f(a, b=1):\n    """Doc\n    string"""\n    # note\n    return f"{a!r} {b:>3}" + \'x\'\n\n\nclass A(object):\n    x = 0x1f\n',
    "c": '#include <stdio.h>\n/* a\n b */\nint main(void) {\n  // x\n  printf("%d\\n", 12);\n  return 0;\n}\n',
    "ini": "[a]\n# c\nkey = value\nother: 12\n", "toml": '[a.b]\nx = """\nmany\nlines\n"""\ny = [1, 2] # c\n', "bash": 'for f in *; do\n  echo "$f" $(ls "x")\ndone <<EOF\nabc\nEOF\n',
    "html": '<p class="a">x</p>\n<script>\nlet a = 1; // c\n</script>\n<style>a { b: c }</style>\n', "kdl": 'node "a" k=1 {\n  /* x\n y */ child true // c\n}\n',
    "yaml": "a:\n  - b: 1\n  - |\n    text\n    more\nc: 'd'\n", "css": "a { color: #fff; }\n/* x */\n@media x { b { c: 1px } }\n", "conf": "a = 1\nb 2\n# c\n[d]\n",
    "markdown": "# A\n\ntext **b** `c`\n\n```python\nx = 1\n```\n- [ ] a\n", "log": "2026-01-02 10:11:12 ERROR x[12]: failed a=1\nJan  3 10:11:12 b info\n",
    "csv": 'a,b,c\n1,"x ""y"" z",3\n,,\n', "fstab": "# x\nUUID=1-2 / btrfs rw,subvol=/@ 0 0\n/dev/sda1 /boot vfat defaults 0 2\n", "json": '{"a": [1, true, null],\n "b": "c"}\n',
}


def colors(alias, text):
    """The colors of a fresh document, one entry per line."""
    found = [None] * (text.count("\n") + 1)
    for first, lines in lexing.Document(languages.lexer_for(alias)).update(text):
        found[first:first + len(lines)] = lines
    return found


def spans(data):
    values = memoryview(data).cast("H")
    return [(values[at], values[at + 1], lexing.KINDS[values[at + 2]]) for at in range(0, len(values), 3)]


class ColorTests(unittest.TestCase):
    def test_every_language_can_be_chosen(self):
        listed = languages.everything()
        self.assertGreater(len(listed), 600)
        text = "".join(SAMPLES.values()) + "ä 😀 \"\n"
        for _, alias in listed:
            lexer = languages.lexer_for(alias)
            if alias == languages.PLAIN:
                self.assertIsNone(lexer)
                continue
            found = colors(alias, text)
            self.assertFalse(None in found, alias)
            if type(lexer).get_tokens_unprocessed is RegexLexer.get_tokens_unprocessed:  # my loop gives what Pygments gives
                self.assertEqual(list(lexing.tokens(lexer, text, 0, ["root"], lambda *_: False)), list(lexer.get_tokens_unprocessed(text)), alias)

    def test_positions(self):
        self.assertEqual(spans(colors("conf", "key = 'ä😀' # b\n")[0]), [(0, 3, "attribute"), (4, 1, "operator"), (6, 5, "string"), (12, 3, "comment")])
        self.assertEqual([spans(line) for line in colors("c", "/* a\n\n b */ 1")], [[(0, 4, "comment")], [], [(0, 5, "comment"), (6, 1, "number")]])
        line = colors("python", "x = '" + "a" * 6000 + "'\n1")[0]
        self.assertLess(max(begin + length for begin, length, _ in spans(line)), lexing.LONGEST)

    def test_edits_give_the_same_as_a_fresh_start(self):
        rng = random.Random(3)
        stopped_early = 0
        for alias, sample in SAMPLES.items():
            text = sample * 60
            document = lexing.Document(languages.lexer_for(alias), step=7)
            shown = [None] * (text.count("\n") + 1)
            for first, lines in document.update(text):
                shown[first:first + len(lines)] = lines
            for step in range(25):
                place = rng.randrange(len(text))
                end = place + rng.choice((0, 0, 1, 30))
                piece = rng.choice(("x", "\n", '"', "/*", "*/", "#", "", "ä", "😀", "\n\n", "'", sample))
                before = text[:place].count("\n")
                gone, new = text[place:end].count("\n"), piece.count("\n")
                text = text[:place] + piece + text[end:]
                shown[before:before + gone + 1] = [None] * (new + 1)
                count = 0
                for first, lines in document.update(text, before, len(shown) - before - new - 1):
                    shown[first:first + len(lines)] = lines
                    count += len(lines)
                    if step % 5 == 4:
                        document.stopped(first + len(lines))
                        break
                stopped_early += count < len(shown) // 2
                if step % 5 == 4:
                    continue
                self.assertFalse(None in shown, alias)
            for first, lines in document.everything():
                shown[first:first + len(lines)] = lines
            self.assertTrue(shown == colors(alias, text), alias)
        self.assertGreater(stopped_early, 100)

    def test_languages(self):
        for path, text, alias in (
                ("/etc/fstab", "", "fstab"), ("a.kdl", "", "kdl"), ("a.fx", "", "hlsl"), ("a.glsl", "", "glsl"), ("a.jsonc", "", "json"), ("a.svelte", "", "html"), ("a.sql", "", "sql"), ("a.csv", "", "csv"),
                ("a.log", "", "log"), (".gitignore", "", "gitignore"), ("a.conf", "a = 1", "conf"), ("a.conf", "# x\n\n[a]\nb=1", "ini"), ("a.toml", "", "toml"),
                ("config.fish", "", "fish"), ("a.service", "", "systemd"), ("a.rules", "", "conf"), ("/usr/share/polkit-1/rules.d/a.rules", "", "javascript"),
                ("run", "#!/usr/bin/env python3\n", "python"), ("run", "#!/bin/sh\n", "bash"), ("run", "#!/usr/bin/env -S fish -N\n", "fish"),
                ("x", "<?xml version='1.0'?>", "xml"), ("x", '{"a": 1}', "json"), ("x", "[a]\nb=1\n", "ini"), ("x", "diff --git a b\n", "diff"), ("x", "[1, 2]", "json"),
                ("x", "Dear all,\n", "text"), ("a.txt", "", "text"), ("", "", "text"), ("fstab.bak", "", "fstab"), ("x.unknown", "hello", "text"),
                ("/etc/environment", "# x\nA=1", "conf"), ("mkinitcpio.conf.pacnew", "", "conf"), ("README.md", "", "markdown")):
            self.assertEqual(languages.detect(path, text), alias, path or text)

    def test_own_lexers_know_every_character(self):
        for lexer in lexers.OWN:
            for text in SAMPLES.values():
                for _, token, value in lexer().get_tokens_unprocessed(text):
                    self.assertNotEqual(str(token), "Token.Error", (lexer.name, value))


class Talk:
    """The real process, spoken to directly."""

    def __init__(self):
        self.process = subprocess.Popen([sys.executable, "-I", APP / "worker.py"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def send(self, **job):
        body = worker.marshal.dumps({"id": 1, **job})
        self.process.stdin.write(len(body).to_bytes(8, "little") + body)
        self.process.stdin.flush()

    def answer(self):
        head = self.process.stdout.read(8)
        return worker.marshal.loads(self.process.stdout.read(int.from_bytes(head, "little"))) if head else None

    def close(self):
        self.process.stdin.close()
        self.process.stdout.close()
        return self.process.wait(10)


class ProcessTests(unittest.TestCase):
    def search(self, text, pattern, **options):
        talk = Talk()
        talk.send(op="search", text=text, pattern=pattern, **{"regex": False, "case": False, "word": False, **options})
        answer = talk.answer()
        talk.close()
        if answer and "found" in answer:
            values = memoryview(answer["found"]).cast("I").tolist()
            return list(zip(values[::2], values[1::2], strict=True))
        return answer

    def replace(self, text, pattern, new, only=None, **options):
        talk = Talk()
        talk.send(op="replace", text=text, pattern=pattern, only=only, **{"with": new, "regex": True, "case": True, "word": False, **options})
        answer = talk.answer()
        talk.close()
        return (text[:answer["start"]] + answer["text"] + text[answer["end"]:], answer["count"]) if "count" in answer else answer

    def test_search(self):
        self.assertEqual(self.search("A.a a.a xa.ay", "a.a"), [(0, 3), (4, 7), (9, 12)])
        self.assertEqual(self.search("A.a a.a xa.ay", "a.a", case=True, word=True), [(4, 7)])
        self.assertEqual(self.search("😀a\n😀😀a", "a"), [(2, 3), (8, 9)])
        self.assertEqual(self.search("a\nb", "^", regex=True), [(0, 0), (2, 2)])
        self.assertIn("error", self.search("a", "(", regex=True))

    def test_replace(self):
        self.assertEqual(self.replace("a1 b2", r"(\w)(\d)", r"$2\1"), ("1a 2b", 2))
        self.assertEqual(self.replace("a1 b2", r"(?P<x>\w)\d", r"${x}$$\t\q\\"), ("a$\t\\q\\ b$\t\\q\\", 2))
        self.assertEqual(self.replace("a.b.c", ".", r"\1$1", regex=False), (r"a\1$1b\1$1c", 2))
        self.assertEqual(self.replace("aaa", "a", "b", only=1), ("aba", 1))
        self.assertEqual(self.replace("a\nb", "^", "# "), ("# a\n# b", 2))
        self.assertEqual(self.replace("abc", "x", "y"), ("abc", 0))
        self.assertIn("error", self.replace("a", "a", "$3"))

    def test_an_expression_that_never_ends_is_stopped(self):
        began = time.monotonic()
        self.assertIsNone(self.search("a" * 60 + "b", r"(a+)+$", regex=True))
        self.assertLess(time.monotonic() - began, 8)

    def test_it_ends_with_the_window(self):
        talk = Talk()
        talk.send(op="languages")
        self.assertGreater(len(talk.answer()["languages"]), 600)
        self.assertEqual(talk.close(), 0)
        busy = Talk()  # also in the middle of an endless expression, by the timer
        busy.send(op="search", text="a" * 60 + "b", pattern=r"(a+)+$", regex=True, case=True, word=False)
        time.sleep(0.5)
        self.assertEqual(busy.close(), -signal.SIGALRM)


COLORS = {name: "#123456" for name in lexing.KINDS if name}
TEXTS = {"picture": "Picture"}


def rendered(text):
    return preview.render("markdown", text, COLORS, TEXTS)


class PreviewTests(unittest.TestCase):
    def test_github_markdown(self):
        page = rendered("# Größe & more!\n\n| a | b |\n| --- | :-: |\n| 1 | ~~2~~ |\n\n- [ ] x\n- [x] y\n\n```python\nx = 'a<b'\n```\n\n> [!NOTE]\n> hi\n\nsee https://a.b/c(d). and www.x.y")
        for part in ('name="größe--more"', "<th>", "<s>2</s>", "☐ x", "☑ y", '<span style="color:#123456">&#x27;a&lt;b&#x27;</span>', "<b>Note</b><br>\nhi",
                     '<a href="https://a.b/c(d)">https://a.b/c(d)</a>.', '<a href="https://www.x.y">', 'name="line-9"'):
            self.assertIn(part, page)
        self.assertEqual(re.findall(r'name="(a[-\d]*)"', rendered("# a\n# a\n# a")), ["a", "a-1", "a-2"])

    def test_html_in_markdown(self):
        page = rendered('<a id="x"></a>\n\n<p align="center">\n<img src="a b.png" width="300" alt="pic">\n</p>\n<table><tr><td valign="top">1</td></tr></table>\n\n<kbd>Q</kbd>')
        for part in ('name="x"', '<p align="center">', '<img src="a b.png" alt="pic" width="300">', '<td valign="top">', "<code>Q</code>"):
            self.assertIn(part, page)

    def test_nothing_dangerous_gets_through(self):
        page = rendered("""<script>alert(1)</script><style>@import url(http://x)</style><iframe src="http://x"></iframe><link rel="stylesheet" href="http://x">
<img src="http://x/a.png" alt="far"> <img src="//x/a.png"> <img src="file:///etc/passwd"> <img src=" HTTPS://x/b"> ![m](https://x/c.png) <img src="data:image/png;base64,xx">
<p style="background:url(http://x)" onclick="x()">t</p><svg><image href="http://x"/></svg><codeblock7> <b>end</b>
""")
        self.assertNotIn("<img", page)
        for word in ("script", "alert", "style=\"b", "iframe", "onclick", "url(", "<link", "<svg", "@import"):
            self.assertNotIn(word, page)
        self.assertIn("▨ far", page)
        self.assertIn("▨ m", page)
        self.assertIn("<b>end</b>", page)

    def test_broken_html_stays_balanced(self):
        page = rendered("<table><tr><td><b>x\n\n</div></td>\n\n> <i>y\n\nz")
        for tag in ("table", "td", "b", "i"):
            self.assertEqual(len(re.findall(f"<{tag}[ >]", page)), page.count(f"</{tag}>"), page)

    def test_front_matter_and_odd_input(self):
        self.assertNotIn("<hr>", rendered("---\ntitle: x\n---\n# a\n"))
        for text in ("", "\0", "<", "&", "[a](", "|", "```", "\n" * 1000, "<!--", "[" * 500, ">" * 200 + "a"):
            rendered(text)

    def test_the_readmes_of_this_project(self):
        for path in [ROOT / "README.md", *ROOT.glob("*/README.md")]:
            if path.exists():
                self.assertGreater(len(rendered(path.read_text())), 500)


if __name__ == "__main__":
    unittest.main()
