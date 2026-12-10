from __future__ import annotations

import traceback
from threading import Event

from PySide6.QtCore import QThread, Signal, QObject, QRunnable

from .imaging import Cancelled


class Job(QThread):
    progress = Signal(int, int, str)
    result = Signal(object)
    failed = Signal(object)
    cancelled = Signal()

    def __init__(self, function, parent=None):
        super().__init__(parent)
        self.function = function
        self.stop = Event()

    def run(self):
        try:
            result = self.function(self.progress.emit, self.stop.is_set)
            self.result.emit(result)
        except Cancelled:
            self.cancelled.emit()
        except Exception as exc:
            self.failed.emit((exc, traceback.format_exc()))


class TaskSignals(QObject):
    done = Signal(object)


class Task(QRunnable):
    def __init__(self, function, callback):
        super().__init__()
        self.function = function
        self.signals = TaskSignals()
        self.signals.done.connect(callback)

    def run(self):
        try:
            value = self.function()
        except Exception as e:
            value = e
        self.signals.done.emit(value)
