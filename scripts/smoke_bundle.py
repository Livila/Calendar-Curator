import os
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from datetime import datetime
from pathlib import Path
from PIL import Image
import pillow_heif

bundle = Path(sys.argv[1]).resolve()
binary = bundle / ("Contents/MacOS" if sys.platform == "darwin" else "")
suffix = ".exe" if sys.platform == "win32" else ""
with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    photos = root/"photos"
    photos.mkdir()
    year = datetime.now().year
    pillow_heif.from_pillow(Image.new("RGB",(120,80),"teal")).save(photos/"sample.heic")
    env = os.environ.copy()
    env["CALENDAR_CURATOR_HOME"] = str(root/"home")
    env["CALENDAR_CURATOR_DATA"] = str(root/"data")
    subprocess.run([str(binary/("calendar-worker"+suffix)),str(photos),str(year),"scan"],
                   env=env,check=True,timeout=120)
    with closing(sqlite3.connect(root/"data"/"calendar.db")) as db:
        assert db.execute("SELECT COUNT(*) FROM photos").fetchone()[0] == 1
    subprocess.run([str(binary/("calendar-curator"+suffix)),"--help"],
                   env=env,check=True,timeout=60)
print("Bundled CLI and HEIC worker passed")
