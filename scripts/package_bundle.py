import shutil
import subprocess
import sys
from pathlib import Path

dist=Path("dist").resolve()
if sys.platform == "darwin":
    subprocess.run(["ditto","-c","-k","--sequesterRsrc","--keepParent",
                    str(dist/"Calendar Curator.app"),str(dist/"CalendarCurator-macOS.zip")],check=True)
elif sys.platform == "win32":
    shutil.make_archive(str(dist/"CalendarCurator-Windows"),"zip",dist,"CalendarCurator")
else:
    shutil.make_archive(str(dist/"CalendarCurator-Linux"),"gztar",dist,"CalendarCurator")
