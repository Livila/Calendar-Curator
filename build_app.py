import subprocess
import sys
from pathlib import Path
root = Path(__file__).resolve().parent
subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                str(root/"CalendarCurator.spec")], cwd=root, check=True)
