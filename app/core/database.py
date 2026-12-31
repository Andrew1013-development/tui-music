from os import walk
from os.path import join, dirname, basename, exists, splitext
from pathlib import Path
from typing import Optional, Callable, Iterator, Sequence
from sqlite3 import Cursor, Connection, Row, connect, IntegrityError
from time import time
from contextlib import closing, contextmanager
from dataclasses import asdict
import logging

from .models import Song, Album, Artist, Playlist
from .scrobble import BATCH, Scrobble

logger = logging.getLogger(__name__)
# last change: added support for playlists
__version__ = "v0.0.5"

class UnsupportedDatabaseError(Exception):
    """The database file predates the oldest schema that can be migrated."""

class DuplicatePlaylistError(Exception):
    """Another playlist already has this name."""

class Database:
    db_path: str
    migrations_path: Path

    SONG_ATTRIBUTES = ["id", "title", "artist", "album_id", "track_number", "year", "plays", "completions", "duration", "filepath"]
    SONG_EXTENSIONS = ["mp3", "flac", "aac", "wav"]

    def __init__(self, db_path: str = "database.db", migrations_path: Path = Path(__file__).parent / "migrations") -> None:
        self.db_path = db_path
        self.migrations_path = migrations_path
        self._migrate()
    # library operations
    def _is_song(self, file: str) -> bool:
        return splitext(file)[1][1:].lower() in self.SONG_EXTENSIONS
    def scan_library(self, library_path: str) -> int:
        """Count the supported audio files under library_path. Walks the whole tree, so run it off the event loop."""
        return sum(self._is_song(file) for (_, _, files) in walk(library_path) for file in files)
    def import_library(
        self,
        library_path: str,
        path_callback: Callable[[str], None] | None = None,
        progress_callback: Callable[[int], None] | None = None,
        finish_callback: Callable[[int], None] | None = None, 
    ) -> None:
        """
        Import all supported audio files from the library directory into the database
    
        :param library_path: library directory
        :type library_path: str
        :param path_callback: callback to run when the imported file's path updates
        :type path_callback: Callable[[str], None]
        :param progress_callback: callback to run when import count updates
        :type progress_callback: Callable[[int], None]
        :param finish_callback: callback to run after the import is finished, with the number of songs added
        :type finish_callback: Callable[[int], None]

        Blocking: run it in a thread worker. The callbacks run on that thread.
        Files already in the database are skipped; progress counts every song file seen.
        """
        import_cnt = 0
        seen_cnt = 0
        known = self._get_all_filepaths()

        # shortcut: one transaction for the whole import, so a crash mid-import loses the batch; commit every few hundred files if that matters
        with closing(self._get_connection()) as conn:
            cursor = conn.cursor()
            for (root, _, files) in walk(library_path): # ignore directories
                for file in files:
                    if not self._is_song(file):
                        continue
                    path = join(root, file)
                    if path_callback:
                        path_callback(path)
                    if path not in known:
                        try:
                            self._insert_song(cursor, Song.from_file(file, root))
                            import_cnt += 1
                        except Exception as e: # one bad file must not abort the import, as in add_song
                            logger.error(f"Skipping {path}: {e}")
                    seen_cnt += 1
                    if progress_callback:
                        progress_callback(seen_cnt)
            conn.commit()
        if finish_callback:
            finish_callback(import_cnt)
    def update_library(self, library_path: str, finish_callback: Callable[[int, int, int], None]) -> None:
        update_cnt = 0 
        disk_files = set()
        db_files = self._get_all_filepaths()
        
        for (root, _, files) in walk(library_path): # ignore directories
            for file in files:
                if self._is_song(file):
                    disk_files.add(join(root, file))

        orphans = disk_files - db_files
        ghosts = db_files - disk_files
        for path in orphans:
            self.add_song(Song.from_file(basename(path), dirname(path)))
        for path in ghosts:
            self.delete_song("filepath", path)
        
        finish_callback(len(orphans), len(ghosts), update_cnt)
    # TODO: rewrite this function later
    def purge_library(self, finish_callback: Callable[[], None]) -> None:
        self._purge_database()
        finish_callback()
    # song operations
    def get_all_songs(self) -> list[Song]:
        song_list = []
        with self._get_connection() as conn:
            cursor = conn.cursor()

            query = """
                SELECT 
                    s.id, s.title, s.artist, s.track_number, s.year, s.plays, s.completions, s.duration, s.filepath,
                    al.name AS album,
                    ar.name AS album_artist,
                    GROUP_CONCAT(sta.artist_id) as artist_ids
                FROM songs s
                LEFT JOIN albums al ON s.album_id = al.id
                LEFT JOIN artists ar ON al.artist_id = ar.id
                LEFT JOIN song_to_artist sta ON s.id = sta.song_id
                GROUP BY s.id
                ORDER BY s.title ASC
            """

            song_rows = cursor.execute(query).fetchall()
            
            for row in song_rows:
                song_list.append(Song(
                    id=row["id"],
                    title=row["title"],
                    artist=row["artist"],
                    album=row["album"] if row["album"] else "",
                    album_artist=row["album_artist"] if row["album_artist"] else "",
                    track_number=row["track_number"],
                    plays=row["plays"],
                    completions=row["completions"],
                    duration=row["duration"],
                    filepath=row["filepath"],
                    year=row["year"],
                    artist_ids=[int(s) for s in row["artist_ids"].split(",")]
                ))
        return song_list
    def get_song(self, song_id: int) -> Optional[Song]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            # find song with matching song id
            song_row = cursor.execute("SELECT * FROM songs WHERE id = ?", (song_id,)).fetchone()
            if song_row is None:
                return None
            
            # parse artist list from artist ids
            artist_ids = []
            artist_rows = cursor.execute("SELECT * FROM song_to_artist WHERE song_id = ?", (song_id,)).fetchall()
            artist_ids = [r["artist_id"] for r in artist_rows]

            # parse album information from album id
            album = ""
            album_artist = ""
            if song_row["album_id"]:
                album_row = cursor.execute("SELECT * FROM albums WHERE id = ?", (song_row["album_id"],)).fetchone()
                if album_row:
                    album = album_row["name"]
                    album_artist = cursor.execute("SELECT * FROM artists WHERE id = ?", (album_row["artist_id"],)).fetchone()["name"]

            # construct final object from data
            return Song(
                id=song_row["id"],
                title=song_row["title"],
                artist=song_row["artist"],
                album=album,
                album_artist=album_artist,
                track_number=song_row["track_number"],
                plays=song_row["plays"],
                completions=song_row["completions"],
                duration=song_row["duration"],
                filepath=song_row["filepath"],
                year=song_row["year"],
                artist_ids=artist_ids
            )
    def add_song(self, song: Song) -> Optional[int]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute("BEGIN TRANSACTION")
                song_id = self._insert_song(cursor, song)
                conn.commit()
                return song_id
            except IntegrityError:
                logger.critical(f"Skipping duplicate file: {song.filepath}")
                conn.rollback()
                return None
            except Exception as e:
                logger.error(e)
                conn.rollback()
                return None
    def _insert_song(self, cursor: Cursor, song: Song) -> int:
        """Insert one song with its artists and album on the caller's cursor; the caller commits."""
        # handling artists
        artists = self._split_artists(song.artist)
        # handling albums
        if song.album:
            song.album_id = self._get_or_create_album(cursor, song)
        # handling songs
        cursor.execute(f"INSERT INTO songs (title, artist, album_id, track_number, year, plays, duration, filepath) " \
                  "VALUES (:title, :artist, :album_id, :track_number, :year, :plays, :duration, :filepath)", song.to_dict())
        song_id = cursor.lastrowid
        # linking artists to song
        for artist in artists:
            artist_id = self._get_or_create_artist(cursor, artist)
            cursor.execute("INSERT OR REPLACE INTO song_to_artist (song_id, artist_id) VALUES (?, ?)", (song_id, artist_id))
        return song_id
    def update_song(self, song: Song, key: str, value: str | int | float):
        if key not in self.SONG_ATTRIBUTES:
            raise ValueError("invalid key")
        with self._get_connection() as conn:
            cursor = conn.cursor()
            try:
                query = f"UPDATE songs SET {key} = ? WHERE id = ?"
                cursor.execute(query, (value, song.id))
                conn.commit()
            except Exception as e:
                logger.error(e)
                conn.rollback()
    def increment_plays(self, song_id: int) -> int:
        return self._increment(song_id, "plays")
    def increment_completions(self, song_id: int) -> int:
        return self._increment(song_id, "completions")
    def add_listened(self, song_id: int, seconds: float) -> float:
        """Add listening time in SQL, like the counters. Returns the song's new total in seconds."""
        with closing(self._get_connection()) as conn, conn:
            rows = conn.execute("UPDATE songs SET listened = listened + ? WHERE id = ? RETURNING listened", (seconds, song_id)).fetchall()
            if not rows:
                raise ValueError(f"no song with id {song_id}")
            return rows[0]["listened"]
    def _increment(self, song_id: int, column: str) -> int:
        """Add 1 in SQL, so a stale Song object can't lose a count. Returns the new value."""
        with closing(self._get_connection()) as conn, conn:
            rows = conn.execute(f"UPDATE songs SET {column} = {column} + 1 WHERE id = ? RETURNING {column}", (song_id,)).fetchall()
            if not rows:
                raise ValueError(f"no song with id {song_id}")
            return rows[0][column]
    def delete_song(self, key: str, value: str | int | float):
        if key not in self.SONG_ATTRIBUTES:
            raise ValueError("invalid key")
        with self._get_connection() as conn:
            cursor = conn.cursor()
            try:
                query = f"DELETE FROM songs WHERE {key} = ?"
                cursor.execute(query, (value, ))
                conn.commit()
            except Exception as e:
                logger.error(e)
                conn.rollback()
    # album functions
    def get_all_albums(self) -> list[Album]:
        album_list = []
        with self._get_connection() as conn:
            cursor = conn.cursor()

            query = """
                SELECT 
                    al.id, al.name, al.year,
                    ar.name AS artist
                FROM albums al
                LEFT JOIN artists ar ON al.artist_id = ar.id
                ORDER BY al.id ASC
            """

            album_rows = cursor.execute(query).fetchall()
            
            for row in album_rows:
                album_list.append(Album(
                    id=row["id"],
                    name=row["name"],
                    artist=row["artist"],
                    year=row["year"],
                ))
        return album_list
    def get_album(self, album_id: int) -> Optional[Album]:
        with self._get_connection() as conn:
            cursor = conn.cursor()

            query = """
                SELECT
                    al.id, al.name, al.year,
                    ar.name as artist,
                    COUNT(s.id) as tracks,
                    SUM(s.duration) as duration
                FROM albums al
                LEFT JOIN artists ar ON al.artist_id = ar.id
                LEFT JOIN songs s ON s.album_id = al.id
                WHERE al.id = ?
            """
            album_row = cursor.execute(query, (album_id,)).fetchone()

            return Album(
                id=album_row["id"],
                name=album_row["name"],
                artist=album_row["artist"],
                year=album_row["year"],
                tracks=album_row["tracks"],
                duration=album_row["duration"]
            )
    def get_songs_from_album(self, album_id: int) -> list[Song]:
        song_list = []
        with self._get_connection() as conn:
            cursor = conn.cursor()

            query = """
                SELECT 
                    s.id, s.title, s.artist, s.track_number, s.year, s.plays, s.completions, s.duration, s.filepath,
                    al.name as album,
                    ar.name as album_artist
                FROM songs s
                LEFT JOIN albums al ON s.album_id = al.id
                LEFT JOIN artists ar ON al.artist_id = ar.id
                WHERE album_id = ?
                ORDER BY track_number ASC, title ASC;
            """

            song_rows = cursor.execute(query, (album_id, )).fetchall()
            
            for row in song_rows:
                song_list.append(Song(
                    id=row["id"],
                    title=row["title"],
                    artist=row["artist"],
                    album=row["album"] if row["album"] else "",
                    album_artist=row["album_artist"] if row["album_artist"] else "",
                    track_number=row["track_number"],
                    plays=row["plays"],
                    completions=row["completions"],
                    duration=row["duration"],
                    filepath=row["filepath"]
                ))
        return song_list
    # artist functions

    # playlist functions
    def get_all_playlists(self) -> list[Playlist]:
        playlist_list = []
        with self._get_connection() as conn:
            cursor = conn.cursor()

            query = """
                SELECT
                    pl.id, pl.name, pl.description, pl.created,
                    COUNT(stp.song_id) AS tracks,
                    COALESCE(SUM(s.duration), 0) AS duration
                FROM playlists pl
                LEFT JOIN song_to_playlist stp ON stp.playlist_id = pl.id
                LEFT JOIN songs s ON s.id = stp.song_id
                GROUP BY pl.id
                ORDER BY pl.name ASC
            """

            playlist_rows = cursor.execute(query).fetchall()
            
            for row in playlist_rows:
                playlist_list.append(Playlist(
                    id=row["id"],
                    name=row["name"],
                    description=row["description"],
                    created=row["created"],
                    tracks=row["tracks"],
                    duration=row["duration"]
                ))
        return playlist_list
    def get_playlist(self, playlist_id: int) -> Playlist:
        with self._get_connection() as conn:
            cursor = conn.cursor()

            query = """
                SELECT
                    pl.id, pl.name, pl.description, pl.created,
                    COUNT(stp.song_id) AS tracks,
                    COALESCE(SUM(s.duration), 0) AS duration
                FROM playlists pl
                LEFT JOIN song_to_playlist stp ON stp.playlist_id = pl.id
                LEFT JOIN songs s ON s.id = stp.song_id
                WHERE pl.id = ?
                GROUP BY pl.id
                ORDER BY pl.name ASC
            """
            playlist_row = cursor.execute(query, (playlist_id,)).fetchone()

            return Playlist(
                id=playlist_row["id"],
                name=playlist_row["name"],
                description=playlist_row["description"],
                created=playlist_row["created"],
                tracks=playlist_row["tracks"],
                duration=playlist_row["duration"]
            )
    def add_playlist(self, playlist: Playlist) -> int:
        with self._write_playlist(playlist.name) as conn:
            query = "INSERT INTO playlists (name, description, created) VALUES (:name, :description, :created)"
            return conn.execute(query, playlist.to_dict()).lastrowid
    def get_songs_from_playlist(self, playlist_id: int) -> list[Song]:
        song_list = []
        with self._get_connection() as conn:
            cursor = conn.cursor()

            query = """
                SELECT
                    s.id, s.title, s.artist, s.track_number, s.year, s.plays, s.completions, s.duration, s.filepath,
                    al.name as album,
                    ar.name as album_artist
                FROM songs s
                LEFT JOIN song_to_playlist stp ON stp.song_id = s.id
                LEFT JOIN albums al ON s.album_id = al.id
                LEFT JOIN artists ar ON al.artist_id = ar.id
                WHERE stp.playlist_id = ?
                ORDER by stp.song_order ASC
            """

            song_rows = cursor.execute(query, (playlist_id, )).fetchall()
            
            for row in song_rows:
                song_list.append(Song(
                    id=row["id"],
                    title=row["title"],
                    artist=row["artist"],
                    album=row["album"] if row["album"] else "",
                    album_artist=row["album_artist"] if row["album_artist"] else "",
                    track_number=row["track_number"],
                    plays=row["plays"],
                    completions=row["completions"],
                    duration=row["duration"],
                    filepath=row["filepath"]
                ))
        return song_list
    def add_song_to_playlist(self, song_id: int, playlist_id: int):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            try:
                query = "INSERT INTO song_to_playlist VALUES (?, ?, ?)"

                cursor.execute("BEGIN TRANSACTION")
                cursor.execute(query, (song_id, playlist_id, self._get_next_song_order(playlist_id), ))
                conn.commit()
            except IntegrityError:
                logger.critical(f"Song id={song_id} already exists in the playlist id={song_id}")
                conn.rollback()
            except Exception as e:
                logger.error(e)
                conn.rollback()
    def update_playlist_fields(self, playlist_id: int, name: str, description: str) -> None:
        with self._write_playlist(name) as conn:
            query = "UPDATE playlists SET name = ?, description = ? WHERE id = ?"
            if conn.execute(query, (name, description, playlist_id)).rowcount == 0:
                raise ValueError(f"no playlist with id {playlist_id}")
    # scrobble functions: a locked database raises sqlite3.OperationalError, and the caller tries again
    def add_scrobble(self, username: str, scrobble: Scrobble) -> int:
        """Keep a play until last.fm answers. Returns its id, which is never used again."""
        query = """
            INSERT INTO unsent_scrobbles (username, artist, title, album, album_artist, track_number, duration, started_at)
            VALUES (:username, :artist, :title, :album, :album_artist, :track_number, :duration, :started_at)
        """
        with closing(self._get_connection()) as conn, conn:
            return conn.execute(query, {"username": username, **asdict(scrobble)}).lastrowid
    def get_scrobbles(self, username: str, limit: int = BATCH) -> list[tuple[int, Scrobble]]:
        """The user's unsent plays with their ids, oldest first. The case of the name doesn't matter."""
        query = "SELECT * FROM unsent_scrobbles WHERE username = ? ORDER BY started_at, id LIMIT ?"
        with closing(self._get_connection()) as conn:
            return [
                (row["id"], Scrobble(
                    artist=row["artist"],
                    title=row["title"],
                    started_at=row["started_at"],
                    album=row["album"],
                    album_artist=row["album_artist"],
                    track_number=row["track_number"],
                    duration=row["duration"]
                ))
                for row in conn.execute(query, (username, limit))
            ]
    def delete_scrobbles(self, ids: Sequence[int]) -> None:
        with closing(self._get_connection()) as conn, conn:
            conn.executemany("DELETE FROM unsent_scrobbles WHERE id = ?", [(scrobble_id,) for scrobble_id in ids])
    def delete_scrobbles_except(self, username: str) -> None:
        """Delete every other user's unsent plays. "" deletes all."""
        with closing(self._get_connection()) as conn, conn:
            conn.execute("DELETE FROM unsent_scrobbles WHERE username != ?", (username,))
    # statistics functions
    @property
    def plays(self) -> int:
        query = "SELECT COALESCE(SUM(plays), 0) AS plays FROM songs"
        with self._get_connection() as conn:
            cursor = conn.cursor()
            return cursor.execute(query).fetchone()["plays"]
    @property
    def completions(self) -> int:
        query = "SELECT COALESCE(SUM(completions), 0) AS completions FROM songs"
        with self._get_connection() as conn:
            cursor = conn.cursor()
            return cursor.execute(query).fetchone()["completions"]
    @property
    def listened(self) -> float:
        """Total listening time in seconds, over every song in the library."""
        query = "SELECT COALESCE(SUM(listened), 0.0) AS listened FROM songs"
        with closing(self._get_connection()) as conn:
            return conn.execute(query).fetchone()["listened"]
    def count_library(self) -> tuple[int, int, int]:
        """The number of songs, and of the albums and artists those songs belong to."""
        query = """
            SELECT
                (SELECT COUNT(*) FROM songs) AS songs,
                (SELECT COUNT(DISTINCT album_id) FROM songs) AS albums,
                (SELECT COUNT(DISTINCT artist_id) FROM song_to_artist) AS artists
        """
        with closing(self._get_connection()) as conn:
            row = conn.execute(query).fetchone()
            return row["songs"], row["albums"], row["artists"]
    @property
    def library_count(self) -> int:
        query = "SELECT COALESCE(COUNT(id), 0) AS library_count FROM songs"
        with self._get_connection() as conn:
            cursor = conn.cursor()
            return cursor.execute(query).fetchone()["library_count"]
    @property
    def library_duration(self) -> float:
        query = "SELECT COALESCE(SUM(duration), 0.0) AS library_duration FROM songs"
        with self._get_connection() as conn:
            cursor = conn.cursor()
            return cursor.execute(query).fetchone()["library_duration"]
    # helper functions
    def _get_all_filepaths(self) -> set[str]:
        query = "SELECT filepath FROM songs"
        with self._get_connection() as conn:
            cursor = conn.cursor()
            return {row["filepath"] for row in cursor.execute(query).fetchall()}
    def _split_artists(self, artist_string: str) -> list[str]:
        artist_list = [a.strip() for a in artist_string.split(",")]
        return artist_list
    def _get_or_create_artist(self, cursor: Cursor, name: str) -> int:
        row = cursor.execute("SELECT id FROM artists WHERE name = ?", (name,)).fetchone()
        if row:
            return row["id"]
        return cursor.execute("INSERT INTO artists (name) VALUES (?)", (name,)).lastrowid
    def _get_or_create_album(self, cursor: Cursor, song: Song) -> int:
        """The album with this name and album artist. Without an album artist tag, the song's first artist is used."""
        album_artist = (song.album_artist or "").strip() or self._split_artists(song.artist or "")[0]
        artist_id = self._get_or_create_artist(cursor, album_artist)
        row = cursor.execute("SELECT id FROM albums WHERE name = ? AND artist_id = ?", (song.album, artist_id)).fetchone()
        if row:
            return row["id"]
        return cursor.execute("INSERT INTO albums (name, year, artist_id) VALUES (?, ?, ?)", (song.album, song.year, artist_id)).lastrowid
    def _get_connection(self) -> Connection:
        conn = connect(self.db_path)
        conn.execute("PRAGMA foreign_keys = ON")
        conn.row_factory = Row
        return conn
    @contextmanager
    def _write_playlist(self, name: str) -> Iterator[Connection]:
        """One transaction: commits on success, rolls back and raises on any error."""
        try:
            with closing(self._get_connection()) as conn, conn:
                yield conn
        except IntegrityError as e:
            if e.sqlite_errorname == "SQLITE_CONSTRAINT_UNIQUE":
                raise DuplicatePlaylistError(f'A playlist named "{name}" already exists.') from e
            raise
    def _migrate(self) -> None:
        """Apply every numbered script newer than the file's PRAGMA user_version, then its data step if it has one."""
        data_steps = {2: self._rebuild_albums}
        with closing(self._get_connection()) as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            scripts = [(int(path.name[:4]), path) for path in sorted(self.migrations_path.glob("[0-9]*.sql"))]
            pending = [(number, path) for number, path in scripts if number > version]
            if not pending:
                return
            if conn.execute("SELECT 1 FROM sqlite_master").fetchone(): # nothing to back up in a new file
                backup_path = f"{self.db_path}.bak-v{version}"
                with closing(connect(backup_path)) as backup:
                    conn.backup(backup)
                columns = {row["name"] for row in conn.execute("PRAGMA table_info(songs)")}
                if version == 0 and columns and not columns.issuperset(self.SONG_ATTRIBUTES):
                    raise UnsupportedDatabaseError(
                        f"{self.db_path} was made by an older TUIMusic and can't be upgraded. A copy is at {backup_path}. "
                        f"Delete {self.db_path}, start TUIMusic again and re-import your library."
                    )
            conn.execute("PRAGMA foreign_keys = OFF") # rebuilding a table drops it while others refer to it; checked below
            conn.autocommit = True # otherwise executescript commits before it runs, which lets go of the lock
            for number, path in pending:
                # one transaction per migration, so a failure leaves the file at the previous version
                conn.execute("BEGIN IMMEDIATE")
                try:
                    if conn.execute("PRAGMA user_version").fetchone()[0] >= number: # another copy of the app ran it first
                        conn.execute("ROLLBACK")
                        continue
                    conn.executescript(path.read_text(encoding="utf-8"))
                    if number in data_steps:
                        data_steps[number](conn.cursor())
                    if conn.execute("PRAGMA foreign_key_check").fetchone():
                        raise IntegrityError(f"migration {path.name} left broken references")
                    conn.execute(f"PRAGMA user_version = {number}")
                    conn.execute("COMMIT")
                except Exception:
                    if conn.in_transaction: # SQLite has already rolled back after some errors, such as a full disk
                        conn.execute("ROLLBACK")
                    raise
                logger.info(f"migrated {self.db_path} to version {number}")
    def _rebuild_albums(self, cursor: Cursor) -> None:
        """Migration 2: put every song on the album its tags name. Song rows keep their id, counts and playlists."""
        songs = cursor.execute("SELECT id, filepath FROM songs WHERE album_id IS NOT NULL").fetchall()
        if songs:
            print(f"Upgrading the albums of {len(songs)} songs. This happens once and can take a minute...")
        for row in songs:
            path = row["filepath"]
            if not exists(path):
                continue # e.g. an unplugged drive: keep the current album
            try:
                song = Song.from_file(basename(path), dirname(path))
            except Exception as e: # one odd tag must not stop the app from starting
                logger.warning(f"keeping the album of {path}: {e}")
                continue
            if song.album:
                cursor.execute("UPDATE songs SET album_id = ? WHERE id = ?", (self._get_or_create_album(cursor, song), row["id"]))
        cursor.execute("DELETE FROM albums WHERE id NOT IN (SELECT album_id FROM songs WHERE album_id IS NOT NULL)")
    # TODO: rewrite this later
    def _purge_database(self) -> None:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("PRAGMA foreign_keys = OFF")
            tables = ["song_to_playlist", "song_to_artist", "songs", "albums", "artists", "playlists"]
            try:
                cursor.execute("BEGIN TRANSACTION")
                for table in tables:
                    cursor.execute(f"DELETE FROM {table}")
                    cursor.execute(f"DELETE FROM sqlite_sequence WHERE name='{table}'")
                conn.commit()
            except Exception as e:
                logger.critical(e)
                conn.rollback()
            finally:
                cursor.execute("PRAGMA foreign_keys = ON")
    def _get_next_song_order(self, playlist_id: int) -> int:
        query = "SELECT COALESCE(COUNT(song_id), 0) AS song_order from song_to_playlist WHERE playlist_id = ?"
        with self._get_connection() as conn:
            cursor = conn.cursor()
            row = cursor.execute(query, (playlist_id, )).fetchone()
            return row["song_order"]

def random_func(a, b, c):
    print(a, b, c)

if __name__ == "__main__":
    db = Database()
    print(db._get_all_filepaths())
    db.update_library("E:\\python\\testlibrary", random_func)
    #db._purge_database()
    #db.import_library("E:\\python\\testlibrary")
    #for album in db.get_all_albums():
    #    print(album)
    #db.add_playlist(Playlist("this is a test", "this is another test", time()))