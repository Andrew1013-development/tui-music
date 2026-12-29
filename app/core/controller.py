import logging
from time import time
from typing import Callable

from textual.app import App

from .models import Playlist
from .textual.messages import DatabaseUpdate

logger = logging.getLogger(__name__)

class LibraryController:
    """
    Owns every library write: each method writes through Database, then posts the DatabaseUpdate that refreshes the UI.
    A failed write raises and posts nothing.

    Safe on any thread: every Database call opens its own connection, and App.post_message is thread-safe.
    The counters, import, update, purge and reset block, so call them from a thread worker when the UI must stay responsive.
    """
    app: App

    def __init__(self, app: App):
        self.app = app
    def _refresh(self, target: str, song_id: int | None = None) -> None:
        self.app.post_message(DatabaseUpdate(target, song_id=song_id))
    # play counting
    def record_play(self, song_id: int) -> int:
        """:raises ValueError: no song has this id"""
        plays = self.app.db.increment_plays(song_id)
        self._refresh("songs", song_id)
        return plays
    def record_completion(self, song_id: int) -> int:
        """:raises ValueError: no song has this id"""
        completions = self.app.db.increment_completions(song_id)
        self._refresh("songs", song_id)
        return completions
    def record_listening(self, song_id: int, seconds: float) -> float:
        """
        Add listening time to a song. Posts no refresh: no table shows it, and Statistics reads it each time it is shown.

        :raises ValueError: no song has this id
        """
        return self.app.db.add_listened(song_id, seconds)
    # playlists
    def create_playlist(self, name: str, description: str) -> int:
        """:raises DuplicatePlaylistError: another playlist has this name"""
        playlist_id = self.app.db.add_playlist(Playlist(name=name, description=description, created=time()))
        self._refresh("playlists")
        return playlist_id
    def edit_playlist(self, playlist_id: int, name: str, description: str) -> None:
        """:raises DuplicatePlaylistError: another playlist has this name"""
        self.app.db.update_playlist_fields(playlist_id, name, description)
        self._refresh("playlists")
    def add_song_to_playlist(self, song_id: int, playlist_id: int) -> None:
        self.app.db.add_song_to_playlist(song_id, playlist_id)
        self._refresh("playlists")
    # library
    def import_library(
        self,
        library_path: str,
        path_callback: Callable[[str], None] | None = None,
        progress_callback: Callable[[int], None] | None = None,
    ) -> int:
        """Import the songs not yet in the database. The callbacks run on the calling thread. Returns the number added."""
        result = []
        self.app.db.import_library(library_path, path_callback, progress_callback, result.append)
        self._refresh("all")
        return result[0]
    def update_library(self, library_path: str) -> tuple[int, int, int]:
        """Match the database to the files on disk. Returns the songs added, removed and updated."""
        result = []
        self.app.db.update_library(library_path, lambda *counts: result.append(counts))
        self._refresh("all")
        return result[0]
    def purge_library(self) -> None:
        """Delete every song, album, artist and playlist. Song ids restart from 1."""
        self.app.db.purge_library(lambda: None)
        self._refresh("all")
    def reset(self) -> None:
        """Restore the default config, which starts first setup on the next launch, and purge the library."""
        self.app.cf.reset_config()
        self.purge_library()
