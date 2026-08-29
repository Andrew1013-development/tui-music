from textual import on
from textual.app import ComposeResult
from textual.screen import Screen
from textual.containers import Horizontal, Vertical, Grid
from textual.widget import Widget
from textual.widgets import ContentSwitcher, Static, Button, Footer, Label, ProgressBar
from textual.binding import Binding
from rich.spinner import Spinner

from core.setup_audio import SetupAudioPlayback
from core.messages import AppRestart

class WelcomeScreen(Screen):
    PAGE_IDS = ["first-start", "appearance", "library-selection", "playback-settings", "online", "library-scanning", "setup-finished"]
    BINDINGS = [
        Binding("left", "retreat_page", "Previous page"),
        Binding("right", "advance_page", "Next page"),
        Binding("?", "toggle_tip", "Tip")
    ]
    cur_page = 0

    def __init__(self):
        super().__init__()
        self._sap = SetupAudioPlayback()
    def compose(self) -> ComposeResult:
        with Horizontal(id="brand-bar"):
            yield Label("TUIMusic", id="brand-badge")
            yield Label("Setup - ? of ?", id="setup-progress")
        with ContentSwitcher(initial=self.PAGE_IDS[0], id="page-switcher"):
            yield FirstStartPage(id="first-start")
            yield AppearancePage(id="appearance")
            yield LibrarySelectionPage(id="library-selection")
            yield PlaybackSettingsPage(id="playback-settings")
            yield OnlinePage(id="online")
            yield LibraryScanningPage(id="library-scanning")
            yield SetupFinishedPage(id="setup-finished")
        yield Footer()
    def _update(self) -> None:
        self.query_one("#page-switcher", ContentSwitcher).current = self.PAGE_IDS[self.cur_page]
        self.query_one("#setup-progress", Static).content = f"Setup - {self.cur_page + 1} of {len(self.PAGE_IDS)}"
    def on_mount(self):
        self._sap.start_bgm()
        self._update()
    def on_unmount(self):
        self._sap.teardown()
    def action_advance_page(self) -> None:
        if self.cur_page < len(self.PAGE_IDS) - 1:
            self.cur_page += 1
        self._update()
    def action_retreat_page(self):
        if self.cur_page > 0:
            self.cur_page -= 1
        self._update()
    def action_toggle_tip(self):
        pass
        
class FirstStartPage(Vertical):
    def compose(self) -> ComposeResult:
        yield Static("Welcome to TUIMusic!")
        yield Static("A music player for the terminal.")

class AppearancePage(Vertical):
    def compose(self) -> ComposeResult:
        yield Static("Appearance")
        yield Static("Choose a theme of your liking")

class LibrarySelectionPage(Vertical):
    def compose(self) -> ComposeResult:
        yield Static("Music Library")
        yield Static("Where do you store your music?")

class PlaybackSettingsPage(Vertical):
    def compose(self) -> ComposeResult:
        yield Static("Playback")
        yield Static("Defaults are pre-selected. Most users can just press Next.")

class OnlinePage(Vertical):
    def compose(self) -> ComposeResult:
        yield Static("Online")
        yield Static("online features page goes here")

class StatsCard(Vertical):
    def __init__(self, border_title: str, **kwargs):
        super().__init__(**kwargs)
        self.border_title = border_title
    def compose(self) -> ComposeResult:
        yield Static("Songs: 65")
        yield Static("Albums: 33")
        yield Static("Artists: 63")

class LibraryScanningPage(Vertical):
    def compose(self) -> ComposeResult:
        yield Static("Scanning your library...")
        yield Static("E:\\python\\tui-music\\ac8.mp3", id="file-progress")
        yield ProgressBar()
        yield StatsCard(border_title="Scanning stats")
        yield Static("69 / 420 files", id="file-counter")

class SetupFinishedPage(Vertical):
    def compose(self) -> ComposeResult:
        yield Static("setup finished")
        yield Button("restart", id="restart-button")
    @on(Button.Pressed, "#restart-button")
    def complete_setup(self):
        self.post_message(AppRestart())
        