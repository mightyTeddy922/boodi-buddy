import re
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from jetson.ai_bridge import AIEventBridge
from jetson.command_processor import CommandProcessor
from jetson.migrate_foreign_keys import DDL, migrate
from jetson.runtime_store import RuntimeStore
from simulator.jetson.game import SimulatorGame

RELATIONS = {
    ("active_pet", "pet_id", "pets"),
    ("game_events", "pet_id", "pets"),
    ("walk_sessions", "pet_id", "pets"),
    ("walk_visits", "session_id", "walk_sessions"),
    ("walk_visits", "place_id", "campus_places"),
}


class ForeignKeyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "boodi.db"
        self.backup = self.path.with_name("before.db")

    def check_schema(self, db):
        actual = set()
        for child in {row[0] for row in RELATIONS}:
            for _, _, parent, key, target, update, delete, _ in db.execute(f"PRAGMA foreign_key_list({child})"):
                self.assertEqual((key, update, delete), (target, "RESTRICT", "RESTRICT"))
                actual.add((child, key, parent))
        self.assertEqual(actual, RELATIONS)
        self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_fresh_databases(self):
        for name in ("seed-dev.sql", "seed-prod.sql"):
            with self.subTest(seed=name), closing(sqlite3.connect(":memory:")) as db:
                db.executescript(DDL.read_text())
                db.executescript(DDL.with_name(name).read_text())
                self.check_schema(db)
                self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone(), (1,))
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone(), ("ok",))

    def legacy(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            old = re.sub(r" REFERENCES \w+\(\w+\) ON UPDATE RESTRICT ON DELETE RESTRICT", "", DDL.read_text())
            db.executescript(old)
            db.executescript(DDL.with_name("seed-dev.sql").read_text())
            db.execute("CREATE INDEX local_index ON game_events(pet_id)")
            db.execute("INSERT INTO game_events(event_id, pet_id, event_type, input_json) VALUES ('e', 1, 'test', '{}')")
            db.execute("INSERT INTO walk_sessions(session_id, pet_id, campus_minutes, hp_gain, settled_at) "
                       "VALUES ('w', 1, 1, 1, '2026-12-13 12:00:00')")
            db.execute("INSERT INTO walk_visits(session_id, place_id) VALUES ('w','statue')")

    def test_backup_preservation_and_idempotence(self):
        self.legacy()
        self.assertTrue(migrate(self.path, self.backup))
        self.assertFalse(migrate(self.path, self.backup))
        with closing(sqlite3.connect(self.path)) as db, closing(sqlite3.connect(self.backup)) as old:
            self.assertFalse(old.execute("PRAGMA foreign_key_list(game_events)").fetchall())
            self.check_schema(db)
            for (table,) in old.execute("SELECT name FROM sqlite_schema WHERE type='table'"):
                stmt = f"SELECT rowid,* FROM {table} ORDER BY rowid"
                self.assertEqual(db.execute(stmt).fetchall(), old.execute(stmt).fetchall())
            self.assertTrue(db.execute("SELECT 1 FROM sqlite_schema WHERE name='local_index'").fetchone())

    def test_game_connections_enforce_all_references(self):
        self.legacy()
        migrate(self.path, self.backup)
        for store in (RuntimeStore(self.path), AIEventBridge(self.path, runtime=object()), SimulatorGame(self.path, {})):
            with self.subTest(store=type(store).__name__), closing(store._connect()) as db:
                self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
                for child, key, parent in RELATIONS:
                    for sql in (
                        f"UPDATE {child} SET {key}=-1",
                        f"UPDATE {parent} SET {key}=-1 WHERE {key} IN (SELECT {key} FROM {child})",
                        f"DELETE FROM {parent} WHERE {key} IN (SELECT {key} FROM {child})",
                    ):
                        with self.assertRaisesRegex(sqlite3.IntegrityError, "FOREIGN KEY"):
                            db.execute(sql)
                        db.rollback()

    def test_command_intake_enforces_foreign_keys_before_insert(self):
        self.legacy()
        migrate(self.path, self.backup)
        with closing(sqlite3.connect(self.path)) as db, db:
            # Inspect the actual HTTP worker connection at insert time.
            db.execute("""CREATE TRIGGER require_fk BEFORE INSERT ON game_events
                          WHEN (SELECT foreign_keys FROM pragma_foreign_keys) = 0
                          BEGIN SELECT RAISE(ABORT, 'foreign keys disabled'); END""")
        notified = []
        processor = CommandProcessor(self.path, notified.append)
        self.assertEqual(processor.submit("fk-check", "기분 어때?"), (202, {"request_id": "fk-check"}))
        self.assertEqual(len(notified), 1)

    def test_orphan_rolls_back_all_tables(self):
        self.legacy()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE walk_visits SET place_id='missing'")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "FOREIGN KEY"):
            migrate(self.path, self.backup)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertFalse(db.execute("PRAGMA foreign_key_list(active_pet)").fetchall())
            self.assertEqual(db.execute("SELECT place_id FROM walk_visits").fetchone(), ("missing",))
            self.assertFalse(db.execute("SELECT name FROM sqlite_schema WHERE name LIKE 'old_%'").fetchall())

    def test_custom_constraint_is_not_silently_removed(self):
        with closing(sqlite3.connect(self.path)) as db:
            old = re.sub(r" REFERENCES \w+\(\w+\) ON UPDATE RESTRICT ON DELETE RESTRICT", "", DDL.read_text())
            db.executescript(old.replace("hp_gain INTEGER NOT NULL", "hp_gain INTEGER NOT NULL CHECK(hp_gain>=0)"))
        with self.assertRaisesRegex(ValueError, "제약"):
            migrate(self.path, self.backup)
        self.assertFalse(self.backup.exists())

    def test_never_overwrite_backup(self):
        self.legacy()
        self.backup.write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            migrate(self.path, self.backup)
        self.assertEqual(self.backup.read_bytes(), b"existing")
