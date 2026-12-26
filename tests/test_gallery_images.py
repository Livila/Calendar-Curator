import os
from pathlib import Path
import tempfile
from threading import Event
import time
import unittest
from unittest.mock import patch

from PIL import Image
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

import gallery_images as images
import worker


class GalleryImageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.dict(os.environ, {"QT_QPA_PLATFORM": "offscreen"}):
            cls.qt = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.queue = images.ImageQueue(None, 1024 * 1024)
        self.addCleanup(self.queue.close)
        self.results = []
        self.queue.ready.connect(lambda *args: self.results.append(args))

    def photo(self, name="photo.jpg", color="red"):
        path = self.root / name
        Image.new("RGB", (81, 60), color).save(path)
        return images.Photo(str(path), worker.stamp(path), self.root)

    def wait(self, condition):
        until = time.monotonic() + 8
        while not condition():
            self.assertLess(time.monotonic(), until, "Gallery operation timed out")
            self.qt.processEvents()
            time.sleep(.002)

    def test_cache_size_recency_replacement_and_clear(self):
        pixel = QImage(10, 10, QImage.Format_RGB32)
        cache = images.ImageCache(800)
        for key in ("first", "second", "second"):
            cache.put(key, pixel)
        self.assertIs(cache.get("first"), pixel)
        cache.put("third", pixel)
        self.assertIsNone(cache.get("second"))
        cache.put("large", QImage(100, 100, QImage.Format_RGB32))
        self.assertIsNone(cache.get("large"))
        self.assertEqual(cache.used, 800)
        cache.clear()
        self.assertEqual(cache.used, 0)
        self.assertIsNone(cache.get("first"))

    def test_prefetch_is_silent_and_validates_original_on_reuse(self):
        photo = self.photo()
        self.queue.replace([photo], prefetch=True)
        self.wait(lambda: self.queue.cache.get(photo) is not None)
        self.assertFalse(self.results)
        with patch.object(images.Image, "open", side_effect=AssertionError("Repeated decode")):
            self.queue.replace([photo])
            self.wait(lambda: self.results)
        self.assertFalse(self.results[0][2])
        self.assertGreater(self.results[0][1].pixelColor(20, 20).red(), 240)
        Path(photo.path).write_bytes(b"changed")
        self.queue.replace([photo])
        self.wait(lambda: len(self.results) == 2)
        self.assertIn("Rescan", self.results[-1][2])
