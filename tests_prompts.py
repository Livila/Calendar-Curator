import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
import prompts
import worker

class PromptTests(unittest.TestCase):
    def test_project_prompt_and_cached_results(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t).resolve()
            photos=root/"photos"
            photos.mkdir()
            Image.new("RGB",(80,80),"green").save(photos/"a.jpg")
            year=str(__import__("datetime").datetime.now().year)
            with patch.object(worker,"DATA",root/"data"), patch.object(worker,"verify_local_model"), patch.object(worker,"local_score",return_value=(8,"test","test")) as score:
                worker.run(str(photos),year,"analyze")
                prompts.save(worker.DATA,"Prefer landscapes")
                worker.run(str(photos),year,"analyze")
                self.assertEqual(score.call_count,1)
                self.assertEqual(prompts.read(worker.DATA),"Prefer landscapes")
                self.assertNotEqual(prompts.version(prompts.DEFAULT),prompts.version("Prefer landscapes"))

    def test_cloud_rejected_before_connection(self):
        with self.assertRaises(RuntimeError):
            worker.verify_local_model("example:cloud")
