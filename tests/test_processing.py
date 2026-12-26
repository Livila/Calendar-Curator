"""Bound the work performed on cached photos, without timing-dependent assertions."""
from contextlib import closing, redirect_stdout
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
import worker


class ProcessingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.photos = root / "photos"
        self.photos.mkdir()
        data = patch.object(worker, "DATA", self.photos / "project")
        data.start()
        self.addCleanup(data.stop)
        self.statements = []
        self.events = []

    def photo(self, name, month=1):
        path = self.photos / name
        exif = Image.Exif()
        exif[36867] = f"2024:{month:02}:01 12:00:00"
        Image.new("RGB", (80, 60), "blue").save(path, exif=exif)
        return path

    def process(self, mode, limit=0):
        self.statements.clear()
        self.events.clear()
        connect = worker.connect

        def traced():
            db = connect()
            db.set_trace_callback(self.statements.append)
            return db

        with patch.object(worker, "connect", traced), redirect_stdout(io.StringIO()), \
                patch.object(worker, "emit", side_effect=lambda **e: self.events.append(e)), \
                patch.object(worker, "verify_local_model"), \
                patch.object(worker, "local_score", return_value=(8, "test", "test")):
            worker.run(self.photos, 2024, mode, quick_limit=limit)
        return [e["file"] for e in self.events if e.get("phase") == "analyzing"]

    def test_cached_reads_are_batched_and_do_not_reopen_photos(self):
        for i in range(12):
            self.photo(f"{i}.jpg")
        self.process("analyze")
        with patch.object(Image, "open", side_effect=AssertionError("unexpected decode")) as opened:
            for mode in ("scan", "analyze"):
                self.process(mode)
                self.assertFalse(any("error" in event for event in self.events))
                self.assertEqual(opened.call_count, 0)
                reads = [q for q in self.statements if q.startswith("SELECT")]
                self.assertLessEqual(len(reads), 2)
                self.assertNotIn("COMMIT", self.statements)
                self.assertEqual(self.events[-1]["processed"], 12)

    def test_limits_and_resume_preserve_ties_months_and_favorite_order(self):
        names = ["a.jpg", "b.jpg", "c.jpg", "d.jpg", "e.jpg", "f.jpg"]
        for i, name in enumerate(names):
            self.photo(name, 1 + i // 4)
        self.process("scan")
        with closing(worker.connect()) as db:
            for name, score, choice in zip(names, [7, 7, 10, 9, 6, 8], [0, 0, -1, 1, 0, 0]):
                db.execute("UPDATE photos SET quick_score=?,choice=? WHERE path=?",
                           (score, choice, str(self.photos / name)))
            db.commit()
        self.assertEqual(self.process("analyze", 1), ["f.jpg", "a.jpg", "d.jpg"])
        self.assertEqual(self.process("analyze", 2), ["b.jpg", "e.jpg"])
        first = next(e for e in self.events if e.get("phase") == "count")
        self.assertEqual((first["total"], first["pending"]), (5, 2))
        self.assertEqual(self.process("analyze"), [])
        self.assertNotIn("COMMIT", self.statements)
