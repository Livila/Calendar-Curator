from pathlib import Path
import re
import subprocess
import sys
import unittest

from app_version import __version__
from scripts.update_readme import update_readme

README = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")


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
        # The checked-in README points to the last published release during a build.
        generated = update_readme(README, __version__)
        self.assertIn(f"Download Calendar Curator {__version__} for your platform.", generated)
        base = f"releases/download/v{__version__}/"
        for platform, extension in (("Linux", "tar.gz"), ("macOS", "zip"), ("Windows", "zip")):
            for kind in ("Full", "CLI"):
                name = f"CalendarCurator-{__version__}-{platform}-{kind}.{extension}"
                self.assertIn(f"[{name}](https://github.com/Livila/Calendar-Curator/{base}{name})", generated)
        self.assertIn(base + "SHA256SUMS.txt", generated)

    def test_only_downloads_change_and_second_run_is_identical(self):
        old = re.search(r"Download Calendar Curator (\S+) for", README)[1]
        new = f"{int(old.split('.')[0]) + 1}.0.0"
        extra = f"\r\n## Other\r\nDownload Calendar Curator {old} for your platform.\r\n"
        downloads = README.split("## Downloads\n")[1].split("\n### ")[0]
        original = "## Downloads\r\n" + downloads.replace("\n", "\r\n") + extra
        result = update_readme(original, new)
        self.assertEqual(result, original[:-len(extra)].replace(old, new) + extra)
        self.assertEqual(update_readme(result, new), result)

    def test_inconsistent_downloads_fail_closed(self):
        for text in (README.replace("## Downloads", "## Files"), README + "\n## Downloads\n",
                     README.replace("-Windows-CLI.zip", "-Windows-CLI.zipx", 1),
                     README.replace("SHA256SUMS.txt", "missing", 1)):
            with self.assertRaises(ValueError):
                update_readme(text, __version__)

    def test_invalid_or_older_version_is_refused(self):
        for version in ("v1.0.4", "01.2.3", "1.2", "1.2.3-beta", "0.0.0"):
            with self.subTest(version=version), self.assertRaises(ValueError):
                update_readme(README, version)
