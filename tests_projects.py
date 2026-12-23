import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
import project_store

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
