"""Run the window without a user: for --selftest, tests/ and tools/."""

import os
import time


def pause(seconds=0.05):
    wait(lambda: False, seconds, strict=False)


def wait(condition, seconds=10, strict=True):
    """Keep the window running until `condition()`. The short sleeps let the threads run."""
    from PySide6.QtCore import QCoreApplication
    end = time.monotonic() + seconds
    while not condition():
        if time.monotonic() > end:
            if strict:
                raise RuntimeError("timed out")
            return
        QCoreApplication.processEvents()
        time.sleep(0.002)


def quiet(window):
    """Wait until every text has its colors and nothing is being read or written."""
    wait(lambda: not window.coloring and not window.color_later and not window.color_timer.isActive() and not window.disk.running
         and not any(tab.saving or tab.opening or tab.editor.loading for tab in window.all_tabs()), 30)


def isolate(home):
    """Keep the user's settings, recent files and unsaved texts out of it, and the window off the desktop."""
    os.environ.update(XDG_DATA_HOME=f"{home}/data", XDG_CONFIG_HOME=f"{home}/config", XDG_STATE_HOME=f"{home}/state", QT_QPA_PLATFORM="offscreen")
    for name in ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORMTHEME", "QT_STYLE_OVERRIDE"):
        os.environ.pop(name, None)


def close(window):
    """Without a question, whatever is unsaved."""
    from PySide6.QtCore import QCoreApplication, QEvent
    window.disk.wait(20)
    window.question.hide()
    window._close_now()
    window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
