import shutil
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from app_version import __version__

dist = root / "dist"
platform = {"darwin": "macOS", "win32": "Windows"}.get(sys.platform, "Linux")
archive = dist / f"CalendarCurator-{__version__}-{platform}"

if sys.platform == "darwin":
    subprocess.run(["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent",
                    str(dist / "Calendar Curator.app"), str(archive) + ".zip"], check=True)
else:
    shutil.make_archive(str(archive), "zip" if sys.platform == "win32" else "gztar",
                        dist, "CalendarCurator")
