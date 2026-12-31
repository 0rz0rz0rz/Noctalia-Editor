"""Noctalia's look as a Qt style sheet, with the sizes of Noctalia Calc."""

import math
import os

from PySide6.QtGui import QColor, QFont, QFontDatabase

ICON_FONT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts", "icons.ttf")
CARD, BUTTON = 12, 8  # corner radius before Noctalia's own scale


def load_icon_font():
    families = QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(ICON_FONT))
    return families[0] if families else ""


def app_font(style):
    font = QFont()
    if style.get("font_family"):
        font.setFamilies([style["font_family"], "sans-serif"])
    font.setPixelSize(13)
    return font


def translucent(color, alpha):
    color = QColor(color)
    return f"rgba({color.red()}, {color.green()}, {color.blue()}, {alpha})"


def corner(style):
    """How far square contents must stay away from the edge of a card to leave its round corners alone."""
    return math.ceil(CARD * style.get("radius_scale", 1.0) * 0.3) + 1


def sheet(roles, style, icons):
    scale = style.get("radius_scale", 1.0)
    # Half of the height at most, or Qt draws square corners: a card with one row is 46 pixels high, a button 32.
    card, button = min(round(CARD * scale), 23), min(round(BUTTON * scale), 16)
    r = roles
    return f"""
    QLabel {{ color: {r['on_surface']}; background: transparent; }}
    QLabel[look="muted"] {{ color: {r['on_surface_variant']}; font-size: 12px; }}
    QLabel[look="title"] {{ font-size: 14px; font-weight: bold; }}
    QLabel[look="heading"] {{ font-size: 18px; font-weight: bold; }}
    QLabel[look="glyph"] {{ font-family: "{icons}"; font-size: 44px; color: {r['on_surface_variant']}; }}
    QLabel[look="small glyph"] {{ font-family: "{icons}"; font-size: 18px; color: {r['primary']}; }}
    QFrame[look="banner"] {{ background: {r['surface_container_high']}; border: none; border-radius: {button}px; }}
    QFrame[look="card"] {{ background: {r['surface_container']}; border: 1px solid {r['outline_variant']}; border-radius: {card}px; }}
    QFrame[look="text card"] {{ background: {r['surface']}; border: 1px solid {r['outline_variant']}; border-radius: {card}px; }}
    QPlainTextEdit, QTextBrowser {{ background: {r['surface']}; color: {r['on_surface']}; border: none;
                                    selection-background-color: {r['primary']}; selection-color: {r['on_primary']}; }}
    QFrame[look="line"] {{ background: {r['outline_variant']}; border: none; }}
    QWidget[look="shade"] {{ background: {translucent(r['surface'], 0.6)}; }}
    QPushButton {{ color: {r['on_surface']}; background: transparent; border: 1px solid transparent; border-radius: {button}px;
                   min-height: 30px; max-height: 30px; padding: 0 10px; font-size: 13px; }}
    QPushButton[look="icon"] {{ font-family: "{icons}"; font-size: 18px; padding: 0; min-width: 30px; max-width: 30px; }}
    QPushButton[look="outline"] {{ border-color: {r['outline_variant']}; }}
    QPushButton[look="primary"], QPushButton:checked {{ background: {r['primary']}; color: {r['on_primary']}; }}
    QPushButton[look="destructive"] {{ background: {r['error']}; color: {r['on_error']}; }}
    QPushButton:focus {{ border-color: {r['primary']}; }}
    QPushButton:hover:enabled {{ background: {r['hover']}; color: {r['on_hover']}; border-color: transparent; }}
    QPushButton:disabled {{ color: {translucent(r['on_surface'], 0.35)}; background: transparent; }}
    QPushButton[look="row"]:hover:enabled {{ background: {r['surface_container_high']}; }}
    QPushButton[look="status"] {{ color: {r['on_surface_variant']}; font-size: 12px; min-height: 24px; max-height: 24px; padding: 0 8px;
                                  border-radius: {min(button, 13)}px; }}
    QPushButton[look="close"] {{ font-family: "{icons}"; font-size: 13px; padding: 0; min-width: 20px; max-width: 20px; min-height: 20px; max-height: 20px;
                                 border-radius: {min(button, 11)}px; color: {r['on_surface_variant']}; }}
    QTabBar {{ background: transparent; border: none; }}
    QTabBar::tab {{ color: {r['on_surface_variant']}; background: transparent; border: none; border-radius: {button}px; height: 32px;
                    padding: 0 4px 0 12px; margin-right: 4px; max-width: 240px; }}
    QTabBar::tab:selected {{ background: {r['surface_container_highest']}; color: {r['on_surface']}; }}
    QTabBar::tab:hover:!selected {{ background: {r['surface_container_high']}; color: {r['on_surface']}; }}
    QTabBar::tear {{ width: 0; }}
    QTabBar QToolButton {{ background: {r['surface_container']}; color: {r['on_surface']}; border: none; }}
    QLineEdit {{ background: {r['surface']}; color: {r['on_surface']}; border: 1px solid {r['outline_variant']}; border-radius: {button}px;
                 min-height: 30px; max-height: 30px; padding: 0 10px; font-size: 13px; selection-background-color: {r['primary']};
                 selection-color: {r['on_primary']}; }}
    QLineEdit:focus {{ border-color: {r['primary']}; }}
    QLineEdit[wrong="true"] {{ border-color: {r['error']}; }}
    QListWidget {{ background: transparent; color: {r['on_surface']}; border: none; outline: none; }}
    QListWidget::item {{ height: 32px; padding: 0 10px; border-radius: {button}px; }}
    QListWidget::item:selected {{ background: {r['hover']}; color: {r['on_hover']}; }}
    QListWidget::item:hover:!selected {{ background: {r['surface_container_high']}; }}
    QSplitter::handle {{ background: {r['outline_variant']}; }}
    QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; }}
    QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 2px; }}
    QScrollBar::handle {{ background: {translucent(r['on_surface'], 0.22)}; border-radius: 4px; min-height: 32px; min-width: 32px; }}
    QScrollBar::handle:hover {{ background: {translucent(r['on_surface'], 0.4)}; }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; border: none; width: 0; height: 0; }}
    QAbstractScrollArea::corner {{ background: transparent; }}
    QToolTip {{ background: {r['surface_container_highest']}; color: {r['on_surface']}; border: 1px solid {r['outline_variant']};
                padding: 5px 8px; font-size: 12px; }}
    QMenu {{ background: {r['surface_container']}; color: {r['on_surface']}; border: 1px solid {r['outline_variant']};
             border-radius: {min(card, 20)}px; padding: 6px; }}
    QMenu::item {{ padding: 7px 26px 7px 12px; border-radius: {min(button, 13)}px; }}
    QMenu::item:selected {{ background: {r['hover']}; color: {r['on_hover']}; }}
    QMenu::item:disabled {{ color: {translucent(r['on_surface'], 0.35)}; background: transparent; }}
    QMenu::separator {{ height: 1px; background: {r['outline_variant']}; margin: 5px 8px; }}
    """
