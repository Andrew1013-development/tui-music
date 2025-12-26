from datetime import datetime

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.style import Style
from textual.containers import Horizontal, HorizontalGroup, Vertical
from textual.widgets import Input, DataTable, Label, ProgressBar, Log
from textual.coordinate import Coordinate
from textual.fuzzy import Matcher

from ui.modals import PropertiesModal

from core.models import Song
from core.helpers import format_time

SONGS_HEADERS = [
    ("Title", "Artist", "Album", "Year", "Plays", "Duration")
]

class SongsPage(Vertical):
    def compose(self) -> ComposeResult:
        yield SongsSearch(id="songs_search")
        yield SongsView()
    @on(Input.Changed, "#songs_search")
    def filter_songs(self, event: Input.Changed):
        results = []
        search_query = event.value
        songs_view = self.app.query_one(SongsView)

        if not search_query:
            songs_view.update_view(songs_view.songs)
            return

        matcher = Matcher(search_query, match_style=Style(bold=True, underline=True))
        for song in songs_view.songs:
            search_score = matcher.match(f"{song.title} {song.artist} {song.album}")
            if search_score > 0:
                results.append((search_score, song))
        results.sort(key=lambda x: x[0], reverse=True)
        songs_view.update_view([item[1] for item in results], matcher)

class SongsSearch(Input):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.placeholder = "Search for a song here..."

class SongsView(DataTable):
    songs: list[Song] = []

    BINDINGS = [
        Binding("1", "rewind", "Rewind"),
        Binding("2", "fast_forward", "Fast forward"),
        Binding("p", "properties", "Properties"),
        Binding("l", "lyrics", "Lyrics")
    ]
    
    def on_mount(self) -> None:
        self.add_columns(*SONGS_HEADERS[0])
        self.cursor_type = "row"
        self.fixed_columns = 1
        self.songs = self.app.db.get_all_songs()
        self.update_view(self.songs)
    def update_view(self, songs: list[Song], matcher: Matcher | None = None):
        self.clear()
        for song in songs:
            title = song.title
            artist = song.artist
            album = song.album
            if matcher:
                title = matcher.highlight(title)
                artist = matcher.highlight(artist)
                album = matcher.highlight(album)
            self.add_row(
                title,
                artist,
                album,
                song.year,
                song.plays,
                format_time(song.duration),
                key=str(song.id)
            )
    def on_data_table_row_selected(self, event: DataTable.RowSelected):
        song = self.app.db.get_song(event.row_key.value)
        self.update_cell_at(Coordinate(event.cursor_row, 4), song.plays + 1)
        self.app.query_one(PlaybackInfo).update_info(song)
        #self.app.rp.update(song)
        self.app.ap.play(song.filepath)
        self.app._ui_timer.resume()        
    def action_rewind(self):
        self.app._ui_timer.pause()
        self.app.ap.seek(-self.app.cf.playback_interval)
        self.app._ui_timer.resume()
    def action_fast_forward(self):
        self.app._ui_timer.pause()
        self.app.ap.seek(self.app.cf.playback_interval)
        self.app._ui_timer.resume()
    def action_properties(self) -> None:
        song = self.app.db.get_song(self.coordinate_to_cell_key(Coordinate(self.cursor_row, 0)).row_key.value)
        self.app.push_screen(PropertiesModal(song))

class PlaybackInfo(Vertical):
    def compose(self) -> ComposeResult:
        # row 1: song progress bar (replacing border from last PlaybackInfo)
        yield ProgressBar(total=100, show_bar=True, show_percentage=False, show_eta=False, id="song_progress")
        # row 2: song playback / controls
        with Horizontal():
            # column 1: playback information
            with Horizontal(id="playback_info"):
                yield Label("--:--:--", id="song_playtime")
                yield Label(" / ")
                yield Label("--:--:--", id="song_length")
            # column 2: song information
            with Vertical(id="song_info"):
                yield Label("----", id="song_name")
                with Horizontal():
                    yield Label("----", id="song_artist")
                    yield Label(" • ")
                    yield Label("----", id="song_album")
                    yield Label(" • ")
                    yield Label(str(datetime.today().date().strftime("%A, %B %d, %Y")), id="song_year")
            # column 3: playback controls
            with Vertical(id="playback_controls"):
                with Horizontal():
                    yield Label(id="volume")
                with Horizontal():
                    yield Label("Loop: off", id="loop")
                    yield Label(" | ")
                    yield Label("Shuffle: off", id="shuffle")
    def update_progress(self, progress: float) -> None:
        self.query_one("#song_progress", ProgressBar).update(progress=progress)
        self.query_one("#song_playtime", Label).update(format_time(progress))
    def finish_progress(self, total: float) -> None:
        self.update_progress(total)
    def update_info(self, song: Song) -> None:
        self.query_one("#song_name", Label).update(song.title)
        self.query_one("#song_playtime", Label).update(format_time(h=(song.duration >= 3600.0)))
        self.query_one("#song_length", Label).update(format_time(song.duration))
        self.query_one("#song_artist", Label).update(song.artist if song.artist else "----")
        self.query_one("#song_album", Label).update(song.album if song.album else "----")
        self.query_one("#song_year", Label).update(str(song.year) if song.year else "----")
        self.query_one("#song_progress", ProgressBar).update(progress=0.0, total=song.duration)
        self.app.db.update_song(song, {"plays": song.plays + 1})
    def update_controls(self, volume: int, loop: bool, shuffle: bool) -> None:
        self.query_one("#volume", Label).update(content=f"{volume}%")
        self.query_one("#loop", Label).update(content=f"Loop: {"on" if loop else "off"}")
        self.query_one("#shuffle", Label).update(content=f"Shuffle: {"on" if shuffle else "off"}")