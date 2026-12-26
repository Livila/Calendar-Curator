"""Regression cases for rescans and selection."""
import io
import json
import os
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import worker


class ScanRegressionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.photos = root / "photos"
        self.photos.mkdir()
        data = patch.object(worker, "DATA", root / "project")
        data.start()
        self.addCleanup(data.stop)
        self.photo = self.photos / "sample.JPG"
        exif = Image.Exif()
        exif[36867] = "2024:02:29 12:00:00"
        Image.new("RGB", (80, 60), "blue").save(self.photo, exif=exif)

    def scan(self):
        output = io.StringIO()
        with redirect_stdout(output):
            worker.run(self.photos, 2024, "scan")
        return [json.loads(line) for line in output.getvalue().splitlines()]

    def test_cached_scan_keeps_choice_and_capture_date(self):
        self.scan()
        with closing(worker.connect()) as db:
            db.execute("UPDATE photos SET choice=1")
            db.commit()
            self.scan()
            self.assertEqual(db.execute("SELECT choice,capture_date FROM photos").fetchall(),
                             [(1, "2024-02-29")])

    def test_timestamp_only_change_keeps_exclusion(self):
        self.scan()
        with closing(worker.connect()) as db:
            db.execute("UPDATE photos SET choice=-1")
            db.commit()
            stamp = self.photo.stat().st_mtime + 60
            os.utime(self.photo, (stamp, stamp))
            self.scan()
            self.assertEqual(db.execute("SELECT choice FROM photos").fetchall(), [(-1,)])

    def test_corrupt_file_is_reported_alongside_valid_photo(self):
        (self.photos / "broken.jpg").write_bytes(b"invalid image")
        events = self.scan()
        with closing(worker.connect()) as db:
            self.assertEqual(db.execute("SELECT path FROM photos").fetchall(), [(str(self.photo),)])
        self.assertTrue(any("broken.jpg" in event.get("error", "") for event in events), events)

    def test_changed_favorite_keeps_choice_but_invalidates_scores(self):
        self.scan()
        with closing(worker.connect()) as db:
            db.execute("UPDATE photos SET choice=1, score=9, quick_score=8, model='old'")
            db.commit()
            stamp = self.photo.stat().st_mtime + 60
            os.utime(self.photo, (stamp, stamp))
            self.scan()
            self.assertEqual(db.execute("SELECT choice,score,quick_score,model FROM photos").fetchone(),
                             (1, None, None, None))

    def test_missing_original_leaves_gallery_and_returns_with_choice(self):
        import selection
        self.scan()
        with closing(worker.connect()) as db:
            db.execute("UPDATE photos SET choice=1")
            db.commit()
            original = self.photo.read_bytes()
            self.photo.unlink()
            self.assertIn({"unavailable": 1}, self.scan())
            self.assertEqual(selection.Scope(2024).periods(db), [])
            self.assertFalse(list(selection.Scope(2024).select(db, 5, favorites=True)))
            self.photo.write_bytes(original)
            self.scan()
            self.assertEqual(selection.Scope(2024).periods(db), ["2024-02"])
            self.assertEqual(db.execute("SELECT choice FROM photos").fetchone(), (1,))
