from just_playback.playback import MiniaudioError
from datetime import date

from textual import on
from textual.reactive import reactive
from textual.app import ComposeResult
from textual.containers import Horizontal, HorizontalGroup, Vertical
from textual.widgets import OptionList, Button, Static, Label, DataTable
from textual.widgets.option_list import Option
from textual.coordinate import Coordinate

from .songs import PlaybackInfo
from ..components.song_table import SongTable
from ...core.models import Playlist
from ...core.helpers import hash_string_to_color, format_time, format_time_full
from ..modals import PlaylistCreateModal, PlaylistEditModal

class PlaylistsPage(Horizontal):
    def compose(self) -> ComposeResult:
        yield PlaylistsSidebar(id="playlists_sidebar")
        yield PlaylistsDetails(id="playlists_details")

class PlaylistOption(Option):
    playlist_id: int

    def __init__(self, name: str, playlist_id: int):
        super().__init__(name)
        self.playlist_id = playlist_id

class PlaylistsSidebar(Vertical):
    playlists: reactive[list[Playlist]] = reactive([])

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
    def compose(self) -> ComposeResult:
        yield OptionList(
            *[PlaylistOption(p.name, p.id) for p in self.playlists]
        )    
        yield Button("Create playlist")
    def on_mount(self):
        self.playlists = self.app.db.get_all_playlists()
    def on_focus(self):
        self.query(OptionList).focus()
    def on_option_list_option_selected(self, event: OptionList.OptionSelected):
        self.screen.query_one(PlaylistsDetails).update_playlist(self.app.db.get_playlist(event.option.playlist_id))
    async def watch_playlists(self):
        await self.recompose()
    @on(Button.Pressed)
    def create_playlist(self):
        self.app.push_screen(PlaylistCreateModal())

class PlaylistsDetails(Vertical):
    playlist: Playlist | None = None
    
    HEADERS = [
        ("Title", "Plays", "Duration")
    ]

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
    def compose(self) -> ComposeResult:
        yield Static(id="playlist_art")
        yield Label("----", id="playlist_name")
        yield Label("----", id="playlist_description")
        with HorizontalGroup():
            yield Label("----", id="playlist_tracks")
            yield Label(" • ")
            yield Label("----", id="playlist_duration")
        yield Label("----", id="playlist_created")
        with HorizontalGroup():
            yield Button("Edit", id="edit_button", disabled=True)
            yield Button("Delete", id="delete_button", disabled=True)
        yield SongTable(id="playlist_songs")
    def on_mount(self):
        playlist_songs = self.query_one("#playlist_songs", DataTable)
        playlist_songs.add_columns(*[(name, name) for name in self.HEADERS[0]])
        playlist_songs.cursor_type = "row"
    def on_focus(self):
        self.query_one("#playlist_songs", DataTable).focus()
    def on_data_table_row_selected(self, event: DataTable.RowSelected):
        song = self.app.db.get_song(event.row_key.value)
        self.query_one("#playlist_songs", DataTable).update_cell_at(Coordinate(event.cursor_row, 1), song.plays + 1)
        self.screen.query_one(PlaybackInfo).update_info(song)
        self.app.rp.update(song)
        try:
            self.app.ap.play(song.filepath)
        except MiniaudioError:
            self.notify("This track could not be played.", title="Audio playback", severity="error")
        self.screen.ui_timer.resume()
    @on(Button.Pressed, "#edit_button")
    def edit_playlist(self):
        self.app.push_screen(PlaylistEditModal(self.playlist))
    def update_playlist(self, playlist: Playlist):
        playlist_songs = self.query_one("#playlist_songs", SongTable)
        if self.playlist is None or self.playlist.id != playlist.id:
            playlist_songs.clear() # another playlist starts at the top, even if it shares the highlighted song
        self.playlist = playlist
        bg_color = hash_string_to_color(playlist.name)
        self.query_one("#playlist_name", Label).content = playlist.name
        self.query_one("#playlist_description", Label).content = playlist.description
        self.query_one("#playlist_tracks", Label).content = f"{playlist.tracks} songs"
        self.query_one("#playlist_duration", Label).content = format_time_full(playlist.duration)
        self.query_one("#playlist_created", Label).content = f"Created on {date.fromtimestamp(playlist.created)}"
        self.query_one("#playlist_art", Static).content = bg_color
        self.query_one("#playlist_art", Static).styles.background = bg_color
        self.query_one("#edit_button", Button).disabled = False
        self.query_one("#delete_button", Button).disabled = False
        with playlist_songs.keep_cursor():
            playlist_songs.clear()
            for index, song in enumerate(self.app.db.get_songs_from_playlist(playlist.id), 1):
                playlist_songs.add_row(
                    song.title,
                    song.plays,
                    format_time(song.duration),
                    key=str(song.id),
                    label=str(index)
                )