import json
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
kind = sys.argv[2] if len(sys.argv) > 2 else "full"
if kind not in ("full", "gui", "cli"):
    raise SystemExit("Expected full or cli")
binary = bundle / ("Contents/MacOS" if sys.platform == "darwin" and kind != "cli" else "")
suffix = ".exe" if sys.platform == "win32" else ""
with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    photos = root / "photos"
    photos.mkdir()
    year = datetime.now().year
    pillow_heif.from_pillow(Image.new("RGB", (120, 80), "teal")).save(photos / "sample.heic")
    env = os.environ.copy()
    env["CALENDAR_CURATOR_HOME"] = str(root / "home")
    env["CALENDAR_CURATOR_DATA"] = str(root / "data")
    if kind in ("full", "gui"):
        subprocess.run([str(binary / ("calendar-worker" + suffix)), str(photos), str(year), "scan"],
                       env=env, check=True, timeout=120)
        with closing(sqlite3.connect(root / "data" / "calendar.db")) as db:
            assert db.execute("SELECT COUNT(*) FROM photos").fetchone()[0] == 1
    if kind != "gui":
        project = root / "project"
        project.mkdir()
        (project / "project.json").write_text(json.dumps({"format": 1, "name": "Smoke test"}))
        subprocess.run([str(binary / ("calendar-curator" + suffix)), str(photos),
                        "--project", str(project), "--action", "scan", "--year", str(year)],
                       env=env, check=True, timeout=120)
        with closing(sqlite3.connect(project / "calendar.db")) as db:
            assert db.execute("SELECT COUNT(*) FROM photos").fetchone()[0] == 1
        subprocess.run([str(binary / ("calendar-curator" + suffix)), "--version"],
                       env=env, check=True, timeout=60)
print("Bundled", kind, "HEIC scan and CLI passed")
