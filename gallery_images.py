"""Bounded background image loading for the desktop gallery."""
from collections import deque
from dataclasses import dataclass
from threading import Event

from PIL import Image, ImageOps
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal, Slot
from PySide6.QtGui import QImage

import project_store
import worker


@dataclass(frozen=True)
class Photo:
    path: str
    stamp: str


def decode(photo, cancelled):
    path = project_store.photo_path(photo.path)
    if project_store.local_path(path) != path:
        raise ValueError("Preview refused a linked original.")
    if worker.stamp(path) != photo.stamp:
        raise ValueError("Photo changed. Rescan the folder.")
    with Image.open(path) as image:
        image.thumbnail((1200, 800))
        if cancelled.is_set():
            return None
        rgb = ImageOps.exif_transpose(image).convert("RGB")
        # Own the pixels independently of Pillow and the temporary byte buffer.
        return QImage(rgb.tobytes(), rgb.width, rgb.height, 3 * rgb.width,
                      QImage.Format_RGB888).copy()


class _Results(QObject):
    finished = Signal(object, object, object, str)


class _Load(QRunnable):
    def __init__(self, photo, cancelled, results):
        super().__init__()
        self.photo = photo
        self.cancelled = cancelled
        self.results = results

    def run(self):
        image, error = None, ""
        try:
            if not self.cancelled.is_set():
                image = decode(self.photo, self.cancelled)
        except Exception as exc:
            error = str(exc) or "Could not read the image."
        self.results.finished.emit(self.cancelled, self.photo, image, error)


class ImageQueue(QObject):
    """Only one job at a time enters the pool. Replacing the list drops pending work."""
    ready = Signal(object, object, str)

    def __init__(self, parent):
        super().__init__(parent)
        self._pending = deque()
        self._active = False
        self._closed = False
        self._cancelled = Event()
        # A running task retains this independent sender even after the window closes.
        self._results = _Results()
        self._results.finished.connect(self._finished, Qt.QueuedConnection)

    def replace(self, photos=()):
        if self._closed:
            return
        self._cancelled.set()
        self._cancelled = Event()
        self._pending = deque(photos)
        self._start()

    def _start(self):
        if not self._active and self._pending:
            self._active = True
            task = _Load(self._pending.popleft(), self._cancelled, self._results)
            QThreadPool.globalInstance().start(task)

    @Slot(object, object, object, str)
    def _finished(self, cancelled, photo, image, error):
        self._active = False
        if not cancelled.is_set():
            self.ready.emit(photo, image, error)
        self._start()

    def close(self):
        self._closed = True
        self._cancelled.set()
        self._pending.clear()
