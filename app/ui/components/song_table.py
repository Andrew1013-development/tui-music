from contextlib import contextmanager

from just_playback.playback import MiniaudioError
from textual.widgets import DataTable

from ...core.models import Song

REMOVED = "This song is no longer in the library."

class SongPlayer:
    """Plays a song picked in a list of songs: the album and playlist tables, and the songs tab's list."""

    def play_song_id(self, song_id: int):
        """Play a listed song as the library has it now. A list can lag the library: an Update removes songs in a
        thread, and the list catches up when the removal's DatabaseUpdate arrives."""
        song = self.app.db.get_song(int(song_id))
        if song is None:
            self.notify(REMOVED, title="Library", severity="warning")
            return
        self.play_song(song)

    def play_song(self, song: Song, position: float = 0.0, paused: bool = False):
        """Play song from position seconds (a restored session), paused there if paused. Starting a song counts nothing."""
        for event in self.screen.tracker.flush(): # the previous song's listening time since its last save
            self.screen.count_event(event)
        info = self.screen.query_one("PlaybackInfo")
        info.update_info(song)
        if position:
            info.update_progress(position)
        self.app.rp.update(song, position)
        if paused:
            self.app.rp.pause(position)
        try:
            self.app.ap.play(song.filepath, position, paused)
            self.screen.tracker.start(song.id, song.duration)
            self.screen.tracker.seeked(self.app.ap.current_time) # not position: the player rounds it down to a frame, which would look like a loop
            self.screen.now_playing = song
        except (MiniaudioError, FileNotFoundError): # FileNotFoundError: moved or deleted since the last import
            self.screen.tracker.stop() # the previous song was unloaded, which isn't a completion
            self.screen.now_playing = None
            self.notify("This track could not be played.", title="Audio playback", severity="error")
        self.screen.ui_timer.resume()

class SongTable(SongPlayer, DataTable):
    """A table with one row per song, keyed by song id, and a column keyed "Plays"."""

    def on_data_table_row_selected(self, event: DataTable.RowSelected):
        self.play_song_id(event.row_key.value)
    @contextmanager
    def keep_cursor(self):
        """Rebuild the rows inside this block; the cursor returns to its song if that song is still listed."""
        row_key = None
        if self.is_valid_row_index(self.cursor_row):
            row_key = self.ordered_rows[self.cursor_row].key
        yield
        if row_key in self.rows:
            self.move_cursor(row=self.get_row_index(row_key), animate=False)
    def update_song(self, song: Song):
        """Refresh one song's row in place, if it is listed."""
        if str(song.id) in self.rows:
            self.update_cell(str(song.id), "Plays", song.plays)
