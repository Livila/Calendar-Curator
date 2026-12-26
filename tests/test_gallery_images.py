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

    def test_slow_decode_never_blocks_navigation_or_delivers_old_results(self):
        slow, skipped, latest = self.photo(), self.photo("skip.jpg"), self.photo("last.jpg")
        entered, release = Event(), Event()
        started = []
        decode = images.decode

        def delayed(photo, cancelled, cached):
            started.append(photo)
            if photo == slow:
                entered.set()
                if not release.wait(5):
                    raise AssertionError("Blocked GUI thread")
                raise OSError("obsolete error")
            return decode(photo, cancelled, cached)

        with patch.object(images, "decode", delayed):
            self.queue.replace([slow])
            try:
                self.wait(entered.is_set)
                self.queue.replace([skipped])
                self.queue.replace([latest], delay=25)
                self.assertFalse(self.results)
            finally:
                release.set()
            self.wait(lambda: self.results)
        self.assertEqual(started, [slow, latest])
        self.assertEqual([r[0] for r in self.results], [latest])
        self.assertFalse(self.results[0][2])

    def test_rapid_selection_decodes_only_last_photo(self):
        photos = [self.photo(f"p{i}.jpg") for i in range(10)]
        with patch.object(images, "decode", wraps=images.decode) as decode:
            for photo in photos:
                self.queue.replace([photo], delay=35)
            self.wait(lambda: self.results)
            self.assertEqual(decode.call_count, 1)
        self.assertEqual(self.results[0][0], photos[-1])

    def test_close_rejects_late_results_and_frees_cache(self):
        image = QImage(10, 10, QImage.Format_RGB32)
        self.queue.cache.put("initial", image)
        entered, release, done = Event(), Event(), Event()

        def blocked(*args):
            entered.set()
            release.wait(5)
            done.set()
            return image

        with patch.object(images, "decode", blocked):
            self.queue.replace([self.photo(), self.photo("pending.jpg")])
            try:
                self.wait(entered.is_set)
                self.queue.close()
                self.assertFalse(done.is_set())
            finally:
                release.set()
            self.wait(done.is_set)
        self.qt.processEvents()
        self.assertFalse(self.results)
        self.assertEqual(self.queue.cache.used, 0)

    def test_heic_and_jpeg_orientation(self):
        for name in ("image.heic", "image.jpg"):
            with self.subTest(name=name):
                path = self.root / name
                image = Image.new("RGB", (81, 60), "green")
                exif = Image.Exif()
                exif[274] = 6
                image.save(path, exif=exif.tobytes())
                key = images.Photo(str(path), worker.stamp(path), self.root)
                self.results.clear()
                self.queue.replace([key])
                self.wait(lambda: self.results)
                _, result, error = self.results[0]
                self.assertFalse(error)
                self.assertEqual((result.width(), result.height()), (60, 81))

    def test_reject_network_and_linked_paths_before_opening(self):
        local = self.photo()
        network = images.Photo("//example.invalid/share/photo.jpg", "1", self.root)
        with patch.object(images.Image, "open") as opener:
            with self.assertRaises(ValueError):
                images.decode(network, Event())
            with patch.object(images.project_store, "local_path", return_value=self.root / "other.jpg"):
                with self.assertRaises(ValueError):
                    images.decode(local, Event())
            opener.assert_not_called()
