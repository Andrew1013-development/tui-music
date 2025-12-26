from textual import on
from textual.app import ComposeResult
from textual.screen import ModalScreen
from textual.containers import HorizontalGroup, VerticalGroup
from textual.widgets import Static, Button, Label

from core.models import Song
from core.helpers import format_time

class VolumeModal(ModalScreen):    
    def __init__(self, volume: int):
        super().__init__()
        self._volume = volume
    def compose(self) -> ComposeResult:
        yield Static(f"Volume: {self._volume}%")
    

class QuitModal(ModalScreen):
    def compose(self) -> ComposeResult:
        yield Static("Are you sure you want to quit?")
        with HorizontalGroup():
            yield Button("Yes", variant="error", id="yes_button")
            yield Button("No", variant="primary", id="no_button")
    @on(Button.Pressed, "#yes_button")
    def quit_modal(self):
        self.app.exit()
    @on(Button.Pressed, "#no_button")
    def dismiss_modal(self):
        self.app.pop_screen()

class PropertiesModal(ModalScreen):    
    _song: Song

    def __init__(self, song: Song):
        super().__init__()
        self._song = song
    def compose(self) -> ComposeResult:
        with HorizontalGroup(id="modal_container"):
            with VerticalGroup(classes="column"):
                with VerticalGroup(classes="field"):
                    yield Static("Title")
                    yield Static(self._song.title)
                with VerticalGroup(classes="field"):
                    yield Static("Album")
                    yield Static(self._song.album)
                with VerticalGroup(classes="field"):
                    yield Static("Track")
                    yield Static(str(self._song.track_number))
                with VerticalGroup(classes="field"):
                    yield Static("Year")
                    yield Static(str(self._song.year) if self._song.year else "")
            with VerticalGroup(classes="column"):
                with VerticalGroup(classes="field"):
                    yield Static("Artist")
                    yield Static(self._song.artist)
                with VerticalGroup(classes="field"):
                    yield Static("Album artist")
                    yield Static(self._song.album_artist)
                with VerticalGroup(classes="field"):
                    yield Static("Length")
                    yield Static(f"{format_time(self._song.duration)} / {round(self._song.duration, 2)} seconds")
                with VerticalGroup(classes="field"):
                    yield Static("File path")
                    yield Static(self._song.filepath)
        yield Button("Close")
    def on_mount(self):
        self.query_one("#modal_container", HorizontalGroup).border_title = "Properties"
    def on_button_pressed(self, event: Button.Pressed):
        self.app.pop_screen()