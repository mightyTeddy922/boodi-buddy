"""Retrofit the five pet/walk references without resetting an existing game."""
import argparse
import re
import sqlite3
from contextlib import closing
from pathlib import Path

DDL = Path(__file__).resolve().parents[1] / "docs/specifications/ddl.sql"
# Rename children before parents and populate the new tables in reverse order.
CHILDREN = ("walk_visits", "walk_sessions", "game_events", "active_pet")


def foreign_keys(db, table):
    return sorted(row[2:] for row in db.execute(f"PRAGMA foreign_key_list({table})"))


def verify(db):
    if db.execute("PRAGMA foreign_key_check").fetchone():
        raise sqlite3.IntegrityError("참조할 수 없는 행이 있습니다.")
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise sqlite3.IntegrityError("SQLite 무결성 검사 실패")


def backup_database(database, backup):
    backup.touch(mode=0o600, exist_ok=False)
    # A separate reader takes a snapshot while BEGIN IMMEDIATE holds the writer lock.
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as source:
        with closing(sqlite3.connect(backup)) as target:
            source.backup(target)
            verify(target)


def migrate(database: Path, backup: Path) -> bool:
    database = database.resolve(strict=True)
    with closing(sqlite3.connect(":memory:")) as schema, closing(
        sqlite3.connect(database.as_uri() + "?mode=rw", uri=True, timeout=5)
    ) as db, db:
        schema.executescript(DDL.read_text(encoding="utf-8"))
        db.execute("PRAGMA foreign_keys = ON")
        if db.execute("PRAGMA foreign_keys").fetchone() != (1,):
            raise RuntimeError("SQLite 외래키 검사를 활성화할 수 없습니다.")
        db.execute("BEGIN IMMEDIATE")
        verify(db)
        tables = "SELECT name, sql FROM sqlite_schema WHERE type='table' AND name NOT GLOB 'sqlite_*'"
        expected = dict(schema.execute(tables))
        existing = dict(db.execute(tables))
        if existing.keys() != expected.keys():
            raise ValueError("기본 6개 테이블이 필요합니다. 001-active-pet 적용 여부를 확인하세요.")
        for table in expected:
            columns = f"PRAGMA table_xinfo({table})"
            if db.execute(columns).fetchall() != schema.execute(columns).fetchall():
                raise ValueError(f"기존 컬럼 구성이 다릅니다. {table}")
        if all(foreign_keys(db, t) == foreign_keys(schema, t) for t in expected):
            return False
        if any(foreign_keys(db, t) for t in expected):
            raise ValueError("외래키가 일부만 설정되었거나 정책이 다릅니다. 기존 제약을 확인하세요.")
        # table_xinfo alone cannot detect custom CHECK, UNIQUE or collation clauses.
        for table in CHILDREN:
            source = re.sub(r"--[^\n]*", "", existing[table])
            original = re.sub(r"--[^\n]*", "", expected[table])
            original = re.sub(r" REFERENCES \w+\(\w+\) ON UPDATE RESTRICT ON DELETE RESTRICT", "", original)
            if source.split() != original.split():
                raise ValueError(f"기존 테이블 제약이 기본 스키마와 다릅니다. {table}")
        if db.execute("SELECT 1 FROM sqlite_schema WHERE type IN ('view','trigger')").fetchone():
            raise ValueError("별도 뷰 또는 트리거가 있어 자동 이관을 중단합니다.")
        indexes = [sql for table, sql in db.execute(
            "SELECT tbl_name, sql FROM sqlite_schema WHERE type='index' AND sql IS NOT NULL"
        ) if table in CHILDREN]
        backup_database(database, backup)
        for table in CHILDREN:
            db.execute(f"ALTER TABLE {table} RENAME TO old_{table}")
        for table in reversed(CHILDREN):
            db.execute(expected[table])
            names = ", ".join(col[1] for col in schema.execute(f"PRAGMA table_info({table})"))
            db.execute(f"INSERT INTO {table} (rowid, {names}) SELECT rowid, {names} FROM old_{table}")
            if db.execute(f"SELECT rowid, * FROM old_{table} EXCEPT SELECT rowid, * FROM {table}").fetchone():
                raise sqlite3.IntegrityError(f"데이터 이관 불일치 {table}")
        for table in CHILDREN:
            db.execute(f"DROP TABLE old_{table}")
        for sql in indexes:
            db.execute(sql)
        verify(db)
        return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="SQLite 게임 DB의 외래키를 복구합니다.")
    parser.add_argument("database", type=Path)
    parser.add_argument("--backup", type=Path, required=True, help="존재하지 않는 새 백업 경로")
    args = parser.parse_args()
    try:
        changed = migrate(args.database, args.backup)
    except (OSError, sqlite3.Error, ValueError, RuntimeError) as exc:
        parser.exit(1, f"이관 중단. {exc}\n")
    print("외래키 복구 및 무결성 검사 완료" if changed else "이미 적용됨. 무결성 검사 완료")
