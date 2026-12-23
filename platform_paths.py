import os
import sys
from pathlib import Path

def data_base(module_file):
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    root = Path(module_file).resolve().parent
    if (root/"pyproject.toml").exists():
        return root
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home()/"AppData"/"Local"))/"CalendarCurator"
    if sys.platform == "darwin":
        return Path.home()/"Library"/"Application Support"/"CalendarCurator"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home()/".local"/"share"))/"calendar-curator"
