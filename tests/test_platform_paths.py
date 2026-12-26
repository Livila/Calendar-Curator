import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from platform_paths import data_base


class PlatformPathTests(unittest.TestCase):
    def test_windows_installations_share_user_data_and_keep_legacy_projects(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t).resolve()
            install = root / "install"
            (install / "data").mkdir(parents=True)
            with patch.object(sys, "platform", "win32"), patch.object(sys, "frozen", True, create=True), \
                    patch.object(sys, "executable", str(install / "CalendarCurator.exe")), \
                    patch.dict(os.environ, {"LOCALAPPDATA": str(root), "CALENDAR_CURATOR_HOME": ""}):
                self.assertEqual(data_base(__file__), root / "CalendarCurator")
                (install / "data" / "project.json").touch()
                self.assertEqual(data_base(__file__), install)
                os.environ["CALENDAR_CURATOR_HOME"] = str(root / "override")
                self.assertEqual(data_base(__file__), root / "override")
