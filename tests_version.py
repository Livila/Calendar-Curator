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
