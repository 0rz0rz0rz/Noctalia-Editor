"""Which language a file is in. Used by the worker process only, because loading Pygments takes time."""

import fnmatch
import os
import re

from pygments.lexers import LEXERS, find_lexer_class_for_filename, get_lexer_by_name
from pygments.util import ClassNotFound

from lexers import OWN

PLAIN = "text"
OWN_BY_NAME = {alias: lexer for lexer in OWN for alias in lexer.aliases}

# Names that Pygments does not know or gives to another language, the first match wins: (pattern for the name, alias)
NAMES = (
    ("fstab", "fstab"), ("crypttab", "fstab"), ("mtab", "fstab"), ("*.kdl", "kdl"), ("*.log", "log"), ("*.log.[0-9]*", "log"),
    ("*.csv", "csv"), ("*.tsv", "csv"), (".*ignore", "gitignore"), (".gitattributes", "gitignore"),
    (".gitconfig", "ini"), (".gitmodules", "ini"), (".editorconfig", "ini"), (".npmrc", "ini"),
    ("*.jsonc", "json"), ("*.json5", "json5"), (".prettierrc", "json"), (".babelrc", "json"), (".eslintrc", "json"), ("*.webmanifest", "json"), ("*.geojson", "json"),
    ("*.svelte", "html"), ("*.astro", "html"), ("*.sql", "sql"), ("*.cjs", "javascript"), ("*.mjs", "javascript"),
    ("*.colors", "ini"), ("*.theme", "ini"), ("*.kvconfig", "ini"), ("*.hook", "ini"), ("*.pc", "conf"), ("mimeapps.list", "ini"), ("*.desktop.in", "ini"),
    ("makepkg.conf", "bash"), ("*.rc", "conf"), ("*.conf", "conf"), ("*.cfg", "conf"), ("*.config", "conf"), ("*.preset", "conf"), ("*.install", "bash"),
    ("sudoers", "conf"), ("passwd", "conf"), ("group", "conf"), ("hosts", "conf"), ("*.env", "bash"), (".env.*", "bash"), ("*.lock", "conf"),
    ("poetry.lock", "toml"), ("uv.lock", "toml"), ("Cargo.lock", "toml"), ("*.markdown", "markdown"), ("*.mdx", "markdown"),
    ("*.fx", "hlsl"), ("*.fxh", "hlsl"), ("*.glsl", "glsl"),
    ("go.mod", "conf"), ("go.sum", "conf"), ("*_config", "conf"), ("CMakeLists.txt", "cmake"), ("*.luau", "luau"), ("PKGBUILD", "bash"), ("*.PKGBUILD", "bash"), (".SRCINFO", "ini"),
    (".bash_*", "bash"), (".profile", "bash"), (".xinitrc", "bash"), (".xprofile", "bash"), ("*.zsh-theme", "zsh"),
)
SECTIONED = re.compile(r"\A(?:[ \t]*(?:[#;][^\n]*)?\n)*[ \t]*\[[^\]\n,\x22{}]+\][ \t]*(?:[#;][^\n]*)?(?:\n|\Z)")
SHEBANG = re.compile(r"#![ \t]*(\S+)(?:[ \t]+(.*))?")
INTERPRETERS = {"sh": "bash", "dash": "bash", "bash": "bash", "zsh": "zsh", "fish": "fish", "node": "javascript", "nodejs": "javascript", "deno": "typescript",
                "bun": "typescript", "python": "python", "pypy": "python", "uv": "python", "perl": "perl", "ruby": "ruby", "lua": "lua", "luajit": "lua",
                "php": "php", "awk": "awk", "gawk": "awk", "make": "make", "Rscript": "r", "tclsh": "tcl", "pkexec": "bash", "qml": "qml", "nu": "nushell"}


def everything():
    """[(name to show, alias)] of all languages, sorted by name."""
    found = {PLAIN: "Plain text"}
    for _, name, aliases, _, _ in LEXERS.values():
        if aliases:
            found.setdefault(aliases[0], name)
    for lexer in OWN:
        found[lexer.aliases[0]] = lexer.name
    return sorted(((name, alias) for alias, name in found.items()), key=lambda entry: entry[0].lower())


def lexer_for(alias):
    """A lexer that keeps the text as it is; None for plain text or an unknown name."""
    if not alias or alias == PLAIN:
        return None
    options = {"stripnl": False, "stripall": False, "ensurenl": False}
    if alias in OWN_BY_NAME:
        return OWN_BY_NAME[alias](**options)
    try:
        return get_lexer_by_name(alias, **options)
    except ClassNotFound:
        return None


def name_of(alias):
    if alias in OWN_BY_NAME:
        return OWN_BY_NAME[alias].name
    lexer = lexer_for(alias)
    return lexer.name if lexer else "Plain text"


def known(alias):
    return alias if alias in OWN_BY_NAME or lexer_for(alias) else None


def by_name(path, text):
    name = os.path.basename(path)
    for ending in (".bak", ".old", ".orig", ".pacnew", ".pacsave", ".new", ".dist", ".example", ".sample", "~"):
        if name.endswith(ending) and len(name) > len(ending):
            name = name[:-len(ending)]
    if fnmatch.fnmatchcase(name, "*.rules"):
        return "javascript" if "polkit" in path else "conf"
    for pattern, alias in NAMES:
        if fnmatch.fnmatchcase(name, pattern) and (alias == PLAIN or known(alias)):
            if alias == "conf" and SECTIONED.match(text):
                return "ini"
            return alias
    try:
        found = find_lexer_class_for_filename(name, text[:20_000])
    except Exception:  # a lexer's own guess may fail on odd content
        found = None
    if found and found.aliases:
        return PLAIN if found.name == "Text only" else found.aliases[0]
    folder = os.path.basename(os.path.dirname(path))
    if folder in ("sudoers.d", "pam.d", "modprobe.d", "modules-load.d", "sysctl.d", "tmpfiles.d", "sysusers.d", "profile.d", "default"):
        return "bash" if folder in ("profile.d", "default") else "conf"
    return None


def by_place(path, text):
    """Settings without a known name, such as /etc/environment: most of them have # comments or a value per line."""
    return "conf" if path.startswith("/etc/") and "." not in os.path.basename(path)[1:-4] and re.search(r"(?m)^\s*#|^\w+=", text[:20_000]) else None


def by_first_line(line):
    match = SHEBANG.match(line)
    if match:
        words = [match.group(1), *(match.group(2) or "").split()]
        if os.path.basename(words[0]) == "env":
            words = [word for word in words[1:] if not word.startswith("-") and "=" not in word] or [""]
        program = re.sub(r"[\d.]+$", "", os.path.basename(words[0]))
        return known(INTERPRETERS.get(program) or program)
    match = re.search(r"-\*-\s*(?:.*\bmode:\s*)?([\w+-]+)\s*(?:;.*)?-\*-|\bvim?:.*\b(?:ft|filetype|syntax)=(\w+)", line)
    return known((match.group(1) or match.group(2)).lower()) if match else None


def by_content(text):
    head = text[:4000].lstrip()
    if head[:5].lower() == "<?xml" or head[:4] == "<svg":
        return "xml"
    if re.match(r"(?i)<!doctype html|<html", head):
        return "html"
    if head[:1] in "{[" and head and (re.match(r'\{\s*("(?:\\.|[^"\\])*"\s*:|\}\s*\Z)', head) or re.match(r'\[\s*(?:[{"\d\[]|\]\s*\Z)', head)):
        if not SECTIONED.match(text[:4000]):
            return "json"
    if head.startswith(("diff --git ", "Index: ")) or re.match(r"--- \S.*\n\+\+\+ \S", head):
        return "diff"
    if SECTIONED.match(text[:4000]):
        return "ini"
    if head.startswith("%YAML") or re.match(r"---\n\s*[\w-]+:", head):
        return "yaml"
    return None


def detect(path, text):
    """The alias of the language, or PLAIN."""
    first = text[:500].split("\n", 1)[0]
    return (by_name(path, text) if path else None) or by_first_line(first) or by_content(text) or by_place(path or "", text) or PLAIN
