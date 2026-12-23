import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image, ImageDraw
import worker
from quick_review import quality_score

class QuickTests(unittest.TestCase):
    def test_quality_range(self):
        im = Image.new("RGB",(200,200),"gray")
        ImageDraw.Draw(im).rectangle((20,20,90,90),fill="white")
        self.assertTrue(0 <= quality_score(im) <= 10)

    def test_limited_analysis(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t).resolve()
            photos=root/"photos"
            photos.mkdir()
            for i in range(3):
                Image.new("RGB",(100,100),(i*80,50,100)).save(photos/f"{i}.jpg")
            year=str(__import__("datetime").datetime.now().year)
            with patch.object(worker,"DATA",root/"data"), patch.object(worker,"verify_local_model"), patch.object(worker,"local_score",return_value=(8,"test","test")) as score:
                worker.run(str(photos),year,"quick")
                worker.run(str(photos),year,"analyze",worker.DEFAULT_MODEL,1)
                self.assertEqual(score.call_count,1)
                worker.run(str(photos),year,"analyze",worker.DEFAULT_MODEL,1)
                self.assertEqual(score.call_count,1)

if __name__ == "__main__":
    unittest.main()
