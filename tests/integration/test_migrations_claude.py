import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from app.core.database import Database, UnsupportedDatabaseError

MIGRATIONS = Path(__file__).parents[2] / "app" / "core" / "migrations"
LATEST = max(int(p.name[:4]) for p in MIGRATIONS.glob("[0-9]*.sql"))

# the only songs table before the current shape (commit 188cc2e)
V001_SCHEMA = """
CREATE TABLE songs (
    title TEXT, artist TEXT, album TEXT, album_artist TEXT, album_pos INTEGER, year INTEGER,
    plays INTEGER NOT NULL DEFAULT 0, duration REAL, filepath TEXT PRIMARY KEY
);
INSERT INTO songs (title, plays, filepath) VALUES ('Old', 7, '/old.mp3');
"""


def sql(path, query):
    with closing(sqlite3.connect(path)) as conn:
        return conn.execute(query).fetchall()


def make_unstamped(path):
    """A current-shape file from before migrations: user_version 0, with data."""
    with closing(sqlite3.connect(path)) as conn:
        conn.executescript((MIGRATIONS / "0001_baseline.sql").read_text(encoding="utf-8"))
        conn.executescript("""
            INSERT INTO songs (id, title, plays, filepath) VALUES (5, 'Kept', 3, '/kept.mp3');
            INSERT INTO playlists (id, name) VALUES (2, 'Mix');
            INSERT INTO song_to_playlist VALUES (5, 2, 0);
        """)


def test_new_file_gets_the_latest_version_without_a_backup(tmp_path):
    path = tmp_path / "database.db"
    db = Database(str(path))
    assert sql(path, "PRAGMA user_version") == [(LATEST,)]
    assert db.get_all_songs() == []
    assert list(tmp_path.glob("*.bak-*")) == []


def test_unstamped_file_is_backed_up_and_keeps_its_data(tmp_path):
    path = tmp_path / "database.db"
    make_unstamped(path)
    before = sql(path, "SELECT * FROM songs")

    db = Database(str(path))

    assert sql(path, "PRAGMA user_version") == [(LATEST,)]
    assert sql(path, "SELECT * FROM songs") == before
    assert [s.id for s in db.get_songs_from_playlist(2)] == [5]
    backup = tmp_path / "database.db.bak-v0"
    assert sql(backup, "PRAGMA user_version") == [(0,)]
    assert sql(backup, "SELECT * FROM songs") == before


def test_reopening_a_migrated_file_changes_nothing(tmp_path):
    path = tmp_path / "database.db"
    make_unstamped(path)
    Database(str(path))
    (tmp_path / "database.db.bak-v0").unlink()
    before = path.read_bytes()

    Database(str(path))

    assert path.read_bytes() == before
    assert list(tmp_path.glob("*.bak-*")) == []


def test_v001_file_is_refused_with_a_backup_and_left_alone(tmp_path):
    path = tmp_path / "database.db"
    with closing(sqlite3.connect(path)) as conn:
        conn.executescript(V001_SCHEMA)
    before = path.read_bytes()

    with pytest.raises(UnsupportedDatabaseError, match="re-import"):
        Database(str(path))

    assert path.read_bytes() == before
    assert sql(tmp_path / "database.db.bak-v0", "SELECT title, plays FROM songs") == [("Old", 7)]


def test_failing_script_rolls_back_and_keeps_the_previous_version(tmp_path):
    scripts = tmp_path / "migrations"
    shutil.copytree(MIGRATIONS, scripts)
    broken = scripts / f"{LATEST + 1:04}_broken.sql"
    broken.write_text("CREATE TABLE half_done (id INTEGER);\nDELETE FROM songs;\nSELECT * FROM no_such_table;")
    path = tmp_path / "database.db"
    make_unstamped(path)

    with pytest.raises(sqlite3.OperationalError):
        Database(str(path), scripts)
    assert sql(path, "PRAGMA user_version") == [(LATEST,)]
    assert sql(path, "SELECT title FROM songs") == [("Kept",)]
    assert sql(path, "SELECT name FROM sqlite_master WHERE name = 'half_done'") == []

    broken.write_text("CREATE TABLE half_done (id INTEGER);  -- ends in a comment")
    Database(str(path), scripts)
    assert sql(path, "PRAGMA user_version") == [(LATEST + 1,)]
    assert (tmp_path / f"database.db.bak-v{LATEST}").exists()
