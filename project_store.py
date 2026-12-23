import json
import os
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

def initialize(folder, name=None):
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    marker = folder / "project.json"
    if not marker.exists():
        marker.write_text(json.dumps({"format": 1, "name": name or folder.name}, indent=2), encoding="utf-8")
    return folder

def validate(folder):
    folder = Path(folder).resolve()
    info = json.loads((folder/"project.json").read_text(encoding="utf-8"))
    if info.get("format") != 1:
        raise ValueError("Unsupported project format")
    return folder

def copy_project(source, destination, name):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if destination.exists() or destination.is_relative_to(source):
        raise ValueError("Choose a new folder outside the source project.")
    destination.mkdir(parents=True)
    try:
        for filename in ("settings.ini", "prompt.json"):
            if (source/filename).exists():
                shutil.copy2(source/filename, destination/filename)
        if (source/"calendar.db").exists():
            with closing(sqlite3.connect((source/"calendar.db").as_uri()+"?mode=ro", uri=True)) as src:
                with closing(sqlite3.connect(destination/"calendar.db")) as dst:
                    src.backup(dst)
        if (source/"thumbnails").exists():
            shutil.copytree(source/"thumbnails", destination/"thumbnails")
        initialize(destination, name)
    except Exception:
        # Keep the incomplete copy for inspection rather than deleting user data.
        raise RuntimeError(f"Copy failed. Incomplete project remains at {destination}")
    return destination

def active_project(base):
    default = initialize(Path(base)/"data", "Default project")
    pointer = default/"active_project.txt"
    if pointer.exists():
        try:
            return validate(pointer.read_text(encoding="utf-8").strip())
        except (OSError, ValueError, KeyError):
            pass
    return default

def remember(base, folder):
    (Path(base)/"data"/"active_project.txt").write_text(str(folder), encoding="utf-8")
