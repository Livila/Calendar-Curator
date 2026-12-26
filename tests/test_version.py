from pathlib import Path
import subprocess
import sys
import unittest

from app_version import __version__


class VersionTests(unittest.TestCase):
    def test_release_tag(self):
        result = subprocess.run([sys.executable, "-m", "app_version", "--check-tag", "v" + __version__],
                                capture_output=True, text=True, check=True)
        self.assertEqual(result.stdout.strip(), __version__)

    def test_mismatched_tag(self):
        result = subprocess.run([sys.executable, "-m", "app_version", "--check-tag", "v999999.0.0"],
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)

    def test_readme_downloads_match_release_version(self):
        readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
        base = f"releases/download/v{__version__}/"
        for platform, extension in (("Linux", "tar.gz"), ("macOS", "zip"), ("Windows", "zip")):
            for kind in ("Full", "CLI"):
                self.assertIn(f"{base}CalendarCurator-{__version__}-{platform}-{kind}.{extension}", readme)
        self.assertIn(base + "SHA256SUMS.txt", readme)
