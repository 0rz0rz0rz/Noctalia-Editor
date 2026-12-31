"""A text as HTML that Qt's text browser can show. Used by the worker process only.

RENDERERS has one function per kind of file; more can follow. The HTML of a file is not trusted: only the tags and attributes
listed here get through, scripts and styles are dropped with their content, and pictures from the internet become a placeholder.
"""

import html
import itertools
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit

from markdown_it import MarkdownIt

import languages
import lexing

SAME = {"a", "b", "strong", "i", "em", "u", "s", "code", "pre", "p", "br", "hr", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li",
        "table", "tr", "td", "th", "thead", "tbody", "tfoot", "img", "div", "span", "center", "sub", "sup", "dl", "dt", "dd", "small", "big", "blockquote"}
OTHER = {"del": "s", "strike": "s", "ins": "u", "kbd": "code", "samp": "code", "tt": "code", "var": "i", "cite": "i", "dfn": "i", "summary": "h4",
         "details": "div", "section": "div", "article": "div", "header": "div", "footer": "div", "figure": "div", "figcaption": "p", "main": "div", "nav": "div"}
DROPPED = {"script", "style", "iframe", "object", "embed", "svg", "math", "noscript", "template", "head", "title", "textarea", "select", "video", "audio", "canvas", "form", "applet"}
INLINE = {"a", "b", "strong", "i", "em", "u", "s", "code", "span", "sub", "sup", "small", "big"}
EMPTY = {"br", "hr", "img"}
ATTRIBUTES = {"align", "valign", "colspan", "rowspan", "start", "type", "border", "cellpadding", "cellspacing"}
SIZE = re.compile(r"\d{1,4}")
BARE_LINK = re.compile(r"(?<![\w/@.])(?:https?://|www\.)[^\s<>\"'`]*[^\s<>\"'`.,;:!?*_~()\[\]]\)?")
TASK = re.compile(r"\[([ xX])\]\s")
ALERT = re.compile(r"\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*")
FRONT = re.compile(r"\A---\n.*?\n(?:---|\.\.\.)(?:\n|\Z)", re.S)


def slug(title, used):
    """The anchor that GitHub gives a heading."""
    name = re.sub(r"[^\w\- ]", "", title.strip().lower()).replace(" ", "-")
    number = used.get(name, -1) + 1
    used[name] = number
    return f"{name}-{number}" if number else name


def remote(address):
    """Everything that is not a plain path beside the file."""
    try:
        parts = urlsplit(address.strip())
    except ValueError:
        return True
    return bool(parts.scheme or parts.netloc) or address.strip().startswith(("//", "\\\\"))


class Cleaner(HTMLParser):
    def __init__(self, texts):
        super().__init__(convert_charrefs=True)
        self.out, self.open, self.skipping, self.marks, self.texts = [], [], [], [], texts

    def _mark(self):
        """Anchors for scrolling go right before the next thing that is seen."""
        for name in dict.fromkeys(self.marks):
            self.out.append(f'<a name="{html.escape(name)}"></a>')
        self.marks = []

    def handle_starttag(self, tag, attributes):
        if self.skipping:
            if tag == self.skipping[0]:
                self.skipping.append(tag)
            return
        if tag in DROPPED:
            self.skipping.append(tag)
            return
        given = {name: value or "" for name, value in attributes}
        for name in ("data-line", "id", "name"):
            if given.get(name) and len(self.marks) < 20:
                self.marks.append(f"line-{given[name]}" if name == "data-line" else given[name])
        tag = tag if tag in SAME else OTHER.get(tag)
        if tag is None:
            return
        kept = [f' {name}="{html.escape(value)}"' for name, value in given.items() if name in ATTRIBUTES]
        kept += [f' {name}="{given[name]}"' for name in ("width", "height") if SIZE.fullmatch(given.get(name, "").removesuffix("px"))]
        if tag == "img":
            self._mark()
            self._picture(given, "".join(kept).replace("px\"", "\""))
            return
        if tag == "a":
            if not given.get("href"):
                return
            kept = [f' href="{html.escape(given["href"].strip())}"']
        elif tag == "br" or tag == "hr":
            self.out.append(f"<{tag}>")
            return
        elif tag == "blockquote":
            self.out.append('<table class="quote" cellspacing="0" cellpadding="0"><tr><td class="bar" width="3"></td><td class="quoted">')
            self.open.append(tag)
            return
        if tag in INLINE:
            self._mark()
        if tag == "table" and "border" not in given:
            kept.append(' class="grid" border="1" cellspacing="0" cellpadding="6"')
        self.out.append(f"<{tag}{''.join(kept)}>")
        self.open.append(tag)

    def _picture(self, given, kept):
        source, alternative = given.get("src", ""), given.get("alt", "").strip()
        if not source or remote(source):
            name = alternative or self.texts["picture"]
            self.out.append(f'<span class="missing">&nbsp;▨ {html.escape(name)}&nbsp;</span>')
        else:
            self.out.append(f'<img src="{html.escape(source.strip())}" alt="{html.escape(alternative)}"{kept}>')

    def handle_startendtag(self, tag, attributes):
        self.handle_starttag(tag, attributes)
        if tag not in EMPTY:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if self.skipping:
            if tag == self.skipping[0]:
                self.skipping.pop()
            return
        tag = tag if tag in SAME else OTHER.get(tag)
        if tag not in self.open:
            return
        while True:  # also closes what the file forgot to close
            last = self.open.pop()
            self.out.append("</td></tr></table>" if last == "blockquote" else f"</{last}>")
            if last == tag:
                return

    def handle_data(self, data):
        if not self.skipping:
            if data.strip():
                self._mark()
            self.out.append(html.escape(data, quote=False))

    def result(self):
        self.close()
        self._mark()
        for tag in reversed(self.open):
            self.out.append("</td></tr></table>" if tag == "blockquote" else f"</{tag}>")
        return "".join(self.out)


def colored(code, language, colors):
    lexer = languages.lexer_for(languages.known(language.lower()) or language.lower()) if language else None
    if lexer is None or len(code) > 200_000:
        return html.escape(code)
    found = ((colors.get(lexing.KINDS[lexing.kind_of(token)]), value) for _, token, value in lexer.get_tokens_unprocessed(code))
    parts = ((color, html.escape("".join(value for _, value in group))) for color, group in itertools.groupby(found, key=lambda pair: pair[0]))
    return "".join(f'<span style="color:{color}">{value}</span>' if color else value for color, value in parts)


def _link_addresses(state):
    """GitHub also links addresses that are not marked as a link."""
    for token in state.tokens:
        if token.type != "inline" or "http" not in token.content and "www." not in token.content:
            continue
        inside, result = 0, []
        for child in token.children:
            inside += (child.type == "link_open") - (child.type == "link_close")
            if child.type != "text" or inside or not BARE_LINK.search(child.content):
                result.append(child)
                continue
            last = 0
            for match in BARE_LINK.finditer(child.content):
                address = match.group()
                if address.endswith(")") and address.count("(") < address.count(")"):
                    address = address[:-1]
                pieces = (("text", "", 0, child.content[last:match.start()]), ("link_open", "a", 1, ""), ("text", "", 0, address), ("link_close", "a", -1, ""))
                for kind, tag, nesting, content in pieces:
                    piece = type(child)(kind, tag, nesting)
                    piece.content = content
                    if kind == "link_open":
                        piece.attrs = {"href": address if address.startswith("http") else "https://" + address}
                    result.append(piece)
                last = match.start() + len(address)
            tail = type(child)("text", "", 0)
            tail.content = child.content[last:]
            result.append(tail)
        token.children = result


def _marks(state):
    """The source line of every block, the anchors of headings, task lists and GitHub's colored notes."""
    used, lists = {}, []    # lists: [token, items, tasks among them]
    for place, token in enumerate(state.tokens):
        if token.type in ("bullet_list_open", "ordered_list_open"):
            lists.append([token, 0, 0])
        elif token.type == "list_item_open":
            lists[-1][1] += 1
        elif token.type in ("bullet_list_close", "ordered_list_close"):
            opening, items, tasks = lists.pop()
            if items == tasks:
                opening.attrSet("type", "none")     # the boxes are marks enough
        if token.map and token.nesting >= 0 and token.type != "inline":
            token.attrSet("data-line", str(token.map[0]))
        if token.type == "inline":
            opening = state.tokens[place - 1]
            if opening.type == "heading_open":
                title = "".join(child.content for child in token.children if child.type in ("text", "code_inline"))
                opening.attrSet("id", slug(title, used))
            first = token.children[0] if token.children else None
            if first is not None and first.type == "text" and opening.type == "paragraph_open" and place > 1:
                outer = state.tokens[place - 2].type
                task = TASK.match(first.content) if outer == "list_item_open" else None
                alert = ALERT.match(first.content) if outer == "blockquote_open" else None
                if task:
                    lists[-1][2] += 1
                    first.content = ("☐ " if task.group(1) == " " else "☑ ") + first.content[task.end():]
                elif alert:
                    name = type(first)("html_inline", "", 0)
                    name.content = f"<b>{alert.group(1).capitalize()}</b><br>"
                    first.content = first.content[alert.end():]
                    token.children.insert(0, name)


def markdown(text, colors, texts):
    parser = MarkdownIt("commonmark", {"html": True}).enable(["table", "strikethrough"])
    parser.core.ruler.push("addresses", _link_addresses)
    parser.core.ruler.push("marks", _marks)

    def code(self, tokens, place, options, env):
        token = tokens[place]
        language = token.info.split()[0].strip("{.}") if token.info.strip() else ""
        body = colored(token.content.rstrip("\n"), language, colors)
        blocks.append(body)
        return f'<div data-line="{token.map[0] if token.map else 0}"></div><codeblock{len(blocks) - 1}>'
    blocks = []
    parser.add_render_rule("fence", code)
    parser.add_render_rule("code_block", code)

    front = FRONT.match(text)
    if front:
        blocks.append(colored(front.group().strip("-.\n"), "yaml", colors))
        text = "\n" * front.group().count("\n") + text[front.end():]
    cleaner = CodeCleaner(texts, blocks)
    if front:
        cleaner.feed("<codeblock0>")
    cleaner.feed(parser.render(text))
    return cleaner.result()


class CodeCleaner(Cleaner):
    """Puts the code blocks, which are safe already, back into the cleaned page."""

    def __init__(self, texts, blocks):
        super().__init__(texts)
        self.blocks = blocks

    def handle_starttag(self, tag, attributes):
        number = tag.removeprefix("codeblock")
        if number != tag and number.isdecimal() and int(number) < len(self.blocks) and not self.skipping:
            self._mark()
            self.out.append(f'<table class="code" width="100%" cellspacing="0" cellpadding="10"><tr><td class="code"><pre>{self.blocks[int(number)]}</pre></td></tr></table>')
        else:
            super().handle_starttag(tag, attributes)


RENDERERS = {"markdown": markdown}


def render(kind, text, colors, texts):
    return RENDERERS[kind](text, colors, texts)
