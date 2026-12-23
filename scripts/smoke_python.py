"""Verify built distributions in temporary install directories without network access."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

archives = Path(sys.argv[1]).resolve()
wheels = list(archives.glob("*.whl"))
sources = list(archives.glob("*.tar.gz"))
if len(wheels) != 1 or len(sources) != 1:
    raise SystemExit("Expected one wheel and one source distribution")

for archive in wheels + sources:
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        target = root / "installed"
        # Source installation uses the locally installed build backend.
        subprocess.run([sys.executable, "-m", "pip", "install", "--no-index", "--no-deps",
                        "--no-build-isolation", "--target", str(target), str(archive)],
                       cwd=root, check=True)
        env = os.environ.copy()
        env.update(PYTHONPATH=str(target), QT_QPA_PLATFORM="offscreen",
                   CALENDAR_CURATOR_HOME=str(root / "data"))
        code = """
from pathlib import Path
import app_version, appearance, app
from PySide6.QtWidgets import QApplication
root = Path(appearance.__file__).resolve().parent
assert (root / 'assets' / 'arrows' / 'up.svg').is_file()
assert (root / 'assets' / 'arrows' / 'down.svg').is_file()
assert (root / 'assets' / 'calendar.png').is_file()
q = QApplication([])
w = app.Window()
w.close()
"""
        subprocess.run([sys.executable, "-c", code], cwd=root, env=env, check=True)
        subprocess.run([sys.executable, "-m", "calendar_curator", "--version"],
                       cwd=root, env=env, check=True)
    print("Verified", archive.name)
