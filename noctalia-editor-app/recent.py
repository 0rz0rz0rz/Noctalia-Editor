"""The files that were opened last, for the start page and the panel of the Noctalia plugin, and the languages that the user chose.

recent.json: {"files": [{"path": …}]}, the newest first. Only the user can read these files.
"""

import contextlib
import itertools
import json
import os

from paths import app_data_dir
from save import write_private

COUNT, LANGUAGES = 24, 500


def _load(name):
    try:
        with open(os.path.join(app_data_dir(), name), encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def _store(name, value):
    with contextlib.suppress(OSError):
        write_private(os.path.join(app_data_dir(), name), json.dumps(value, ensure_ascii=False, indent=1).encode("utf-8", "replace"), sync=False)


def paths():
    try:
        return [entry["path"] for entry in _load("recent.json")["files"] if isinstance(entry["path"], str)][:COUNT]
    except (TypeError, KeyError):
        return []


def existing(count):
    """The newest ones that are still there. A folder on the network can make this slow."""
    return list(itertools.islice(filter(os.path.isfile, paths()), count))


def add(path):
    if path.isprintable():  # else not a name that JSON and the plugin could carry
        before = paths()
        kept = [path, *(other for other in before if other != path)][:COUNT]
        if kept != before:
            _store("recent.json", {"files": [{"path": name} for name in kept]})


def clear():
    with contextlib.suppress(OSError):
        os.unlink(os.path.join(app_data_dir(), "recent.json"))


def language(path):
    """What the user chose for this file, or None."""
    chosen = _load("languages.json")
    found = chosen.get(path) if isinstance(chosen, dict) else None
    return found if isinstance(found, str) else None


def set_language(path, alias):
    """`alias` None: detect it again."""
    chosen = _load("languages.json")
    chosen = chosen if isinstance(chosen, dict) else {}
    chosen.pop(path, None)
    if alias:
        chosen[path] = alias
    _store("languages.json", dict(list(chosen.items())[-LANGUAGES:]))
