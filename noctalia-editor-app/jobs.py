"""Work that touches the disk, in threads, with the answer in the window's thread."""

import concurrent.futures

from PySide6.QtCore import QObject, Signal


class Jobs(QObject):
    _done = Signal(object, object)

    def __init__(self, parent=None, threads=4):
        super().__init__(parent)
        self.pool = concurrent.futures.ThreadPoolExecutor(threads)
        self.running = set()
        self._done.connect(lambda then, result: then(result))

    def run(self, work, then=None):
        """`then` gets what `work` returned, or the exception it raised."""
        def job():
            try:
                result = work()
            except Exception as error:
                result = error
            if then:
                self._done.emit(then, result)
            return result
        future = self.pool.submit(job)
        self.running.add(future)
        future.add_done_callback(self.running.discard)
        return future

    def wait(self, seconds=None):
        concurrent.futures.wait(list(self.running), seconds)
