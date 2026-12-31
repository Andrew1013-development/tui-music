import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from app.core.database import Database, UnsupportedDatabaseError
from app.core.models import Song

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
    old_columns = ", ".join(row[1] for row in sql(path, "PRAGMA table_info(songs)"))

    db = Database(str(path))

    assert sql(path, "PRAGMA user_version") == [(LATEST,)]
    assert sql(path, f"SELECT {old_columns} FROM songs") == before  # later migrations only add columns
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


def test_two_copies_opening_a_new_file_together_both_start(tmp_path):
    path = tmp_path / "database.db"
    class Scripts:
        def glob(self, pattern):  # called once this copy has read the version: the other copy migrates the file now
            Database(str(path))
            return MIGRATIONS.glob(pattern)

    Database(str(path), Scripts())

    assert sql(path, "PRAGMA user_version") == [(LATEST,)]
    Database(str(path))  # and the next launch works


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


def make_version_1(tmp_path, tags):
    """A version 1 file where every song sits on one "Greatest Hits" album, as the old name-only lookup left it.

    :param tags: filename -> (album, album artist, artist), or None for a song whose file is missing"""
    path = tmp_path / "database.db"
    with closing(sqlite3.connect(path)) as conn:
        conn.executescript((MIGRATIONS / "0001_baseline.sql").read_text(encoding="utf-8"))
        conn.executescript("""
            INSERT INTO artists (id, name) VALUES (1, 'Queen');
            INSERT INTO albums (id, name, year, artist_id) VALUES (1, 'Greatest Hits', 1981, 1);
            INSERT INTO playlists (id, name) VALUES (1, 'Mix');
            PRAGMA user_version = 1;
        """)
        for number, (name, tag) in enumerate(tags.items(), 1):
            if tag is not None:
                (tmp_path / name).touch()
            conn.execute("INSERT INTO songs (id, title, album_id, plays, completions, filepath) VALUES (?, ?, 1, ?, 1, ?)",
                         (number * 10, name, number, str(tmp_path / name)))
            conn.execute("INSERT INTO song_to_playlist VALUES (?, 1, ?)", (number * 10, number))
            conn.execute("INSERT INTO song_to_artist VALUES (?, 1)", (number * 10,))
        conn.commit()
    return path


@pytest.fixture
def fake_tags(monkeypatch):
    tags = {}
    def from_file(file, folder):
        if isinstance(tags[file], Exception):
            raise tags[file]
        album, album_artist, artist = tags[file]
        return Song(title=file, artist=artist, album=album, album_artist=album_artist, track_number=0,
                    plays=0, completions=0, duration=1.0, filepath=str(Path(folder) / file), year=1992)
    monkeypatch.setattr("app.core.database.Song.from_file", from_file)
    return tags


def test_albums_split_by_album_artist_and_songs_keep_everything(tmp_path, fake_tags):
    fake_tags.update({
        "queen.mp3": ("Greatest Hits", "Queen", "Queen"),
        "abba.mp3": ("Greatest Hits", "ABBA", "ABBA"),
        "abba guest.mp3": ("Greatest Hits", "", "ABBA, Guest"),
        "missing.mp3": None,
        "odd tag.mp3": ValueError("bad date"),
        "untagged.mp3": ("", "", ""),
    })
    path = make_version_1(tmp_path, fake_tags)
    keep = "SELECT id, title, plays, completions, filepath FROM songs ORDER BY id"
    before, playlist = sql(path, keep), sql(path, "SELECT * FROM song_to_playlist")

    db = Database(str(path))

    assert {(a.name, a.artist) for a in db.get_all_albums()} == {("Greatest Hits", "Queen"), ("Greatest Hits", "ABBA")}
    assert {s.title: s.album_artist for s in db.get_all_songs()} == {
        "queen.mp3": "Queen", "abba.mp3": "ABBA", "abba guest.mp3": "ABBA",
        "missing.mp3": "Queen", "odd tag.mp3": "Queen", "untagged.mp3": "Queen",  # unreadable: stay put
    }
    assert sql(path, keep) == before
    assert sql(path, "SELECT * FROM song_to_playlist") == playlist
    assert sql(path, "PRAGMA foreign_key_check") == []
    assert (tmp_path / "database.db.bak-v1").exists()
    with pytest.raises(sqlite3.IntegrityError), closing(sqlite3.connect(path)) as conn:
        conn.execute("INSERT INTO albums (name, artist_id) SELECT name, artist_id FROM albums")


def test_album_left_without_songs_is_deleted(tmp_path, fake_tags):
    fake_tags["a.mp3"] = ("Greatest Hits", "Various Artists", "Queen")
    path = make_version_1(tmp_path, fake_tags)
    Database(str(path))
    assert sql(path, "SELECT al.name, ar.name FROM albums al JOIN artists ar ON ar.id = al.artist_id") == [("Greatest Hits", "Various Artists")]


def test_failing_data_step_rolls_back_the_table_rebuild(tmp_path, fake_tags, monkeypatch):
    fake_tags["a.mp3"] = ("Greatest Hits", "ABBA", "ABBA")
    path = make_version_1(tmp_path, fake_tags)
    before = sql(path, "SELECT * FROM albums"), sql(path, "SELECT * FROM songs"), sql(path, "SELECT sql FROM sqlite_master")
    def fail(self, cursor, song):
        cursor.execute("DELETE FROM songs")
        raise RuntimeError("disk full")
    monkeypatch.setattr(Database, "_get_or_create_album", fail)
    with pytest.raises(RuntimeError):
        Database(str(path))
    assert sql(path, "PRAGMA user_version") == [(1,)]
    assert (sql(path, "SELECT * FROM albums"), sql(path, "SELECT * FROM songs"), sql(path, "SELECT sql FROM sqlite_master")) == before


def test_listening_time_starts_at_zero_and_keeps_the_counts(tmp_path):
    path = tmp_path / "database.db"
    make_unstamped(path)
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("PRAGMA user_version = 2")  # as if migrations 1 and 2 had run
        conn.commit()

    db = Database(str(path))

    assert sql(path, "PRAGMA user_version") == [(LATEST,)]
    assert sql(path, "SELECT id, plays, listened FROM songs") == [(5, 3, 0.0)]
    assert (tmp_path / "database.db.bak-v2").exists()
    assert db.add_listened(5, 12.5) == 12.5


def test_version_3_file_keeps_its_songs_and_gains_an_empty_scrobble_table(tmp_path, sample_song):
    scripts = tmp_path / "migrations"
    scripts.mkdir()
    for name in ("0001_baseline.sql", "0002_album_identity.sql", "0003_listening_time.sql"):
        shutil.copy(MIGRATIONS / name, scripts)
    path = tmp_path / "database.db"
    Database(str(path), scripts).add_song(sample_song)
    assert sql(path, "PRAGMA user_version") == [(3,)]
    before = sql(path, "SELECT * FROM songs")

    db = Database(str(path))

    assert sql(path, "PRAGMA user_version") == [(LATEST,)]
    assert sql(path, "SELECT * FROM songs") == before
    assert [s.title for s in db.get_all_songs()] == [sample_song.title]
    assert sql(path, "SELECT * FROM unsent_scrobbles") == []
    assert (tmp_path / "database.db.bak-v3").exists()
