import subprocess
from pathlib import Path

files = subprocess.check_output(["git","ls-files","-z"]).decode().split("\0")
allowed = {"assets/calendar.png", "assets/calendar.ico"}
private_suffixes = {".heic",".heif",".jpg",".jpeg",".png",".tif",".tiff",".webp",".db",".sqlite",".log"}
bad = []
for name in filter(None,files):
    path = Path(name)
    if name not in allowed and (path.suffix.lower() in private_suffixes or
        any(part in {"data","logs","thumbnails"} for part in path.parts)):
        bad.append(name)
    if path.is_file() and path.suffix.lower() in {".py",".md",".toml",".yml",".ini"}:
        text = path.read_text(encoding="utf-8-sig")
        if "C:" + chr(92) + "Jonathan" + chr(92) in text:
            bad.append(name + " contains a personal path")
if bad:
    raise SystemExit("Private tracked files or paths: " + ", ".join(bad))
print("Tracked-file privacy check passed")
