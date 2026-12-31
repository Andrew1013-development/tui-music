import asyncio
import dataclasses
import sqlite3
from contextlib import closing
from functools import partial
from time import time

import pytest

from app.core.database import Database, DuplicatePlaylistError
from app.core.models import Song, Album, Playlist
from app.core.scrobble import Scrobble


def make_song(tmp_path, filename="song.mp3", **overrides):
    """Build a Song with sane defaults, overriding only what a given test
    cares about. Keeps filepath unique per call (tmp_path / filename) so
    tests don't collide on the songs.filepath UNIQUE constraint by accident."""
    defaults = dict(
        title="Test Title",
        artist="Test Artist",
        album="",
        album_artist="",
        track_number=0,
        plays=0,
        completions=0,
        duration=100.0,
        filepath=str(tmp_path / filename),
    )
    defaults.update(overrides)
    return Song(**defaults)


def _artist_names(db) -> list[str]:
    """The Database class has no public accessor for the artists table
    (the '# artist functions' section in database.py is empty), so a few
    tests here reach through the protected _get_connection() helper to
    verify what actually landed in the table. This is integration-testing
    the real schema, not the public API surface."""
    with db._get_connection() as conn:
        rows = conn.execute("SELECT name FROM artists").fetchall()
    return [r["name"] for r in rows]


class TestSong:
    def test_add_song_returns_new_id(self, db, sample_song):
        song_id = db.add_song(sample_song)
        assert isinstance(song_id, int)
    def test_get_song_returns_matching_fields(self, db, sample_song):
        song_id = db.add_song(sample_song)
        fetched = db.get_song(song_id)
        assert fetched.title == sample_song.title
        assert fetched.artist == sample_song.artist
        assert fetched.album == sample_song.album
        assert fetched.duration == sample_song.duration
        assert fetched.filepath == sample_song.filepath
        assert fetched.plays == sample_song.plays
    def test_get_song_of_a_missing_id_is_none(self, db):
        assert db.get_song(999) is None  # e.g. the last session's song, removed since
    def test_get_all_songs_sorted_by_title(self, db, tmp_path):
        db.add_song(make_song(tmp_path, "b.mp3", title="Bravo"))
        db.add_song(make_song(tmp_path, "a.mp3", title="Alpha"))
        db.add_song(make_song(tmp_path, "c.mp3", title="Charlie"))
        titles = [s.title for s in db.get_all_songs()]
        assert titles == ["Alpha", "Bravo", "Charlie"]
    def test_update_song_persists_new_value(self, db, sample_song):
        song_id = db.add_song(sample_song)
        song = db.get_song(song_id)
        db.update_song(song, "plays", 99)
        assert db.get_song(song_id).plays == 99
    def test_update_song_invalid_key_raises(self, db, sample_song):
        song_id = db.add_song(sample_song)
        song = db.get_song(song_id)
        with pytest.raises(ValueError):
            db.update_song(song, "not_a_real_column", 1)
    def test_update_song_persists_completions(self, db, sample_song):
        # this key used to raise ValueError
        song = db.get_song(db.add_song(sample_song))
        db.update_song(song, "completions", song.completions + 1)
        assert db.get_song(song.id).completions == song.completions + 1
    def test_increments_do_not_depend_on_the_loaded_song(self, db, sample_song):
        song_id = db.add_song(sample_song)
        assert [db.increment_plays(song_id), db.increment_plays(song_id)] == [11, 12]  # sample_song starts at 10
        assert db.increment_completions(song_id) == 1
        song = db.get_song(song_id)
        assert (song.plays, song.completions) == (12, 1)
    def test_increment_unknown_song_raises(self, db):
        with pytest.raises(ValueError):
            db.increment_plays(99)
    def test_listening_time_adds_up_per_song_and_in_total(self, db, sample_song):
        song_id = db.add_song(sample_song)
        assert db.listened == 0.0
        assert [db.add_listened(song_id, 30.0), db.add_listened(song_id, 12.5)] == [30.0, 42.5]
        assert db.listened == 42.5
    def test_listening_time_for_an_unknown_song_raises(self, db):
        with pytest.raises(ValueError):
            db.add_listened(99, 30.0)
    def test_delete_song_by_filepath(self, db, sample_song):
        db.add_song(sample_song)
        db.delete_song("filepath", sample_song.filepath)
        assert db.get_all_songs() == []
    def test_delete_song_invalid_key_raises(self, db, sample_song):
        db.add_song(sample_song)
        with pytest.raises(ValueError):
            db.delete_song("not_a_real_column", "x")
    def test_duplicate_filepath_is_rejected(self, db, sample_song):
        first_id = db.add_song(sample_song)
        second_id = db.add_song(sample_song)
        assert first_id is not None
        assert second_id is None
        assert db.library_count == 1
    def test_multiple_artists_are_split_and_linked(self, db, tmp_path):
        song = make_song(tmp_path, "multi.mp3", artist="Artist A, Artist B")
        song_id = db.add_song(song)
        fetched = db.get_song(song_id)
        assert len(fetched.artist_ids) == 2
        assert set(_artist_names(db)) == {"Artist A", "Artist B"}
    def test_empty_artist_string_creates_blank_named_artist(self, db, tmp_path):
        # Documents current behaviour rather than endorsing it:
        # _split_artists("") -> [""], so a song with no artist tag at all
        # gets linked to an artists row literally named "".
        song = make_song(tmp_path, "noartist.mp3", artist="")
        song_id = db.add_song(song)
        fetched = db.get_song(song_id)
        assert len(fetched.artist_ids) == 1
        assert "" in _artist_names(db)


class TestAlbum:
    def test_add_song_creates_album_with_artist_and_year(self, db, tmp_path):
        song = make_song(
            tmp_path, "album1.mp3",
            album="My Album", album_artist="My Artist", artist="My Artist", year=2020,
        )
        db.add_song(song)
        albums = db.get_all_albums()
        assert len(albums) == 1
        assert albums[0].name == "My Album"
        assert albums[0].artist == "My Artist"
        assert albums[0].year == 2020
    def test_song_without_album_creates_no_album_row(self, db, tmp_path):
        song = make_song(tmp_path, "noalbum.mp3", album="")
        song_id = db.add_song(song)
        assert db.get_all_albums() == []
        assert db.get_song(song_id).album == ""
    def test_same_name_by_two_album_artists_is_two_albums(self, db, tmp_path):
        for artist in ("Queen", "ABBA"):
            db.add_song(make_song(tmp_path, f"{artist}.mp3", artist=artist, album="Greatest Hits", album_artist=artist))
        assert {(a.name, a.artist) for a in db.get_all_albums()} == {("Greatest Hits", "Queen"), ("Greatest Hits", "ABBA")}
    def test_compilation_is_one_album_under_its_album_artist(self, db, tmp_path):
        for artist in ("Queen", "ABBA"):
            db.add_song(make_song(tmp_path, f"{artist}.mp3", artist=artist, album="Hits 80", album_artist="Various Artists"))
        assert [(a.name, a.artist) for a in db.get_all_albums()] == [("Hits 80", "Various Artists")]
    def test_missing_album_artist_falls_back_to_the_first_artist(self, db, tmp_path):
        db.add_song(make_song(tmp_path, "a.mp3", artist="Queen, David Bowie", album="Hot Space"))
        db.add_song(make_song(tmp_path, "b.mp3", artist="Queen", album="Hot Space", album_artist="Queen"))
        assert [(a.name, a.artist) for a in db.get_all_albums()] == [("Hot Space", "Queen")]
    def test_get_album_aggregates_tracks_and_duration(self, db, tmp_path):
        for i, dur in enumerate([100.0, 150.0, 50.0], start=1):
            db.add_song(make_song(tmp_path, f"t{i}.mp3", album="Compilation", track_number=i, duration=dur))
        album_id = db.get_all_albums()[0].id
        album = db.get_album(album_id)
        assert album.tracks == 3
        assert album.duration == 300.0
    def test_get_songs_from_album_ordered_by_track_number(self, db, tmp_path):
        db.add_song(make_song(tmp_path, "c.mp3", album="Ordered", track_number=3, title="Track C"))
        db.add_song(make_song(tmp_path, "a.mp3", album="Ordered", track_number=1, title="Track A"))
        db.add_song(make_song(tmp_path, "b.mp3", album="Ordered", track_number=2, title="Track B"))
        album_id = db.get_all_albums()[0].id
        songs = db.get_songs_from_album(album_id)
        assert [s.title for s in songs] == ["Track A", "Track B", "Track C"]


class TestPlaylist:
    def test_add_and_get_playlist(self, db):
        pid = db.add_playlist(Playlist(name="Chill", description="chill vibes", created=time()))
        playlist = db.get_playlist(pid)
        assert playlist.name == "Chill"
        assert playlist.description == "chill vibes"
        assert playlist.tracks == 0
        assert playlist.duration == 0
    def test_duplicate_playlist_name_raises(self, db):
        db.add_playlist(Playlist(name="Dup", description="", created=time()))
        with pytest.raises(DuplicatePlaylistError):
            db.add_playlist(Playlist(name="Dup", description="", created=time()))
        assert len(db.get_all_playlists()) == 1
    def test_update_playlist_fields_persists_both(self, db):
        pid = db.add_playlist(Playlist(name="Old Name", description="old", created=time()))
        db.update_playlist_fields(pid, "New Name", "new desc")
        reloaded = db.get_playlist(pid)
        assert (reloaded.name, reloaded.description) == ("New Name", "new desc")
    def test_renaming_to_a_taken_name_changes_neither_field(self, db):
        db.add_playlist(Playlist(name="Taken", description="", created=time()))
        pid = db.add_playlist(Playlist(name="Mine", description="old", created=time()))
        with pytest.raises(DuplicatePlaylistError):
            db.update_playlist_fields(pid, "Taken", "new desc")
        reloaded = db.get_playlist(pid)
        assert (reloaded.name, reloaded.description) == ("Mine", "old")
    def test_update_playlist_fields_unknown_id_raises(self, db):
        with pytest.raises(ValueError):
            db.update_playlist_fields(99, "Name", "")
    def test_add_song_to_playlist_preserves_insertion_order(self, db, tmp_path):
        pid = db.add_playlist(Playlist(name="Ordered", description="", created=time()))
        id1 = db.add_song(make_song(tmp_path, "first.mp3", title="First"))
        id2 = db.add_song(make_song(tmp_path, "second.mp3", title="Second"))
        id3 = db.add_song(make_song(tmp_path, "third.mp3", title="Third"))
        db.add_song_to_playlist(id2, pid)
        db.add_song_to_playlist(id3, pid)
        db.add_song_to_playlist(id1, pid)
        ordered_titles = [s.title for s in db.get_songs_from_playlist(pid)]
        assert ordered_titles == ["Second", "Third", "First"]
    def test_duplicate_song_in_playlist_is_ignored_not_duplicated(self, db, tmp_path):
        pid = db.add_playlist(Playlist(name="NoDupes", description="", created=time()))
        song_id = db.add_song(make_song(tmp_path, "once.mp3"))
        db.add_song_to_playlist(song_id, pid)
        db.add_song_to_playlist(song_id, pid)  # duplicate; composite PK (song_id, playlist_id)
        assert len(db.get_songs_from_playlist(pid)) == 1
    def test_get_all_playlists_reports_actual_duration(self, db, tmp_path):
        pid = db.add_playlist(Playlist(name="DurationCheck", description="", created=time()))
        id1 = db.add_song(make_song(tmp_path, "one.mp3", duration=100.0))
        id2 = db.add_song(make_song(tmp_path, "two.mp3", duration=250.0))
        db.add_song_to_playlist(id1, pid)
        db.add_song_to_playlist(id2, pid)
        listed = next(p for p in db.get_all_playlists() if p.id == pid)
        assert listed.duration == 350.0


""" NOTE: For later consideration / implementation, these pages are unused in the main app
class TestArtist:
    pass

class TestGenre:
    pass
"""


class TestLibrary:
    def test_scan_library_counts_matching_extensions(self, db, tmp_path):
        (tmp_path / "a.mp3").write_bytes(b"")
        (tmp_path / "b.flac").write_bytes(b"")
        (tmp_path / "notes.txt").write_bytes(b"")  # not a recognised extension
        count = db.scan_library(str(tmp_path))
        assert count == 2
    def test_scan_library_uppercase_extension_is_still_counted(self, db, tmp_path):
        (tmp_path / "a.MP3").write_bytes(b"")
        count = db.scan_library(str(tmp_path))
        assert count == 1
    def test_scan_library_skips_extensionless_and_dotted_names(self, db, tmp_path):
        (tmp_path / "README").write_bytes(b"")
        (tmp_path / "01. Intro.mp3").write_bytes(b"")
        assert db.scan_library(str(tmp_path)) == 1
    def test_interrupted_import_commits_nothing(self, db, tmp_path, monkeypatch):
        for name in ("a.mp3", "b.mp3", "c.mp3"):
            (tmp_path / name).write_bytes(b"")
        real_insert, inserted = Database._insert_song, []
        def insert(self, cursor, song):
            if len(inserted) == 1:
                raise KeyboardInterrupt  # the user quits mid-import
            inserted.append(song)
            return real_insert(self, cursor, song)
        monkeypatch.setattr(Database, "_insert_song", insert)
        with pytest.raises(KeyboardInterrupt):
            db.import_library(str(tmp_path))
        monkeypatch.undo()
        assert db.get_all_songs() == []  # one transaction: nothing half-imported is left behind
    def test_count_library_counts_songs_and_what_they_link_to(self, db, sample_song):
        assert db.count_library() == (0, 0, 0)
        db.add_song(sample_song)
        db.add_song(dataclasses.replace(sample_song, title="second", filepath="/second.mp3"))
        assert db.count_library() == (2, 1, 1)  # same album and artist
        db.purge_library(lambda: None)
        assert db.count_library() == (0, 0, 0)
    async def test_import_library_adds_songs_with_fallback_metadata(self, db, tmp_path):
        (tmp_path / "song1.mp3").write_bytes(b"not real audio")
        (tmp_path / "song2.flac").write_bytes(b"not real audio either")
        (tmp_path / "cover.jpg").write_bytes(b"ignored, not a recognised extension")
        db.import_library(str(tmp_path))
        titles = sorted(s.title for s in db.get_all_songs())
        # mutagen can't parse either fake file, so Song.from_file falls
        # back to the filename and duration=0.0 -- exercised here as the
        # real, un-mocked integration path.
        assert titles == ["song1.mp3", "song2.flac"]
        assert db.library_count == 2
    async def test_import_library_reports_progress_via_callbacks(self, db, tmp_path):
        (tmp_path / "song1.mp3").write_bytes(b"")
        (tmp_path / "song2.mp3").write_bytes(b"")
        seen_paths = []
        progress_values = []
        finished = {}
        db.import_library(
            str(tmp_path),
            path_callback=seen_paths.append,
            progress_callback=progress_values.append,
            finish_callback=lambda cnt: finished.update(count=cnt),
        )
        assert len(seen_paths) == 2
        assert progress_values == [1, 2]
        assert finished == {"count": 2}
    async def test_import_library_twice_adds_nothing_the_second_time(self, db, tmp_path):
        (tmp_path / "song1.mp3").write_bytes(b"")
        (tmp_path / "song2.mp3").write_bytes(b"")
        counts = []
        db.import_library(str(tmp_path), finish_callback=counts.append)
        db.import_library(str(tmp_path), finish_callback=counts.append)
        assert counts == [2, 0]
        assert db.library_count == 2
    async def test_import_library_counts_only_new_songs(self, db, tmp_path):
        (tmp_path / "known.mp3").write_bytes(b"")
        db.import_library(str(tmp_path))
        (tmp_path / "new.mp3").write_bytes(b"")
        counts, progress = [], []
        db.import_library(str(tmp_path), progress_callback=progress.append, finish_callback=counts.append)
        assert counts == [1]
        assert progress == [1, 2]  # progress counts every song file seen, so it reaches the scan total
        assert db.library_count == 2
    async def test_import_library_skips_extensionless_file(self, db, tmp_path):
        (tmp_path / "LICENSE").write_bytes(b"")
        db.import_library(str(tmp_path))
        assert db.get_all_songs() == []

    def test_update_library_detects_orphan_and_ghost(self, db, tmp_path):
        # ghost: present in the DB, missing from disk -> should be deleted
        ghost_song = make_song(tmp_path, "ghost.mp3")
        db.add_song(ghost_song)
        # orphan: present on disk, missing from the DB -> should be added
        (tmp_path / "orphan.mp3").write_bytes(b"")
        results = {}
        db.update_library(str(tmp_path), lambda o, g, u: results.update(orphans=o, ghosts=g, updated=u))
        assert results["orphans"] == 1
        assert results["ghosts"] == 1
        remaining = [s.filepath for s in db.get_all_songs()]
        assert ghost_song.filepath not in remaining
        assert str(tmp_path / "orphan.mp3") in remaining
    def test_update_library_skips_extensionless_file(self, db, tmp_path):
        (tmp_path / "Makefile").write_bytes(b"")
        db.update_library(str(tmp_path), lambda o, g, u: None)
        assert db.get_all_songs() == []
    def test_update_library_does_not_delete_uppercase_extension_files(self, db, tmp_path):
        song = make_song(tmp_path, "Song.MP3")
        db.add_song(song)
        (tmp_path / "Song.MP3").write_bytes(b"")  # the file genuinely still exists on disk
        db.update_library(str(tmp_path), lambda o, g, u: None)
        remaining = [s.filepath for s in db.get_all_songs()]
        assert song.filepath in remaining

    def test_purge_library_clears_all_tables(self, db, sample_song):
        pid = db.add_playlist(Playlist(name="Gone Soon", description="", created=time()))
        song_id = db.add_song(sample_song)
        db.add_song_to_playlist(song_id, pid)

        db.purge_library(lambda: None)

        assert db.library_count == 0
        assert db.get_all_albums() == []
        assert db.get_all_playlists() == []
    def test_purge_library_resets_autoincrement(self, db, tmp_path):
        first_id = db.add_song(make_song(tmp_path, "first.mp3"))
        assert first_id == 1

        db.purge_library(lambda: None)

        second_id = db.add_song(make_song(tmp_path, "second.mp3"))
        assert second_id == 1  # IDs restart rather than continuing from 2

    def test_plays_completions_and_duration_aggregate_across_songs(self, db, tmp_path):
        id1 = db.add_song(make_song(tmp_path, "s1.mp3", duration=100.0))
        id2 = db.add_song(make_song(tmp_path, "s2.mp3", duration=200.0))
        db.update_song(db.get_song(id1), "plays", 5)
        db.update_song(db.get_song(id2), "plays", 3)
        assert db.plays == 8
        assert db.library_duration == 300.0
        assert db.library_count == 2
    def test_aggregate_properties_on_empty_library(self, db):
        assert db.plays == 0
        assert db.completions == 0
        assert db.library_count == 0
        assert db.library_duration == 0.0


class TestScrobbles:
    def test_come_back_whole_and_oldest_first(self, db):
        new, old = Scrobble("B", "Trễ giờ cơm", 20, "Al", "AA", 2, 90), Scrobble("黒", "黒い涙", 10)
        db.add_scrobble("ann", new)
        db.add_scrobble("ann", old)
        assert repr([s for _, s in db.get_scrobbles("ann")]) == repr([old, new])  # last.fm must get 20, and 20.0 == 20
    def test_limit(self, db):
        for t in range(60):
            db.add_scrobble("ann", Scrobble("A", "T", t))
        assert [s.started_at for _, s in db.get_scrobbles("ann")] == list(range(50))
    def test_plays_with_one_start_time_keep_the_order_they_were_saved_in(self, db):
        ids = [db.add_scrobble("ann", Scrobble("A", title, 10)) for title in "zyxabc"]
        assert [i for i, _ in db.get_scrobbles("ann", limit=4)] == ids[:4]
    def test_users_never_mix_and_case_does_not_matter(self, db):
        db.add_scrobble("Ann", Scrobble("A", "T", 1))
        db.add_scrobble("bob", Scrobble("A", "T", 2))
        assert [s.started_at for _, s in db.get_scrobbles("ann")] == [1]
        db.delete_scrobbles_except("ANN")
        assert len(db.get_scrobbles("Ann")) == 1 and db.get_scrobbles("bob") == []
    def test_deleting_all_but_no_one_deletes_all(self, db):
        db.add_scrobble("ann", Scrobble("A", "T", 1))
        db.add_scrobble("bob", Scrobble("A", "T", 2))
        db.delete_scrobbles_except("")
        assert db.get_scrobbles("ann") == db.get_scrobbles("bob") == []
    def test_delete_by_id(self, db):
        play = Scrobble("A", "T", 1)
        ids = [db.add_scrobble("ann", play) for _ in range(5)]  # the same play five times is five rows
        db.delete_scrobbles(ids[::2])  # last.fm can answer for only some plays of a batch
        assert db.get_scrobbles("ann") == [(ids[1], play), (ids[3], play)]
        db.delete_scrobbles([])
        assert len(db.get_scrobbles("ann")) == 2
    def test_purge_keeps_them(self, db):
        db.add_scrobble("ann", Scrobble("A", "T", 1))
        db._purge_database()
        assert [s for _, s in db.get_scrobbles("ann")] == [Scrobble("A", "T", 1)]
    def test_an_id_is_never_used_again(self, db):
        """A delete that comes late, after the table was emptied, must not hit a newer play."""
        sent = db.add_scrobble("ann", Scrobble("A", "T", 1))
        db.delete_scrobbles_except("")
        db._purge_database()
        db.add_scrobble("ann", Scrobble("A", "T", 2))
        db.delete_scrobbles([sent])
        assert [s.started_at for _, s in db.get_scrobbles("ann")] == [2]
    def test_a_locked_database_raises_and_changes_nothing(self, db, monkeypatch):
        """An import holds the lock for minutes, so callers must see the failure to try again."""
        monkeypatch.setattr("app.core.database.connect", partial(sqlite3.connect, timeout=0))
        kept = db.add_scrobble("ann", Scrobble("A", "T", 1))
        with closing(sqlite3.connect(db.db_path)) as importing:
            importing.execute("BEGIN EXCLUSIVE")
            for access in (
                lambda: db.add_scrobble("ann", Scrobble("A", "T", 2)),
                lambda: db.get_scrobbles("ann"),
                lambda: db.delete_scrobbles([kept]),
                lambda: db.delete_scrobbles_except("bob"),
            ):
                with pytest.raises(sqlite3.OperationalError, match="locked"):
                    access()
        assert db.get_scrobbles("ann") == [(kept, Scrobble("A", "T", 1))]
