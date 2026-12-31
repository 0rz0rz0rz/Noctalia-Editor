"""The colors of the text, made from Noctalia's palette: no theme of anybody else is used."""

import math

from PySide6.QtGui import QColor, QFont, QTextCharFormat

KINDS = ("", "comment", "string", "number", "keyword", "type", "function", "constant", "attribute", "tag", "operator", "heading",
         "emphasis", "strong", "inserted", "deleted", "error", "special", "escape", "link")  # the same order as in lexing.py
CONTRAST = 4.6      # against the background; WCAG asks for 4.5
OFFSETS = (0, 150, 60, 230, 290, 105, 190, 330)  # hues to fall back on, as degrees from the first color


def _linear(value):
    value /= 255
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def luminance(color):
    color = QColor(color)
    return 0.2126 * _linear(color.red()) + 0.7152 * _linear(color.green()) + 0.0722 * _linear(color.blue())


def contrast(one, two):
    high, low = sorted((luminance(one), luminance(two)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def to_oklch(color):
    """(lightness 0…1, chroma, hue in degrees): steps look equally large to the eye. https://bottosson.github.io/posts/oklab/"""
    color = QColor(color)
    r, g, b = (_linear(value) for value in (color.red(), color.green(), color.blue()))
    one = math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
    two = math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
    three = math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
    a = 1.9779984951 * one - 2.4285922050 * two + 0.4505937099 * three
    bb = 0.0259040371 * one + 0.7827717662 * two - 0.8086757660 * three
    return 0.2104542553 * one + 0.7936177850 * two - 0.0040720468 * three, math.hypot(a, bb), math.degrees(math.atan2(bb, a)) % 360


def from_oklch(lightness, chroma, hue):
    """The closest color of the screen: too much chroma is taken back."""
    for step in range(12):
        a, b = chroma * math.cos(math.radians(hue)), chroma * math.sin(math.radians(hue))
        one, two, three = ((lightness + x * a + y * b) ** 3 for x, y in
                           ((0.3963377774, 0.2158037573), (-0.1055613458, -0.0638541728), (-0.0894841775, -1.2914855480)))
        rgb = (4.0767416621 * one - 3.3077115913 * two + 0.2309699292 * three, -1.2684380046 * one + 2.6097574011 * two - 0.3413193965 * three,
               -0.0041960863 * one - 0.7034186147 * two + 1.7076147010 * three)
        if all(-0.001 <= value <= 1.001 for value in rgb) or step == 11:
            break
        chroma *= 0.9
    values = (min(max(value, 0), 1) for value in rgb)
    return "#" + "".join(f"{round(255 * (12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055)):02x}" for v in values)


def readable(color, background, wanted=CONTRAST):
    """`color`, lighter or darker until it can be read."""
    lightness, chroma, hue = to_oklch(color)
    step = 0.01 if luminance(background) < 0.18 else -0.01
    while contrast(color, background) < wanted and 0 < lightness < 1:
        lightness += step
        color = from_oklch(lightness, chroma, hue)
    return color


def _apart(one, two):
    return abs((one - two + 180) % 360 - 180)


def hues(roles, count=6):
    """The hues of the palette first, as far as they can be told apart, then others at a distance from them."""
    found, first = [], None
    for name in ("primary", "secondary", "tertiary"):
        _, chroma, hue = to_oklch(roles[name])
        if chroma > 0.035 and all(_apart(hue, other) > 32 for other in found):
            found.append(hue)
        if first is None:
            first = hue if chroma > 0.02 else 265
    for distance in (32, 20, 0):
        for offset in OFFSETS:
            hue = (first + offset) % 360
            if len(found) < count and all(_apart(hue, other) > distance for other in found):
                found.append(hue)
    return found


def colors(roles):
    """{kind: "#rrggbb"}"""
    background, text = roles["surface"], roles["on_surface"]
    dark = luminance(background) < 0.18
    lightness, chroma = (0.82, 0.105) if dark else (0.47, 0.14)
    a, b, c, d, e, f = (readable(from_oklch(lightness, chroma, hue), background) for hue in hues(roles))
    quiet = readable(roles["on_surface_variant"], background)
    level, tint, hue = to_oklch(quiet)
    comment = readable(from_oklch(level + (-0.12 if dark else 0.12), min(tint, 0.05), hue), background)
    return {
        "comment": comment, "string": b, "number": d, "keyword": a, "type": e, "function": c, "constant": d, "attribute": c, "tag": a,
        "operator": quiet, "heading": a, "emphasis": text, "strong": text, "inserted": readable(from_oklch(lightness, chroma, 145), background),
        "deleted": readable(roles["error"], background), "error": readable(roles["error"], background), "special": e, "escape": f, "link": f,
    }


def formats(found):
    """One QTextCharFormat per kind, in the order of KINDS."""
    result = []
    for kind in KINDS:
        form = QTextCharFormat()
        if kind:
            form.setForeground(QColor(found[kind]))
        if kind in ("heading", "strong"):
            form.setFontWeight(QFont.Weight.Bold)
        if kind in ("emphasis", "comment"):
            form.setFontItalic(True)
        result.append(form)
    return result
