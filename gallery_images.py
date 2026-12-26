"""Bounded background image loading for the desktop gallery."""
from collections import OrderedDict, deque
from dataclasses import dataclass
from pathlib import Path
from threading import Event, Lock

from PIL import Image, ImageOps
from PySide6.QtCore import QCoreApplication, QObject, QRunnable, QThreadPool, QTimer, Qt, Signal, Slot
from PySide6.QtGui import QImage

import project_store
import worker


@dataclass(frozen=True)
class Photo:
    path: str
    stamp: str
    project: Path
    thumbnail: bool = False


def pixels(image, size, cancelled):
    if cancelled.is_set():
        return None
    image.thumbnail(size)
    if cancelled.is_set():
        return None
    rgb = ImageOps.exif_transpose(image).convert("RGB")
    # Own the pixels independently of Pillow and the temporary byte buffer.
    return QImage(rgb.tobytes(), rgb.width, rgb.height, 3 * rgb.width,
                  QImage.Format_RGB888).copy()


def decode(photo, cancelled, cached=None):
    path = project_store.photo_path(photo.path)
    if photo.thumbnail:
        thumb = worker._thumbnail_file(photo.path, photo.stamp, project=photo.project)
        if project_store.local_path(thumb) != thumb:
            raise ValueError("Refusing a linked thumbnail.")
        try:
            with Image.open(thumb, formats=["JPEG"]) as image:
                return pixels(image, (240, 180), cancelled)
        except (OSError, ValueError, Image.DecompressionBombError):
            # A missing or corrupt scan cache need not prevent review.
            if cancelled.is_set():
                return None

    if project_store.local_path(path) != path:
        raise ValueError("Preview refused a linked original.")
    if worker.stamp(path) != photo.stamp:
        raise ValueError("Photo changed. Rescan the folder.")
    if cached is not None:
        return cached
    with Image.open(path) as image:
        return pixels(image, (240, 180) if photo.thumbnail else (1200, 800), cancelled)


class ImageCache:
    """GUI-thread LRU bounded by pixel storage and number of entries."""

    def __init__(self, budget):
        self.budget = budget
        self.images = OrderedDict()
        self.used = 0

    def get(self, photo):
        image = self.images.get(photo)
        if image is not None:
            self.images.move_to_end(photo)
        return image

    def put(self, photo, image):
        old = self.images.pop(photo, None)
        if old is not None:
            self.used -= old.sizeInBytes()
        if image.sizeInBytes() > self.budget:
            return
        self.images[photo] = image
        self.used += image.sizeInBytes()
        while self.used > self.budget or len(self.images) > 200:
            self.used -= self.images.popitem(last=False)[1].sizeInBytes()

    def clear(self):
        self.images.clear()
        self.used = 0


class _Results(QObject):
    finished = Signal(object, object, object, str)

    def __init__(self):
        super().__init__()
        self._lock = Lock()
        self._stopped = False

    def send(self, *args):
        # Serialize just the queued signal with teardown, never the decode itself.
        with self._lock:
            if not self._stopped:
                self.finished.emit(*args)

    def stop(self):
        with self._lock:
            self._stopped = True


class _Load(QRunnable):
    def __init__(self, photo, cancelled, results, cached):
        super().__init__()
        self.cached = cached
        self.photo = photo
        self.cancelled = cancelled
        self.results = results

    def run(self):
        image, error = None, ""
        try:
            if not self.cancelled.is_set():
                image = decode(self.photo, self.cancelled, self.cached)
        except FileNotFoundError:
            error = "Original not found. Reconnect the drive or rescan the folder."
        except PermissionError:
            error = "Check that you have permission to read the original."
        except OSError:
            error = "Could not read the original. Check the file and rescan the folder."
        except Exception as exc:
            error = str(exc) or "Could not read the image."
        self.results.send(self.cancelled, self.photo, image, error)


class ImageQueue(QObject):
    """Only one job at a time enters the pool. Replacing the list drops pending work."""
    ready = Signal(object, object, str)

    def __init__(self, parent, budget):
        super().__init__(parent)
        self.cache = ImageCache(budget)
        self._prefetch = False
        self._pending = deque()
        self._active = False
        self._delay = QTimer(self)
        self._delay.setSingleShot(True)
        self._delay.timeout.connect(self._start)
        self._closed = False
        self._cancelled = Event()
        # A running task retains this independent sender even after the window closes.
        self._results = _Results()
        self._results.finished.connect(self._finished, Qt.QueuedConnection)
        QCoreApplication.instance().aboutToQuit.connect(self.close)

    def replace(self, photos=(), *, prefetch=False, delay=0):
        if self._closed:
            return
        self._cancelled.set()
        self._cancelled = Event()
        self._prefetch = prefetch
        self._pending = deque(photos)
        self._delay.stop()
        if delay and self._pending and self.cache.get(self._pending[0]) is None:
            self._delay.start(delay)
        else:
            self._start()

    def _start(self):
        if not self._active and not self._delay.isActive() and self._pending:
            self._active = True
            photo = self._pending.popleft()
            # Revalidate the original on the worker even for a warm preview.
            task = _Load(photo, self._cancelled, self._results, self.cache.get(photo))
            QThreadPool.globalInstance().start(task)

    @Slot(object, object, object, str)
    def _finished(self, cancelled, photo, image, error):
        self._active = False
        if not cancelled.is_set():
            if image is not None:
                self.cache.put(photo, image)
            if not self._prefetch:
                self.ready.emit(photo, image, error)
        self._start()

    @Slot()
    def close(self):
        self._results.stop()
        self._delay.stop()
        self._closed = True
        self._cancelled.set()
        self._pending.clear()
        self.cache.clear()
