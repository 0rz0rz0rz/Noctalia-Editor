"""A temporary home for the tests: generated files, their own settings and recovery folder, no window on the desktop.

Import this before anything of the app. Nothing outside the temporary folder is ever read or written.
"""

import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "noctalia-editor-app"
sys.path[:0] = [str(APP), str(APP / "host")]
HOME = Path(tempfile.mkdtemp(prefix="noctalia-editor-test-"))
atexit.register(shutil.rmtree, HOME, ignore_errors=True)
os.environ.update(HOME=str(HOME), XDG_DATA_HOME=str(HOME / "data"), XDG_CONFIG_HOME=str(HOME / "config"),
                  XDG_STATE_HOME=str(HOME / "state"), XDG_RUNTIME_DIR=str(HOME), QT_QPA_PLATFORM="offscreen",
                  LANG="en_US.UTF-8", LC_NUMERIC="de_DE.UTF-8", LC_TIME="de_DE.UTF-8")
for name in ("LC_ALL", "DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORMTHEME", "QT_STYLE_OVERRIDE", "DBUS_SESSION_BUS_ADDRESS"):
    os.environ.pop(name, None)
STATE = HOME / "state" / "noctalia-editor"


def folder(name):
    path = HOME / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def run():
    """Like the app, leave without taking Qt and the threads apart."""
    import unittest
    result = unittest.main(exit=False).result
    shutil.rmtree(HOME, ignore_errors=True)
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(not result.wasSuccessful())
