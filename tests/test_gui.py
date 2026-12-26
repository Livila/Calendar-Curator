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

    def test_review_interactions_offscreen(self):
        code = """import tempfile
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import QApplication
import app, worker
import time
def wait_for_preview():
    deadline = time.monotonic() + 5
    while w.photo.source.isNull() and time.monotonic() < deadline:
        q.processEvents()
        time.sleep(0.005)
    assert not w.photo.source.isNull(), w.status.text()
with tempfile.TemporaryDirectory() as t:
    base = Path(t).resolve()
    with patch.object(app, 'BASE', base):
        q = QApplication([])
        w = app.Window()
        w.year.setValue(2026)
        w.show()
        q.processEvents()
        assert w.gallery_stack.currentWidget() is w.empty
        assert not w.stop_button.isEnabled()
        assert not w.choice_buttons[0].isEnabled()
        w.options_toggle.click()
        assert w.options_panel.isVisible()
        assert not w.quick_limit.isEnabled()
        w.use_quick.setChecked(True)
        assert w.quick_limit.isEnabled()
        w.options_toggle.click()
        db = worker.connect()
        for i in range(3):
            p = base / f'photo{i}.jpg'
            Image.new('RGB', (400, 300), (50+i*50, 100, 120)).save(p)
            sig = worker.stamp(p)
            if i == 0:
                Image.new('RGB', (240, 180)).save(worker.thumbnail_path(p, sig))
            elif i == 1:
                worker.thumbnail_path(p, sig).write_bytes(b"broken")
            db.execute('INSERT INTO photos(path,stamp,month,date_source,score,description,capture_date) VALUES(?,?,?,?,?,?,?)',
                       (str(p),sig,'2026-07','EXIF',9-i,'Sample description','2026-07-12'))
        db.commit()
        db.close()
        w.reload()
        q.processEvents()
        assert w.list.count() == 3
        assert w.list.currentRow() == 0
        wait_for_preview()
        deadline = time.monotonic() + 5
        while any(w.list.item(i).icon().cacheKey() == w.placeholder.cacheKey() for i in range(3)):
            assert time.monotonic() < deadline, "Missing thumbnails"
            q.processEvents()
            time.sleep(0.005)
        assert w.list.item(0).icon().pixmap(32).toImage().pixelColor(10, 10).red() == 0
        assert w.list.item(2).icon().pixmap(32).toImage().pixelColor(10, 10).red() > 120
        w.next_photo.click()
        assert w.list.currentRow() == 1
        w.choice_buttons[0].click()
        w.filter.setCurrentIndex(2)
        assert w.list.count() == 1
        w.choice_buttons[1].click()
        assert w.list.count() == 0
        assert w.gallery_stack.currentWidget() is w.empty
        w.filter.setCurrentIndex(3)
        assert w.list.count() == 1
        w.choice_buttons[2].click()
        w.filter.setCurrentIndex(1)
        w.period.setCurrentIndex(1)
        assert w.list.count() == 3
        w.period.setCurrentIndex(2)
        w.start_date.setDate(QDate(2026, 7, 1))
        w.end_date.setDate(QDate(2026, 7, 31))
        assert w.list.count() == 3
        w.resize(740, 540)
        q.processEvents()
        assert not w.heading.isVisible()
        wait_for_preview()
        selected = Path(w.list.currentItem().data(Qt.UserRole))
        w.status.setText("Analysis running")
        selected.unlink()
        w.preview(w.list.currentItem())
        deadline = time.monotonic() + 5
        while "Original not found" not in w.photo.text():
            assert time.monotonic() < deadline, w.photo.text()
            q.processEvents()
            time.sleep(0.005)
        assert w.photo.source.isNull()
        assert w.status.text() == "Analysis running"
        w.move_photo(1)
        wait_for_preview()
        assert w.photo_title.text() != selected.name
        w.close()
        q.processEvents()
"""
        env = os.environ.copy()
        env["QT_QPA_PLATFORM"] = "offscreen"
        subprocess.run([sys.executable, "-c", code], env=env, check=True, timeout=60)

    def test_appearance_modes_offscreen(self):
        code = """import tempfile
from pathlib import Path
from unittest.mock import patch
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
import app, appearance
with tempfile.TemporaryDirectory() as t:
    with patch.object(app, 'BASE', Path(t)):
        q = QApplication([])
        w = app.Window()
        assert w.appearance_mode == 'System'
        w.system_appearance_changed(Qt.ColorScheme.Dark)
        assert w.effective_appearance == 'Dark'
        w.system_appearance_changed(Qt.ColorScheme.Light)
        assert w.effective_appearance == 'Light'
        w.set_appearance('Dark')
        assert w.effective_appearance == 'Dark'
        assert appearance.COLORS['Dark']['text'] in q.styleSheet()
        assert [a.text() for a in w.appearance_group.actions() if a.isChecked()] == ['Dark']
        w.system_appearance_changed(Qt.ColorScheme.Light)
        assert w.effective_appearance == 'Dark'
        w.close()
        w2 = app.Window()
        assert w2.appearance_mode == 'Dark'
        w2.set_appearance('Light')
        assert appearance.COLORS['Light']['text'] in q.styleSheet()
        w2.set_appearance('System')
        assert w2.effective_appearance == appearance.system_mode()
        w2.close()
"""
        env = os.environ.copy()
        env["QT_QPA_PLATFORM"] = "offscreen"
        subprocess.run([sys.executable, "-c", code], env=env, check=True, timeout=60)

    def test_close_with_active_preview_and_thumbnail(self):
        code = """import time
from threading import Event
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
import app, gallery_images
q = QApplication([])
w = app.Window()
w.show()
started = Event()
def delayed(*args):
    started.set()
    time.sleep(.25)
    raise OSError("closed while loading")
gallery_images.decode = delayed
for queue in (w.previews, w.thumbnails):
    queue.replace([gallery_images.Photo("photo.jpg", "stamp", w.project_dir)])
assert started.wait(5)
QTimer.singleShot(0, w.close)
q.exec()
"""
        with tempfile.TemporaryDirectory() as root:
            env = dict(os.environ, QT_QPA_PLATFORM="offscreen", CALENDAR_CURATOR_HOME=root)
            env.pop("CALENDAR_CURATOR_DATA", None)
            proc = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True,
                                  timeout=30, check=True)
            self.assertNotIn(b"Traceback", proc.stderr, proc.stderr)
