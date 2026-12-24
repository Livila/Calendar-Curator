import shutil
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from app_version import __version__

dist = root / "dist"
platform = {"darwin": "macOS", "win32": "Windows"}.get(sys.platform, "Linux")
prefix = f"CalendarCurator-{__version__}-{platform}"

if sys.platform == "darwin":
    for kind, app in (("Full", "Calendar Curator.app"), ("GUI", "Calendar Curator GUI.app")):
        subprocess.run(["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent",
                        str(dist / app), str(dist / f"{prefix}-{kind}.zip")], check=True)
else:
    for kind, folder in (("Full", "CalendarCurator"), ("GUI", "CalendarCurator-GUI")):
        shutil.make_archive(str(dist / f"{prefix}-{kind}"),
                            "zip" if sys.platform == "win32" else "gztar", dist, folder)

shutil.make_archive(str(dist / f"{prefix}-CLI"),
                    "zip" if sys.platform in ("win32", "darwin") else "gztar",
                    dist, "CalendarCurator-CLI")
