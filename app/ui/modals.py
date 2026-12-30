from textual import on
from textual.app import ComposeResult
from textual.screen import ModalScreen, Screen
from textual.binding import Binding
from textual.containers import HorizontalGroup, VerticalGroup, Container
from textual.widgets import Static, Button, Label, Input, OptionList, Select
from textual.validation import Length
from textual.coordinate import Coordinate

from ..core.database import DuplicatePlaylistError
from ..core.models import Song, Playlist
from ..core.textual.messages import AppExit
from ..core.helpers import format_time
from .components.song_table import REMOVED

class QuitModal(ModalScreen):
    def compose(self) -> ComposeResult:
        with VerticalGroup():
            yield Label("Are you sure you want to quit?")
            with HorizontalGroup(id="buttons"):
                yield Button("Yes", variant="error", id="yes_button")
                yield Button("No", variant="primary", id="no_button")
    @on(Button.Pressed, "#yes_button")
    def quit_modal(self):
        self.post_message(AppExit()) # the orchestrator saves the session first
    @on(Button.Pressed, "#no_button")
    def dismiss_modal(self):
        self.app.pop_screen()

class ResetModal(ModalScreen[bool]):
    """Asks before Reset empties the library and restores the default settings. Only the Reset button returns True."""
    AUTO_FOCUS = "#cancel-reset" # Enter straight away keeps everything
    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def compose(self) -> ComposeResult:
        with VerticalGroup():
            yield Label("Reset TUIMusic?", id="reset-title")
            yield Static("This deletes every song, playlist and play count from the library and restores the default settings. Your music files are not touched.")
            with HorizontalGroup(id="reset-buttons"):
                yield Button("Cancel", variant="primary", id="cancel-reset")
                yield Button("Reset", variant="error", id="confirm-reset")
    @on(Button.Pressed, "#confirm-reset")
    def confirm(self):
        self.dismiss(True)
    @on(Button.Pressed, "#cancel-reset")
    def action_cancel(self):
        self.dismiss(False)

class PropertiesModal(ModalScreen):    
    song: Song

    def __init__(self, song: Song):
        super().__init__()
        self.song = song
    def compose(self) -> ComposeResult:
        with HorizontalGroup(id="modal_container"):
            with VerticalGroup(classes="column"):
                with VerticalGroup(classes="field"):
                    yield Static("Title")
                    yield Static(self.song.title)
                with VerticalGroup(classes="field"):
                    yield Static("Album")
                    yield Static(self.song.album)
                with VerticalGroup(classes="field"):
                    yield Static("Track")
                    yield Static(str(self.song.track_number) if self.song.track_number else "")
                with VerticalGroup(classes="field"):
                    yield Static("Year")
                    yield Static(str(self.song.year) if self.song.year else "")
            with VerticalGroup(classes="column"):
                with VerticalGroup(classes="field"):
                    yield Static("Artist")
                    yield Static(self.song.artist)
                with VerticalGroup(classes="field"):
                    yield Static("Album artist")
                    yield Static(self.song.album_artist)
                with VerticalGroup(classes="field"):
                    yield Static("Length")
                    yield Static(f"{format_time(self.song.duration)} / {round(self.song.duration, 2)} seconds")
                with VerticalGroup(classes="field"):
                    yield Static("File path")
                    yield Static(self.song.filepath)
        yield Button("Edit", id="edit_button")
        yield Button("Close", id="#close_button")
    def on_mount(self):
        self.query_one("#modal_container", HorizontalGroup).border_title = "Properties"
    @on(Button.Pressed, "#edit_button")
    def edit_metadata(self):
        pass
    @on(Button.Pressed, "#close_button")
    def dismiss_modal(self):
        self.app.pop_screen()

class PlaylistCreateModal(ModalScreen):
    def compose(self) -> ComposeResult:
        with Container():
            yield Static("Playlist name")
            yield Input(id="playlist_name", validators=Length(minimum=1))
            yield Static("Playlist description")
            yield Input(id="playlist_description")
            with HorizontalGroup():
                yield Button("Create", id="create_button", disabled=True)
                yield Button("Back", id="back_button")
    @on(Input.Changed, "#playlist_name")
    def validate_playlist(self, event: Input.Changed):
        if not event.validation_result.is_valid:
            self.query_one("#create_button", Button).disabled = True
        else:
            self.query_one("#create_button", Button).disabled = False
    @on(Button.Pressed, "#create_button")
    def create_playlist(self):
        try:
            self.app.library.create_playlist(
                self.query_one("#playlist_name", Input).value,
                self.query_one("#playlist_description", Input).value,
            )
        except DuplicatePlaylistError as e: # stay open so the user can pick another name
            self.notify(str(e), title="Playlists", severity="error")
            return
        self.notify(f"Created playlist \"{self.query_one("#playlist_name", Input).value}\"", title="Playlists")
        self.app.pop_screen()
    @on(Button.Pressed, "#back_button")
    def dismiss_modal(self):
        self.dismiss()

class PlaylistEditModal(ModalScreen):
    playlist: Playlist

    def __init__(self, playlist: Playlist):
        super().__init__()
        self.playlist = playlist
    def compose(self) -> ComposeResult:
        yield Static("Playlist name")
        yield Input(self.playlist.name, id="playlist_name", validators=Length(minimum=1))
        yield Static("Playlist description")
        yield Input(self.playlist.description, id="playlist_description")
        with HorizontalGroup():
            yield Button("Edit", id="edit_button")
            yield Button("Back", id="back_button")
    @on(Input.Changed, "#playlist_name")
    def validate_playlist(self, event: Input.Changed):
        if not event.validation_result.is_valid:
            self.query_one("#edit_button", Button).disabled = True
        else:
            self.query_one("#edit_button", Button).disabled = False
    @on(Button.Pressed, "#edit_button")
    def edit_playlist(self):
        try:
            self.app.library.edit_playlist(
                self.playlist.id,
                self.query_one("#playlist_name", Input).value,
                self.query_one("#playlist_description", Input).value,
            )
        except DuplicatePlaylistError as e:
            self.notify(str(e), title="Playlists", severity="error")
            return
        self.notify(f"Saved playlist \"{self.query_one("#playlist_name", Input).value}\"", title="Playlists")
        self.dismiss()
    @on(Button.Pressed, "#back_button")
    def dismiss_modal(self):
        self.dismiss()

class PlaylistSelectionModal(ModalScreen):
    song_id: int
    playlist_id: int

    def __init__(self, song_id: int):
        super().__init__()
        self.song_id = song_id
    def compose(self) -> ComposeResult:
        with Container():
            yield Static("Add to playlist")
            yield Select([(pl.name, pl.id) for pl in self.app.db.get_all_playlists()], allow_blank=False, type_to_search=True)
            with HorizontalGroup():
                yield Button("Add", id="add_button")
                yield Button("Cancel", id="cancel_button")
    def on_select_changed(self, event: Select.Changed):
        self.playlist_id = int(event.value)
    @on(Button.Pressed, "#add_button")
    def add_to_playlist(self):
        self.app.library.add_song_to_playlist(self.song_id, self.playlist_id)
        self.dismiss()
    @on(Button.Pressed, "#cancel_button")
    def dismiss_modal(self):
        self.dismiss()

class ContextMenu(Screen):
    y: int
    song_id: int

    OFFSET_TOP = 8 # accounting for app bar + tab bar + other elements above
    BINDINGS = [
        Binding("escape", "dismiss"),
        Binding("m", "dismiss"),
    ]

    def __init__(self, y: int, song_id: int):
        super().__init__()
        self.y = y
        self.song_id = song_id
    def compose(self) -> ComposeResult:
        with Container():
            yield OptionList(
                "Properties",
                "Add to playlist",
                "Add to queue",
            )
    def on_mount(self):
        self.query_one(Container).styles.margin = (self.y + self.OFFSET_TOP, 0, 0, 0)
    def on_option_list_option_selected(self, event: OptionList.OptionSelected):
        self.dismiss()
        match str(event.option.prompt):
            case "Properties":
                song = self.app.db.get_song(self.song_id)
                if song is None: # removed since the list was drawn
                    self.app.notify(REMOVED, title="Library", severity="warning")
                else:
                    self.app.push_screen(PropertiesModal(song))
            case "Add to playlist":
                self.app.push_screen(PlaylistSelectionModal(self.song_id))
            case "Add to queue":
                pass
        