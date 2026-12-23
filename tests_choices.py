import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
import worker

class ChoiceTests(unittest.TestCase):
    def test_skip_and_favorites_last(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t).resolve()
            photos=root/"photos"
            photos.mkdir()
            for n in range(3):
                Image.new("RGB",(80,80),(n*80,50,80)).save(photos/f"{n}.jpg")
            year=str(__import__("datetime").datetime.now().year)
            order=[]
            def score(image, model):
                order.append(1)
                return 8,"test","test"
            with patch.object(worker,"DATA",root/"data"), patch.object(worker,"verify_local_model"), patch.object(worker,"local_score",side_effect=score):
                worker.run(str(photos),year,"quick")
                db=worker.connect()
                self.assertEqual(db.execute("UPDATE photos SET choice=-1 WHERE path=?", (str(photos/"0.jpg"),)).rowcount, 1)
                self.assertEqual(db.execute("UPDATE photos SET choice=1 WHERE path=?", (str(photos/"1.jpg"),)).rowcount, 1)
                db.commit()
                db.close()
                calls=[]
                original=worker.emit
                def events(**event):
                    if event.get("phase")=="analyzing": calls.append(event["file"])
                    original(**event)
                with patch.object(worker,"emit",side_effect=events):
                    worker.run(str(photos),year,"analyze",worker.DEFAULT_MODEL,1)
                self.assertEqual(calls,["2.jpg","1.jpg"])
                self.assertEqual(len(order),2)
