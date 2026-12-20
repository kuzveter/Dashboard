"""Bounded background execution on one QThreadPool. Callbacks are always delivered on the thread that
created the pool (the GUI thread) through a relay QObject; worker errors are reported, never swallowed."""
import logging
import threading

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

log = logging.getLogger("nexus.workers")


class _Relay(QObject):
    deliver = Signal(object, object)

    def __init__(self):
        super().__init__()
        self.deliver.connect(self._call)

    @Slot(object, object)
    def _call(self, cb, arg):
        try:
            cb(arg)
        except Exception:
            log.exception("worker callback failed")


class _Task(QRunnable):
    def __init__(self, relay, fn, args, kwargs, on_result, on_error):
        super().__init__()
        self.relay, self.fn, self.args, self.kwargs = relay, fn, args, kwargs
        self.on_result, self.on_error = on_result, on_error

    def run(self):
        try:
            res = self.fn(*self.args, **self.kwargs)
        except Exception as e:
            log.exception("worker task failed")
            if self.on_error:
                self.relay.deliver.emit(self.on_error, f"{type(e).__name__}: {e}")
        else:
            if self.on_result:
                self.relay.deliver.emit(self.on_result, res)


class WorkerPool:
    def __init__(self, max_threads: int = 4):
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(max_threads)
        self.relay = _Relay()
        self._cancels: list[threading.Event] = []

    def submit(self, fn, on_result=None, on_error=None, *args, **kwargs):
        t = _Task(self.relay, fn, args, kwargs, on_result, on_error)
        self.pool.start(t)
        return t

    def stream(self, gen_factory, on_batch, on_done=None, on_error=None, batch: int = 50) -> threading.Event:
        """gen_factory(cancel_event) -> iterable; items delivered to on_batch(list) in batches."""
        cancel = threading.Event()
        self._cancels.append(cancel)

        def run():
            buf = []
            try:
                for item in gen_factory(cancel):
                    buf.append(item)
                    if len(buf) >= batch:
                        self.relay.deliver.emit(on_batch, buf)
                        buf = []
                    if cancel.is_set():
                        break
                if buf:
                    self.relay.deliver.emit(on_batch, buf)
                return len(buf)
            finally:
                try:                        # завершённые стримы не копят cancel-события (review fix 7)
                    self._cancels.remove(cancel)
                except ValueError:
                    pass
        self.submit(run, on_done, on_error)
        return cancel

    def shutdown(self, timeout_ms: int = 5000) -> bool:
        for c in self._cancels:
            c.set()
        return self.pool.waitForDone(timeout_ms)
