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
            with closing(sqlite3.connect(source/"calendar.db")) as db:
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
