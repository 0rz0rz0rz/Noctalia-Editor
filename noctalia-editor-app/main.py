#!/usr/bin/env python3
"""Entry point of the editor.

    main.py [file, file:line or file:line:column …]    open them; a window that is already open does it instead
    main.py --selftest [picture.png]                   check the app without a window, save a picture of it and exit
"""

import os
import re
import sys

APP_DIR = os.path.dirname(os.path.abspath(__file__))
for _path in (os.path.join(APP_DIR, "host"), APP_DIR):
    if _path not in sys.path:
        sys.path.insert(0, _path)

APP_ID = "noctalia-editor"


def create_app():
    # The desktop portal brings the desktop's own file dialog (in Noctalia: Luciole's). KDE's theme has one itself.
    if "KDE" not in os.environ.get("XDG_CURRENT_DESKTOP", "").split(":"):
        os.environ["QT_QPA_PLATFORMTHEME"] = "xdgdesktopportal"
    from PySide6.QtWidgets import QApplication
    from strings import t
    QApplication.setStyle("Fusion")  # the style sheet draws everything; don't load the desktop's style for it
    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_ID)
    app.setApplicationDisplayName(t("app.name"))
    app.setDesktopFileName(APP_ID)  # the Wayland app id
    return app


def quit_on_signals(app, window):
    """Ctrl+C and SIGTERM keep the unsaved text and end the app without a question. Python runs signal handlers only between its
    own steps, so a wakeup socket gives Qt's event loop something to do."""
    import signal
    import socket
    from PySide6.QtCore import QSocketNotifier
    reader, writer = socket.socketpair()
    writer.setblocking(False)
    signal.set_wakeup_fd(writer.fileno())
    notifier = QSocketNotifier(reader.fileno(), QSocketNotifier.Type.Read, app)
    notifier.activated.connect(lambda *_: reader.recv(64))
    app._signal_wakeup = (reader, writer, notifier)
    for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, lambda *_: window.end_now())
    app.commitDataRequest.connect(lambda *_: window.keep_everything())


def create_window(app, colorer=None):
    from theme import Theme
    from window import EditorWindow
    return EditorWindow(Theme(app.palette, app), colorer)


def places(arguments, folder=""):
    """[[full path, line, column]] from the command line. A file that is really called "a:12" is that file."""
    found = []
    for argument in arguments:
        if argument.startswith("file://"):
            from PySide6.QtCore import QUrl
            argument = QUrl(argument).toLocalFile()
        line = column = 0
        path = os.path.abspath(os.path.join(folder, argument))
        match = re.fullmatch(r"(.+?):(\d{1,9})(?::(\d{1,9}))?:?", path, re.S)
        if match and not os.path.lexists(path):
            path, line, column = match.group(1), int(match.group(2)), int(match.group(3) or 1)
        found.append([path, line, column])
    return found


def run(arguments):
    import instance
    import work
    wanted, made = places(arguments), {}

    def prepare():
        made["colorer"] = work.spawn("color")   # it gets ready while Qt loads
        made["app"] = create_app()              # Qt's sockets need it
    # A launcher's activation token lets the running window take the focus on Wayland.
    message = {"files": wanted, "token": os.environ.get("XDG_ACTIVATION_TOKEN", "")}
    server = instance.claim(message, meanwhile=prepare)
    if server is None:
        return 0
    app = made["app"]
    window = create_window(app, made["colorer"])
    quit_on_signals(app, window)

    def activated(message):
        if isinstance(message.get("token"), str) and message["token"]:
            os.environ["XDG_ACTIVATION_TOKEN"] = message["token"]
        window.raise_()
        window.activateWindow()
        files = message.get("files")
        window.open_all([place for place in files if isinstance(place, list) and len(place) == 3 and isinstance(place[0], str)]
                        if isinstance(files, list) else [])
    server.activated.connect(activated)
    window.start(wanted)
    window.show()
    status = app.exec()
    server.server.close()
    sys.stdout.flush()
    os._exit(status)  # everything is written by now; don't wait for threads that only read


def main():
    import argparse
    parser = argparse.ArgumentParser(prog=APP_ID, description="A text editor that looks like the Noctalia shell.")
    parser.add_argument("files", nargs="*", metavar="file", help="a file, file:line or file:line:column")
    parser.add_argument("--selftest", nargs="?", metavar="PICTURE", const="", default=None,
                        help="check the app without a window, save a picture of it and exit")
    args = parser.parse_args()
    if args.selftest is not None:
        import selftest
        return selftest.main(args.selftest)
    return run(args.files)


if __name__ == "__main__":
    sys.exit(main())
