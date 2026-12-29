from contextlib import contextmanager

from just_playback.playback import MiniaudioError
from textual.widgets import DataTable

from ...core.models import Song

class SongTable(DataTable):
    """A table with one row per song, keyed by song id, and a column keyed "Plays"."""

    def on_data_table_row_selected(self, event: DataTable.RowSelected):
        self.play_song(self.app.db.get_song(event.row_key.value))
    def play_song(self, song: Song):
        for event in self.screen.tracker.flush(): # the previous song's listening time since its last save
            self.screen.count_event(event)
        self.screen.query_one("PlaybackInfo").update_info(song)
        self.app.rp.update(song)
        try:
            self.app.ap.play(song.filepath)
            self.screen.tracker.start(song.id, song.duration)
        except MiniaudioError:
            self.screen.tracker.stop() # the previous song was unloaded, which isn't a completion
            self.notify("This track could not be played.", title="Audio playback", severity="error")
        self.screen.ui_timer.resume()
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
