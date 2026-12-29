from contextlib import contextmanager

from just_playback.playback import MiniaudioError
from textual.widgets import DataTable

from ...core.models import Song

class SongTable(DataTable):
    """A table with one row per song, keyed by song id, and a column keyed "Plays"."""

    def on_data_table_row_selected(self, event: DataTable.RowSelected):
        self.play_song(self.app.db.get_song(event.row_key.value))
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
            self.screen.tracker.seeked(position) # not a loop back to the start
            self.screen.now_playing = song
        except (MiniaudioError, FileNotFoundError): # FileNotFoundError: moved or deleted since the last import
            self.screen.tracker.stop() # the previous song was unloaded, which isn't a completion
            self.screen.now_playing = None
            self.notify("This track could not be played.", title="Audio playback", severity="error")
        self.screen.ui_timer.resume()
    def _update_dimensions(self, new_rows):
        # DataTable measures every cell of every new row to size auto-width columns, and each measurement asks the OS for
        # the terminal's size: most of the time 10,000 rows took. With fixed widths and one-line rows nothing needs it.
        if not any(column.auto_width for column in self.columns.values()) and not any(
                self.rows[key].auto_height for key in new_rows if key in self.rows):
            new_rows = ()
        super()._update_dimensions(new_rows) # still sets the scrollable size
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
