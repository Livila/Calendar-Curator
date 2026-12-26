import json
import re
from datetime import date
import prompts
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".tif", ".tiff"}


def local_path(value):
    """Reject explicit network shares before asking the filesystem to resolve them."""
    if str(value).replace("\\", "/").startswith("//"):
        raise ValueError("Choose a local path instead of a network share.")
    result = Path(value).resolve()
    if str(result).replace("\\", "/").startswith("//"):
        raise ValueError("This path points to a network share.")
    return result


def photo_path(value):
    path = Path(value)
    if (not path.is_absolute() or ".." in path.parts or path.suffix.lower() not in PHOTO_EXTENSIONS
            or str(value).replace("\\", "/").startswith("//")):
        raise ValueError("Invalid local photo path in project.")
    return path


def check_month(month):
    if not isinstance(month, str) or not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", month):
        raise ValueError("Invalid photo month in project.")


def check_files(folder):
    for name in ("project.json", "settings.ini", "prompt.json", "calendar.db", "calendar.db-wal",
                 "calendar.db-shm", "calendar.db-journal", "thumbnails", "backups", "active_project.txt"):
        path = folder / name
        if path.is_symlink() or path.resolve() != path:
            raise ValueError(f"Unexpected linked project entry: {name}")


def check_database(path):
    if not path.exists():
        return
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            if db.execute("SELECT 1 FROM sqlite_master WHERE type IN ('trigger','view')").fetchone():
                raise ValueError("Unexpected views or triggers in project database.")
            columns = {row[1] for row in db.execute("PRAGMA table_info(photos)")}
            if not columns and not db.execute("SELECT 1 FROM sqlite_master").fetchone():
                return  # Empty databases from projects created before the first scan.
            if not {"path","stamp","month","date_source","score","description","reason","choice"} <= columns:
                raise ValueError("Invalid photos table in project database.")
            optional = [name if name in columns else "NULL" for name in ("capture_date", "fingerprint")]
            query = "SELECT path,stamp,month,choice,score," + ",".join(optional) + " FROM photos"
            for value, stamp, month, choice, score, captured, fingerprint in db.execute(query):
                if not isinstance(value, str) or not isinstance(stamp, str):
                    raise ValueError("Invalid photo record in project.")
                photo_path(value)
                check_month(month)
                if choice not in (-1, 0, 1) or (score is not None and
                        (not isinstance(score, int) or not 0 <= score <= 10)):
                    raise ValueError("Invalid choice or score in project.")
                if captured is not None and (not isinstance(captured, str) or
                        not captured.startswith(month + "-") or date.fromisoformat(captured).isoformat() != captured):
                    raise ValueError("Invalid capture date in project.")
                if fingerprint is not None and (not isinstance(fingerprint, str) or
                        not re.fullmatch("[a-fA-F0-9]{16}", fingerprint)):
                    raise ValueError("Invalid photo fingerprint in project.")
    except sqlite3.Error as exc:
        raise ValueError(f"Cannot read project database: {exc}") from exc


def initialize(folder, name=None):
    folder = local_path(folder)
    check_files(folder)
    folder.mkdir(parents=True, exist_ok=True)
    marker = folder / "project.json"
    if not marker.exists():
        marker.write_text(json.dumps({"format": 1, "name": name or folder.name}, indent=2), encoding="utf-8")
    return folder

def validate(folder):
    folder = local_path(folder)
    check_files(folder)
    info = json.loads((folder/"project.json").read_text(encoding="utf-8"))
    if not isinstance(info, dict) or type(info.get("format")) is not int or info["format"] != 1:
        raise ValueError("Unsupported project format")
    from PySide6.QtCore import QSettings
    saved = QSettings(str(folder / "settings.ini"), QSettings.IniFormat)
    for key in ("year", "limit", "quick_limit"):
        if saved.contains(key):
            try:
                number = int(saved.value(key))
            except (TypeError, ValueError, OverflowError):
                raise ValueError(f"Invalid project setting: {key}") from None
            if not 1 <= number <= 2147483647 or (key == "year" and not 1900 <= number <= 2100):
                raise ValueError(f"Invalid project setting: {key}")
    for key in ("folder", "model"):
        if saved.contains(key) and not isinstance(saved.value(key), str):
            raise ValueError(f"Invalid project setting: {key}")
    if saved.value("folder", ""):
        local_path(saved.value("folder"))
    if saved.status() != QSettings.NoError:
        raise ValueError("Unreadable project settings.")
    prompts.read(folder)
    check_database(folder / "calendar.db")
    return folder

def copy_project(source, destination, name):
    source, destination = validate(source), local_path(destination)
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
            cache = destination / "thumbnails"
            cache.mkdir()
            for thumb in (source / "thumbnails").iterdir():
                if (re.fullmatch("[0-9a-f]{64}[.]jpg", thumb.name) and not thumb.is_symlink()
                        and thumb.is_file() and thumb.resolve().parent == source / "thumbnails"):
                    shutil.copy2(thumb, cache / thumb.name)
        initialize(destination, name)
    except Exception:
        # Keep the incomplete copy for inspection rather than deleting user data.
        raise RuntimeError(f"Copy failed. Incomplete project remains at {destination}")
    return destination

def active_project(base, on_error=None):
    default = initialize(Path(base)/"data", "Default project")
    pointer = default/"active_project.txt"
    if pointer.exists():
        try:
            saved = pointer.read_text(encoding="utf-8").strip()
            if not Path(saved).is_absolute():
                raise ValueError("Invalid active project path.")
            return validate(saved)
        except (OSError, ValueError) as exc:
            if on_error is None:
                raise ValueError(f"Cannot open active project. Specify --project. {exc}") from exc
            on_error(f"Cannot open previous project. Opened default project. {exc}")
    return validate(default)

def remember(base, folder):
    (Path(base)/"data"/"active_project.txt").write_text(str(folder), encoding="utf-8")
