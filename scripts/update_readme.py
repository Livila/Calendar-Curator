"""Update the published download links without reformatting the README."""
import argparse
from pathlib import Path
import re

from app_version import __version__, version_key

ROOT = Path(__file__).resolve().parents[1]
DOWNLOADS = "https://github.com/Livila/Calendar-Curator/releases/download"


def native_archives(version):
    for platform, extension in (("Linux", "tar.gz"), ("macOS", "zip"), ("Windows", "zip")):
        for kind in ("Full", "CLI"):
            yield f"CalendarCurator-{version}-{platform}-{kind}.{extension}"


def download_entries(version):
    yield f"Download Calendar Curator {version} for your platform."
    for name in (*native_archives(version), "SHA256SUMS.txt"):
        yield f"[{name}]({DOWNLOADS}/v{version}/{name})"


def update_readme(text, version):
    """Require a single, internally consistent Downloads section before editing."""
    sections = list(re.finditer(r"(?ms)^## Downloads\r?\n.*?(?=^## |\Z)", text))
    if len(sections) != 1:
        raise ValueError("Expected one Downloads section")
    section = sections[0]
    body = section.group()
    titles = re.findall(r"^Download Calendar Curator (\S+) for your platform\.", body, re.M)
    if len(titles) != 1:
        raise ValueError("Expected one download version")
    current = titles[0]
    if version_key(version) < version_key(current):
        raise ValueError("Refusing to downgrade the README")
    for old, new in zip(download_entries(current), download_entries(version), strict=True):
        if body.count(old) != 1:
            raise ValueError(f"Missing, inconsistent or duplicate download entry: {old}")
        body = body.replace(old, new)
    return text[:section.start()] + body + text[section.end():]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Require the published version without editing.")
    args = parser.parse_args()
    path = ROOT / "README.md"
    original = path.read_bytes()
    try:
        updated = update_readme(original.decode("utf-8"), __version__).encode("utf-8")
    except ValueError as exc:
        parser.error(str(exc))
    if updated != original:
        if args.check:
            parser.error(f"Downloads do not match {__version__}")
        path.write_bytes(updated)


if __name__ == "__main__":
    main()
