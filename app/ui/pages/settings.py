import logging

from textual import on, work
from textual.app import ComposeResult
from textual.containers import VerticalScroll, VerticalGroup, HorizontalGroup
from textual.widgets import Static, Input, Button, Select, Label, Rule

from ...core.textual.messages import AppReset
from ..modals import ResetModal
from ..components.options import OnlineOptions, PlaybackOptions
from ..components.theme import ThemePicker

logger = logging.getLogger(__name__)

class SettingsSection(VerticalGroup):
    pass

class SettingsPage(VerticalScroll):
    def compose(self) -> ComposeResult:
        # library settings
        yield Static("Library", classes="section-heading")
        with VerticalGroup():
            yield Static("Library path (absolute directory)")
            yield Input(id="library_path")
            with HorizontalGroup():
                yield Button("Import", id="import_button")
                yield Button("Update", id="update_button")
                yield Button("Purge", id="purge_button")
        with HorizontalGroup(classes="settings-inline"):
            yield Label("Update library")
            yield Select([("On startup", 0), ("On interval", 1), ("Manual", 2)], id="library_update")
        yield Rule()
        # playback settings, with the startup ones (first setup shows the same controls)
        yield Static("Playback", classes="section-heading")
        yield PlaybackOptions()
        yield Rule()
        # online settings
        yield Static("Online", classes="section-heading")
        yield OnlineOptions()
        yield Rule()
        # debug settings
        yield Static("Debug", classes="section-heading")
        with HorizontalGroup(classes="settings-inline"):
            yield Label("Logging level")
            yield Select([("INFO", logging.INFO), ("DEBUG", logging.DEBUG), ("WARNING", logging.WARNING), ("ERROR", logging.ERROR), ("CRITICAL", logging.CRITICAL)], id="logging_level")
        with HorizontalGroup():
            yield Button("Clear logs")
        yield Rule()
        # appearance settings
        yield Static("Appearance", classes="section-heading")
        yield ThemePicker()
        yield Rule()
        # update settings
        yield Static("Update", classes="section-heading")
        yield Rule()
        # advanced settings
        yield Static("Advanced", classes="section-heading")
        with HorizontalGroup():
            yield Button("Reset", variant="error", id="reset-button")
        with HorizontalGroup():
            yield Button("Export configuration")
    def on_mount(self):
        self.query_one("#library_path", Input).value = self.app.cf.library_path
        self.query_one("#library_update", Select).value = self.app.cf.library_update
        self.query_one("#logging_level", Select).value = self.app.cf.logging_level
    def on_select_changed(self, event: Select.Changed):
        match (event.select.id):
            case "library_update":
                self.app.cf.library_update = event.value
    @on(Button.Pressed, "#import_button")
    def import_library(self):
        path = self.query_one("#library_path", Input).value
        self.notify(f"Importing library from {path}...", title="Library")
        self.app.cf.library_path = path
        self._import_library(path)
    @work(thread=True, exclusive=True, group="library") # blocking: walks the folder and reads every new file's tags
    def _import_library(self, path: str):
        import_cnt = self.app.library.import_library(path)
        self.app.call_from_thread(self._post_import_library, import_cnt)
    @on(Button.Pressed, "#update_button")
    def update_library(self):
        self.notify("Updating library...", title="Library")
        self._update_library(self.app.cf.library_path)
    @work(thread=True, exclusive=True, group="library")
    def _update_library(self, path: str):
        counts = self.app.library.update_library(path)
        self.app.call_from_thread(self._post_update_library, *counts)
    @on(Button.Pressed, "#purge_button")
    def purge_library(self):
        self.notify("Purging library...", title="Library")
        self.screen.tracker.stop() # song ids restart after a purge, so a later count could hit another song
        self.app.library.purge_library()
        self._post_purge_library()
    @on(Button.Pressed, "#reset-button")
    def reset(self):
        self.app.push_screen(ResetModal(), self._reset_confirmed)
    def _reset_confirmed(self, confirmed: bool | None):
        if confirmed:
            self.post_message(AppReset()) # the orchestrator stops playback, resets and opens setup
    def _post_import_library(self, import_cnt: int):
        self.notify(f"Imported {import_cnt} songs.", title="Library")
    def _post_update_library(self, orphan_cnt: int, ghost_cnt: int, update_cnt: int):
        self.notify(f"Added {orphan_cnt} songs, removed {ghost_cnt} songs and updated {update_cnt} songs.", title="Library")
    def _post_purge_library(self):
        self.notify("Purging complete.", title="Library")
    