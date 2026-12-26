"""Exercise the same temporary project through the GUI and CLI."""
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from PySide6.QtWidgets import QApplication

import app
import worker


class ReviewRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        environment = patch.dict(os.environ, {"QT_QPA_PLATFORM": "offscreen"})
        environment.start()
        cls.addClassCleanup(environment.stop)
        cls.qt = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        for target in (patch.object(app, "BASE", self.root),
                       patch.object(worker, "DATA", self.root / "data"),
                       patch.dict(os.environ, {"CALENDAR_CURATOR_HOME": str(self.root)})):
            target.start()
            self.addCleanup(target.stop)
        self.window = app.Window()
        self.addCleanup(self.qt.processEvents)
        self.addCleanup(self.window.close)
        self.window.year.setValue(2024)
        self.destination = self.root / "export"
        self.destination.mkdir()
        with closing(worker.connect()) as db:
            for name, date, choice, score in [
                ("favorite", "2024-01-01", 1, None),
                ("ranked", "2024-01-02", 0, 9),
                ("excluded", "2024-01-03", -1, 10),
                ("outside", "2023-12-31", 1, 8),
            ]:
                photo = self.root / (name + ".jpg")
                Image.new("RGB", (20, 20), "red").save(photo)
                db.execute("INSERT INTO photos(path,stamp,month,capture_date,choice,score) "
                           "VALUES(?,?,?,?,?,?)", (str(photo), worker.stamp(photo),
                                                  date[:7], date, choice, score))
            db.commit()

    def export_gui(self, shortlist=True):
        with patch.object(app.QFileDialog, "getExistingDirectory", return_value=str(self.destination)):
            self.window.export(shortlist)

    def assert_current_year_export(self, destination):
        files = sorted(path.relative_to(destination).as_posix() for path in destination.rglob("*.jpg"))
        self.assertEqual(files, ["2024-01/favorite.jpg", "2024-01/ranked.jpg"])
        for name in files:
            self.assertEqual((destination / name).read_bytes(), (self.root / Path(name).name).read_bytes())

    def test_cli_exports_year_with_unscored_favorites_and_without_exclusions(self):
        output = self.root / "cli-output"
        subprocess.run([sys.executable, "-m", "calendar_curator", str(self.root), str(output),
                        "--action", "export", "--year", "2024", "--project", str(self.window.project_dir)],
                       check=True, timeout=30, cwd=Path(app.__file__).parent)
        self.assert_current_year_export(output)

    def test_gui_export_respects_selected_year(self):
        self.export_gui()
        self.assert_current_year_export(self.destination)

    def test_gui_reports_missing_original_instead_of_counting_it(self):
        with closing(worker.connect()) as db:
            db.execute("DELETE FROM photos WHERE month='2023-12'")
            db.commit()
        (self.root / "favorite.jpg").unlink()
        self.export_gui(shortlist=False)
        self.assertFalse(list(self.destination.rglob("*.jpg")))
        self.assertRegex(self.window.status.text().lower(), r"missing|skipped|unavailable")

    def test_gui_custom_dates_follow_year_change(self):
        self.window.year.setValue(2025)
        self.window.period.setCurrentIndex(2)
        self.assertEqual(self.window.start_date.date().toString("yyyy-MM-dd"), "2025-01-01")
        self.assertEqual(self.window.end_date.date().toString("yyyy-MM-dd"), "2025-12-31")

    def test_gui_worker_crash_is_reported_as_failure(self):
        self.window.finished(1, app.QProcess.CrashExit)
        self.assertRegex(self.window.status.text().lower(), r"crash|fail|error")

    def test_inclusive_range_matches_in_gui_and_cli(self):
        self.window.period.setCurrentIndex(2)
        self.window.start_date.setDate(app.QDate(2023, 12, 31))
        self.window.end_date.setDate(app.QDate(2024, 1, 1))
        self.export_gui()
        output = self.root / "cli-range"
        subprocess.run([sys.executable, "-m", "calendar_curator", "--action", "export", str(output),
                        "--period", "range", "--start-date", "2023-12-31", "--end-date", "2024-01-01",
                        "--project", str(self.window.project_dir)], check=True, timeout=30)
        for folder in (output, self.destination):
            self.assertEqual(sorted(p.name for p in folder.rglob("*.jpg")), ["favorite.jpg", "outside.jpg"])

    def test_week_starting_last_year_uses_capture_year(self):
        self.window.year.setValue(2023)
        with closing(worker.connect()) as db:
            db.execute("UPDATE photos SET capture_date='2023-01-01', month='2023-01' WHERE month='2023-12'")
            db.commit()
        self.window.period.setCurrentIndex(1)
        self.assertEqual(self.window.month.currentText(), "2022-12-26")
        self.assertEqual(self.window.list.count(), 1)
        self.export_gui()
        self.assertEqual([p.name for p in self.destination.rglob("*.jpg")], ["outside.jpg"])

    def test_damaged_project_does_not_replace_active_project(self):
        original = self.window.project_dir
        damaged = app.project_store.initialize(self.root/"damaged")
        (damaged/"calendar.db").write_bytes(b"damaged")
        with patch.object(app.QFileDialog, "getOpenFileName", return_value=(str(damaged/"project.json"), "")), \
                patch.object(app.QMessageBox, "warning") as warning:
            self.window.open_project()
        warning.assert_called_once()
        self.assertEqual(self.window.project_dir, original)
        self.assertEqual(worker.DATA, original)
        self.assertEqual(app.project_store.active_project(self.root), original)

    def test_existing_original_is_never_overwritten(self):
        target = self.destination / "2024-01" / "favorite.jpg"
        target.parent.mkdir()
        target.write_bytes(b"existing file")
        self.export_gui(shortlist=False)
        self.assertEqual(target.read_bytes(), b"existing file")
        self.assertEqual((target.parent/"favorite_1.jpg").read_bytes(),
                         (self.root/"favorite.jpg").read_bytes())

    def test_export_skips_replaced_original_until_rescan(self):
        (self.root/"favorite.jpg").write_bytes(b"changed")
        self.export_gui(shortlist=False)
        self.assertIn("Skipped 1", self.window.status.text())
        self.assertFalse(list(self.destination.rglob("*.jpg")))

    def test_export_rejects_bad_month_before_copying(self):
        with closing(worker.connect()) as db:
            db.execute("UPDATE photos SET month='2024-01/../../outside' WHERE choice=1")
            db.commit()
        self.export_gui()
        self.assertIn("Export failed", self.window.status.text())
        self.assertFalse(list(self.destination.iterdir()))

    def test_export_refuses_linked_month_folder(self):
        try:
            (self.destination/"2024-01").symlink_to(self.root, target_is_directory=True)
        except OSError:
            # Standard Windows accounts can lack permission to create a real symlink.
            original = Path.is_symlink
            month = self.destination / "2024-01"
            with patch.object(Path, "is_symlink", lambda path: path == month or original(path)):
                self.export_gui()
        else:
            self.export_gui()
        self.assertIn("Export failed", self.window.status.text())
        self.assertFalse((self.root/"favorite_1.jpg").exists())

    def test_startup_frame_fits_small_secondary_monitor(self):
        from PySide6.QtCore import QRect
        work = QRect(-1280, 40, 1280, 680)
        self.window.show()
        self.qt.processEvents()
        self.window.fit_startup_window(work)
        self.qt.processEvents()
        self.assertTrue(work.adjusted(10, 10, -10, -10).contains(self.window.frameGeometry()))
        self.window.fit_startup_window(QRect(0, 30, 800, 500))
        self.assertGreaterEqual(self.window.frameGeometry().top(), 40)

    def test_quick_review_progress_and_cli_cache_reuse(self):
        import pillow_heif
        source = self.root / "incoming"
        source.mkdir()
        exif = Image.Exif()
        exif[36867] = "2024:07:05 12:00:00"
        image = Image.new("RGB", (160, 120), "green")
        path = source / "original.heic"
        pillow_heif.from_pillow(image).save(path, exif=exif.tobytes())
        self.window.folder.setText(str(source))
        self.window.start("quick")
        self.assertTrue(self.window.proc.waitForFinished(30000))
        self.qt.processEvents()
        self.assertFalse(self.window.last_error)
        self.assertEqual(self.window.analyzed, 1)
        self.assertEqual(self.window.progress.value(), 100)
        self.assertIn("00:00:00", self.window.eta_label.text())
        with closing(worker.connect()) as db:
            score = db.execute("SELECT quick_score FROM photos WHERE path=?", (str(path),)).fetchone()[0]
            self.assertIsNotNone(score)
        result = subprocess.run(
            [sys.executable, "-m", "calendar_curator", str(source), "--action", "quick",
             "--year", "2024", "--project", str(self.window.project_dir)],
            capture_output=True, check=True, timeout=30)
        self.assertIn(b"Remaining 0", result.stdout)
        self.assertNotIn(b"Average", result.stdout)  # No new scoring events.

    def test_project_switch_discards_in_flight_preview(self):
        import time
        from threading import Event
        import gallery_images

        other = app.project_store.initialize(self.root / "other")
        entered, release = Event(), Event()
        decode = gallery_images.decode

        def slow_preview(photo, cancelled, cached):
            result = decode(photo, cancelled, cached)
            if not photo.thumbnail:
                entered.set()
                release.wait(5)
            return result

        def wait(predicate):
            deadline = time.monotonic() + 8
            while not predicate():
                self.assertLess(time.monotonic(), deadline)
                self.qt.processEvents()
                time.sleep(.005)

        w = self.window
        with patch.object(gallery_images, "decode", slow_preview):
            try:
                w.reload()
                wait(entered.is_set)
                w.switch_project(other)
                self.assertEqual(w.project_dir, other)
                self.assertEqual(w.list.count(), 0)
            finally:
                release.set()
            wait(lambda: not w.previews._active and not w.thumbnails._active)
        self.assertTrue(w.photo.source.isNull())
        self.assertEqual(w.previews.cache.used, 0)
        self.assertEqual(w.thumbnails.cache.used, 0)

    def test_navigation_across_pages_keeps_details_and_preview_in_sync(self):
        import time

        w = self.window
        with closing(worker.connect()) as db:
            db.execute("DELETE FROM photos")
            for number in range(101):
                path = self.root / f"{number:03d}.png"
                Image.new("RGB", (20, 20), (number, 0, 0)).save(path)
                db.execute("INSERT INTO photos(path,stamp,month,description,score) VALUES(?,?,?,?,?)",
                           (str(path), worker.stamp(path), "2024-01", str(number), 8))
            db.commit()
        w.filter.setCurrentIndex(1)
        w.reload()
        self.assertEqual(w.list.count(), 100)
        with patch.object(w, "db", side_effect=AssertionError("database opened during navigation")):
            w.list.setCurrentRow(99)
        w.move_photo(1)
        self.assertEqual(w.page, 1)
        self.assertEqual(w.photo_title.text(), "100.png")
        w.move_photo(-1)
        self.assertEqual(w.page, 0)
        self.assertEqual(w.list.currentRow(), 99)
        self.assertEqual(w.details.text(), "99")
        deadline = time.monotonic() + 10
        neighbor = w.preview_key(w.list.item(98))
        while w.previews.cache.get(neighbor) is None or w.thumbnails._active:
            self.assertLess(time.monotonic(), deadline)
            self.qt.processEvents()
            time.sleep(.002)
        self.assertEqual(w.photo.source.toImage().pixelColor(5, 5).red(), 99)
        self.assertEqual(w.photo_title.text(), "099.png")
        self.assertEqual(w.list.item(99).icon().pixmap(20).toImage().pixelColor(5, 5).red(), 99)
