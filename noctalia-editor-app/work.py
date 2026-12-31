"""The window's side of worker.py: starts the process, sends jobs, hands the answers over, and starts it again when it dies."""

import marshal
import os
import queue
import subprocess
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))


def spawn(purpose):
    """Start the process. Without Qt, so that main.py can do it before loading Qt."""
    return subprocess.Popen([sys.executable, "-I", os.path.join(HERE, "worker.py"), purpose], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0, start_new_session=True)


def _make_worker():
    from PySide6.QtCore import QObject, QSocketNotifier, Signal

    class Worker(QObject):
        """`answered` gets a dict with the "id" that `send` returned; {"id": …, "died": True} when the process ended over a job."""

        answered = Signal(dict)

        def __init__(self, purpose, parent=None, process=None):
            super().__init__(parent)
            self.purpose, self.process, self.notifier = purpose, None, None
            self.buffer, self.number, self.waiting = bytearray(), 0, []
            if process:
                self._attach(process)

        def _attach(self, process):
            self.process, self.buffer = process, bytearray()
            os.set_blocking(process.stdout.fileno(), False)
            self.notifier = QSocketNotifier(process.stdout.fileno(), QSocketNotifier.Type.Read, self)
            self.notifier.activated.connect(self._read)
            self.outbox = queue.SimpleQueue()
            # A thread, because a pipe holds only 64 KB and the process may be busy: the window must not wait for it.
            threading.Thread(target=self._write, args=(process.stdin, self.outbox), daemon=True).start()

        @staticmethod
        def _write(target, outbox):
            while (message := outbox.get()) is not None:
                body = marshal.dumps(message)
                try:
                    view = memoryview(len(body).to_bytes(8, "little") + body)
                    while view:
                        view = view[target.write(view):]
                except (OSError, ValueError):
                    return
            try:
                target.close()
            except OSError:
                pass

        def send(self, op, **values):
            if self.process is None:
                self._attach(spawn(self.purpose))
            self.number += 1
            if op != "close":
                self.waiting.append(self.number)
            self.outbox.put({"op": op, "id": self.number, **values})
            return self.number

        def _read(self):
            try:
                while data := os.read(self.process.stdout.fileno(), 1 << 20):
                    self.buffer += data
                    if len(self.buffer) > 4 << 20:
                        break
                else:
                    self._died()
                    return
            except BlockingIOError:
                pass
            except OSError:
                self._died()
                return
            at = 0
            messages = []
            while len(self.buffer) - at >= 8:
                size = int.from_bytes(self.buffer[at:at + 8], "little")
                if len(self.buffer) - at - 8 < size:
                    break
                messages.append(marshal.loads(memoryview(self.buffer)[at + 8:at + 8 + size]))
                at += 8 + size
            del self.buffer[:at]
            for message in messages:
                if message["id"] in self.waiting and ("line" not in message and "name" not in message):
                    self.waiting = [number for number in self.waiting if number > message["id"]]
                self.answered.emit(message)

        def _died(self):
            """Over the job it was working on, which is the oldest one. The caller sends the others again if they still matter."""
            waiting, self.waiting = self.waiting, []
            self.stop()
            for number in waiting:
                self.answered.emit({"id": number, "died": True})

        def stop(self):
            if self.process:
                process, self.process = self.process, None
                self.notifier.setEnabled(False)
                self.notifier.deleteLater()
                self.outbox.put(None)
                process.kill()
                process.wait()
                process.stdout.close()

    return Worker


def __getattr__(name):
    """`work.Worker` needs Qt; `work.spawn` runs before Qt is loaded."""
    if name == "Worker":
        globals()["Worker"] = _make_worker()
        return globals()["Worker"]
    raise AttributeError(name)
