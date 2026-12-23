from contextlib import closing
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
import pillow_heif
import worker

class LocalWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.photos = self.root / "photos"
        self.photos.mkdir()
        self.data = patch.object(worker, "DATA", self.root / "data")
        self.data.start()

    def tearDown(self):
        self.data.stop()
        self.temp.cleanup()

    def test_heic_scan_and_resume(self):
        image = Image.new("RGB", (320, 240), "green")
        exif = Image.Exif()
        exif[36867] = "2026:03:12 12:00:00"
        pillow_heif.from_pillow(image).save(self.photos / "sample.heic", exif=exif.tobytes())
        with patch.object(worker, "verify_local_model"), patch.object(worker, "local_score", return_value=(8,"Green","Clear")) as score:
            worker.run(str(self.photos), "2026", "scan")
            worker.run(str(self.photos), "2026", "analyze")
            worker.run(str(self.photos), "2026", "analyze")
            self.assertEqual(score.call_count, 1)
        with closing(worker.connect()) as db:
            self.assertEqual(db.execute("SELECT month,score FROM photos").fetchone(), ("2026-03",8))

    def test_unavailable_model_never_scores(self):
        with patch.object(worker, "verify_local_model", side_effect=RuntimeError("offline")), patch.object(worker, "local_score") as score:
            worker.run(str(self.photos), "2026", "analyze")
            score.assert_not_called()

    def test_thumbnail_key_changes_with_signature(self):
        a = worker.thumbnail_path(self.photos / "a.jpg", "1")
        b = worker.thumbnail_path(self.photos / "a.jpg", "2")
        self.assertNotEqual(a,b)

if __name__ == "__main__":
    unittest.main()

