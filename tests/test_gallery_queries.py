"""Indexed gallery queries must preserve selection and migration behavior."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from selection import Scope
import worker


class GalleryQueryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = worker.connect(self.root)
        self.addCleanup(self.db.close)

    def test_existing_database_gets_indexes_and_one_snapshot(self):
        self.db.execute("DROP INDEX photos_visible_month")
        self.db.close()
        for _ in range(2):
            with closing(worker.connect(self.root)) as db:
                names = {r[1] for r in db.execute("PRAGMA index_list(photos)")}
                self.assertIn("photos_visible_month", names)
        snapshot, = (self.root / "backups").glob("*.db")
        with closing(sqlite3.connect(snapshot)) as db:
            names = {r[1] for r in db.execute("PRAGMA index_list(photos)")}
            self.assertNotIn("photos_visible_month", names)

    def test_month_and_date_queries_use_indexes(self):
        for scope, selected, index in (
            (Scope(2024), "2024-01", "photos_visible_month"),
            (Scope(2024, "range", "2024-01-01", "2024-01-07"), None, "photos_visible_date"),
        ):
            where, args = scope.where(selected)
            plan = self.db.execute("EXPLAIN QUERY PLAN SELECT path FROM photos WHERE " + where, args)
            self.assertIn(index, " ".join(r[3] for r in plan))

    def test_limit_stops_after_distinct_photos_but_exports_all_favorites(self):
        self.db.executemany("INSERT INTO photos(path,month,score,fingerprint,choice) "
                            "VALUES(?,'2024-01',?,?,?)", [
            ("first", 10, "0000000000000000", 0), ("similar", 9, "0000000000000001", 0),
            ("second", 8, "ffffffffffffffff", 0), ("favorite", 7, None, 1),
            ("unscored", None, None, 1), ("excluded", 10, None, -1)])
        scope = Scope(2024)
        def paths(limit, favorites):
            return [p.path for p in scope.select(self.db, limit, selected="2024-01", favorites=favorites)]
        self.assertEqual(paths(2, False), ["first", "second"])
        self.assertEqual(paths(2, True), ["first", "second", "favorite", "unscored"])
        self.assertEqual(paths(0, True), ["favorite", "unscored"])
        self.assertFalse(list(Scope(2023).select(self.db, 2, selected="2024-01")))
