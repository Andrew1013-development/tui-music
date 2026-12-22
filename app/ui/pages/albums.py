from just_playback.playback import MiniaudioError

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import VerticalScroll, Grid, HorizontalGroup, VerticalGroup, Vertical
from textual.widget import Widget
from textual.widgets import ContentSwitcher, Static, Label, DataTable
from textual.coordinate import Coordinate
from textual.reactive import reactive

from .songs import PlaybackInfo
from ..components.song_table import SongTable
from ...core.models import Album
from ...core.helpers import hash_string_to_color, format_time, format_time_full

class AlbumsPage(VerticalScroll):
    def compose(self) -> ComposeResult:
        with ContentSwitcher(initial="albums_grid", id="albums_switcher"):
            yield AlbumsGrid(id="albums_grid")
            yield AlbumsDetails(id="albums_details")
    def on_focus(self):
        album_switcher = self.query_one(ContentSwitcher)
        if album_switcher.visible_content:
            album_switcher.visible_content.focus()

class AlbumsGrid(Grid):
    can_focus = True
    
    GRID_SIZE = 5
    BINDINGS = [
        Binding("left", "navigate(-1, 0)"),
        Binding("right", "navigate(1, 0)"),
        Binding("up",  "navigate(0, -1)"),
        Binding("down", "navigate(0, 1)"),
        Binding("tab", "unfocus"),
    ]

    albums: reactive[list[Album]] = reactive([])
    current_index: int

    def compose(self) -> ComposeResult:
        for album in self.albums:
            yield AlbumsWidget(album.id, album.name, album.artist, album.year)
    def on_mount(self):
        self.albums = self.app.db.get_all_albums()
        self.current_index = 0
    def on_focus(self):
        self.children[self.current_index].focus()
    async def watch_albums(self):
        self.current_index = 0
        await self.recompose()
    def action_navigate(self, dx: int, dy: int):
        self.current_index += dx + dy * self.GRID_SIZE
        if dy:
            if self.current_index >= len(self.children):
                self.current_index = self.current_index % self.GRID_SIZE
            if self.current_index < 0:
                self.current_index += len(self.children) // self.GRID_SIZE * self.GRID_SIZE
        else: 
            self.current_index = self.current_index % len(self.children)
        self.children[self.current_index].focus()
    def action_unfocus(self):
        # focus the tab heading of the page
        self.screen.focus_next("ContentTabs")

class AlbumsWidget(Widget):
    FOCUS_ON_CLICK = True
    can_focus = True

    album_id: int
    album_name: str
    album_artist: str
    album_year: str

    BINDINGS = [
        Binding("enter", "select")
    ]

    def __init__(self, album_id: int, album_name: str, album_artist: str, album_year: int):
        super().__init__()
        self.album_id = album_id
        self.album_name = album_name
        self.album_artist = album_artist
        self.album_year = str(album_year) if album_year else ""
    def compose(self) -> ComposeResult:
        yield Static(id="album_art")
        yield Static(self.album_name, id="album_name")
        yield Static(self.album_artist, id="album_artist")
        yield Static(self.album_year, id="album_year")
    def on_mount(self):
        bg_color = hash_string_to_color(self.album_name)
        self.query_one("#album_art", Static).content = bg_color
        self.query_one("#album_art", Static).styles.background = bg_color
    def on_click(self):
        self.action_select()
    def action_select(self):
        albums_switcher = self.screen.query_one("#albums_switcher", ContentSwitcher)
        albums_details = self.screen.query_one("#albums_details", AlbumsDetails)

        albums_details.update_album(self.app.db.get_album(self.album_id))
        albums_switcher.current = "albums_details"  

        albums_details.focus()

class AlbumsDetails(Vertical):
    can_focus = True

    HEADERS = [
        ("#", "Title", "Plays", "Duration")
    ]

    BINDINGS = [
        Binding("escape", "return", show=False)
    ]

    def compose(self) -> ComposeResult:
        yield Static(id="album_art")
        with VerticalGroup():
            yield Label(id="album_name")
            yield Label(id="album_artist")
            with HorizontalGroup():
                yield Label(id="album_year")
                yield Label(" • ")
                yield Label("0 songs", id="album_tracks")
                yield Label(" • ")
                yield Label("0 minutes 0 seconds", id="album_duration")
        yield SongTable(id="album_songs")
    def on_mount(self):
        album_songs = self.query_one("#album_songs", DataTable)
        album_songs.add_columns(*[(name, name) for name in self.HEADERS[0]])
        album_songs.cursor_type = "row"
    def on_focus(self):
        self.query_one("#album_songs", DataTable).focus()
    def on_data_table_row_selected(self, event: DataTable.RowSelected):
        song = self.app.db.get_song(event.row_key.value)
        self.query_one("#album_songs", DataTable).update_cell_at(Coordinate(event.cursor_row, 2), song.plays + 1)
        self.screen.query_one(PlaybackInfo).update_info(song)
        self.app.rp.update(song)
        try:
            self.app.ap.play(song.filepath)
        except MiniaudioError:
            self.notify("This track could not be played.", title="Audio playback", severity="error")
        self.screen.ui_timer.resume()
    def action_return(self):
        albums_switcher = self.screen.query_one("#albums_switcher", ContentSwitcher)
        albums_switcher.current = "albums_grid"
        if albums_switcher.visible_content:
            albums_switcher.visible_content.focus()
    def update_album(self, album: Album):
        bg_color = hash_string_to_color(album.name)
        self.query_one("#album_name", Label).content = album.name
        self.query_one("#album_artist", Label).content = album.artist
        self.query_one("#album_year", Label).content = str(album.year) if album.year else "----"
        self.query_one("#album_tracks", Label).content = f"{album.tracks} songs"
        self.query_one("#album_duration", Label).content = format_time_full(album.duration)
        self.query_one("#album_art", Static).content = bg_color
        self.query_one("#album_art", Static).styles.background = bg_color
        album_songs = self.query_one("#album_songs", SongTable)
        with album_songs.keep_cursor():
            album_songs.clear()
            for song in self.app.db.get_songs_from_album(album.id):
                album_songs.add_row(
                    song.track_number if song.track_number != 0 else "",
                    song.title,
                    song.plays,
                    format_time(song.duration),
                    key=str(song.id)
                )
