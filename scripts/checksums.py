import hashlib
from pathlib import Path

root=Path("release-files")
files=sorted(p for p in root.iterdir() if p.is_file() and p.name != "SHA256SUMS.txt")
if not files:
    raise SystemExit("No release artifacts")
with (root/"SHA256SUMS.txt").open("w",encoding="utf-8",newline="\n") as out:
    for path in files:
        digest=hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda:f.read(1024*1024),b""):
                digest.update(chunk)
        out.write(f"{digest.hexdigest()}  {path.name}\n")
