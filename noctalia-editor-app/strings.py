"""All texts of the interface come from translations/en.json. Numbers and dates follow the user's region."""

import json
import os

from PySide6.QtCore import QDateTime, QLocale

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "translations", "en.json"), encoding="utf-8") as _handle:
    TEXTS = json.load(_handle)


def t(key, **values):
    text = TEXTS[key]
    return text.format(**values) if values else text


def readable(name):
    """A file name that is safe to show: no control characters, no broken encoding."""
    return "".join(char if char.isprintable() else "\ufffd" for char in name)


def number(value, decimals=0):
    return QLocale.system().toString(float(value), "f", decimals)


def date(when):
    """`when`: a datetime"""
    return QLocale.system().toString(QDateTime(when), QLocale.FormatType.ShortFormat)


def file_size(count):
    return QLocale.system().formattedDataSize(count, 1, QLocale.DataSizeFormat.DataSizeTraditionalFormat)
