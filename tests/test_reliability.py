import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from PIL import Image
import worker

class ReliabilityTests(unittest.TestCase):
    def test_fingerprints(self):
        image = Image.new("RGB", (100, 100), "green")
        a = worker.fingerprint(image)
        self.assertTrue(worker.near_duplicate(a, a))
        self.assertFalse(worker.near_duplicate(a, None))
        self.assertFalse(worker.near_duplicate("0000000000000000", "ffffffffffffffff"))

    def test_model_change_reanalyzes(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t).resolve()
            photo = root / "photo.jpg"
            Image.new("RGB", (80,80), "green").save(photo)
            year = str(__import__("datetime").datetime.fromtimestamp(photo.stat().st_mtime).year)
            with patch.object(worker, "DATA", root/"data"), patch.object(worker,"verify_local_model"), patch.object(worker,"local_score",return_value=(8,"test","test")) as score:
                worker.run(str(root),year,"analyze","model-a")
                worker.run(str(root),year,"analyze","model-a")
                worker.run(str(root),year,"analyze","model-b")
                self.assertEqual(score.call_count,2)

    def test_cached_scan_does_not_report_errors(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t).resolve()
            photos=root/"photos"
            photos.mkdir()
            Image.new("RGB",(80,80),"green").save(photos/"a.jpg")
            year=str(__import__("datetime").datetime.now().year)
            with patch.object(worker,"DATA",root/"data"):
                worker.run(str(photos),year,"scan")
                with patch.object(worker,"emit") as emit:
                    worker.run(str(photos),year,"scan")
                    self.assertFalse(any("error" in call.kwargs for call in emit.call_args_list))

    def test_terminated_worker_resumes(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t).resolve()
            photos = root/"photos"
            photos.mkdir()
            for i in range(2):
                Image.new("RGB",(80,80),(i*100,80,40)).save(photos/f"{i}.jpg")
            year = str(__import__("datetime").datetime.now().year)
            child = """import worker,sys,time
from pathlib import Path
worker.DATA=Path(sys.argv[1])/'data'
worker.verify_local_model=lambda *a: None
count=0
def score(*a):
 global count
 count+=1
 if count>1: time.sleep(60)
 return 8,'test','test'
worker.local_score=score
worker.run(str(Path(sys.argv[1])/'photos'),sys.argv[2],'analyze')
"""
            proc = subprocess.Popen([sys.executable,"-c",child,t,year],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            try:
                while True:
                    line = proc.stdout.readline()
                    self.assertTrue(line, "Worker exited before saving progress")
                    if '"progress"' in line:
                        break
            finally:
                proc.terminate()
                proc.communicate(timeout=10)
            with patch.object(worker,"DATA",root/"data"), patch.object(worker,"verify_local_model"), patch.object(worker,"local_score",return_value=(8,"test","test")) as score:
                worker.run(str(photos),year,"analyze")
                self.assertEqual(score.call_count,1)
if __name__ == "__main__":
    unittest.main()
