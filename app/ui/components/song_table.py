from contextlib import contextmanager

from textual.widgets import DataTable

from ...core.models import Song

class SongTable(DataTable):
    """A table with one row per song, keyed by song id, and a column keyed "Plays"."""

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
