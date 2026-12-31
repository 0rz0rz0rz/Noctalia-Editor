"""Lexers for a few kinds of files that Pygments does not know. Written for this app."""

from pygments.lexer import RegexLexer, bygroups
from pygments.token import Comment, Generic, Keyword, Name, Number, Operator, Punctuation, String, Text, Whitespace

QUOTED = [(r'"(?:\\.|[^"\\\n])*"', String), (r"'(?:\\.|[^'\\\n])*'", String)]
VALUES = [
    (r"\$\{?\w+\}?", Name.Variable),
    (r"(?i)\b(?:true|false|yes|no|on|off|none|null|default|auto)\b", Keyword.Constant),
    (r"#[0-9a-fA-F]{3,8}\b", Number.Hex),
    (r"(?<![\w.-])[-+]?(?:0x[0-9a-fA-F]+|\d+(?:\.\d+)*)(?:%|[a-zA-Z]{1,3})?(?![\w.-])", Number),
]


class ConfLexer(RegexLexer):
    """Settings files without a common grammar: "key value", "key = value", sections, comments with # or ;"""

    name, aliases, filenames = "Configuration", ["conf"], []
    tokens = {
        "root": [
            (r"\s+", Whitespace),
            (r"[#;].*", Comment.Single),
            (r"//.*", Comment.Single),
            (r"\[[^\]\n]*\]", Name.Namespace),
            (r"[{}()\[\],]", Punctuation),
            (r"([$\w][\w.:/*@+-]*)([ \t]*)([=:]|\{)", bygroups(Name.Attribute, Whitespace, Operator), "value"),
            (r"[$\w][\w.:/*@+-]*", Name.Attribute, "value"),
            *QUOTED,
            (r".", Text),
        ],
        "value": [
            (r"\n", Whitespace, "#pop"),
            (r"[ \t]+", Whitespace),
            (r"(?<=[ \t])#(?![0-9a-fA-F]{3,8}\b).*", Comment.Single),
            *QUOTED, *VALUES,
            (r"[{}()\[\],=|]", Punctuation),
            (r"[^\s\"'$#{}()\[\],=|]+", Text),
            (r".", Text),
        ],
    }


class FstabLexer(RegexLexer):
    name, aliases, filenames = "fstab", ["fstab"], ["fstab", "crypttab", "mtab"]
    tokens = {
        "root": [
            (r"[ \t]*#.*", Comment.Single),
            (r"\s+", Whitespace),
            (r"((?:PART)?(?:UUID|LABEL))(=)(\S+)", bygroups(Keyword, Operator, String), "target"),
            (r"\S+", Name.Function, "target"),
        ],
        "target": [(r"[ \t]+", Whitespace), (r"\n", Whitespace, "#pop"), (r"\S+", Name.Attribute, "type")],
        "type": [(r"[ \t]+", Whitespace), (r"\n", Whitespace, "#pop:2"), (r"\S+", Keyword.Type, "options")],
        "options": [
            (r"[ \t]+", Whitespace), (r"\n", Whitespace, "#pop:3"), (r"([\w.-]+)(=)([^,\s]+)", bygroups(Name.Attribute, Operator, String)),
            (r"\d+(?=\s|$)", Number), (r",", Punctuation), (r"[^,\s=]+", Text), (r"=", Operator),
        ],
    }


class KdlLexer(RegexLexer):
    """KDL, versions 1 and 2: https://kdl.dev"""

    name, aliases, filenames = "KDL", ["kdl"], ["*.kdl"]
    tokens = {
        "root": [
            (r"[ \t\r\n]+", Whitespace),
            (r"[;{}]", Punctuation),
            (r"/-", Comment.Preproc),
            (r"//.*", Comment.Single),
            (r"/\*", Comment.Multiline, "comment"),
            (r"\([^)\n]*\)", Keyword.Type),
            (r'"(?:\\.|[^"\\])*"', Name.Tag, "node"),
            (r"[^\s;{}()=\"/\\#]+", Name.Tag, "node"),
            (r".", Text),
        ],
        "comment": [(r"[^*/]+", Comment.Multiline), (r"/\*", Comment.Multiline, "#push"), (r"\*/", Comment.Multiline, "#pop"),
                    (r"[*/]", Comment.Multiline)],
        "node": [
            (r"\\[ \t]*(?://.*)?\n", Punctuation),
            (r"(?=[;{}])|\n", Whitespace, "#pop"),
            (r"[ \t\r]+", Whitespace),
            (r"/-", Comment.Preproc),
            (r"//.*", Comment.Single),
            (r"/\*", Comment.Multiline, "comment"),
            (r"\([^)\n]*\)", Keyword.Type),
            (r'#*"""(?:.|\n)*?"""#*', String),
            (r'r?(#+)"(?:.|\n)*?"\1', String),
            (r'([\w-]+|"(?:\\.|[^"\\])*")(=)', bygroups(Name.Attribute, Operator)),
            (r'"(?:\\.|[^"\\])*"', String),
            (r"#?(?:true|false|null|inf|-inf|nan)\b", Keyword.Constant),
            (r"[-+]?(?:0[xob][0-9a-fA-F_]+|\d[\d_]*(?:\.[\d_]+)?(?:[eE][-+]?\d+)?)(?![\w-])", Number),
            (r"[^\s;{}()=\"\\]+", String.Symbol),
            (r".", Text),
        ],
    }


class LogLexer(RegexLexer):
    name, aliases, filenames = "Log", ["log"], ["*.log"]
    tokens = {
        "root": [
            (r"\s+", Whitespace),
            (r"\b\d{4}-\d\d-\d\d(?:[T ]\d\d:\d\d(?::\d\d(?:[.,]\d+)?)?(?:Z|[+-]\d\d:?\d\d)?)?", Number.Date),
            (r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec|Mär|Mai|Okt|Dez)\.? +\d+ \d\d:\d\d:\d\d", Number.Date),
            (r"\b\d\d:\d\d:\d\d(?:[.,]\d+)?\b", Number.Date),
            (r"(?i)\b(?:emerg(?:ency)?|alert|crit(?:ical)?|fatal|panic|err(?:or)?s?|fail(?:ed|ure)?|traceback|exception)\b|\(EE\)", Generic.Error),
            (r"(?i)\bwarn(?:ing)?s?\b|\(WW\)", Generic.Subheading),
            (r"(?i)\b(?:info|notice)\b|\(II\)", Name.Function),
            (r"(?i)\b(?:debug|trace|verbose)\b", Comment),
            (r"\w+://[^\s\"'<>]+", String.Other),
            (r"[\w.-]+(?=\[\d+\])", Name.Tag),
            (r'"(?:\\.|[^"\\\n])*"', String),
            (r"\b\d+(?:\.\d+)*%?\b", Number),
            (r"[\w./-]+(?==)", Name.Attribute),
            (r"\w+", Text),
            (r".", Text),
        ],
    }


class CsvLexer(RegexLexer):
    """Six colors that repeat, so that a column can be followed."""

    name, aliases, filenames = "CSV", ["csv", "tsv"], ["*.csv", "*.tsv"]
    COLORS = (Name.Function, String, Keyword, Number, Name.Tag, Keyword.Type)
    CELL = r'(?:"(?:[^"]|"")*"|[^,;\t\n"]+)'
    tokens = {"root": [(r"\n", Whitespace), (CELL, COLORS[0]), (r"[,;\t]", Punctuation, "1"), (r".", Text)]}
    for _number in range(1, 6):
        _next = str(_number + 1) if _number < 5 else "0"
        tokens[str(_number)] = [(r"\n", Whitespace, "#pop"), (CELL, COLORS[_number]), (r"[,;\t]", Punctuation, ("#pop", _next)), (r".", Text)]
    tokens["0"] = [(r"\n", Whitespace, "#pop"), (CELL, COLORS[0]), (r"[,;\t]", Punctuation, ("#pop", "1")), (r".", Text)]


class IgnoreLexer(RegexLexer):
    name, aliases, filenames = "Ignore list", ["gitignore"], [".gitignore", ".*ignore", ".gitattributes"]
    tokens = {
        "root": [
            (r"^#.*", Comment.Single),
            (r"\s+", Whitespace),
            (r"^!", Operator),
            (r"[*?]+|\[[^\]\n]*\]", Keyword),
            (r"/", Punctuation),
            (r"[^\s*?\[/]+", String),
            (r".", Text),
        ],
    }


OWN = (ConfLexer, FstabLexer, KdlLexer, LogLexer, CsvLexer, IgnoreLexer)
