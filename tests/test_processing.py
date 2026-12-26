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

    def test_quick_uses_one_open_and_matches_oriented_scores(self):
        import pillow_heif
        from quick_review import quality_score
        source = Image.linear_gradient("L").resize((640, 320)).convert("RGB")
        exif = Image.Exif()
        exif[274] = 6
        exif[36867] = "2024:02:13 14:15:16"
        jpeg, heic = self.photos / "sample.jpg", self.photos / "sample.heic"
        source.save(jpeg, exif=exif)
        pillow_heif.from_pillow(source).save(heic, exif=exif.tobytes())
        expected = {}
        for path in (jpeg, heic):
            with Image.open(path) as image:
                expected[str(path)] = (worker.fingerprint(image), quality_score(image))
        with patch.object(Image, "open", wraps=Image.open) as opened:
            self.process("quick")
            self.assertEqual(opened.call_count, 2)
            self.process("quick")
            self.assertEqual(opened.call_count, 2)
            self.assertNotIn("COMMIT", self.statements)
        with closing(worker.connect()) as db:
            rows = db.execute("SELECT path,fingerprint,quick_score FROM photos")
            self.assertEqual({key: (fp, score) for key, fp, score in rows}, expected)

    def test_quick_skips_exclusions_and_preserves_existing_analysis(self):
        good = self.photo("good.jpg")
        excluded = self.photo("excluded.jpg")
        self.process("analyze")
        with closing(worker.connect()) as db:
            db.execute("UPDATE photos SET choice=-1 WHERE path=?", (str(excluded),))
            db.commit()
            before = db.execute("SELECT score,description,model FROM photos WHERE path=?",
                                (str(good),)).fetchone()
            with patch.object(Image, "open", wraps=Image.open) as opened:
                self.process("quick")
                opened.assert_called_once_with(good)
            self.assertEqual(db.execute("SELECT score,description,model FROM photos WHERE path=?",
                                        (str(good),)).fetchone(), before)
            self.assertEqual(db.execute("SELECT choice,quick_score FROM photos WHERE path=?",
                                        (str(excluded),)).fetchone(), (-1, None))
            self.assertEqual(self.events[1]["pending"], 1)
            self.assertEqual(self.events[-2]["pending"], 0)

    def test_interrupted_quick_resumes_from_last_reported_checkpoint(self):
        for i in range(35):
            self.photo(f"{i}.jpg")
        committed = []

        def interrupt(**event):
            if event.get("phase") == "count" and event["processed"]:
                committed.append(event["processed"])
                raise KeyboardInterrupt

        with patch.object(worker, "emit", side_effect=interrupt), \
                patch.object(worker.time, "monotonic", return_value=0):
            with self.assertRaises(KeyboardInterrupt):
                worker.run(self.photos, 2024, "quick")
        self.assertEqual(committed, [32])
        with closing(worker.connect()) as db:
            self.assertEqual(db.execute("SELECT COUNT(quick_score) FROM photos").fetchone()[0], 32)
        with patch.object(Image, "open", wraps=Image.open) as opened:
            self.process("quick")
            self.assertEqual(opened.call_count, 3)
        self.assertEqual(self.events[-2]["processed"], 35)

    def test_scan_skips_other_years_and_repairs_only_missing_thumbnail(self):
        path = self.photo("current.jpg")
        exif = Image.Exif()
        exif[36867] = "2023:10:01 10:00:00"
        Image.new("RGB", (20, 20)).save(self.photos / "older.jpg", exif=exif)
        self.process("quick")
        self.assertEqual(self.events[-2]["outside"], 1)
        self.assertEqual(self.events[-2]["processed"], 1)
        self.assertEqual(self.events[-2]["percent"], 100)
        thumb = worker.thumbnail_path(path, worker.stamp(path))
        thumb.unlink()
        self.process("quick")
        self.assertTrue(thumb.is_file())
        self.assertEqual(self.events[1]["pending"], 1)  # Only the unknown date remains.
        self.assertFalse(any(e.get("phase") == "quick_analyzed" for e in self.events))
        self.assertNotIn("COMMIT", self.statements)

    def test_inventory_chunks_do_not_lose_candidates_or_read_unrelated_rows(self):
        directory = self.photos / "subfolder"
        directory.mkdir()
        one = self.photo("one.jpg")
        self.process("scan")
        signature = worker.stamp(one)
        entries = [(directory / f"{i}.jpg", signature) for i in range(804)]
        entries.insert(400, (one, signature))
        with closing(worker.connect()) as db, patch.object(worker, "photo_files", return_value=iter(entries)):
            db.set_trace_callback(self.statements.append)
            self.statements.clear()
            items = list(worker.inventory(db, self.photos, 2024, "scan"))
        self.assertEqual(len(items), 805)
        self.assertEqual([item.path for item in items if item.cached], [one])
        self.assertEqual(len(self.statements), 3)

    def test_nested_inventory_prunes_own_project_and_keeps_real_subfolders(self):
        path = self.photo("one.jpg")
        nested = self.photos / "subfolder"
        nested.mkdir()
        child = nested / "two.JPG"
        child.write_bytes(path.read_bytes())
        self.process("scan")
        self.assertEqual(dict(worker.photo_files(self.photos)),
                         {path: worker.stamp(path), child: worker.stamp(child)})
