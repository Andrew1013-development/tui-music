from textual.app import ComposeResult
from textual.containers import Grid
from textual.widgets import Static

class ThemePreview(Grid):
    def compose(self) -> ComposeResult:
        # header row
        yield Static("Title", classes="header cell")
        yield Static("Artist", classes="header cell")
        yield Static("Album", classes="header cell")
        # row 1
        yield Static("song1", classes="highlight-column cell")
        yield Static("artist1", classes="normal-column cell")
        yield Static("album1", classes="normal-column cell")
        # row 2
        yield Static("song2", classes="selected-column cell")
        yield Static("artist2", classes="selected-column cell")
        yield Static("album2", classes="selected-column cell")
    