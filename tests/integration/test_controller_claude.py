import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock, create_autospec

import pytest

from app.core.config import Configuration
from app.core.controller import LibraryController
from app.core.database import DuplicatePlaylistError
from app.core.scrobble import Scrobble
from app.core.textual.messages import DatabaseUpdate


@pytest.fixture
def controller(db):
    """A real temp Database; post_message records what the controller sends to the app."""
    posted = []
    app = SimpleNamespace(db=db, cf=create_autospec(Configuration, instance=True, spec_set=True), post_message=posted.append)
    controller = LibraryController(app)
    controller.posted = posted  # test-only handle
    return controller


def refreshes(controller):
    return [(m.target, m.song_id) for m in controller.posted if isinstance(m, DatabaseUpdate)]


def add_song(db, sample_song):
    return db.add_song(sample_song)


class TestCounters:
    def test_record_play_counts_once_and_refreshes_that_row(self, controller, db, sample_song):
        song_id = add_song(db, sample_song)
        assert controller.record_play(song_id) == sample_song.plays + 1
        assert db.get_song(song_id).plays == sample_song.plays + 1
        assert refreshes(controller) == [("songs", song_id)]
    def test_record_completion_counts_once_and_refreshes_that_row(self, controller, db, sample_song):
        song_id = add_song(db, sample_song)
        before = db.get_song(song_id).completions
        assert controller.record_completion(song_id) == before + 1
        assert db.get_song(song_id).completions == before + 1
        assert refreshes(controller) == [("songs", song_id)]
    def test_missing_song_raises_and_refreshes_nothing(self, controller):
        with pytest.raises(ValueError):
            controller.record_play(404)
        assert refreshes(controller) == []
    def test_record_listening_adds_time_without_a_refresh(self, controller, db, sample_song):
        song_id = add_song(db, sample_song)
        assert controller.record_listening(song_id, 30.0) == 30.0
        assert db.listened == 30.0
        assert refreshes(controller) == []  # no table shows it; Statistics reads it when shown


class TestScrobbles:
    def test_saving_and_deleting_post_nothing(self, controller, db):
        first, second = Scrobble("A", "T", 1), Scrobble("A", "T", 2)
        sent = controller.save_scrobble("ann", first)
        kept = controller.save_scrobble("ann", second)
        assert db.get_scrobbles("ann") == [(sent, first), (kept, second)]
        controller.delete_scrobbles([sent])
        assert db.get_scrobbles("ann") == [(kept, second)]
        controller.save_scrobble("bob", first)
        controller.delete_scrobbles_except("ann")
        assert (len(db.get_scrobbles("ann")), db.get_scrobbles("bob")) == (1, [])
        assert controller.posted == []  # no table shows unsent plays
    @pytest.mark.parametrize("write, db_method", [
        (lambda c: c.save_scrobble("ann", Scrobble("A", "T", 1)), "add_scrobble"),
        (lambda c: c.delete_scrobbles([1]), "delete_scrobbles"),
        (lambda c: c.delete_scrobbles_except("ann"), "delete_scrobbles_except"),
    ])
    def test_a_locked_database_raises_and_posts_nothing(self, controller, db, monkeypatch, write, db_method):
        """Callers try again only if they see the failure. A hidden one loses a play, or sends it twice."""
        monkeypatch.setattr(db, db_method, Mock(side_effect=sqlite3.OperationalError("database is locked")))
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            write(controller)
        assert controller.posted == []


class TestPlaylists:
    def test_create_writes_and_refreshes_playlists(self, controller, db):
        playlist_id = controller.create_playlist("Gym", "loud")
        playlist = db.get_playlist(playlist_id)
        assert (playlist.name, playlist.description) == ("Gym", "loud")
        assert playlist.created > 0
        assert refreshes(controller) == [("playlists", None)]
    def test_duplicate_create_raises_and_refreshes_nothing(self, controller):
        controller.create_playlist("Gym", "")
        controller.posted.clear()
        with pytest.raises(DuplicatePlaylistError):
            controller.create_playlist("Gym", "again")
        assert refreshes(controller) == []
    def test_edit_writes_both_fields_and_refreshes(self, controller, db):
        playlist_id = controller.create_playlist("Gym", "old")
        controller.posted.clear()
        controller.edit_playlist(playlist_id, "Chill", "new")
        playlist = db.get_playlist(playlist_id)
        assert (playlist.name, playlist.description) == ("Chill", "new")
        assert refreshes(controller) == [("playlists", None)]
    def test_edit_to_a_taken_name_changes_nothing(self, controller, db):
        controller.create_playlist("Chill", "")
        gym = controller.create_playlist("Gym", "old")
        controller.posted.clear()
        with pytest.raises(DuplicatePlaylistError):
            controller.edit_playlist(gym, "Chill", "new")
        playlist = db.get_playlist(gym)
        assert (playlist.name, playlist.description) == ("Gym", "old")
        assert refreshes(controller) == []
    def test_add_song_to_playlist_writes_and_refreshes(self, controller, db, sample_song):
        song_id = add_song(db, sample_song)
        playlist_id = controller.create_playlist("Gym", "")
        controller.posted.clear()
        controller.add_song_to_playlist(song_id, playlist_id)
        assert [s.id for s in db.get_songs_from_playlist(playlist_id)] == [song_id]
        assert refreshes(controller) == [("playlists", None)]


class TestLibrary:
    def test_import_returns_the_count_and_refreshes_all(self, controller, db, tmp_path):
        library = tmp_path / "library"
        library.mkdir()
        for name in ("a.mp3", "b.wav", "notes.txt"):
            (library / name).write_bytes(b"")
        seen = []
        assert controller.import_library(str(library), progress_callback=seen.append) == 2
        assert db.library_count == 2
        assert seen == [1, 2]
        assert refreshes(controller) == [("all", None)]
    def test_update_returns_added_removed_updated_and_refreshes_all(self, controller, db, tmp_path):
        library = tmp_path / "library"
        library.mkdir()
        (library / "a.mp3").write_bytes(b"")
        controller.import_library(str(library))
        controller.posted.clear()
        (library / "a.mp3").unlink()
        (library / "b.mp3").write_bytes(b"")
        assert controller.update_library(str(library)) == (1, 1, 0)
        assert db.library_count == 1
        assert refreshes(controller) == [("all", None)]
    def test_purge_empties_the_library_and_refreshes_all(self, controller, db, sample_song):
        add_song(db, sample_song)
        controller.purge_library()
        assert db.library_count == 0
        assert refreshes(controller) == [("all", None)]
    def test_reset_restores_the_config_and_purges(self, controller, db, sample_song):
        add_song(db, sample_song)
        controller.reset()
        controller.app.cf.reset_config.assert_called_once_with()
        assert db.library_count == 0
        assert refreshes(controller) == [("all", None)]
    def test_purge_keeps_unsent_scrobbles_and_reset_deletes_them(self, controller, db):
        controller.save_scrobble("ann", Scrobble("A", "T", 1))
        controller.purge_library()
        assert len(db.get_scrobbles("ann")) == 1
        controller.reset()
        assert db.get_scrobbles("ann") == []
    def test_reset_finishes_when_the_scrobbles_cannot_be_deleted(self, controller, db, sample_song, monkeypatch, caplog):
        add_song(db, sample_song)
        monkeypatch.setattr(db, "delete_scrobbles_except", Mock(side_effect=sqlite3.Error("database is damaged")))
        controller.reset()
        controller.app.cf.reset_config.assert_called_once_with()
        assert db.library_count == 0
        assert refreshes(controller) == [("all", None)]
        assert "database is damaged" in caplog.text
