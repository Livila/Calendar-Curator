import unittest

from scripts.check_privacy import PERSONAL_PATH, private_path


class PrivacyTests(unittest.TestCase):
    def test_project_files_photos_and_backups(self):
        for name in ("local/Project.json", "prompt.json", "settings.ini", "active_project.txt",
                     "example/CalendarSelections_2026/list.csv", "data/output.txt", "local/DCIM/photo",
                     "sample.HEIC", "calendar.db-wal", "calendar.sqlite3-shm", "worker.log.2"):
            with self.subTest(name=name):
                self.assertTrue(private_path(name))
        for name in ("assets/calendar.png", "project_store.py", "docs/installation/README.md"):
            self.assertFalse(private_path(name))

    def test_personal_paths_on_all_platforms(self):
        for home in ("D:" + r"\Users", "C:" + "/Users", "/" + "home", "/" + "Users"):
            self.assertRegex(home + "/example/Pictures", PERSONAL_PATH)
        self.assertNotRegex("C:/Photos", PERSONAL_PATH)
