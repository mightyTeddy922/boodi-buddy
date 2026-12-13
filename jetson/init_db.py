import os
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

DATABASE_PATH = Path("/app/data/sqlite/boodi.db")
SQL_DIRECTORY = Path("/app/sql")
SEED_BY_ENV = {
    "development": "seed-dev.sql",
    "test": "seed-dev.sql",
    "production": "seed-prod.sql",
}


def initialize_database(environment: str) -> None:
    if environment not in SEED_BY_ENV:
        raise ValueError("APP_ENV 값은 development, test, production 중 하나여야 합니다.")
    if DATABASE_PATH.exists():
        raise FileExistsError(f"이미 초기화된 DB입니다. {DATABASE_PATH}")

    with TemporaryDirectory(dir=DATABASE_PATH.parent) as temporary_dir:
        staged_database = Path(temporary_dir) / DATABASE_PATH.name
        staged_database.touch(mode=0o600, exist_ok=False)
        with closing(sqlite3.connect(staged_database)) as connection:
            connection.executescript((SQL_DIRECTORY / "ddl.sql").read_text(encoding="utf-8"))
            seed_path = SQL_DIRECTORY / SEED_BY_ENV[environment]
            connection.executescript(seed_path.read_text(encoding="utf-8"))
            if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise sqlite3.IntegrityError("초기 데이터의 외래키 위반")

        # 같은 파일 시스템에서 완성된 DB만 연결하며 기존 경로는 덮어쓰지 않는다.
        DATABASE_PATH.hardlink_to(staged_database)


if __name__ == "__main__":
    try:
        initialize_database(os.environ.get("APP_ENV", ""))
    except (OSError, ValueError, sqlite3.Error) as error:
        raise SystemExit(str(error)) from error
    print(f"SQLite 초기화 완료. {DATABASE_PATH}")
