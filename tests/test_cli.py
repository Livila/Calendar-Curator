import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from PIL import Image

class CLITests(unittest.TestCase):
    def test_project_workflow(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t).resolve()
            project=root/"project"
            photos=root/"photos"
            photos.mkdir()
            image=photos/"sample.jpg"
            Image.new("RGB",(80,80),"green").save(image)
            def run(*args):
                subprocess.run([sys.executable,"calendar_curator.py",*map(str,args)],check=True,
                               stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            run("--action","new",project)
            run("--action","save-as","--project",project,root/"saved")
            run("--action","import","--project",root/"saved",root/"imported")
            self.assertTrue((root/"imported"/"project.json").is_file())
            year=__import__("datetime").datetime.now().year
            run(photos,"--project",project,"--action","quick","--year",year)
            run("--project",project,"--action","review","--photo",image,"--choice","favorite")
            run("--project",project,"--action","favorites","--year",year,"",root/"export")
            self.assertTrue((root/"export").is_dir())
