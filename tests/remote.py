"""The real app in a process of its own, controlled through its standard input. Used by test_processes.py.

Each line is a Python expression about `w` (the window); the answer is its repr on a line of its own.
"""

import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "noctalia-editor-app"
sys.path[:0] = [str(APP), str(APP / "host")]

import main

create = main.create_window


def create_window(app, colorer=None):
    from PySide6.QtCore import QSocketNotifier
    from PySide6.QtTest import QTest
    window = create(app, colorer)
    names = {"w": window, "QTest": QTest, "app": app}
    notifier = QSocketNotifier(0, QSocketNotifier.Type.Read, app)

    def answer():
        line = sys.stdin.readline()
        if not line:
            notifier.setEnabled(False)
            return
        try:
            result = eval(line, names)
        except Exception as error:
            result = f"{type(error).__name__}: {error}"
        print(repr(result), flush=True)
    notifier.activated.connect(answer)
    window.control = notifier
    return window


main.create_window = create_window
sys.exit(main.run(sys.argv[1:]))
