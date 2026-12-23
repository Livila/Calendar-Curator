import os
import subprocess
import sys
import tempfile
import unittest

class GuiSmokeTests(unittest.TestCase):
    def test_window_offscreen(self):
        code = """import tempfile
from pathlib import Path
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
import app
with tempfile.TemporaryDirectory() as t:
    with patch.object(app,'BASE',Path(t)):
        q=QApplication([])
        w=app.Window()
        assert w.menu.actions()
        w.close()
        q.processEvents()
"""
        env = os.environ.copy()
        env["QT_QPA_PLATFORM"] = "offscreen"
        subprocess.run([sys.executable,"-c",code],env=env,check=True,timeout=60)
