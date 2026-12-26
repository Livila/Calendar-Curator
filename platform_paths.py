import os
import sys
from pathlib import Path

def data_base(module_file):
    override = os.environ.get("CALENDAR_CURATOR_HOME")
    if override:
        return Path(override).resolve()
    if getattr(sys, "frozen", False):
        # Keep older portable Windows installations on their existing project.
        if sys.platform == "win32":
            legacy = Path(sys.executable).resolve().parent
            if (legacy/"data"/"project.json").is_file() or (legacy/"data"/"calendar.db").is_file():
                return legacy
    else:
        root = Path(module_file).resolve().parent
        if (root/"pyproject.toml").exists():
            return root
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home()/"AppData"/"Local"))/"CalendarCurator"
    if sys.platform == "darwin":
        return Path.home()/"Library"/"Application Support"/"CalendarCurator"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home()/".local"/"share"))/"calendar-curator"
