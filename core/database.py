from os import walk
from typing import Optional
from sqlite3 import Cursor, Connection, Row, connect, IntegrityError
from core.models import Song, Album, Artist

__version__ = "v0.0.2"

class Database:
    db_path: str
    schema_path: str

    def __init__(self, db_path: str = "database.db", schema_path: str = "schema.sql") -> None:
        self.db_path = db_path
        self.schema_path = schema_path
        self._init_tables()
    # library operations
    def import_library(self, library_path: str) -> None:
        for (root, directories, files) in walk(library_path):
            for file in files:
                self.add_song(Song.from_file(file, root))
    def update_library(self) -> None:
        pass
    def purge_library(self) -> None:
        pass
    # song operations
    def get_all_songs(self) -> list[Song]:
        song_list = []
        with self._get_connection() as conn:
            cursor = conn.cursor()

            query = """
                SELECT 
                    s.id, s.title, s.artist, s.track_number, s.year, s.plays, s.duration, s.filepath,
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
                # handling artists
                artists = self._split_artists(song.artist)
                main_artist_id = self._get_or_create_id(cursor, "artists", artists[0])
                # handling albums
                if song.album:
                    song.album_id = self._get_or_create_id(cursor, "albums", song.album, {"year": song.year, "artist_id": main_artist_id})
                # handling songs
                cursor.execute(f"INSERT INTO songs (title, artist, album_id, track_number, year, plays, duration, filepath) " \
                          "VALUES (:title, :artist, :album_id, :track_number, :year, :plays, :duration, :filepath)", song.to_dict())
                song_id = cursor.lastrowid
                # linking artists to song
                for artist in artists:
                    artist_id = self._get_or_create_id(cursor, "artists", artist)
                    cursor.execute("INSERT OR REPLACE INTO song_to_artist (song_id, artist_id) VALUES (?, ?)", (song_id, artist_id))
                conn.commit()
                return song_id
            except IntegrityError:
                print(f"Skipping duplicate file: {song.filepath}")
                conn.rollback()
                return None
            except Exception as e:
                print(e.__traceback__)
                conn.rollback()
                return None
    def update_song(self, song: Song, updates: dict[str, str | int | float]):
        pass
    # album functions

    # artist functions

    # playlist functions
    
    # helper functions
    def _split_artists(self, artist_string: str) -> list[str]:
        artist_list = [a.strip() for a in artist_string.split(",")]
        return artist_list
    def _get_or_create_id(self, cursor: Cursor, table: str, name: str, data: dict = {}) -> int | None:
        row = cursor.execute(f"SELECT id FROM {table} where name = ?", (name,)).fetchone()
        if row:
            return row["id"]
        
        keys = ["name"]
        values = [name]
        if data:
            for k,v in data.items():
                keys.append(k)
                values.append(v)
        cursor.execute(f"INSERT INTO {table} ({", ".join(keys)}) VALUES ({", ".join(["?"] * len(keys))})", values)
        return cursor.lastrowid
    def _get_connection(self) -> Connection:
        conn = connect(self.db_path)
        conn.execute("PRAGMA foreign_keys = ON")
        conn.row_factory = Row
        return conn
    def _init_tables(self) -> None:
        schema = open(self.schema_path, "r").read()
        with self._get_connection() as c:
            c.executescript(schema)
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
                print(e)
                conn.rollback()
            finally:
                cursor.execute("PRAGMA foreign_keys = ON")
    
if __name__ == "__main__":
    db = Database("..\\database2.db", "..\\schema2.sql")
    db._purge_database()
    #db.add_song(Song.from_file("会えない.mp3", "E:\\python\\testlibrary"))
    #db.import_library("E:\\python\\testlibrary")
    #print(db.get_song(1))
    #print(db.get_song(3))
    #for s in db.get_all_songs():
    #    print(s)