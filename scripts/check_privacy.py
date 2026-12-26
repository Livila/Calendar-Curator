"""Reject private project data and machine-specific paths in tracked files."""
import re
import subprocess
from pathlib import Path, PurePosixPath

ALLOWED = {"assets/calendar.png", "assets/calendar.ico"}
PRIVATE_FILES = {"settings.ini", "prompt.json", "project.json", "active_project.txt", "appearance.ini"}
PRIVATE_DIRS = {"data", "logs", "thumbnails", "backups", "dcim"}
PRIVATE_SUFFIX = re.compile(r"\.(?:heic|heif|jpg|jpeg|png|tiff?|webp|db(?:-.*)?|sqlite.*|log(?:\.\d+)?)$")
PERSONAL_PATH = re.compile(
    r"(?i)(?:[a-z]:[\\/]+(?:users[\\/]+[^\\/\s]+|jonathan)[\\/]+|/(?:users|home)/[^/\s]+/)"
)


def private_path(name):
    if name in ALLOWED:
        return False
    path = PurePosixPath(name.lower())
    return bool(path.name in PRIVATE_FILES or PRIVATE_SUFFIX.search(path.name)
                or any(part in PRIVATE_DIRS or part.startswith(("calendarselections_", "calendar2026-ollama-result-"))
                       for part in path.parts[:-1]))


def main():
    files = subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0")
    bad = []
    for name in filter(None, files):
        path = Path(name)
        if private_path(name) or path.is_symlink():
            bad.append(name)
        elif path.is_file() and path.suffix.lower() in {
                ".py", ".md", ".toml", ".yml", ".yaml", ".ini", ".json", ".txt", ".spec"}:
            if PERSONAL_PATH.search(path.read_text(encoding="utf-8-sig")):
                bad.append(name + " contains a personal path")
    if bad:
        raise SystemExit("Private tracked files or paths: " + ", ".join(bad))
    print("Tracked-file privacy check passed")


if __name__ == "__main__":
    main()
