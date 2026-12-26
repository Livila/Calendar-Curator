import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
import project_store
import worker

class ProjectTests(unittest.TestCase):
    def test_copy_and_active(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t).resolve()
            source=project_store.initialize(root/"data","Original")
            with closing(worker.connect(source)) as db:
                db.execute("CREATE TABLE example(value TEXT)")
                db.execute("INSERT INTO example VALUES ('local')")
                db.commit()
            dest=project_store.copy_project(source,root/"copy","Copy")
            self.assertEqual(project_store.validate(dest),dest)
            with closing(sqlite3.connect(dest/"calendar.db")) as db:
                self.assertEqual(db.execute("SELECT value FROM example").fetchone()[0],"local")
            project_store.remember(root,dest)
            self.assertEqual(project_store.active_project(root),dest)
            with self.assertRaises(ValueError):
                project_store.copy_project(source,source/"nested","Bad")

    def test_upgrade_backs_up_original_schema_once(self):
        with tempfile.TemporaryDirectory() as t:
            folder = Path(t)
            with closing(sqlite3.connect(folder/"calendar.db")) as db:
                db.execute("PRAGMA journal_mode=WAL")
                db.execute("CREATE TABLE photos(path TEXT PRIMARY KEY,stamp,month,date_source,"
                           "score,description,reason,choice)")
                db.execute("INSERT INTO photos(path,choice) VALUES('sample',1)")
                db.commit()
                worker.connect(folder).close()
            with closing(worker.connect(folder)) as db:
                self.assertEqual(db.execute("SELECT choice,missing FROM photos").fetchone(), (1, 0))
            backup, = (folder/"backups").glob("*.db")
            with closing(sqlite3.connect(backup)) as db:
                self.assertEqual(db.execute("SELECT choice FROM photos").fetchone(), (1,))
                self.assertNotIn("missing", [r[1] for r in db.execute("PRAGMA table_info(photos)")])

    def test_backup_failure_prevents_partial_upgrade(self):
        with tempfile.TemporaryDirectory() as t:
            folder = Path(t)
            (folder/"backups").write_text("blocked")
            with closing(sqlite3.connect(folder/"calendar.db")) as db:
                db.execute("CREATE TABLE photos(path TEXT PRIMARY KEY,stamp,month,date_source,"
                           "score,description,reason,choice)")
                with self.assertRaises(OSError):
                    worker.connect(folder)
                self.assertEqual(len(db.execute("PRAGMA table_info(photos)").fetchall()), 8)

    def test_bad_project_data_rejected_before_copy(self):
        for name, value in (("project.json", "[]"), ("settings.ini", "[General]\nyear=oops"),
                            ("prompt.json", '{"prompt": 1}'), ("calendar.db", "not a database")):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as t:
                source = project_store.initialize(Path(t)/"source")
                (source/name).write_text(value, encoding="utf-8")
                destination = Path(t)/"copy"
                with self.assertRaises(ValueError):
                    project_store.copy_project(source, destination, "Copy")
                self.assertFalse(destination.exists())

    def test_invalid_project_records_are_refused(self):
        with tempfile.TemporaryDirectory() as t:
            project = project_store.initialize(Path(t)/"source")
            with closing(worker.connect(project)) as db:
                for path, month in [(str(project/"sample.jpg"), "../escape"),
                                    ("//server/share/test.jpg", "2024-01"),
                                    (str(project/"settings.ini"), "2024-01")]:
                    db.execute("DELETE FROM photos")
                    db.execute("INSERT INTO photos(path,stamp,month) VALUES(?,?,?)", (path, "1:2", month))
                    db.commit()
                    with self.assertRaises(ValueError):
                        project_store.validate(project)

    def test_missing_active_project_never_silently_redirects_cli(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t).resolve()
            default = project_store.active_project(root)
            project_store.remember(root, root/"missing")
            with self.assertRaisesRegex(ValueError, "--project"):
                project_store.active_project(root)
            messages = []
            self.assertEqual(project_store.active_project(root, messages.append), default)
            self.assertTrue(messages)
